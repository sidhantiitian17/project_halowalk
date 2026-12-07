"""W23 venue Wi-Fi hybrid and USB-tethered phone campaigns."""

import argparse
import json
import os
from contextlib import contextmanager
from dataclasses import dataclass
import ipaddress
from pathlib import Path
import re
import shutil
import signal
import sys
import time
from uuid import uuid4

from hw import phone, run as hw, state, wifi_ap
from hw.common import (
    ARMS, GATEWAY, INTERNET, PEER, PHONE, PHONE_NET, PYTHON, SERVERS, STOP_SIGNALS,
    VETH, W19_REPS, WIFI_STA, Runner, cleanup_signals, defer_signals, on_signal,
    read_json, root_only, write_json,
)
from hw.forwarding import pair_rules
from hw.run_wifi import failure

CLASSES = {
    "hybrid": "hybrid (physical phone over venue Wi-Fi, emulated WAN)",
    "physical": "physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether)",
}
# Dry-run and test placeholders only. Live runs read the gateway address from the Wi-Fi interface and the
# phone address from HALO_PHONE_IP (DHCP changes both between sessions).
VENUE_CLIENT, VENUE_HOST = "192.168.1.120", "192.168.1.115"


def venue_addresses(run, address):
    """Return (phone, gateway) for the venue subnet; the phone must share the gateway's Wi-Fi subnet."""
    host = str(address.ip)
    client = os.environ.get("HALO_PHONE_IP", "").strip() or (VENUE_CLIENT if run.dry else "")
    if not client:
        raise RuntimeError("HALO_PHONE_IP is not set (the phone's current venue Wi-Fi IPv4 address; see .env.example)")
    phone = ipaddress.IPv4Address(client)
    if phone not in address.network or str(phone) == host:
        raise RuntimeError(f"phone {client} must be another address on the venue Wi-Fi subnet {address.network}")
    return client, host
HOTSPOT, SSID = "HALO-Walk-AP", "HALO-Walk-Test"
REGDOM = "IN"
TABLE = "halo_w23_guard"
PLAN = (20.0, 4.0)
STOP_BYTES = 800_000_000
RESERVE_BYTES = 50_000_000
PHONE_WAIT = 90


class BudgetStop(RuntimeError):
    pass


class BypassOrLoop(RuntimeError):
    pass


@dataclass(frozen=True)
class USB:
    dev: str
    address: str
    gateway: str


def record(run, path, doc):
    if not run.dry:
        write_json(path, doc, durable=True)


def route(run, target, dev, *args, source=None):
    rows = state.json_cmd(run, "ip", "-j", "-4", "route", "get", target, *args)
    if not run.dry and (len(rows) != 1 or rows[0].get("dev") != dev
                        or (source and rows[0].get("prefsrc") != source)):
        raise RuntimeError(f"route to {target} must use {dev}, got {rows}")
    return rows


def global_address(run, dev, *, dry_address):
    rows = state.json_cmd(run, "ip", "-j", "-4", "addr", "show", "dev", dev)
    if run.dry:
        return ipaddress.IPv4Interface(dry_address)
    addresses = [ipaddress.IPv4Interface(f"{addr['local']}/{addr['prefixlen']}")
                 for row in rows for addr in row["addr_info"] if addr["scope"] == "global"]
    if len(addresses) != 1:
        raise RuntimeError(f"expected one global IPv4 address on {dev}")
    return addresses[0]


def hybrid_rules(network):
    client, host, server = network.client, network.host_source, SERVERS[0]
    return (
        pair_rules("inet", TABLE, WIFI_STA, VETH, f"{client}/32",
                   baseline_forwarding=True, service=server)
        + f"add chain inet {TABLE} prerouting {{ type nat hook prerouting priority dstnat; }}\n"
        + f'add rule inet {TABLE} prerouting iifname "{WIFI_STA}" ip saddr {client} ip daddr {host} '
        f"tcp dport 5201 counter dnat ip to {server}\n"
        + f'add rule inet {TABLE} prerouting iifname "{WIFI_STA}" ip saddr {client} ip daddr {host} '
        f"udp dport {phone.PROBE_PORT} counter dnat ip to {server}\n"
    )


