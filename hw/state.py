"""Snapshot host configuration and roll back the changes recorded by one test."""

import argparse
from contextvars import ContextVar
import difflib
import fcntl
from graphlib import TopologicalSorter
import hashlib
import ipaddress
import json
import os
import re
from pathlib import Path
import secrets
import signal
import sys
import time

from halo.enforcer import cake_matches
from hw import path_evidence

from hw.common import (
    LAN, NS, ROOT, STOP_SIGNALS, VETH, VETH_ADDR, WAN, WIFI_AP, WIFI_STA, Runner, defer_signals, emit, on_signal,
    read_json, root_only, write_json,
)

OWNED_TABLES = {
    "marking_table": "halo",
    "path_table": path_evidence.TABLE,
    "product_path_table": path_evidence.PRODUCT_TABLE,
}
HOST_DEVS = (LAN, WAN, VETH, WIFI_AP)
SYSCTLS = (
    "net.ipv4.ip_forward", "net.ipv6.conf.all.forwarding", "net.netfilter.nf_conntrack_acct",
    "net.core.default_qdisc", "net.bridge.bridge-nf-call-iptables",
    *(f"net.ipv4.conf.{dev}.{key}" for dev in ("all", "default", LAN, WAN)
      for key in ("forwarding", "rp_filter", "accept_redirects", "send_redirects")),
    *(f"net.ipv6.conf.{dev}.{key}" for dev in ("all", "default", LAN, WAN)
      for key in ("forwarding", "disable_ipv6", "accept_ra")),
)
# Modules that may be autoloaded by this test. No forced unloads.
TEST_MODULES = set("""
    act_mirred cls_fw cls_matchall dummy ifb sch_ingress sch_cake sch_htb sch_netem sch_fifo
    bridge stp llc veth nf_tables nf_conntrack nf_conntrack_netlink nfnetlink_log nfnetlink
    nf_nat nft_nat nft_chain_nat nft_ct nft_limit nft_log nft_masq nft_counter nft_quota nft_compat nf_defrag_ipv4
    nf_defrag_ipv6 nft_reject nft_reject_inet nf_reject_ipv4 nf_reject_ipv6
    libcrc32c br_netfilter psample udp_diag tcp_diag inet_diag raw_diag
""".split())


def usb_device_name(dev):
    return re.fullmatch(r"(?:usb\d+|enx[0-9a-f]{12})", dev) is not None


def json_cmd(run, *command):
    raw = run.call(*command, capture=True) or "[]"
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # iproute2 6.1 prints invalid JSON for some objects (e.g. `tc -j class show` with CAKE): keep the text form instead
        text = run.call(*[c for c in command if c not in ("-j",)], capture=True) or ""
        return [{"text": line} for line in text.splitlines() if line.strip()]


def text_cmd(run, *command):
    return run.call(*command, capture=True)


def modules(run):
    result = text_cmd(run, "cat", "/proc/modules")
    return {name: holders.rstrip(",").split(",") if holders != "-" else []
            for name, _, _, holders, *_ in map(str.split, result.splitlines())}


def namespace_id(name):
    try:
        item = (Path("/run/netns") / name).stat()
    except FileNotFoundError:
        return None
    return f"{item.st_dev}:{item.st_ino}"


def read_qdiscs(run, dev):
    return json_cmd(run, "tc", "-j", "-d", "qdisc", "show", "dev", dev)


def without_refcnt(qdisc):
    return {key: val for key, val in qdisc.items() if key != "refcnt"}


def tc_state(run, dev, raw=None):
    qdiscs = read_qdiscs(run, dev)
    classes = json_cmd(run, "tc", "-j", "-d", "class", "show", "dev", dev)
    # fq_codel reports live flow buckets as classes. They carry no configured class state.
    configured_classes = [row for row in classes if row.get("kind") != "fq_codel"]
    # Explicit scopes also capture clsact and filters attached to individual classes.
    scopes = [("root",), ("ingress",), ("egress",)]
    scopes += [("parent", h) for h in {row["handle"] for row in qdiscs + configured_classes
                                       if row.get("handle") not in (None, "0:", "ffff:")}]
    filters = {" ".join(scope): json_cmd(run, "tc", "-j", "-d", "filter", "show", "dev", dev, *scope)
               for scope in sorted(scopes)}
    if raw:
        write_json(raw, {"qdisc": qdiscs, "class": classes, "filter": filters})
    return {"qdisc": [without_refcnt(row) for row in qdiscs],
            "class": configured_classes, "filter": filters}


