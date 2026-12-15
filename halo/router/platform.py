"""What this OpenWrt router has: interfaces from ubus/UCI, and the compatibility checks behind `halo doctor`."""
import importlib.util, ipaddress, json, os, re, shutil, subprocess

MIN_FREE_RAM_KB = 60 * 1024
REQUIRED_MODULES = ("sch_cake", "nf_conntrack_netlink", "nfnetlink_log", "dummy", "act_mirred", "cls_fw")
REQUIRED_PY = ("ctypes", "email", "urllib.request", "uuid", "json", "http.server", "encodings.idna")


def sh(cmd, payload=None, check=False):
    """-> (returncode, stdout). Never through a shell."""
    p = subprocess.run(cmd, input=payload, capture_output=True, text=True)
    if check and p.returncode:
        raise RuntimeError("%s failed: %s" % (cmd[0], (p.stderr or p.stdout).strip()[:300]))
    return p.returncode, p.stdout


def uci_get(key, default=None):
    rc, out = sh(["uci", "-q", "get", key])
    return out.strip() if rc == 0 else default


def iface_status(name):
    rc, out = sh(["ubus", "call", "network.interface.%s" % name, "status"])
    if rc:
        return {}
    try:
        return json.loads(out)
    except ValueError:
        return {}


_IFNAME = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}")


def wan_device():
    """layer-3 device of the WAN (eth1, wan, pppoe-wan ...) or None"""
    st = iface_status("wan")
    dev = st.get("l3_device") or st.get("device") or uci_get("network.wan.device")
    return dev if dev and _IFNAME.fullmatch(dev) else None


def lan_device():
    st = iface_status("lan")
    dev = st.get("l3_device") or st.get("device") or "br-lan"
    return dev if _IFNAME.fullmatch(dev) else None


def lan_cidrs():
    """networks (not host addresses) of the LAN, e.g. 192.168.1.0/24 and the delegated IPv6 prefix"""
    st = iface_status("lan")
    out = []
    for a in st.get("ipv4-address", []) + st.get("ipv6-prefix-assignment", []):
        try:
            out.append(str(ipaddress.ip_interface("%s/%s" % (a["address"], a["mask"])).network))
        except (KeyError, ValueError):
            continue
    return out


def lan_address():
    st = iface_status("lan")
    a = st.get("ipv4-address") or []
    return a[0]["address"] if a else None


def release():
    info = {}
    try:
        with open("/etc/openwrt_release") as f:
            for line in f:
                k, _, v = line.strip().partition("=")
                info[k] = v.strip("'\"")
    except OSError:
        pass
    return info


def _kernel_modules():
    try:
        with open("/proc/modules") as f:
            loaded = {line.split()[0] for line in f}
    except OSError:
        loaded = set()
    rel = os.uname().release
    have = set(loaded)
    for root in ("/lib/modules/%s" % rel,):
        if os.path.isdir(root):
            have |= {n[:-3] for n in os.listdir(root) if n.endswith(".ko")}
    return have


def _mem_available_kb():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1])
    except OSError:
        pass
    return 0


def _check(cid, ok, detail, fix="", severity="error"):
    return {"id": cid, "ok": bool(ok), "severity": "info" if ok else severity, "detail": detail, "fix_hint": "" if ok else fix}


def doctor():
    """list of checks; verdict READY / NOT_READY. Read-only."""
    checks = []
    rel = release()
    is_owrt = rel.get("DISTRIB_ID") == "OpenWrt"
    checks.append(_check("os", is_owrt, "%s %s" % (rel.get("DISTRIB_ID", "unknown"), rel.get("DISTRIB_RELEASE", "")),
                         "Halo for routers needs OpenWrt 24.10 or newer"))
    missing_py = []
    for m in REQUIRED_PY:
        try:
            if importlib.util.find_spec(m) is None:
                missing_py.append(m)
        except ImportError:
            missing_py.append(m)
    checks.append(_check("python", not missing_py, "Python modules present" if not missing_py else "missing: " + ", ".join(missing_py),
                         "reinstall halo-gateway so its Python dependencies are pulled in"))
    have = _kernel_modules()
    miss = [m for m in REQUIRED_MODULES if m not in have]
    checks.append(_check("kernel", not miss, "traffic-control modules present" if not miss else "missing: " + ", ".join(miss),
                         "install kmod-sched-cake, kmod-sched-core, kmod-dummy, kmod-nf-conntrack-netlink, kmod-nfnetlink-log"))
    tools = {"tc": "tc-full", "nft": "nftables-json", "ip": "ip-full", "ubus": "ubus", "uci": "uci"}
    miss = [pkg for t, pkg in tools.items() if shutil.which(t) is None]
    if not miss and sh(["ip", "-j", "link", "show", "lo"])[0]:
        miss.append("ip-full")
    if not miss and sh(["tc", "-j", "qdisc", "show", "dev", "lo"])[0]:
        miss.append("tc-full")
    checks.append(_check("tools", not miss, "tc, nft, ip, ubus present" if not miss else "missing: " + ", ".join(miss),
                         "install the missing packages from System > Software"))
    wan, lan = wan_device(), lan_device()
    up = bool(iface_status("wan").get("up"))
    checks.append(_check("wan", wan and up, "internet port %s %s" % (wan or "?", "is up" if up else "is down"),
                         "connect the router's internet (WAN) port and check System > Network"))
    checks.append(_check("lan", bool(lan), "home network %s, %s" % (lan or "?", ", ".join(lan_cidrs()) or "no address"),
                         "the LAN interface is missing"))
    mem = _mem_available_kb()
    checks.append(_check("memory", mem >= MIN_FREE_RAM_KB, "%d MB free" % (mem // 1024),
                         "Halo needs about 60 MB of free memory; stop other services or use a router with more RAM"))
    sw = uci_get("firewall.@defaults[0].flow_offloading", "0") == "1"
    hw = uci_get("firewall.@defaults[0].flow_offloading_hw", "0") == "1"
    checks.append(_check("offload", not (sw or hw), "flow offloading %s" % ("on (%s)" % ("hardware" if hw else "software") if sw or hw else "off"),
                         "Halo will switch flow offloading off while it runs and restore it when disabled", "warning"))
    sqm = sqm_enabled_sections()
    checks.append(_check("sqm", not sqm, "SQM %s" % ("enabled on " + ", ".join(sqm) if sqm else "not active"),
                         "Halo will pause SQM while it runs and restore it when disabled", "warning"))
    checks.append(_check("password", root_password_set(), "router admin password %s" % ("set" if root_password_set() else "not set"),
                         "set a router password in LuCI (System > Administration); Halo's sign-in uses it"))
    ready = all(c["ok"] or c["severity"] == "warning" for c in checks)
    return {"verdict": "READY" if ready else "NOT_READY", "checks": checks}


def sqm_enabled_sections():
    rc, out = sh(["uci", "-q", "show", "sqm"])
    if rc:
        return []
    return [m.group(1) for m in re.finditer(r"^sqm\.([^.]+)\.enabled='1'$", out, re.MULTILINE)]


def root_password_set(path="/etc/shadow"):
    try:
        with open(path) as f:
            for line in f:
                user, _, rest = line.partition(":")
                if user == "root":
                    pw = rest.split(":", 1)[0]
                    return pw not in ("", "!", "*", "x")
    except OSError:
        return False
    return False