def usb_rules(usb, server, baseline, allowance):
    dev, address = usb.dev, usb.address
    prior = baseline["sysctls"]
    rules = pair_rules("inet", TABLE, WIFI_STA, dev, PHONE_NET,
                       baseline_forwarding=prior.get(wifi_ap.FORWARD) == "1")
    # Shared mode can change IPv4 forwarding on other devices as a side effect.
    for link in baseline["links"]:
        iface = link["ifname"]
        if prior.get(f"net.ipv4.conf.{iface}.forwarding") != "1":
            quoted_iface = iface.replace("\\", "\\\\").replace('"', '\\"')
            rules += f'add rule inet {TABLE} forward iifname "{quoted_iface}" meta nfproto ipv4 counter drop\n'
    for name in ("wifi_probe_in", "wifi_probe_out", "usb_probe_out", "usb_up", "usb_down"):
        rules += f"add counter inet {TABLE} {name}\n"
    return rules + (
        f"add chain inet {TABLE} quarantine {{ type filter hook forward priority -11; policy accept; }}\n"
        + quarantine_rules(usb)
        # Under shared mode only the HTTPS and public ICMP paths need forwarding.
        + f"add chain inet {TABLE} usb_scope {{ type filter hook forward priority -12; policy accept; }}\n"
        f'add rule inet {TABLE} usb_scope iifname "{WIFI_STA}" oifname "{dev}" '
        f"ip daddr {server} tcp dport 443 accept\n"
        f'add rule inet {TABLE} usb_scope iifname "{WIFI_STA}" oifname "{dev}" '
        f"ip daddr {INTERNET} icmp type echo-request accept\n"
        f'add rule inet {TABLE} usb_scope iifname "{WIFI_STA}" oifname "{dev}" counter drop\n'
        f"add quota inet {TABLE} mobile {{ over {allowance} bytes; }}\n"
        f"add chain inet {TABLE} ingress {{ type filter hook prerouting priority -110; policy accept; }}\n"
        f"add chain inet {TABLE} egress {{ type filter hook postrouting priority 110; policy accept; }}\n"
        f'add rule inet {TABLE} ingress iifname "{dev}" quota name mobile drop\n'
        f'add rule inet {TABLE} egress oifname "{dev}" quota name mobile drop\n'
        f'add rule inet {TABLE} ingress iifname "{WIFI_STA}" ip saddr {INTERNET} counter name wifi_probe_in\n'
        f'add rule inet {TABLE} ingress iifname "{WIFI_STA}" ip daddr {INTERNET} counter name wifi_probe_in\n'
        f'add rule inet {TABLE} egress oifname "{WIFI_STA}" ip daddr {INTERNET} counter name wifi_probe_out\n'
        f'add rule inet {TABLE} egress oifname "{dev}" ip saddr {address} ip daddr {INTERNET} '
        f"counter name usb_probe_out\n"
        f'add rule inet {TABLE} ingress iifname "{dev}" ip saddr {server} ip daddr {address} '
        f"tcp sport 443 ct direction reply ct status snat counter name usb_down\n"
        f'add rule inet {TABLE} egress iifname "{WIFI_STA}" oifname "{dev}" ip saddr {address} ip daddr {server} '
        f"tcp dport 443 ct direction original ct status snat counter name usb_up\n"
    )


def quarantine_rules(usb):
    return (f'add rule inet {TABLE} quarantine iifname "{WIFI_STA}" oifname "{usb.dev}" counter drop\n'
            f'add rule inet {TABLE} quarantine iifname "{usb.dev}" oifname "{WIFI_STA}" counter drop\n')