def sysctls(run):
    values = {}
    interfaces = (tuple(Path("/proc/sys/net/ipv4/conf").iterdir())
                  if not run.dry and getattr(run, "expanded_forwarding", False) else ())
    per_device = (f"net.ipv4.conf.{entry.name}.{key}" for entry in interfaces
                  for key in ("forwarding", "rp_filter", "accept_redirects", "send_redirects"))
    for key in dict.fromkeys((*SYSCTLS, *per_device)):
        node = Path("/proc/sys", *key.split("."))
        if run.dry or node.is_file():
            values[key] = text_cmd(run, "sysctl", "-n", key).strip()
    return values


def collect(run, dest):
    if not run.dry:
        dest.mkdir(mode=0o700)
    loaded = sorted(modules(run))
    links = json_cmd(run, "ip", "-j", "-d", "link", "show")
    state = {"links": sorted(links, key=lambda link: link["ifindex"])}
    for version in ("-4", "-6"):
        for category, args in (("addr", ("addr", "show")), ("route", ("route", "show", "table", "all")),
                               ("rule", ("rule", "show"))):
            rows = json_cmd(run, "ip", version, "-j", "-d", *args)
            if not run.dry:
                write_json(dest / f"ip{version}-{category}.json", rows)
            if category == "route":   # kernel-managed link-local local routes appear asynchronously after DAD
                rows = [r for r in rows if not (r.get("table") == "local" and str(r.get("dst", "")).startswith("fe80"))]
                # route order is not configuration (NetworkManager re-adds equal-prefix defaults in activation order)
                rows = sorted(rows, key=lambda r: json.dumps(r, sort_keys=True))
            for item in rows:
                item.pop("expires", None)
                for address in item.get("addr_info", []):
                    address.pop("tentative", None)   # transient DAD state
                    # Preserve permanent vs leased addresses while ignoring countdown ticks.
                    for key in ("valid_life_time", "preferred_life_time"):
                        if key in address and address[key] not in (0, 4294967295, "forever"):
                            address[key] = "finite"
            state[f"ip{version}-{category}"] = rows
    devices = (LAN, WAN, "ifb*") if run.dry else sorted(link["ifname"] for link in links)
    state["tc"] = {dev: tc_state(run, dev, None if run.dry else dest / f"tc-{dev}.json") for dev in devices}
    # stateless (-s): live packet/byte counters of other tables (e.g. NetworkManager's hotspot NAT) change with any traffic
    nft = "\n".join(l for l in text_cmd(run, "nft", "-s", "list", "ruleset").splitlines() if not l.startswith("# Warning")) + "\n"
    tables = json_cmd(run, "nft", "-j", "list", "tables")
    state["nft_tables"] = [] if run.dry else tables["nftables"]
    state["sysctls"] = sysctls(run)
    active = text_cmd(run, "nmcli", "-t", "-f", "NAME,UUID,TYPE,DEVICE", "connection", "show", "--active")
    names = text_cmd(run, "ip", "netns", "list").splitlines()
    state["netns"] = {row.split()[0]: namespace_id(row.split()[0]) for row in sorted(names)}
    state["modules"] = loaded
    if not run.dry:
        (dest / "nft.txt").write_text(nft)
        (dest / "nm-active.txt").write_text("\n".join(sorted(active.splitlines())) + "\n")
        write_json(dest / "state.json", state)
    return state


# Disk journals authorize only explicit, identity-checked static CAKE recovery.
ACTIVE_CHECKPOINTS = ContextVar("active_hardware_checkpoints", default=None)


class Checkpoint:
    def __init__(self, run, path, before):
        self.run = run
        self.path = path
        self.before = before
        self.record = {}
        self.installed_static_rates = {}
        active = ACTIVE_CHECKPOINTS.get()
        if active is not None:
            active.append(self)

    def claim(self, **changes):
        self.record.update(changes)
        if not self.run.dry:
            write_json(self.path / "owned.json", self.record, durable=True)



def root_qdisc(state):
    roots = [row for row in state["qdisc"] if row.get("root")]
    if len(roots) != 1:
        raise RuntimeError("expected exactly one root qdisc")
    return roots[0]


