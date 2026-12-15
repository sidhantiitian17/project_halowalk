"""Safe enable/disable on an OpenWrt router.

Before Halo touches anything, `snapshot()` records the settings it will change in /etc/halo/snapshot.json (on flash,
so it survives a crash or power cut): firewall flow offloading, enabled SQM sections and conntrack accounting.
`restore()` removes everything Halo installs (nft table inet halo, CAKE and clsact on the LAN/WAN devices, mon0),
puts the recorded settings back, verifies them and only then deletes the snapshot.
"""
import json, os

from halo.router.platform import sh, sqm_enabled_sections, uci_get

ETC = os.environ.get("HALO_ROUTER_ETC", "/etc/halo")
SNAPSHOT = os.path.join(ETC, "snapshot.json")
ACCT = "net.netfilter.nf_conntrack_acct"
OFFLOAD_KEYS = ("flow_offloading", "flow_offloading_hw")


def load_snapshot():
    try:
        with open(SNAPSHOT) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write_atomic(path, obj):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _sysctl(key):
    rc, out = sh(["sysctl", "-n", key])
    return out.strip() if rc == 0 else None


def snapshot(lan, wan):
    """record what enable() will change; keeps an existing snapshot (a crashed run's) untouched"""
    old = load_snapshot()
    if old is not None:
        return old
    snap = {
        "lan": lan, "wan": wan,
        "offload": {k: uci_get("firewall.@defaults[0].%s" % k) for k in OFFLOAD_KEYS},
        "sqm": sqm_enabled_sections(),
        "acct": _sysctl(ACCT),
    }
    _write_atomic(SNAPSHOT, snap)
    return snap


def plan(snap):
    """human-readable list of the changes enable() makes (shown before approval)"""
    out = ["Shape traffic with CAKE on the internet port (%s) and the home network (%s)" % (snap["wan"], snap["lan"]),
           "Add Halo's firewall table (nftables 'inet halo') to classify and prioritise traffic",
           "Turn on connection byte counting (%s)" % ACCT]
    if any(v == "1" for v in snap["offload"].values()):
        out.append("Switch off flow offloading while Halo runs (it bypasses traffic shaping); restored when Halo is disabled")
    if snap["sqm"]:
        out.append("Pause SQM (%s) while Halo runs; restored when Halo is disabled" % ", ".join(snap["sqm"]))
    return out


def apply_conflicts(snap):
    changed = False
    for k, v in snap["offload"].items():
        if v == "1":
            sh(["uci", "set", "firewall.@defaults[0].%s=0" % k], check=True)
            changed = True
    if changed:
        sh(["uci", "commit", "firewall"], check=True)
        sh(["/etc/init.d/firewall", "reload"])
    if snap["sqm"]:
        for s in snap["sqm"]:
            sh(["uci", "set", "sqm.%s.enabled=0" % s], check=True)
        sh(["uci", "commit", "sqm"], check=True)
        sh(["/etc/init.d/sqm", "stop"])


def teardown(lan, wan):
    """remove what Halo installed; safe to call when nothing is installed"""
    sh(["nft", "delete", "table", "inet", "halo"])
    for dev in filter(None, (lan, wan)):
        sh(["tc", "qdisc", "del", "dev", dev, "root"])
        sh(["tc", "qdisc", "del", "dev", dev, "clsact"])
    sh(["ip", "link", "del", "mon0"])


def _halo_left(lan, wan):
    left = []
    if sh(["nft", "list", "table", "inet", "halo"])[0] == 0:
        left.append("nft table inet halo")
    for dev in filter(None, (lan, wan)):
        rc, out = sh(["tc", "qdisc", "show", "dev", dev])
        if rc == 0 and ("cake" in out or "clsact" in out):
            left.append("qdisc on %s" % dev)
    if sh(["ip", "link", "show", "mon0"])[0] == 0:
        left.append("mon0")
    return left


def restore():
    """-> list of problems (empty = restored and verified). The snapshot is deleted only when verified."""
    snap = load_snapshot()
    if snap is None:
        return []
    lan, wan = snap.get("lan"), snap.get("wan")
    teardown(lan, wan)
    if snap.get("acct") is not None:
        sh(["sysctl", "-qw", "%s=%s" % (ACCT, snap["acct"])])
    changed = False
    for k, v in snap["offload"].items():
        if uci_get("firewall.@defaults[0].%s" % k) != v:
            if v is None:
                sh(["uci", "-q", "delete", "firewall.@defaults[0].%s" % k])
            else:
                sh(["uci", "set", "firewall.@defaults[0].%s=%s" % (k, v)])
            changed = True
    if changed:
        sh(["uci", "commit", "firewall"])
        sh(["/etc/init.d/firewall", "reload"])
    if snap["sqm"]:
        for s in snap["sqm"]:
            sh(["uci", "set", "sqm.%s.enabled=1" % s])
        sh(["uci", "commit", "sqm"])
        sh(["/etc/init.d/sqm", "restart"])
    problems = ["still installed: %s" % x for x in _halo_left(lan, wan) if not (snap["sqm"] and x.startswith("qdisc"))]
    for k, v in snap["offload"].items():
        if uci_get("firewall.@defaults[0].%s" % k) != v:
            problems.append("firewall %s not restored" % k)
    if sorted(sqm_enabled_sections()) != sorted(snap["sqm"]):
        problems.append("SQM sections not restored")
    if snap.get("acct") is not None and _sysctl(ACCT) != snap["acct"]:
        problems.append("%s not restored" % ACCT)
    if not problems:
        os.unlink(SNAPSHOT)
    return problems