@contextmanager
def boundary(run, out, rules, restore):
    if state.table_handle(run, TABLE) is not None:
        raise RuntimeError(f"existing nft table inet {TABLE}")
    marker = "hw_owner_" + uuid4().hex
    rules = f"create table inet {TABLE}\nadd counter inet {TABLE} {marker}\n" + rules
    if run.dry:
        print(rules, end="", flush=True)
    else:
        (out / "guard.nft").write_text(rules)
    handle = None
    installed = False
    try:
        with defer_signals():
            run.call("nft", "-f", "-", payload=rules)
            installed = True
            handle = state.marked_table_handle(run, marker, table=TABLE)
            if not run.dry and handle is None:
                raise RuntimeError("forward filter ownership could not be verified")
            record(run, out / "guard.json", {"marker": marker, "handle": handle, "table": TABLE})
        yield
    finally:
        with cleanup_signals():
            # A failed restoration must leave the forward filter in place.
            restore()
            if run.dry:
                run.log(("nft", "delete", "table", "inet", "handle", "<guard-handle>"))
            elif installed:
                state.delete_marking_table(run, marker, handle, table=TABLE)


def restore_sysctl(run, key, value):
    if run.dry or state.text_cmd(run, "sysctl", "-n", key).strip() != value:
        run.call("sysctl", "-qw", f"{key}={value}")


def scoped_counters(run):
    rows = state.json_cmd(run, "nft", "-j", "list", "table", "inet", TABLE)
    if run.dry:
        return {}
    return {row["counter"]["name"]: row["counter"]["bytes"] for row in rows["nftables"] if "counter" in row}


class MobileBudget:
    """Track total USB link traffic, including probes, ACKs, retransmits and failed transfers."""

    def __init__(self, run, out, usb):
        self.run, self.out, self.usb = run, out, usb
        self.ifindex, self.last = self.read()

    def read(self):
        rows = state.json_cmd(self.run, "ip", "-j", "-s", "link", "show", "dev", self.usb.dev)
        if self.run.dry:
            return 0, (0, 0)
        link = rows[0]
        stats = link.get("stats64") or link["stats"]
        return link["ifindex"], tuple(stats[direction]["bytes"] for direction in ("rx", "tx"))

    def check(self, label, *, reserve=0):
        index, current = self.read()
        if index != self.ifindex or any(now < old for now, old in zip(current, self.last)):
            raise BudgetStop("USB link identity or byte counters changed")
        self.last = current
        rx, tx = current
        record(self.run, self.out / "mobile-budget.json",
               {"rx_bytes": rx, "tx_bytes": tx, "total_bytes": rx + tx, "limit_bytes": STOP_BYTES,
                "label": label, "reserve_bytes": reserve, "ifindex": index})
        if rx + tx + reserve >= STOP_BYTES:
            raise BudgetStop(f"mobile data stop at {rx + tx} USB bytes ({reserve} bytes reserved)")
        return STOP_BYTES - rx - tx


def usb_link(run):
    links = state.json_cmd(run, "ip", "-j", "link", "show")
    if run.dry:
        return USB("usb0", "192.0.2.2", "192.0.2.1")
    devices = [link["ifname"] for link in links if state.usb_device_name(link["ifname"])
               and (Path("/sys/class/net") / link["ifname"] / "device/driver").resolve().name
               in ("rndis_host", "cdc_ncm", "cdc_ether")]
    if len(devices) != 1:
        raise RuntimeError(f"expected one OPPO USB tether interface, found {devices}")
    dev = devices[0]
    defaults = state.json_cmd(run, "ip", "-j", "-4", "route", "show", "default", "dev", dev)
    if len(defaults) != 1 or not defaults[0].get("gateway") or defaults[0].get("protocol") != "dhcp":
        raise RuntimeError(f"{dev} must have one IPv4 default route from DHCP")
    address = global_address(run, dev, dry_address="192.0.2.2/24")
    gateway = ipaddress.IPv4Address(defaults[0]["gateway"])
    if gateway not in address.network or address.network.overlaps(ipaddress.IPv4Network(PHONE_NET)):
        raise RuntimeError(f"USB gateway/subnet is incompatible with {PHONE_NET}")
    return USB(dev, str(address.ip), str(gateway))