def halo_root(qdisc):
    # Host arms install CAKE with this handle. HTB/netem live in the owned test namespaces.
    return (qdisc.get("kind"), qdisc.get("handle")) == ("cake", "1:")


def fq_codel_command(dev, qdisc):
    if qdisc["handle"] == "0:":
        # A kernel default qdisc uses handle zero. Deletion reattaches it.
        return ("tc", "qdisc", "del", "dev", dev, "root", "handle", "1:")
    opts = qdisc["options"]
    integer = ("limit", "flows", "quantum", "drop_batch", "memory_limit")
    times = ("target", "interval", "ce_threshold")
    other = ("ecn", "ce_threshold_selector", "ce_threshold_mask")
    if set(opts).difference(integer + times + other):
        raise RuntimeError(f"unrecognized fq_codel options on {dev}: {opts}")
    args = ["tc", "qdisc", "replace", "dev", dev, "root", "handle", qdisc["handle"], "fq_codel"]
    for key in integer:
        if key in opts:
            args.extend((key, str(int(opts[key]))))
    for key in times:
        if key in opts:
            # The dump truncates the internal 1024 ns tick. The next whole us maps back to that tick.
            args.extend((key, f"{int(opts[key]) + 1}us"))
    args.append("ecn" if opts.get("ecn") else "noecn")
    if "ce_threshold_mask" in opts or "ce_threshold_selector" in opts:
        args.extend(("ce_threshold_selector", f"{opts['ce_threshold_selector']:#x}/{opts['ce_threshold_mask']:#x}"))
    return tuple(args)


def check_original(state, *, host=False, wan=WAN, lan=LAN, wifi=False, uplink=None):
    links = {link["ifname"]: link for link in state["links"]}
    if host and any(dev in links for dev in (VETH, "mon0")):
        raise RuntimeError(f"{VETH} and mon0 must be free before hardware tests")
    if host and NS in state["netns"]:
        raise RuntimeError(f"network namespace {NS} already exists")
    if host:
        chosen = ipaddress.ip_interface(VETH_ADDR).network
        for row in state["ip-4-route"]:
            dst = row.get("dst", "default")
            if dst != "default" and chosen.overlaps(ipaddress.ip_network(dst, strict=False)):
                raise RuntimeError(f"hybrid WAN subnet overlaps an existing route: {dst}")
    if "mon0" in links or any(obj.get("table", {}).get("name") in OWNED_TABLES.values() and
                              obj["table"].get("family") == "inet" for obj in state["nft_tables"]):
        raise RuntimeError("a HALO monitor or nft table already exists")
    for dev in dict.fromkeys((lan, wan)):
        check_original_tc(state, dev, wifi=wifi, uplink=uplink)


def check_original_tc(state, dev, *, wifi=False, uplink=None):
    tc = state["tc"][dev]
    qdisc = root_qdisc(tc)
    expected = "fq_codel" if dev in (WAN, uplink) else "noqueue"
    is_uplink = bool(uplink and dev == uplink)
    # mac80211 and multi-queue Ethernet devices can have a kernel-created mq root with default leaves.
    if ((wifi and dev in (WIFI_AP, WIFI_STA)) or is_uplink) and qdisc["kind"] == "mq":
        default = state["sysctls"].get("net.core.default_qdisc")
        if (qdisc["handle"] == "0:" and not any(tc["filter"].values())
                and all(row.get("kind") == "mq" for row in tc["class"])
                and all(row.get("handle") == "0:" and row.get("kind") == default
                        and row.get("parent") for row in tc["qdisc"] if row != qdisc)):
            return
        raise RuntimeError(f"{dev} must have a default mq root and leaves with no filters")
    if ((wifi and (dev in (WIFI_AP, WIFI_STA) or usb_device_name(dev))) or is_uplink) and qdisc["kind"] in ("fq_codel", "noqueue"):
        expected = qdisc["kind"]
    if (len(tc["qdisc"]) != 1 or tc["class"] or any(tc["filter"].values())
            or qdisc["kind"] != expected or set(qdisc) - {"kind", "handle", "dev", "root", "options"}):
        raise RuntimeError(f"{dev} must have a plain {expected} root with no filters or classes")
    if expected == "fq_codel":
        fq_codel_command(dev, qdisc)
        if qdisc["handle"] == "0:" and state["sysctls"].get("net.core.default_qdisc", expected) != expected:
            raise RuntimeError(f"the kernel default qdisc would not restore {dev} to {expected}")
    elif qdisc["handle"] != "0:":
        raise RuntimeError(f"{dev} must use the kernel's default {expected} handle")


