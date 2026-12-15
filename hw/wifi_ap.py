"""Manage the temporary same-radio hostapd AP for W22."""

import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from uuid import uuid4

from hw import state
from hw.forwarding import pair_rules
from hw.common import (
    INTERNET, PYTHON, ROOT, STOP_SIGNALS, WIFI_AP, WIFI_STA, Runner,
    cleanup_signals, defer_signals, on_signal, read_json, root_only, stop, write_json,
)

SSID = "HALO-Walk-WiFi"


def parse_iw_link_ssid(text):
    """Extract the connected SSID from `iw dev <if> link` output, or '' if disconnected/missing."""
    if not text:
        return ""
    for line in text.splitlines():
        if line.strip() == "Not connected.":
            return ""
        stripped = line.lstrip(" \t")
        if stripped.startswith("SSID: "):
            return stripped[len("SSID: "):]
    return ""


def _read_iw_link(wifi_if):
    try:
        proc = subprocess.run(
            ["iw", "dev", wifi_if, "link"],
            capture_output=True, text=True, timeout=2, check=False,
            env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return proc.stdout if proc.returncode == 0 else ""


def detect_venue_ssid(environ=None, wifi_if=WIFI_STA, link_lookup=None):
    """Return the venue SSID: HALO_VENUE_SSID override, `iw dev <if> link` SSID, or ''."""
    env = os.environ if environ is None else environ
    override = env.get("HALO_VENUE_SSID") or ""
    if override.strip():
        return override
    if not wifi_if:
        return ""
    lookup = _read_iw_link if link_lookup is None else link_lookup
    try:
        raw = lookup(wifi_if)
    except Exception:
        return ""
    return parse_iw_link_ssid(raw)


# Venue Wi-Fi SSID the laptop station must stay associated with (optional HALO_VENUE_SSID override;
# when unset, derived from `iw dev <WIFI_STA> link`; empty fails the uplink probe closed).
VENUE = detect_venue_ssid()
RESULTS = ROOT / "hw/results"
STANDALONE = RESULTS / ".wifi-ap"
RUNTIME = Path("/run")
LEASES = "dnsmasq.leases"
AP_ADDRESS = ipaddress.IPv4Interface("10.43.0.1/24")
DHCP_FIRST, DHCP_LAST = "10.43.0.10", "10.43.0.50"
NAT_TABLE = "halo_wifi_nat"
FORWARD = "net.ipv4.ip_forward"
# Optional IPv6 on the AP (HALO_IPV6=on): a unique-local /64 announced by dnsmasq (SLAAC, no DHCPv6, no RDNSS: clients
# keep the DHCPv4 resolvers) and masqueraded out of the uplink, so it works behind a home router's single /64.
AP_ADDRESS6 = ipaddress.IPv6Interface("fd43:4841:4c4f::1/64")
FORWARD6 = "net.ipv6.conf.all.forwarding"


def ipv6_enabled(env=None):
    value = (os.environ if env is None else env).get("HALO_IPV6", "off").strip().lower()
    if value not in ("on", "off"):
        raise ValueError("HALO_IPV6 must be on or off")
    return value == "on"


def check_ipv6_uplink(run, dev):
    """IPv6 forwarding makes the kernel ignore router advertisements on interfaces with accept_ra=1, which would let
    the laptop's own IPv6 route expire. Allowed: accept_ra=0 (NetworkManager handles RAs itself) or 2."""
    accept = run.call("sysctl", "-n", f"net.ipv6.conf.{dev}.accept_ra", capture=True).strip()
    if not run.dry and accept not in ("0", "2"):
        raise RuntimeError(f"HALO_IPV6=on needs net.ipv6.conf.{dev}.accept_ra 0 or 2, found {accept}")
    route = run.call("ip", "-6", "route", "show", "default", "dev", dev, capture=True).strip()
    if not run.dry and not route:
        raise RuntimeError(f"HALO_IPV6=on but {dev} has no IPv6 default route")
PING_INTERVAL = 2
LOSS_LIMIT = 10
UPLINK_MODES = ("auto", "wifi", "ethernet")
DEFAULT_AP_CHANNEL = 6
AP_CHANNELS_2G = frozenset(range(1, 14))
AP_CHANNELS_5G = frozenset((36, 40, 44, 48))


@dataclass(frozen=True)
class Uplink:
    gateway: str
    channel: int
    frequency: int
    width: str = "20"
    center1: int | None = None
    center2: int | None = None
    kind: str = "wifi"
    dev: str = WIFI_STA
    sta_associated: bool = True


def parse_uplink_mode(text):
    """Parse HALO_UPLINK mode: auto, wifi, or ethernet."""
    value = (text or "").strip().lower()
    if not value:
        return "auto"
    if value not in UPLINK_MODES:
        raise ValueError(f"HALO_UPLINK must be one of {', '.join(UPLINK_MODES)}")
    return value


def _default_internet_route_dev():
    try:
        proc = subprocess.run(
            ["ip", "-j", "-4", "route", "get", INTERNET],
            capture_output=True, text=True, timeout=2, check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return ""
        rows = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return ""
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        dev = rows[0].get("dev")
        return dev if isinstance(dev, str) else ""
    return ""


def is_ethernet_dev(dev, sysfs_net=Path("/sys/class/net")):
    """True when dev is a physical non-wireless interface under sysfs_net."""
    if not dev:
        return False
    entry = Path(sysfs_net) / dev
    try:
        return entry.is_dir() and not (entry / "wireless").exists() and (entry / "device").exists()
    except OSError:
        return False


def first_ethernet_dev(sysfs_net=Path("/sys/class/net")):
    """Return the first physical non-wireless interface under sysfs_net, or ''."""
    try:
        entries = sorted(Path(sysfs_net).iterdir(), key=lambda entry: entry.name)
    except OSError:
        return ""
    for entry in entries:
        if is_ethernet_dev(entry.name, sysfs_net):
            return entry.name
    return ""


def read_carrier(dev, *, sysfs_net=Path("/sys/class/net")):
    """Return True iff /sys/class/net/<dev>/carrier reads '1'."""
    if not dev:
        return False
    try:
        return (Path(sysfs_net) / dev / "carrier").read_text(encoding="utf-8").strip() == "1"
    except OSError:
        return False


def detect_uplink_kind(environ=None, sysfs_net=Path("/sys/class/net"), route_lookup=None, *, dry=False):
    """Select uplink kind ('wifi' or 'ethernet') via HALO_UPLINK or default route to INTERNET."""
    env = os.environ if environ is None else environ
    mode = parse_uplink_mode(env.get("HALO_UPLINK", ""))
    if mode in ("wifi", "ethernet"):
        return mode
    if dry:
        return "wifi"
    lookup = _default_internet_route_dev if route_lookup is None else route_lookup
    try:
        raw = lookup()
    except Exception:
        return "wifi"
    if isinstance(raw, str):
        dev = raw
    elif raw:
        dev = next((item for item in raw if isinstance(item, str) and item), "")
    else:
        dev = ""
    return "ethernet" if is_ethernet_dev(dev, sysfs_net) else "wifi"


def ap_channel_from_env(environ=None):
    """Return (channel, frequency, width, center1, center2) for HALO_AP_CHANNEL (default 6)."""
    env = os.environ if environ is None else environ
    raw = str(env.get("HALO_AP_CHANNEL") or "").strip()
    if not raw:
        ch = DEFAULT_AP_CHANNEL
    else:
        if not (raw.isascii() and raw.isdigit()):
            raise ValueError(f"invalid HALO_AP_CHANNEL {raw!r}: allowed 1..13 (2.4 GHz) or 36/40/44/48 (5 GHz)")
        ch = int(raw)
    if ch in AP_CHANNELS_2G:
        return ch, 2407 + 5 * ch, "20", None, None
    if ch in AP_CHANNELS_5G:
        return ch, 5000 + 5 * ch, "20", None, None
    raise ValueError(f"unsupported HALO_AP_CHANNEL {ch}: allowed 1..13 (2.4 GHz) or 36/40/44/48 (5 GHz)")


def channel(run, dev, mode):
    info = run.call("iw", "dev", dev, "info", capture=True, timeout=2)
    if run.dry:
        return 161, 5805, "80", 5775, None
    match = re.search(
        r"^\s*channel (\d+) \((\d+) MHz\), width: ([\d+]+) MHz( \(no HT\))?, "
        r"center1: (\d+) MHz(?:, center2: (\d+) MHz)?", info, re.M,
    )
    if not match or not re.search(rf"^\s*type {mode}\s*$", info, re.M):
        raise RuntimeError(f"{dev} must be up in {mode} mode with a known channel")
    ch, freq, width, no_ht, center1, center2 = match.groups()
    return int(ch), int(freq), "no HT" if no_ht else width, int(center1), int(center2) if center2 else None


def _check_uplink_route(run, uplink):
    defaults = state.json_cmd(run, "ip", "-j", "-4", "route", "show", "default")
    route = state.json_cmd(run, "ip", "-j", "-4", "route", "get", INTERNET)
    if not run.dry and (
        not any((row.get("dev"), row.get("gateway")) == (uplink.dev, uplink.gateway) for row in defaults)
        or not route or (route[0].get("dev"), route[0].get("gateway")) != (uplink.dev, uplink.gateway)
    ):
        raise RuntimeError(f"{uplink.dev} must still carry the IPv4 default route through {uplink.gateway}")


def probe(run, uplink, *, sysfs_net=Path("/sys/class/net")):
    if uplink.kind == "ethernet":
        if not run.dry and not read_carrier(uplink.dev, sysfs_net=sysfs_net):
            raise RuntimeError(f"ethernet uplink {uplink.dev} has no carrier")
        _check_uplink_route(run, uplink)
        if uplink.sta_associated:
            link = run.call("iw", "dev", WIFI_STA, "link", capture=True, timeout=1.5)
            if not run.dry and (
                not link.startswith("Connected to ")
                or not re.search(rf"^\s*freq: {uplink.frequency}(?:\.0+)?\s*$", link, re.M)
            ):
                raise RuntimeError(f"{WIFI_STA} lost association on channel {uplink.channel}")
        run.call("ping", "-n", "-I", uplink.dev, "-c", "1", "-W", "1", "-w", "1",
                 uplink.gateway, capture=True, timeout=1.5)
        return

    link = run.call("iw", "dev", WIFI_STA, "link", capture=True, timeout=1.5)
    if not run.dry and (
        not link.startswith("Connected to ")
        or not re.search(rf"^\s*SSID: {re.escape(VENUE)}$", link, re.M)
        or not re.search(rf"^\s*freq: {uplink.frequency}(?:\.0+)?\s*$", link, re.M)
    ):
        raise RuntimeError(f"{WIFI_STA} lost association with the venue on channel {uplink.channel}")
    run.call("ping", "-n", "-I", WIFI_STA, "-c", "1", "-W", "1", "-w", "1",
             uplink.gateway, capture=True, timeout=1.5)


def verify_uplink(run, uplink, *, sysfs_net=Path("/sys/class/net")):
    if uplink.kind == "ethernet":
        probe(run, uplink, sysfs_net=sysfs_net)
        return
    _check_uplink_route(run, uplink)
    probe(run, uplink, sysfs_net=sysfs_net)


def discover_uplink(run, *, kind=None, environ=None, sysfs_net=Path("/sys/class/net"), route_lookup=None):
    selected = detect_uplink_kind(environ=environ, sysfs_net=sysfs_net, route_lookup=route_lookup, dry=run.dry) if kind is None else kind
    if selected == "ethernet":
        routes = state.json_cmd(run, "ip", "-j", "-4", "route", "get", INTERNET)
        if run.dry:
            dev = (routes[0].get("dev") if routes and isinstance(routes[0], dict) else None) or first_ethernet_dev(sysfs_net) or "eth0"
            gateway = "192.0.2.1"
            link = run.call("iw", "dev", WIFI_STA, "link", capture=True, timeout=1.5)
            sta_associated = False
            radio = ap_channel_from_env(environ)
        else:
            dev = routes[0].get("dev") if routes and isinstance(routes[0], dict) else None
            if not dev or not is_ethernet_dev(dev, sysfs_net):
                raise RuntimeError(f"expected wired Ethernet default route interface, got {dev or '<none>'}")
            if not read_carrier(dev, sysfs_net=sysfs_net):
                raise RuntimeError(f"ethernet uplink {dev} has no carrier")
            gateway = routes[0].get("gateway") if routes else None
            if not gateway:
                raise RuntimeError(f"no IPv4 default gateway found on {dev}")
            link = run.call("iw", "dev", WIFI_STA, "link", capture=True, timeout=1.5)
            sta_associated = link.startswith("Connected to ")
            if sta_associated:
                radio = channel(run, WIFI_STA, "managed")
                ch, freq = radio[:2]
                if not (5000 < freq < 5900 or 2400 < freq < 2500):
                    raise RuntimeError(f"{WIFI_STA} must be associated on 2.4 or 5 GHz")
            else:
                radio = ap_channel_from_env(environ)
        uplink = Uplink(
            str(ipaddress.IPv4Address(gateway)),
            *radio,
            kind="ethernet",
            dev=dev,
            sta_associated=sta_associated,
        )
        verify_uplink(run, uplink, sysfs_net=sysfs_net)
        return uplink

    radio = channel(run, WIFI_STA, "managed")
    ch, freq = radio[:2]
    if not (5000 < freq < 5900 or 2400 < freq < 2500):
        raise RuntimeError(f"{WIFI_STA} must be associated on 2.4 or 5 GHz")
    routes = state.json_cmd(run, "ip", "-j", "-4", "route", "get", INTERNET)
    gateway = "192.0.2.1" if run.dry else (routes[0].get("gateway") if routes else None)
    if not gateway:
        raise RuntimeError(f"no IPv4 default gateway found on {WIFI_STA}")
    uplink = Uplink(str(ipaddress.IPv4Address(gateway)), *radio, kind="wifi", dev=WIFI_STA, sta_associated=True)
    verify_uplink(run, uplink, sysfs_net=sysfs_net)
    return uplink


def _phy_supports_ap(capabilities):
    in_modes = False
    for line in capabilities.splitlines():
        if re.match(r"^\s*Supported interface modes:\s*$", line):
            in_modes = True
            continue
        if in_modes:
            stripped = line.strip()
            if not stripped:
                continue
            if not stripped.startswith("*"):
                break
            if stripped[1:].strip() == "AP":
                return True
    return False


def check_radio(run, *, need_concurrency=True):
    info = run.call("iw", "dev", WIFI_STA, "info", capture=True, timeout=2)
    phy = re.search(r"^\s*wiphy (\d+)\s*$", info, re.M)
    if not run.dry and not phy:
        raise RuntimeError(f"cannot determine the radio for {WIFI_STA}")
    capabilities = run.call("iw", "phy", f"phy{phy[1]}" if phy else "phy<id>", "info",
                            capture=True, timeout=3)
    if run.dry:
        return
    if not need_concurrency:
        if _phy_supports_ap(capabilities):
            return
        raise RuntimeError(f"the {WIFI_STA} radio does not advertise AP support")
    for combo in re.findall(r"^\s*\*\s*(#\{[^*]+?#channels\s*<=\s*\d+)", capabilities, re.M):
        groups = [(set(re.split(r"\s*,\s*", modes)), int(limit))
                  for modes, limit in re.findall(r"#\{\s*(.*?)\s*\}\s*<=\s*(\d+)", combo)]
        desired = {"managed", "AP"}
        total = re.search(r"total\s*<=\s*(\d+)", combo)
        if (total and int(total[1]) >= 2
                and desired <= set().union(*(modes for modes, _ in groups))
                and all(len(modes & desired) <= limit for modes, limit in groups)):
            return
    raise RuntimeError(f"the {WIFI_STA} radio does not advertise a simultaneous managed interface and AP")


TOOLS = ("iw", "ping", "nmcli", "hostapd", "hostapd_cli", "dnsmasq")


def check_tools(run):
    for command in TOOLS:
        if run.dry:
            run.log(("command", "-v", command))
        elif not shutil.which(command):
            raise RuntimeError(f"required host command missing: {command}")


def nat_exists(run):
    tables = state.json_cmd(run, "nft", "-j", "list", "tables")
    return any(
        table.get("family") in ("ip", "inet") and table.get("name") == NAT_TABLE
        for obj in tables["nftables"] if (table := obj.get("table"))
    )


def check_available(run):
    if not run.dry and state.current_link(run, WIFI_AP) is not None:
        raise RuntimeError(f"{WIFI_AP} already exists")


def parse_dns_resolvers(rows):
    """Extract unique valid IPv4 DNS resolver addresses from `nmcli -g IP4.DNS` output."""
    resolvers = []
    for row in (rows or "").splitlines():
        try:
            address = ipaddress.IPv4Address(row.strip())
        except ValueError:
            continue
        if not (address.is_loopback or address.is_unspecified or address.is_multicast):
            resolvers.append(str(address))
    return ",".join(dict.fromkeys(resolvers))


def sta_resolvers(run, dev=WIFI_STA):
    rows = run.call("nmcli", "-g", "IP4.DNS", "device", "show", dev, capture=True)
    if run.dry:
        return "192.0.2.53"
    joined = parse_dns_resolvers(rows)
    if not joined:
        raise RuntimeError(f"no IPv4 DNS resolver found on {dev}")
    return joined


def hostapd_config(uplink, control, password):
    config = [
        f"interface={WIFI_AP}", "driver=nl80211", f"ctrl_interface={control}",
        f"ssid={SSID}", "hw_mode=g" if uplink.frequency < 2500 else "hw_mode=a", f"channel={uplink.channel}", "auth_algs=1",
        "wpa=2", "wpa_key_mgmt=WPA-PSK", "rsn_pairwise=CCMP",
    ]
    width = uplink.width
    vht_widths = {"80": 1, "160": 2, "80+80": 3}
    if width not in ("no HT", "20", "40", *vht_widths):
        raise RuntimeError(f"unsupported STA channel width {width} MHz")
    width = os.environ.get("HALO_WIFI_AP_WIDTH", width)   # override for drivers that refuse the STA width on the AP vif
    if width != "no HT":
        config.extend(("ieee80211n=1", "wmm_enabled=1"))
    if width in ("40", *vht_widths):
        bandwidth = 80 if width == "80+80" else int(width)
        if uplink.center1 is None:
            raise RuntimeError(f"missing STA center frequency for {width} MHz")
        lowest = uplink.center1 - bandwidth // 2 + 10
        secondary = "+" if ((uplink.frequency - lowest) // 20) % 2 == 0 else "-"
        config.append(f"ht_capab=[HT40{secondary}]")
    if width in vht_widths:
        config.extend(("ieee80211ac=1", f"vht_oper_chwidth={vht_widths[width]}",
                       f"vht_oper_centr_freq_seg0_idx={(uplink.center1 - 5000) // 5}"))
        if width == "80+80":
            if uplink.center2 is None:
                raise RuntimeError("missing second STA center frequency for 80+80 MHz")
            config.append(f"vht_oper_centr_freq_seg1_idx={(uplink.center2 - 5000) // 5}")
    return "\n".join([*config, f"wpa_passphrase={password}", ""])


def password_file(run, owner):
    folder = Path(owner.pw_dir) / "halowalk/.orchestra/runs/hw"
    if run.dry:
        print(f"# Generate a fresh WPA2 passphrase in a 0600 file under {folder}.", flush=True)
        return folder / "wifi-passphrase-<random>", "<generated>"
    run.call("runuser", "-u", owner.pw_name, "--", "mkdir", "-p", "-m", "700", folder)
    # Short, easy to type on a TV remote: 10 characters, no look-alikes (0/o, 1/l), about 50 bits.
    password = "".join(secrets.choice("abcdefghijkmnpqrstuvwxyz23456789") for _ in range(10))
    fd, name = tempfile.mkstemp(prefix="wifi-passphrase-", dir=folder, text=True)
    with os.fdopen(fd, "w") as stream:
        os.fchown(stream.fileno(), owner.pw_uid, owner.pw_gid)
        stream.write(f"802-11-wireless-security.psk:{password}\n")
    return Path(name), password


def process_start(pid):
    # The executable name in /proc/PID/stat can contain spaces and parentheses.
    return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]


def stop_daemon(run, identity):
    pid = identity["pid"]
    if run.dry:
        run.log(("kill", "-TERM", pid))
        return
    try:
        fd = os.pidfd_open(pid)
    except ProcessLookupError:
        return
    try:
        if process_start(pid) != identity["start"]:
            return
        poll = select.poll()
        poll.register(fd, select.POLLIN)
        signal.pidfd_send_signal(fd, signal.SIGTERM)
        if not poll.poll(3000):
            signal.pidfd_send_signal(fd, signal.SIGKILL)
            if not poll.poll(3000):
                raise RuntimeError(f"daemon PID {pid} did not stop")
    except (FileNotFoundError, ProcessLookupError):
        pass
    finally:
        os.close(fd)


class AccessPoint:
    def __init__(self, run, folder, uplink, *, receipt=None, host=None):
        self.run = run
        self.folder = folder
        self.uplink = uplink
        self.receipt = {} if receipt is None else receipt
        self.ipv6 = False
        self.host = host
        self.processes = {}
        self.passphrase_path = None

    def save(self, **fields):
        self.receipt.update(fields)
        if not self.run.dry:
            write_json(self.folder / "ap.json", self.receipt, durable=True)

    def start_daemon(self, name, command):
        log = self.folder / (self.host or "") / f"{name}.log"
        self.run.log(command, out=log)
        if self.run.dry:
            return
        with defer_signals(), log.open("w") as stream:
            proc = subprocess.Popen(command, cwd=ROOT, env=self.run.env, stdin=subprocess.DEVNULL,
                                    stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                self.save(**{name: {"pid": proc.pid, "start": process_start(proc.pid)}})
            except BaseException:
                stop(proc)
                raise
            self.processes[name] = proc

    def wait_ready(self, name, ready):
        if self.run.dry:
            ready()
            return
        proc = self.processes[name]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            if ready() and proc.poll() is None:
                return
            time.sleep(0.2)
        raise RuntimeError(f"{name} did not start on {WIFI_AP}. See {name}.log in the result directory.")

    def hostapd_ready(self, directory):
        if not self.run.dry and not (directory / WIFI_AP).exists():
            return False
        status = self.run.call("hostapd_cli", "-p", directory, "-i", WIFI_AP, "status",
                               capture=True, timeout=2)
        return "state=ENABLED" in status.splitlines()

    def up(self):
        run = self.run
        check_available(run)
        if not run.dry and nat_exists(run):
            raise RuntimeError(f"nft table {NAT_TABLE} already exists")
        verify_uplink(run, self.uplink)
        resolvers = sta_resolvers(run, self.uplink.dev)
        forwarding = run.call("sysctl", "-n", FORWARD, capture=True).strip()
        self.ipv6 = ipv6_enabled()
        forwarding6 = None
        if self.ipv6:
            check_ipv6_uplink(run, self.uplink.dev)
            forwarding6 = run.call("sysctl", "-n", FORWARD6, capture=True).strip()
        owner = pwd.getpwuid(ROOT.stat().st_uid)
        path, password = password_file(run, owner)
        self.passphrase_path = path
        ident = str(uuid4()) if not run.dry else "<temporary-uuid>"
        self.save(uuid=ident, uplink=asdict(self.uplink), ifindex=None, host=self.host,
                  original_forwarding=forwarding, original_forwarding6=forwarding6)
        rules = (
            f"create table inet {NAT_TABLE}\n"
            + pair_rules("inet", NAT_TABLE, WIFI_AP, self.uplink.dev, AP_ADDRESS.network,
                         baseline_forwarding=forwarding == "1",
                         subnet6=AP_ADDRESS6.network if self.ipv6 else None,
                         baseline_forwarding6=forwarding6 == "1")
            + f"add chain inet {NAT_TABLE} postrouting {{ type nat hook postrouting priority srcnat; }}\n"
            + f'add rule inet {NAT_TABLE} postrouting iifname "{WIFI_AP}" oifname "{self.uplink.dev}" '
            f"ip saddr {AP_ADDRESS.network} masquerade\n"
            + (f'add rule inet {NAT_TABLE} postrouting iifname "{WIFI_AP}" oifname "{self.uplink.dev}" '
               f"ip6 saddr {AP_ADDRESS6.network} masquerade\n" if self.ipv6 else "")
        )
        if run.dry:
            print(rules, end="", flush=True)
        with defer_signals():
            run.call("nft", "-f", "-", payload=rules)
            self.save(nat=True, nat_family="inet")
        with defer_signals():
            private = RUNTIME / "halo-wifi-<random>" if run.dry else Path(
                tempfile.mkdtemp(prefix="halo-wifi-", dir=RUNTIME)
            )
            self.save(private=str(private))
        control = private / "ctrl"
        config = private / "hostapd.conf"
        contents = hostapd_config(self.uplink, control, password)
        if run.dry:
            print(f"# Private hostapd config at {config}\n{contents}", end="", flush=True)
        else:
            with os.fdopen(os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
                stream.write(contents)

        with defer_signals():
            # Use a distinct, locally administered MAC derived from the STA MAC.
            sta_mac = "02:00:00:00:00:01"
            if not run.dry:
                sta = state.current_link(run, WIFI_STA)
                if sta is None or not sta.get("address"):
                    raise RuntimeError(f"could not read MAC address for {WIFI_STA}")
                sta_mac = sta["address"]
            octets = sta_mac.split(":")
            octets[0] = "%02x" % ((int(octets[0], 16) | 0x02) & 0xFE)
            octets[5] = "%02x" % (int(octets[5], 16) ^ 0x01)
            run.call("iw", "dev", WIFI_STA, "interface", "add", WIFI_AP, "type", "__ap", "addr", ":".join(octets))
            if not run.dry:
                link = state.current_link(run, WIFI_AP)
                if link is None:
                    raise RuntimeError(f"new interface {WIFI_AP} is missing")
                self.save(ifindex=link["ifindex"])
        # NetworkManager can claim a new Wi-Fi interface and switch it to station mode.
        # Release only the temporary interface and let hostapd set AP mode before bringing it up.
        run.call("nmcli", "device", "set", WIFI_AP, "managed", "no", timeout=5)
        self.start_daemon("hostapd", ("hostapd", config))
        self.wait_ready("hostapd", lambda: self.hostapd_ready(control))
        ap_chan = channel(run, WIFI_AP, "AP")[:2]
        if not run.dry and ap_chan != (self.uplink.channel, self.uplink.frequency):
            raise RuntimeError(f"{WIFI_AP} did not start on the venue channel")
        run.call("ip", "-4", "addr", "add", str(AP_ADDRESS), "dev", WIFI_AP)
        if run.dry or forwarding != "1":
            run.call("sysctl", "-qw", f"{FORWARD}=1")
        if self.ipv6:
            run.call("ip", "-6", "addr", "add", str(AP_ADDRESS6), "dev", WIFI_AP, "nodad")
            if run.dry or forwarding6 != "1":
                run.call("sysctl", "-qw", f"{FORWARD6}=1")

        lease_file = self.folder / (self.host or "") / LEASES
        self.start_daemon("dnsmasq", (
            "dnsmasq", "--keep-in-foreground", "--conf-file=/dev/null", "--pid-file", "--log-facility=-",
            f"--interface={WIFI_AP}", "--bind-interfaces", "--except-interface=lo", "--port=0",
            f"--dhcp-range={DHCP_FIRST},{DHCP_LAST},255.255.255.0,1h", f"--dhcp-leasefile={lease_file}",
            f"--dhcp-option=option:router,{AP_ADDRESS.ip}", f"--dhcp-option=option:dns-server,{resolvers}",
            *((f"--dhcp-range={AP_ADDRESS6.network.network_address},ra-stateless,64,1h", "--enable-ra")
              if self.ipv6 else ()),
        ))
        self.wait_ready("dnsmasq", lease_file.is_file)
        verify_uplink(run, self.uplink)
        print(f"SSID {SSID}. Passphrase file {path}", flush=True)

    def down(self):
        if not self.receipt:
            return
        run = self.run
        errors = []
        for name in ("dnsmasq", "hostapd"):
            try:
                if name in self.receipt or run.dry:
                    stop_daemon(run, self.receipt.get(name, {"pid": f"<{name}-pid>"}))
                if name in self.processes:
                    self.processes[name].poll()
            except (OSError, RuntimeError) as error:
                errors.append(str(error))
        try:
            if run.dry or (self.receipt.get("nat") and nat_exists(run)):
                # Keep the filter installed until global forwarding is at its baseline.
                prior = self.receipt.get("original_forwarding", "<pinned-value>")
                if run.dry or run.call("sysctl", "-n", FORWARD, capture=True).strip() != prior:
                    run.call("sysctl", "-qw", f"{FORWARD}={prior}")
                prior6 = self.receipt.get("original_forwarding6")
                if prior6 is not None and (run.dry or run.call("sysctl", "-n", FORWARD6, capture=True).strip() != prior6):
                    run.call("sysctl", "-qw", f"{FORWARD6}={prior6}")
                run.call("nft", "delete", "table", "inet" if run.dry else self.receipt.get("nat_family", "ip"),
                         NAT_TABLE)
        except (OSError, RuntimeError) as error:
            errors.append(str(error))
        try:
            link = None if run.dry else state.current_link(run, WIFI_AP)
            if link is not None and link["ifindex"] != self.receipt.get("ifindex"):
                raise RuntimeError(f"{WIFI_AP} interface ownership is unverified")
            if link is not None or run.dry:
                try:
                    run.call("ip", "-4", "addr", "flush", "dev", WIFI_AP)
                    if self.receipt.get("original_forwarding6") is not None:
                        run.call("ip", "-6", "addr", "flush", "dev", WIFI_AP, "scope", "global")
                finally:
                    run.call("iw", "dev", WIFI_AP, "del")
        except (OSError, RuntimeError) as error:
            errors.append(str(error))
        try:
            if run.dry:
                run.log(("rm", "-r", RUNTIME / "halo-wifi-<random>"))
            elif self.receipt.get("private"):
                private = Path(self.receipt["private"])
                if private.parent != RUNTIME or not private.name.startswith("halo-wifi-"):
                    raise RuntimeError(f"unexpected private AP directory: {private}")
                shutil.rmtree(private)
        except FileNotFoundError:
            pass
        except (OSError, RuntimeError) as error:
            errors.append(str(error))
        try:
            verify_uplink(run, self.uplink)
        except (OSError, RuntimeError) as error:
            errors.append(str(error))
        if errors:
            raise RuntimeError("\n".join(errors))


def restore_forwarding(run, original):
    # Restore that switch first because the kernel changes per-interface settings with it.
    keys = original["sysctls"]
    names = [FORWARD, FORWARD6, *(name for name in keys if name.startswith("net.ipv4.conf.")),
             *(name for name in keys if name.startswith("net.ipv6.conf.") and name.endswith(".forwarding")
               and name != FORWARD6)]
    for key in names:
        if key not in keys:
            continue
        current = state.text_cmd(run, "sysctl", "-n", key).strip()
        if run.dry or current != keys[key]:
            value = keys[key] if not run.dry else "<pinned-value>"
            run.call("sysctl", "-qw", f"{key}={value}")


def teardown(ap, host, baseline):
    # Compare the pre-AP snapshot even if one of the cleanup operations fails.
    try:
        ap.down()
    finally:
        try:
            try:
                if ap.receipt:
                    restore_forwarding(ap.run, baseline)
            finally:
                if not ap.run.dry:
                    state.unload(ap.run, baseline["modules"])
        finally:
            state.restore(ap.run, host, active=True)


def monitor(run, uplink, wait, on_loss, *, now=time.monotonic):
    """Probe on a two-second cadence and fire once after more than ten seconds of loss."""
    tick = last_reply = now()
    while True:
        try:
            probe(run, uplink)
        except (OSError, RuntimeError) as error:
            if now() - last_reply > LOSS_LIMIT:
                on_loss(str(error))
                return
        else:
            last_reply = now()
        tick += PING_INTERVAL
        if wait(max(0, tick - now())):
            return


@contextmanager
def guard(run, uplink, folder):
    if run.dry:
        print("# Guard pings the venue gateway every 2 seconds and initiates rollback after >10 seconds of loss.",
              flush=True)
        yield
        return
    stop = threading.Event()
    loss = []

    def abort(reason):
        loss.append(reason)
        os.kill(os.getpid(), signal.SIGTERM)

    thread = threading.Thread(target=monitor, args=(Runner(quiet=True), uplink, stop.wait, abort), daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        if loss:
            write_json(folder / "uplink-failure.json", {"error": loss[0]}, durable=True)


def leases(path, stations, subnet, gateway, *, now):
    try:
        rows = path.read_text().splitlines()
    except FileNotFoundError:
        return []
    clients = set()
    for line in rows:
        fields = line.split()
        if len(fields) < 4 or fields[1].lower() not in stations:
            continue
        try:
            expiry, address = int(fields[0]), ipaddress.IPv4Address(fields[2])
        except ValueError:
            continue
        if (expiry == 0 or expiry > now) and address in subnet and address != gateway:
            clients.add(address)
    return sorted(clients)


def shared_address(run):
    rows = state.json_cmd(run, "ip", "-j", "-4", "addr", "show", "dev", WIFI_AP)
    if run.dry:
        return AP_ADDRESS
    addresses = [ipaddress.IPv4Interface(f"{addr['local']}/{addr['prefixlen']}")
                 for row in rows for addr in row["addr_info"] if addr["scope"] == "global"]
    if addresses != [AP_ADDRESS]:
        raise RuntimeError(f"expected {AP_ADDRESS} as the only global IPv4 address on {WIFI_AP}")
    return AP_ADDRESS


@contextmanager
def ap_lock(run, *, blocking=False):
    if run.dry:
        yield
        return
    RESULTS.mkdir(exist_ok=True)
    with (RESULTS / ".wifi-ap.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        yield


def standalone_guard(ident):
    run = Runner(quiet=True)
    path = STANDALONE / "ap.json"
    if not path.is_file():
        return
    receipt = read_json(path)
    if receipt["uuid"] != ident:
        return
    uplink = Uplink(**receipt["uplink"])

    def wait(seconds):
        time.sleep(seconds)
        return not path.is_file() or read_json(path).get("uuid") != ident

    def abort(reason):
        with ap_lock(run, blocking=True):
            if path.is_file() and read_json(path).get("uuid") == ident:
                write_json(STANDALONE / "uplink-failure.json", {"error": reason}, durable=True)
                standalone_down(run, receipt)

    monitor(run, uplink, wait, abort)


def standalone_down(run, receipt):
    host = STANDALONE / receipt["host"]
    baseline = read_json(host / "before/state.json")
    teardown(AccessPoint(run, STANDALONE, Uplink(**receipt["uplink"]), receipt=receipt), host, baseline)
    (STANDALONE / "ap.json").unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("up", "down", "status", "_guard"))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--uuid", help=argparse.SUPPRESS)
    args = parser.parse_args()
    run = Runner(args.dry_run)
    run.expanded_forwarding = True
    try:
        if args.action == "status":
            uplink = discover_uplink(run)
            exists = run.dry or state.current_link(run, WIFI_AP) is not None
            detail = f"AP on channel {channel(run, WIFI_AP, 'AP')[0]}" if exists else "absent"
            print(f"Venue uplink verified on channel {uplink.channel} via {uplink.gateway}. "
                  f"{WIFI_AP} {detail}.")
            return
        if not run.dry:
            root_only()
        if args.action == "_guard":
            if not run.dry:
                standalone_guard(args.uuid)
            return
        for sig in STOP_SIGNALS:
            signal.signal(sig, on_signal)
        with ap_lock(run):
            path = STANDALONE / "ap.json"
            if args.action == "down":
                if run.dry:
                    uplink = discover_uplink(run)
                    AccessPoint(run, STANDALONE, uplink, receipt={"uplink": asdict(uplink)}).down()
                    restore_forwarding(run, {"sysctls": {FORWARD: "<pinned-value>"}})
                elif path.is_file():
                    with cleanup_signals():
                        standalone_down(run, read_json(path))
                else:
                    discover_uplink(run)
                    check_available(run)
                return

            check_tools(run)
            uplink = discover_uplink(run)
            check_radio(run)
            check_available(run)
            if not run.dry and path.is_file():
                raise RuntimeError(f"an existing AP receipt needs cleanup: {path}")
            # Retain the last standalone baseline and its restore receipts with a unique directory.
            host = STANDALONE / f"host-{uuid4().hex}"
            if not run.dry:
                host.mkdir(mode=0o700, parents=True)
            baseline = state.collect(run, host / "before")
            ap = AccessPoint(run, STANDALONE, uplink, host=host.name)
            try:
                with guard(run, uplink, STANDALONE):
                    ap.up()
                if not run.dry:
                    with (host / "guard.log").open("w") as log:
                        subprocess.Popen([PYTHON, "-B", "-m", "hw.wifi_ap", "_guard", "--uuid", ap.receipt["uuid"]],
                                         cwd=ROOT, env=run.env, stdin=subprocess.DEVNULL,
                                         stdout=log, stderr=log, start_new_session=True)
            except BaseException:
                with cleanup_signals():
                    teardown(ap, host, baseline)
                    if not run.dry:
                        path.unlink(missing_ok=True)
                raise
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