def public_ip(run, dev, log):
    raw = run.call("curl", "-q", "-4", "--interface", dev, "--noproxy", "*", "--fail", "--silent",
                   "--show-error", "--connect-timeout", "5", "--max-time", "8", "--max-filesize", "4096",
                   f"https://{INTERNET}/cdn-cgi/trace", out=log, timeout=10)
    if run.dry:
        return "198.51.100.1" if dev == WIFI_STA else "198.51.100.2"
    ips = [ipaddress.IPv4Address(line[3:]) for line in raw.splitlines() if line.startswith("ip=")]
    if len(ips) != 1 or not ips[0].is_global:
        raise RuntimeError(f"public IPv4 proof missing for {dev}")
    return str(ips[0])


def prove_usb_upstream(run, out, usb, venue_gateway, venue_ip, original_ip):
    route(run, INTERNET, usb.dev, source=usb.address)
    before = scoped_counters(run)
    current = public_ip(run, usb.dev, out / "usb-public-after-hotspot.txt")
    hops = {}
    for ttl in ("1", "2"):
        # ping exits 1 when it receives an ICMP Time Exceeded instead of an Echo Reply.
        result = run.call("bash", "-c", 'ping -4 -n -I "$1" -t "$2" -c 1 -w 3 "$3"; [[ $? -le 1 ]]',
                          "usb-ttl", usb.dev, ttl, INTERNET, out=out / f"usb-ttl-{ttl}.txt", timeout=5)
        hop = re.search(r"^From ([\d.]+)\s+.*Time to live exceeded", result, re.M | re.I)
        if hop:
            hops[ttl] = hop[1]
    after = scoped_counters(run)
    record(run, out / "usb-upstream.json", {"public_ip": current, "venue_public_ip": venue_ip,
                                           "original_usb_ip": original_ip, "hops": hops,
                                           "before": before, "after": after})
    if not run.dry and (current != original_ip or current == venue_ip or hops.get("1") != usb.gateway
                        or hops.get("2") in (None, usb.gateway, venue_gateway, GATEWAY)
                        or any(after[name] != before[name] for name in ("wifi_probe_in", "wifi_probe_out"))
                        or after["usb_probe_out"] <= before["usb_probe_out"]):
        raise BypassOrLoop("USB upstream proof failed (public IPv4, TTL hops or Wi-Fi re-entry)")
    record(run, out / "usb-upstream-verified.json", {"verified": True})


def hotspot_phone(run, out, address):
    def network(client):
        return hw.PhoneNetwork(WIFI_STA, client, str(address.network), str(address.ip),
                               str(address.ip), wifi=True, host_source=str(address.ip))

    expires = time.monotonic() + PHONE_WAIT
    lease_file = Path(f"/var/lib/NetworkManager/dnsmasq-{WIFI_STA}.leases")
    while True:
        neighbors = state.json_cmd(run, "ip", "-j", "-4", "neigh", "show", "dev", WIFI_STA)
        leases = []
        if not run.dry:
            try:
                # Read only the assigned addresses. Never persist DHCP identities.
                leases = [fields[2] for line in lease_file.read_text().splitlines()
                          if len(fields := line.split()) >= 3]
            except FileNotFoundError:
                pass
        clients = dict.fromkeys([PHONE, *leases, *(row["dst"] for row in neighbors if row.get("lladdr"))])
        for client in clients:
            if ipaddress.IPv4Address(client) not in address.network or client == str(address.ip):
                continue
            selected = network(client)
            try:
                route(run, client, WIFI_STA, source=str(address.ip))
                hw.ssh(run, "ready", "--bind-device", out=out / "phone-preflight.json", network=selected, timeout=6)
            except RuntimeError:
                continue
            return selected
        if time.monotonic() >= expires:
            raise RuntimeError(f"OPPO did not answer SSH on {SSID}")
        time.sleep(2)