def ifindex(links, dev):
    return next((link["ifindex"] for link in links if link["ifname"] == dev), None)


def restore_tc(run, before, dev, clsact):
    index = ifindex(json_cmd(run, "ip", "-j", "link", "show"), dev)
    if dev in (VETH, WIFI_AP) and index is None:
        # Removing a campaign interface also removes its qdiscs.
        return
    if index is None or index != ifindex(before["links"], dev):
        raise RuntimeError(f"interface identity changed: {dev}")
    old = root_qdisc(before["tc"][dev])
    # Do not depend on class/filter dumps before removing a root we own.
    qdiscs = read_qdiscs(run, dev)
    root = without_refcnt(root_qdisc({"qdisc": qdiscs}))
    if root != old and not halo_root(root):
        raise RuntimeError(f"unexpected qdisc on {dev}: {root}")
    try:
        if clsact and any(q["kind"] == "clsact" for q in qdiscs):
            run.call("tc", "qdisc", "del", "dev", dev, "clsact")
    finally:
        if root != old:
            if old["kind"] == "fq_codel":
                run.call(*fq_codel_command(dev, old))
            else:
                run.call("tc", "qdisc", "del", "dev", dev, "root", "handle", "1:")
    if tc_state(run, dev) != before["tc"][dev]:
        raise RuntimeError(f"traffic control did not restore on {dev}")


def fresh_cake_handle():
    # Stay below the kernel's automatic handle range and avoid legacy handle 1:.
    return f"{secrets.randbelow(0x7ffe) + 2:x}:"


def recovery_epoch():
    return (Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
            Path("/proc/self/ns/net").stat().st_ino)


def baseline_digest(path):
    return {name: hashlib.sha256((path / "before" / name).read_bytes()).hexdigest()
            for name in ("state.json", "nft.txt", "nm-active.txt")}


def current_link(run, dev):
    return next((link for link in json_cmd(run, "ip", "-j", "-d", "link", "show")
                 if link["ifname"] == dev), None)


def link_identity(link):
    keys = ("ifindex", "ifname", "address", "permaddr", "link_type", "link_index", "link_netnsid")
    return tuple(link.get(key) for key in keys) + (link.get("linkinfo", {}).get("info_kind"),)


def check_static_baseline(run, before, dev, *, wifi=False, uplink=None):
    check_original_tc(before, dev, wifi=wifi, uplink=uplink)
    if root_qdisc(before["tc"][dev])["handle"] != "0:":
        raise RuntimeError(f"exclusive STATIC installation requires the default root on {dev}")
    expected = next(link for link in before["links"] if link["ifname"] == dev)
    current = current_link(run, dev)
    if current is None or link_identity(current) != link_identity(expected):
        raise RuntimeError(f"interface identity changed: {dev}")
    if sysctls(run).get("net.core.default_qdisc") != before["sysctls"].get("net.core.default_qdisc"):
        raise RuntimeError("default qdisc configuration changed")


def install_static_root(run, journal, dev, handle, rate, command, *, wifi=False, download=None, uplink=None):
    before = journal.before
    check_static_baseline(run, before, dev, wifi=wifi, uplink=uplink)
    if tc_state(run, dev) != before["tc"][dev]:
        raise RuntimeError(f"traffic control changed before STATIC installation on {dev}")
    boot, netns = recovery_epoch()
    receipt = {"boot": boot, "netns": netns, "baseline": baseline_digest(journal.path), "handle": handle}
    if wifi:
        receipt["wifi"] = True
    if download is not None:
        receipt["download"] = download
    if uplink is not None:
        receipt["uplink"] = uplink
    roots = journal.record.get("static_cake", {}) | {dev: receipt}
    journal.claim(static_cake=roots)
    run.call(*command)
    # Only the live checkpoint knows the exclusive add completed successfully.
    journal.installed_static_rates[dev] = rate
    root = without_refcnt(root_qdisc({"qdisc": read_qdiscs(run, dev)}))
    download = dev == (WIFI_AP if wifi else LAN) if download is None else download
    if root.get("handle") != handle or not cake_matches(root, rate, download=download):
        raise RuntimeError(f"STATIC CAKE read-back unverified on {dev}")
    journal.claim(static_cake=roots | {dev: receipt | {"root": root}})


def static_root_to_remove(run, path, before, dev, receipt, *, installed_rate=None):
    recorded_uplink = receipt.get("uplink")
    allowed_uplink = isinstance(recorded_uplink, str) and dev == recorded_uplink and recorded_uplink in before.get("tc", {})
    if (not (dev in HOST_DEVS or usb_device_name(dev) or allowed_uplink)
            or recovery_epoch() != (receipt["boot"], receipt["netns"])
            or baseline_digest(path) != receipt["baseline"]):
        raise RuntimeError(f"STATIC recovery identity or baseline changed on {dev}")
    wifi = receipt.get("wifi") is True
    check_static_baseline(run, before, dev, wifi=wifi, uplink=recorded_uplink if allowed_uplink else None)
    current = [without_refcnt(row) for row in read_qdiscs(run, dev)]
    if current == before["tc"][dev]["qdisc"]:
        if tc_state(run, dev) != before["tc"][dev]:
            raise RuntimeError(f"traffic control changed on {dev}")
        return None
    handle = receipt["handle"]
    if (len(current) != 1 or not current[0].get("root") or current[0].get("kind") != "cake"
            or current[0].get("handle") != handle
            or not re.fullmatch(r"[1-7]?[0-9a-f]{1,3}:", handle) or handle in ("0:", "1:")):
        raise RuntimeError(f"STATIC CAKE ownership unverified on {dev}")
    recorded = receipt.get("root")
    if recorded is not None:
        matches = current[0] == recorded
    else:
        matches = (installed_rate is not None
                   and cake_matches(current[0], installed_rate,
                                    download=receipt.get("download", dev == (WIFI_AP if wifi else LAN)))
                   and current[0]["options"]["bandwidth"] == int(installed_rate * 1000) * 125)
    if not matches:
        raise RuntimeError(f"STATIC CAKE ownership unverified on {dev}")
    observed = tc_state(run, dev)
    if observed["qdisc"] != current or any(observed["filter"].values()):
        raise RuntimeError(f"STATIC CAKE ownership unverified on {dev}")
    return handle


def restore_static_root(run, path, before, dev, receipt, *, installed_rate=None):
    if dev == WIFI_AP and receipt.get("wifi") is True and current_link(run, dev) is None:
        return
    handle = static_root_to_remove(run, path, before, dev, receipt, installed_rate=installed_rate)
    if handle:
        run.call("tc", "qdisc", "del", "dev", dev, "root", "handle", handle)
    if tc_state(run, dev) != before["tc"][dev]:
        raise RuntimeError(f"traffic control did not restore on {dev}")


def recover_static(run, path):
    # The caller holds the campaign lock. Validate every candidate before any mutation.
    for item in (path, path / "before", path / "owned.json",
                 *(path / "before" / name for name in baseline_digest(path))):
        info = item.stat()
        if item.is_symlink() or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise RuntimeError(f"untrusted STATIC recovery checkpoint: {item}")
    before = read_json(path / "before/state.json")
    roots = read_json(path / "owned.json").get("static_cake")
    if not isinstance(roots, dict) or not roots:
        raise RuntimeError("no STATIC CAKE ownership receipts in this arm checkpoint")
    for dev, receipt in roots.items():
        static_root_to_remove(run, path, before, dev, receipt)
    for dev, receipt in roots.items():
        restore_static_root(run, path, before, dev, receipt)


def table_handle(run, table):
    listed = json_cmd(run, "nft", "-j", "-a", "list", "tables")
    if run.dry:
        return None
    for obj in listed["nftables"]:
        record = obj.get("table", {})
        if record.get("family") == "inet" and record.get("name") == table:
            handle = record.get("handle")
            if type(handle) is not int or handle <= 0:
                raise RuntimeError(f"nft table has no usable handle: inet {table}")
            return handle
    return None


def create_table_with_echo(run, table, rules):
    echo = run.call("nft", "-e", "-a", "-f", "-", payload=rules, capture=True)
    if run.dry:
        return None
    handles = set(re.findall(rf"^(?:add|create) table inet {re.escape(table)} # handle ([1-9][0-9]*)$",
                             echo, re.MULTILINE))
    if len(handles) != 1:
        raise RuntimeError(f"nft create did not echo a unique table handle: inet {table}")
    return int(handles.pop())