def trials(run, out, mode, wan, network, server, *, wire_server=None, budget=None):
    all_ok = True
    for arm in ARMS:
        hw.mkdir(run, out / arm)
    for rep in W19_REPS:
        for arm in ARMS:
            folder = out / arm / f"r{rep:02d}"
            hw.mkdir(run, folder)
            hw.describe(run, folder, mode, **{"class": CLASSES[mode]}, arm=arm, rep=rep,
                        server=wire_server or server, path_server=server, lan=network.lan, wan=wan,
                        client=network.client, targets=list(network.targets), step=mode == "hybrid",
                        plan_mbit=list(PLAN))
            try:
                trial(run, folder, mode, arm, wan, network, server, wire_server=wire_server, budget=budget)
            except (BudgetStop, BypassOrLoop):
                raise
            except Exception as error:
                all_ok = False
                failure(run, folder, error)
                if not run.dry:
                    from analysis.score_hw import verified_restore
                    verified_restore(folder / "host")
    return all_ok


def trial(run, out, mode, arm, wan, network, server, *, wire_server=None, budget=None, probe=False):
    step = mode == "hybrid"
    with hw.checkpoint(run, out / "host") as (before, journal), hw.services() as processes:
        if not run.dry:
            state.check_original(before, wan=wan, lan=network.lan, wifi=True)
        journal.claim(modules=True)
        if budget:
            journal.claim(usb_tether=wan)
        if step:
            processes.callback(run.call, *hw.htb_class(PEER, 20, "change"))
        if budget:
            budget.check(f"{arm} setup", reserve=RESERVE_BYTES)
        controller = hw.start_arm(run, out, mode, arm, wan, journal, processes, network=network, rates=PLAN,
                                  proof_flow=(network.client, server, 5201 if step else 443))
        snapshots = {}

        def before_load(direction):
            budget.check(f"{arm} {direction} start", reserve=RESERVE_BYTES)
            snapshots[direction] = scoped_counters(run)

        def after_load(direction):
            budget.check(f"{arm} {direction} end")
            if run.dry:
                return
            doc = read_json(out / f"{direction}.json")
            size = phone.USB_PROBE_BYTES if probe else phone.USB_BYTES
            key = "usb_down" if direction == "download" else "usb_up"
            after = scoped_counters(run)
            deltas = {name: after[name] - snapshots[direction][name] for name in ("usb_up", "usb_down")}
            path = read_json(out / f"{direction}-delta.json")["nft"]
            verified = (doc["load"][f"size_{direction}"] == size
                        and min(deltas.values()) > 0
                        and deltas[key] >= size and path[direction]["bytes"] >= size)
            record(run, out / f"{direction}-usb-path.json", {"usb_bytes": deltas, "verified": verified,
                                                            "payload_bytes": size})
            if not verified:
                raise BypassOrLoop(f"phone {direction} did not traverse Wi-Fi and translated USB")

        try:
            hw.load(run, out, mode, arm, server, wan, step, controller, journal, w19=True, network=network,
                    wire_server=wire_server, directions=("download",) if probe else ("download", "upload"),
                    remote_mode=("usb-probe" if probe else "usb") if budget else None,
                    before_load=before_load if budget else None, after_load=after_load if budget else None,
                    check_load=(lambda: budget.check(f"{arm} load")) if budget else None)
        except ValueError as error:
            if budget:
                raise BypassOrLoop(f"phone Wi-Fi/USB evidence failed: {error}") from error
            raise