def marked_table_handle(run, marker, *, table="halo"):
    handle = table_handle(run, table)
    if handle is None:
        return None
    objects = json_cmd(run, "nft", "-j", "-a", "list", "table", "inet", table)["nftables"]
    tables = [obj["table"] for obj in objects if "table" in obj]
    counters = [obj["counter"] for obj in objects if "counter" in obj]
    if (not any((obj.get("family"), obj.get("name"), obj.get("handle")) == ("inet", table, handle)
                for obj in tables)
            or not any((counter.get("family"), counter.get("table"), counter.get("name")) == ("inet", table, marker)
                       for counter in counters)):
        raise RuntimeError(f"nft table ownership unverified: inet {table}")
    return handle


def delete_marking_table(run, marker, handle=None, *, table="halo"):
    current = marked_table_handle(run, marker, table=table)
    if current is None:
        return
    if handle is not None and current != handle:
        raise RuntimeError(f"nft table identity changed: inet {table}")
    run.call("nft", "delete", "table", "inet", "handle", str(current))


def delete_table(run, table, handle):
    if type(handle) is not int or handle <= 0:
        raise RuntimeError(f"nft table ownership unverified: inet {table}")
    current = table_handle(run, table)
    if current is None:
        return
    if current != handle:
        raise RuntimeError(f"nft table identity changed: inet {table}")
    run.call("nft", "delete", "table", "inet", "handle", str(current))


def unload(run, before):
    eligible = TEST_MODULES.difference(before)
    for _ in range(10):   # module refcounts drop asynchronously after rule deletion (observed ~5 s in 20261206T082128Z)
        errors = []
        loaded = modules(run)
        candidates = {mod for mod in loaded if mod in eligible}
        # The fourth /proc/modules field lists the modules holding a reference.
        order = TopologicalSorter({mod: [holder for holder in loaded[mod] if holder in candidates]
                                   for mod in loaded if mod in candidates})
        for mod in order.static_order():
            try:
                run.call("rmmod", mod)
            except RuntimeError as error:
                errors.append(str(error))
        if not errors:
            return
        time.sleep(0.5)
    raise RuntimeError("\n".join(errors))


def tether_ra_route(route, dev):
    if not (route.get("dev") == dev and route.get("protocol") == "ra"
            and route.get("table") == "main" and route.get("type") == "unicast"
            and route.get("scope") == "global"):
        return False
    dst = route.get("dst", "")
    # Router advertisements can expire both the on-link prefix and the default.
    return dst == "default" or ("/" in dst and "gateway" not in route)


def normalize_dhcp_metric(original, restored, dev):
    # Match the full DHCP default route before accepting the connectivity penalty.
    old_routes = original.get("ip-4-route", [])
    routes = restored.get("ip-4-route", [])
    for route in routes:
        metric = route.get("metric")
        if (route.get("dev") == dev and route.get("dst") == "default" and route.get("protocol") == "dhcp"
                and route.get("table") == "main" and route.get("type") == "unicast"
                and isinstance(metric, int) and metric >= 20_000 and route not in old_routes
                and dict(route, metric=metric - 20_000) in old_routes):
            route["metric"] = metric - 20_000
    routes.sort(key=lambda route: json.dumps(route, sort_keys=True))


def normalize_usb_restore(original, restored, dev, *, uplink=None):
    old_ra = {route["dst"] for route in original.get("ip-6-route", []) if tether_ra_route(route, dev)}
    new_ra = {route["dst"] for route in restored.get("ip-6-route", []) if tether_ra_route(route, dev)}
    renewed = old_ra ^ new_ra
    for snapshot in (original, restored):
        for link in snapshot.get("ip-6-addr", []):
            if link.get("ifname") != dev:
                continue
            for address in link.get("addr_info", []):
                if address.get("family") == "inet6" and address.get("scope") == "global" and address.get("dynamic"):
                    address.pop("deprecated", None)
                    for key in ("valid_life_time", "preferred_life_time"):
                        if address.get(key) == 0:
                            address[key] = "finite"
        if "ip-6-route" in snapshot:
            snapshot["ip-6-route"] = [route for route in snapshot["ip-6-route"]
                                      if not (route.get("dst") in renewed and tether_ra_route(route, dev))]

    normalize_dhcp_metric(original, restored, uplink or WIFI_STA)


def restore(run, path, *, active=False):
    names = ("state.json", "nft.txt", "nm-active.txt")
    if run.dry and active:
        print(f"# Restore active ownership recorded in {path}/owned.json.", flush=True)
        run.log(("nft", "delete", "table", "inet", "handle", "<owned-table-handle>"))
        run.log(("tc", "qdisc", "del", "dev", "<owned-dev>", "clsact"))
        run.log(("tc", "qdisc", "del", "dev", "<owned-dev>", "root", "handle", "1:"))
        run.log(("tc", "qdisc", "replace", "dev", "<owned-dev>", "root", "handle", "<original>", "fq_codel",
                 "<saved-options>"))
        run.log(("ip", "link", "del", "mon0"))
        run.log(("sysctl", "-qw", "net.netfilter.nf_conntrack_acct=<saved-value>"))
        run.log(("ip", "netns", "pids", NS))
        run.log(("ip", "netns", "del", NS))
        run.log(("rmmod", "<new-test-module>"))
    if run.dry:
        collect(run, path / "after")
        for name in names:
            run.log(("diff", "-u", path / "before" / name, path / "after" / name))
        return

    baseline = {name: (path / "before" / name).read_text().splitlines(keepends=True) for name in names}
    original = json.loads("".join(baseline["state.json"]))
    if not isinstance(original, dict):
        raise RuntimeError(f"invalid host baseline: {path / 'before/state.json'}")

    errors = []

    def attempt(fn, *args, **kwargs):
        try:
            fn(*args, **kwargs)
            return True
        except Exception as error:
            errors.append(f"{fn.__name__}: {error}")
            return False

    journal = path / "owned.json"
    journal_data = read_json(journal) if journal.is_file() else {}
    tether = journal_data.get("usb_tether")
    uplink_dev = journal_data.get("uplink")

    if active:
        checkpoints = list(ACTIVE_CHECKPOINTS.get() or ())
        # Roll back only this checkpoint and those opened after it (nested inside it). A sibling path in the
        # same folder that was opened earlier encloses this one and still owns its changes.
        own = next((i for i in range(len(checkpoints) - 1, -1, -1)
                    if checkpoints[i].run is run and checkpoints[i].path == path), None)
        if own is not None:
            checkpoints = checkpoints[own:]
        for checkpoint in reversed(checkpoints):
            if (checkpoint.run is run
                    and checkpoint.path.parent.is_relative_to(path.parent)
                    and checkpoint.record):
                attempt(rollback, checkpoint, attempt)

    count = len(list(path.glob("after-*")))
    after = path / f"after-{count:02}"
    expanded = getattr(run, "expanded_forwarding", False)
    run.expanded_forwarding = any(key not in SYSCTLS and key.startswith("net.ipv4.conf.")
                                  for key in original["sysctls"])
    try:
        collected = attempt(collect, run, after)
    finally:
        run.expanded_forwarding = expanded
    if collected:
        for name, old in baseline.items():
            new = (after / name).read_text().splitlines(keepends=True)
            if name == "state.json" and (tether or uplink_dev):
                restored = json.loads("".join(new))
                if tether:
                    normalize_usb_restore(original, restored, tether, uplink=uplink_dev or WIFI_STA)
                elif uplink_dev:
                    normalize_dhcp_metric(original, restored, uplink_dev)
                old, new = [(json.dumps(snapshot, indent=2, sort_keys=True) + "\n").splitlines(keepends=True)
                            for snapshot in (original, restored)]
            errors.extend(difflib.unified_diff(old, new, fromfile=f"before/{name}", tofile=f"{after.name}/{name}"))
    after.mkdir(exist_ok=True, mode=0o700)
    (after / "restore.diff").write_text("".join(error.rstrip() + "\n" for error in errors))
    if errors:
        raise RuntimeError(f"host restore differs from snapshot. See {after / 'restore.diff'}")
    status = "restored and verified" if active else "verified"
    emit(f"Host configuration {status} against {path / 'before'}.")