def venue_stage(run, out, baseline):
    hw.preflight_tools(run, out, "hybrid")
    uplink = wifi_ap.discover_uplink(run)
    address = global_address(run, WIFI_STA, dry_address=f"{VENUE_HOST}/24")
    client, host = venue_addresses(run, address)
    route(run, client, WIFI_STA, source=host)
    network = hw.PhoneNetwork(WIFI_STA, client, f"{client}/32", uplink.gateway,
                              uplink.gateway, wifi=True, host_source=host)
    hw.ssh(run, "preflight", out=out / "phone-preflight.json", network=network)
    if not run.dry:
        state.check_original(baseline, host=True, wan=WIFI_STA, wifi=True)
    key = f"net.ipv4.conf.{WIFI_STA}.forwarding"
    original = "0" if run.dry else baseline["sysctls"][key]
    with boundary(run, out, hybrid_rules(network), lambda: restore_sysctl(run, key, original)):
        restore_sysctl(run, key, "1")
        with hw.checkpoint(run, out / "network-host") as (_, journal), hw.services() as servers:
            journal.claim(modules=True)
            hw.hybrid_network(run, journal, True, network=network, forward_veth=True)
            record(run, out / "phone-return-route.json",
                   route(run, network.client, WIFI_STA, "from", SERVERS[0], "iif", VETH))
            servers.enter_context(run.service(*hw.NX, "iperf3", "-s", "-B", SERVERS[0], "-p", "5201",
                                              log=out / "iperf3.log"))
            servers.enter_context(run.service(*hw.NX, PYTHON, hw.PHONE_SCRIPT, "echo", SERVERS[0],
                                              log=out / "echo.log"))
            servers.enter_context(run.service(*hw.NX, PYTHON, "-m", "halo.gen", "reflector", "--addrs", *SERVERS,
                                              log=out / "reflector.log"))
            for flags, port in (("-lnt", 5201), ("-lnu", phone.PROBE_PORT), ("-lnu", 7000)):
                hw.ready(run, *hw.NX, "ss", "-H", flags, "sport", "=", f":{port}")
            with wifi_ap.guard(run, uplink, out):
                return trials(run, out, "hybrid", VETH, network, SERVERS[0], wire_server=host)


def usb_stage(run, out, baseline, usb):
    budget = MobileBudget(run, out, usb)
    hw.preflight_tools(run, out, "physical")
    for executable in ("iw", "ping", "curl", "getent"):
        if run.dry:
            run.log(("command", "-v", executable))
        elif not shutil.which(executable):
            raise RuntimeError(f"missing required command {executable}")
    if not run.dry:
        state.check_original(baseline, lan=WIFI_STA, wan=usb.dev, wifi=True)
    venue = run.call("nmcli", "-g", "GENERAL.CONNECTION", "device", "show", WIFI_STA, capture=True).strip()
    hotspot = run.call("nmcli", "-g", "802-11-wireless.mode,802-11-wireless.ssid,ipv4.method,ipv6.method",
                       "connection", "show", HOTSPOT, capture=True).splitlines()
    if not run.dry and (not venue or venue == HOTSPOT or hotspot[:3] != ["ap", SSID, "shared"]
                        or len(hotspot) != 4 or hotspot[3] == "shared"):
        raise RuntimeError("expected venue Wi-Fi and an IPv4 shared HALO-Walk-AP profile")
    venue = venue or wifi_ap.VENUE
    # Check venue association while accepting a USB default with a better metric.
    venue_routes = state.json_cmd(run, "ip", "-j", "-4", "route", "show", "default", "dev", WIFI_STA)
    gateway = "192.168.1.1" if run.dry else venue_routes[0]["gateway"]
    radio = wifi_ap.Uplink(gateway, *wifi_ap.channel(run, WIFI_STA, "managed"))
    wifi_ap.probe(run, radio)
    venue_ip = public_ip(run, WIFI_STA, out / "venue-public-before.txt")
    found = run.call("getent", "ahostsv4", phone.PUBLIC_HOST, capture=True)
    server = "198.51.100.10" if run.dry else str(ipaddress.IPv4Address(found.split()[0]))
    if not run.dry and not ipaddress.IPv4Address(server).is_global:
        raise RuntimeError("HTTPS bulk endpoint did not resolve to a public IPv4 address")
    changed = False
    opened = False

    def restore():
        if not changed:
            return
        # Reconnect by the original profile name without modifying either profile.
        try:
            if opened:
                try:
                    run.call("nft", "-f", "-", payload=quarantine_rules(usb))
                except RuntimeError as error:
                    failure(run, out, error, filename="quarantine-failure.json")
            active = run.call("nmcli", "-g", "GENERAL.CONNECTION", "device", "show", WIFI_STA,
                              capture=True).strip()
            if run.dry or active == HOTSPOT:
                try:
                    run.call("nmcli", "--wait", "20", "connection", "down", "id", HOTSPOT, timeout=25)
                except RuntimeError as error:
                    failure(run, out, error, filename="hotspot-down-failure.json")
        finally:
            try:
                run.call("nmcli", "--wait", "45", "connection", "up", "id", venue, "ifname", WIFI_STA, timeout=50)
            finally:
                wifi_ap.restore_forwarding(run, baseline)
                if run.dry or (out / "regdom.json").is_file():
                    # clear our user hint (the prior country came from venue beacons, e.g. "BR" or the intersected "98",
                    # which is not settable); a failure here must never skip the remaining cleanup
                    try:
                        run.call("iw", "reg", "set", "00")
                    except RuntimeError as error:
                        failure(run, out, error, filename="regdom-restore-failure.json")
            restored = wifi_ap.Uplink(gateway, *wifi_ap.channel(run, WIFI_STA, "managed"))
            wifi_ap.probe(run, restored)

    try:
        allowance = budget.check("before forwarding guard", reserve=RESERVE_BYTES)
        with boundary(run, out, usb_rules(usb, server, baseline, allowance), restore):
            budget.check("USB preflight", reserve=RESERVE_BYTES)
            route(run, INTERNET, usb.dev, "oif", usb.dev, source=usb.address)
            original_ip = public_ip(run, usb.dev, out / "usb-public-before-hotspot.txt")
            if original_ip == venue_ip:
                raise BypassOrLoop("USB public IPv4 matches the venue before hotspot activation")
            changed = True
            # the hotspot PSK is agent-owned (desktop keyring): activate as the invoking desktop user so its secret agent answers
            user = os.environ.get("SUDO_USER")
            prefix = ("runuser", "-u", user, "--") if user and os.geteuid() == 0 else ()
            # once the STA leaves, the regdom falls back to WORLD, which forbids starting an AP on 5 GHz: pin the host
            # country (India, the ISP location) for the stage; the previous country is restored in the finally block below
            if not run.dry:
                prior = re.search(r"^country (\w\w):", run.call("iw", "reg", "get", capture=True), re.M)
                record(run, out / "regdom.json", {"before": prior.group(1) if prior else None, "set": REGDOM})
            run.call("iw", "reg", "set", REGDOM)
            run.call(*prefix, "nmcli", "--wait", "30", "connection", "up", "id", HOTSPOT, "ifname", WIFI_STA, timeout=35)
            address = global_address(run, WIFI_STA, dry_address=f"{GATEWAY}/24")
            if (str(address.ip), str(address.network)) != (GATEWAY, PHONE_NET):
                raise RuntimeError(f"hotspot must use {GATEWAY} on {PHONE_NET}")
            network = hotspot_phone(run, out, address)
            prove_usb_upstream(run, out, usb, gateway, venue_ip, original_ip)
            budget.check("before opening phone forwarding", reserve=RESERVE_BYTES)
            with defer_signals():
                run.call("nft", "flush", "chain", "inet", TABLE, "quarantine")
                opened = True
            for target in (INTERNET, server):
                hw.routed_to(run, target, usb.dev, usb.gateway, network=network)
            hw.ssh(run, "curl-ready", out=out / "phone-curl.json", network=network)
            record(run, out / "phone.json", {"address": network.client, "gateway": network.gateway,
                                             "lan": WIFI_STA, "wan": usb.dev, "server": server})
            probe = out / "phone-path-probe"
            hw.mkdir(run, probe)
            for attempt in range(3):   # the phone may still be settling on the hotspot right after it joins
                attempt_dir = probe if attempt == 0 else out / f"phone-path-probe-retry{attempt}"
                if attempt:
                    hw.mkdir(run, attempt_dir)
                try:
                    trial(run, attempt_dir, "physical", "halo", usb.dev, network, server, budget=budget, probe=True)
                    break
                except (RuntimeError, ValueError) as error:
                    if isinstance(error, BudgetStop):
                        raise
                    # only a failure to connect is retried; any counter/path evidence failure aborts immediately
                    if attempt == 2 or "curl: (7)" not in str(error):
                        raise BypassOrLoop(f"pre-load phone Wi-Fi/USB proof failed: {error}") from error
                    time.sleep(10)
            result = trials(run, out, "physical", usb.dev, network, server, budget=budget)
        return result
    finally:
        with cleanup_signals():
            try:
                if changed and state.table_handle(run, TABLE) is None:
                    public_ip(run, WIFI_STA, out / "venue-public-restored.txt")
            finally:
                budget.check("stage exit including restoration")