def remove_monitor(run, index):
    if type(index) is not int or index <= 0:
        raise RuntimeError("monitor ownership unverified")
    links = json_cmd(run, "ip", "-j", "-d", "link", "show")
    for link in links:
        if link["ifname"] == "mon0":
            if (link["ifindex"] != index
                    or link.get("linkinfo", {}).get("info_kind") != "dummy"):
                raise RuntimeError("monitor identity changed")
            run.call("ip", "link", "del", "mon0")


def remove_namespace(run, identity):
    if not identity:
        raise RuntimeError(f"namespace ownership unverified: {NS}")
    current = namespace_id(NS)
    if current is None:
        return
    if current != identity:
        raise RuntimeError(f"namespace identity changed: {NS}")
    # Services are stopped by their process owners. Untracked PIDs are not ours to signal.
    if text_cmd(run, "ip", "netns", "pids", NS).strip():
        raise RuntimeError(f"namespace still has processes: {NS}")
    if namespace_id(NS) != identity:
        raise RuntimeError(f"namespace identity changed: {NS}")
    # The veth pair, upload IFB and their qdiscs die with the peer namespace.
    run.call("ip", "netns", "del", NS)


def rollback(checkpoint, attempt):
    run = checkpoint.run
    owned = checkpoint.record
    before = checkpoint.before
    remaining = owned.copy()
    for key, table in OWNED_TABLES.items():
        identity = owned.get(key)
        if not identity:
            continue
        if "echo_handle" in identity:
            removed = attempt(delete_table, run, table, identity["echo_handle"])
        else:
            removed = attempt(delete_marking_table, run, identity["marker"], identity.get("handle"), table=table)
        if removed:
            remaining.pop(key)
    for dev, receipt in owned.get("static_cake", {}).items():
        if attempt(restore_static_root, run, checkpoint.path, before, dev, receipt,
                   installed_rate=checkpoint.installed_static_rates.get(dev)):
            checkpoint.installed_static_rates.pop(dev, None)
            remaining["static_cake"] = {name: record for name, record in remaining["static_cake"].items()
                                        if name != dev}
    recorded_uplink = owned.get("uplink")
    for dev in owned.get("qdiscs", ()):
        if (dev in HOST_DEVS or usb_device_name(dev) or dev == recorded_uplink) and attempt(
            restore_tc, run, before, dev, owned.get("clsact", False)
        ):
            remaining["qdiscs"] = [item for item in remaining["qdiscs"] if item != dev]
    if not remaining.get("qdiscs"):
        remaining.pop("clsact", None)
    if "monitor" in owned and attempt(remove_monitor, run, owned["monitor"]):
        remaining.pop("monitor")
    acct = "net.netfilter.nf_conntrack_acct"
    if owned.get("acct"):
        if acct not in before["sysctls"] or attempt(run.call, "sysctl", "-qw", f"{acct}={before['sysctls'][acct]}"):
            remaining.pop("acct")
    if "netns" in owned and attempt(remove_namespace, run, owned["netns"]):
        remaining.pop("netns")
    if owned.get("modules") and attempt(unload, run, before["modules"]):
        remaining.pop("modules")
    checkpoint.record = {
        key: value for key, value in remaining.items()
        if (value or key in ("monitor", "netns")) and key != "uplink"
    }
    write_json(checkpoint.path / "owned.json", remaining)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("snapshot", "restore"))
    parser.add_argument("--recover-static-cake", action="store_true",
                        help="restore positively identified roots from a STATIC arm checkpoint")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("path", type=Path, help="checkpoint directory")
    args = parser.parse_args()
    if args.recover_static_cake and (args.action != "restore" or args.dry_run):
        parser.error("--recover-static-cake requires a live restore of a STATIC arm checkpoint")
    run = Runner(args.dry_run)
    try:
        if run.dry:
            if args.action == "snapshot":
                collect(run, args.path / "before")
            else:
                restore(run, args.path)
            return
        root_only()
        for sig in STOP_SIGNALS:
            signal.signal(sig, on_signal)
        args.path = args.path.resolve()
        if not args.path.is_relative_to(ROOT):
            raise RuntimeError("Use a checkpoint directory inside the worktree.")
        result_dir = ROOT / "hw/results"
        result_dir.mkdir(exist_ok=True)
        with (result_dir / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if args.action == "snapshot":
                args.path.mkdir(mode=0o700, parents=True)
                collect(run, args.path / "before")
            else:
                with defer_signals():
                    if args.recover_static_cake:
                        recover_static(run, args.path)
                    restore(run, args.path)
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