def campaign(run, out, mode):
    stage = out / mode
    hw.mkdir(run, stage)
    try:
        with hw.checkpoint(run, stage / "host") as (before, journal):
            journal.claim(modules=True)
            if mode == "hybrid":
                return venue_stage(run, stage, before)
            usb = usb_link(run)
            journal.claim(usb_tether=usb.dev)
            return usb_stage(run, stage, before, usb)
    except (Exception, SystemExit, KeyboardInterrupt) as error:
        failure(run, stage, error)
        if not run.dry:
            cause = error
            while cause.__context__ is not None and not isinstance(cause, (BypassOrLoop, BudgetStop)):
                cause = cause.__context__
            if isinstance(cause, (BypassOrLoop, BudgetStop)):
                record(run, stage / "abort.json", {"result": "bypass/loop" if isinstance(cause, BypassOrLoop)
                                                  else "data budget stop", "error": str(cause)})
        if isinstance(error, (SystemExit, KeyboardInterrupt)) or run.dry:
            raise
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=CLASSES)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    run = Runner(args.dry_run)
    run.expanded_forwarding = True
    print("One-time user step: keep the OPPO on the venue Wi-Fi with Termux sshd running. "
          "No Wi-Fi change is needed." if args.mode == "hybrid" else
          "One-time user step: connect the OPPO by USB and enable USB tethering with mobile data on. "
          f"Leave Termux sshd running and let the phone join its saved {SSID} network when it appears. "
          "Disable tethering only after venue restoration is verified.", flush=True)
    if len(W19_REPS) * phone.USB_BYTES > 40_000_000:
        parser.error("USB payload exceeds 40 MB per arm and direction")
    try:
        if not run.dry:
            root_only()
        for sig in STOP_SIGNALS:
            signal.signal(sig, on_signal)
        with hw.locked_results(run, label="W23") as out, wifi_ap.ap_lock(run):
            if run.dry:
                campaign(run, out, args.mode)
                run.log((PYTHON, "-B", "-m", "analysis.score_hw", "--w23", out))
            else:
                from analysis.score_hw import w23_report

                try:
                    ok = campaign(run, out, args.mode)
                finally:
                    with cleanup_signals():
                        report, complete = w23_report(out)
                        (out / "W23_RESULTS.md").write_text(report)
                if not ok or not complete:
                    sys.exit(1)
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
