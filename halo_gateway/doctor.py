"""Read-only host readiness checks for HALO-Walk live gateway and demo modes."""

import importlib
import inspect
import os
from pathlib import Path
import re
import shutil
import subprocess

from hw import common, wifi_ap

VERDICT_LIVE = "LIVE_CAPABLE"
VERDICT_DEMO = "DEMO_ONLY"
VERDICT_NOT_READY = "NOT_READY"
VERDICT_EXIT = {
    VERDICT_LIVE: 0,
    VERDICT_DEMO: 10,
    VERDICT_NOT_READY: 20,
}

REQUIRED_MODULES = (
    "sch_cake",
    "sch_htb",
    "sch_netem",
    "ifb",
    "act_ctinfo",
    "act_mirred",
    "nf_tables",
    "nf_conntrack",
    "nf_conntrack_netlink",
    "nfnetlink_log",
    "veth",
)
REQUIRED_COMMANDS = (*wifi_ap.TOOLS, "tc", "nft", "conntrack", "ip", "iperf3", "systemd-run")
RECOMMENDED_PYTHON_DEPS = ("fastapi", "uvicorn", "pydantic")
LIVE_ONLY_CHECKS = {"uplink", "radio_ap"}


def _result(check_id, ok, severity, detail, fix_hint=""):
    return {
        "id": check_id,
        "ok": bool(ok),
        "severity": severity,
        "detail": detail,
        "fix_hint": fix_hint,
    }


def _parse_os_release(text):
    data = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip('"\'')
    return data


def _check_os(os_release_path):
    try:
        info = _parse_os_release(Path(os_release_path).read_text(encoding="utf-8"))
    except OSError as error:
        return _result(
            "os", False, "recommended",
            f"cannot read {os_release_path}: {error}",
            "Ubuntu 24.04 LTS is the target platform.",
        )
    distro = info.get("ID", "").lower()
    version = info.get("VERSION_ID", "")
    pretty = info.get("PRETTY_NAME") or f"{info.get('ID', 'unknown')} {version}".strip()
    if distro == "ubuntu" and version == "24.04":
        return _result("os", True, "recommended", pretty)
    return _result(
        "os", False, "recommended",
        f"{pretty or 'unknown OS'} (target: Ubuntu 24.04)",
        "Ubuntu 24.04 LTS is the target platform.",
    )


def _default_module_exists(name):
    modinfo = shutil.which("modinfo") or ("/usr/sbin/modinfo" if Path("/usr/sbin/modinfo").exists() else "modinfo")
    try:
        proc = subprocess.run(
            [modinfo, "-n", name],
            capture_output=True, text=True, timeout=2, check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _check_modules(module_exists):
    missing = [mod for mod in REQUIRED_MODULES if not module_exists(mod)]
    if not missing:
        return _result("kernel_modules", True, "required", f"all {len(REQUIRED_MODULES)} modules available")
    return _result(
        "kernel_modules", False, "required",
        f"missing: {', '.join(missing)}",
        "sudo apt install linux-modules-extra-$(uname -r)",
    )


def _check_commands(which):
    missing = [cmd for cmd in REQUIRED_COMMANDS if not which(cmd)]
    if not missing:
        return _result("commands", True, "required", f"all {len(REQUIRED_COMMANDS)} commands found")
    return _result(
        "commands", False, "required",
        f"missing: {', '.join(missing)}",
        f"Install missing host tools: {', '.join(missing)}",
    )


def _default_nm_running():
    try:
        proc = subprocess.run(
            ["nmcli", "-t", "-f", "RUNNING", "general"],
            capture_output=True, text=True, timeout=2, check=False,
            env={**os.environ, "LC_ALL": "C"},
        )
        return proc.returncode == 0 and proc.stdout.strip().lower() == "running"
    except (OSError, subprocess.SubprocessError):
        return False


def _check_network_manager(nm_running):
    try:
        running = bool(nm_running())
    except Exception:
        running = False
    if running:
        return _result("network_manager", True, "required", "NetworkManager is running")
    return _result(
        "network_manager", False, "required",
        "NetworkManager is not running",
        "sudo systemctl start NetworkManager",
    )


def _normalize_devs(value):
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,) if value else ()
    return tuple(dev for dev in value if isinstance(dev, str) and dev)


WIFI_DETAIL_RE = re.compile(r"^(?:kind=wifi, )?if=(?P<iface>[^,]*), ssid=(?P<ssid>.*), default_route=(?P<route>yes|no)$")
ETH_DETAIL_RE = re.compile(
    r"^kind=ethernet, if=(?P<iface>[^,]*), carrier=(?P<carrier>yes|no), "
    r"default_route=(?P<route>yes|no), dns=(?P<dns>yes|no), sta_associated=(?P<sta>yes|no)$"
)


def parse_uplink_detail(detail):
    """Parse structured fields from the doctor 'uplink' check detail string."""
    text = detail or ""
    eth = ETH_DETAIL_RE.match(text)
    if eth:
        iface = eth.group("iface")
        return {
            "kind": "ethernet",
            "interface": "" if iface == "<none>" else iface,
            "ssid": "",
            "carrier": eth.group("carrier") == "yes",
            "has_default_route": eth.group("route") == "yes",
            "dns": eth.group("dns") == "yes",
            "sta_associated": eth.group("sta") == "yes",
        }
    wifi = WIFI_DETAIL_RE.match(text)
    if wifi:
        raw_ssid = wifi.group("ssid")
        return {
            "kind": "wifi",
            "interface": wifi.group("iface"),
            "ssid": "" if raw_ssid == "<none>" else raw_ssid,
            "carrier": None,
            "has_default_route": wifi.group("route") == "yes",
            "dns": None,
            "sta_associated": True,
        }
    return {
        "kind": "wifi",
        "interface": "",
        "ssid": "",
        "carrier": None,
        "has_default_route": False,
        "dns": None,
        "sta_associated": True,
    }


def _default_dns_lookup(dev):
    if not dev:
        return ""
    try:
        proc = subprocess.run(
            ["nmcli", "-g", "IP4.DNS", "device", "show", dev],
            capture_output=True, text=True, timeout=2, check=False,
            env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return wifi_ap.parse_dns_resolvers(proc.stdout) if proc.returncode == 0 else ""


def _check_uplink(environ, sysfs_net, route_lookup, link_lookup, dns_lookup):
    lookup = common._default_route_devs if route_lookup is None else route_lookup
    try:
        route_devs = _normalize_devs(lookup())
    except Exception:
        route_devs = ()

    inet_lookup = None if route_lookup is None else (lambda: route_devs[0] if route_devs else "")
    try:
        kind = wifi_ap.detect_uplink_kind(environ=environ, sysfs_net=sysfs_net, route_lookup=inet_lookup)
    except ValueError as error:
        return _result("uplink", False, "required", str(error), "Set HALO_UPLINK to auto, wifi, or ethernet."), "wifi", True

    wifi_if = common.detect_wifi_if(environ=environ, sysfs_net=sysfs_net, route_lookup=route_lookup)
    read_link = wifi_ap._read_iw_link if link_lookup is None else link_lookup
    try:
        link_text = read_link(wifi_if) if wifi_if else ""
    except Exception:
        link_text = ""
    sta_associated = str(link_text or "").startswith("Connected to ")

    if kind == "ethernet":
        eth_if = next((dev for dev in route_devs if wifi_ap.is_ethernet_dev(dev, sysfs_net)), "")
        if not eth_if:
            eth_if = wifi_ap.first_ethernet_dev(sysfs_net)
        has_carrier = bool(eth_if) and wifi_ap.read_carrier(eth_if, sysfs_net=sysfs_net)
        has_default = bool(eth_if) and eth_if in route_devs
        dns_fn = _default_dns_lookup if dns_lookup is None else dns_lookup
        try:
            dns_raw = dns_fn(eth_if) if eth_if else ""
        except Exception:
            dns_raw = ""
        if isinstance(dns_raw, (list, tuple, set)):
            dns_ok = any(bool(wifi_ap.parse_dns_resolvers(str(item))) for item in dns_raw)
        elif isinstance(dns_raw, bool):
            dns_ok = dns_raw
        else:
            dns_ok = bool(wifi_ap.parse_dns_resolvers(str(dns_raw or "")))
        ok = bool(eth_if and has_carrier and has_default and dns_ok)
        detail = (
            f"kind=ethernet, if={eth_if or '<none>'}, carrier={'yes' if has_carrier else 'no'}, "
            f"default_route={'yes' if has_default else 'no'}, dns={'yes' if dns_ok else 'no'}, "
            f"sta_associated={'yes' if sta_associated else 'no'}"
        )
        hint = "" if ok else "Plug in Ethernet with carrier, an IPv4 default route, and IPv4 DNS (or set HALO_UPLINK=wifi)."
        return _result("uplink", ok, "required", detail, hint), "ethernet", sta_associated

    ssid = wifi_ap.detect_venue_ssid(environ=environ, wifi_if=wifi_if, link_lookup=lambda _dev: link_text)
    has_default = wifi_if in route_devs
    ok = bool(wifi_if and ssid and has_default)
    detail = f"kind=wifi, if={wifi_if}, ssid={ssid or '<none>'}, default_route={'yes' if has_default else 'no'}"
    hint = "" if ok else "Connect the Wi-Fi uplink with an IPv4 default route (or set HALO_WIFI_IF / HALO_VENUE_SSID)."
    return _result("uplink", ok, "required", detail, hint), "wifi", True


def _default_radio_check(need_concurrency=True):
    wifi_ap.check_radio(common.Runner(quiet=True), need_concurrency=need_concurrency)


def _check_radio(radio_check, *, need_concurrency=True):
    try:
        sig = inspect.signature(radio_check)
        if "need_concurrency" in sig.parameters or any(
            param.kind == inspect.Parameter.VAR_KEYWORD for param in sig.parameters.values()
        ):
            radio_check(need_concurrency=need_concurrency)
        else:
            radio_check()
        detail = "simultaneous managed + AP supported" if need_concurrency else "AP mode supported (Wi-Fi uplink not used)"
        return _result("radio_ap", True, "required", detail)
    except (RuntimeError, OSError) as error:
        hint = (
            "Wi-Fi adapter must support simultaneous managed and AP modes (VM demo remains available)."
            if need_concurrency
            else "Wi-Fi adapter must support AP mode (VM demo remains available)."
        )
        return _result("radio_ap", False, "required", str(error), hint)


def _check_ethernet(sysfs_net):
    eths = []
    try:
        entries = sorted(Path(sysfs_net).iterdir(), key=lambda entry: entry.name)
    except OSError:
        entries = ()
    for entry in entries:
        try:
            if (entry / "device").exists() and not (entry / "wireless").exists():
                eths.append(entry.name)
        except OSError:
            continue
    if eths:
        return _result("ethernet", True, "recommended", f"present: {', '.join(eths)}")
    return _result("ethernet", False, "recommended", "no physical non-wireless interface found")


def _default_import_check(name):
    try:
        importlib.import_module(name)
        return True
    except Exception:
        return False


def _check_python_runtime(import_check, repo_root):
    missing_pkgs = [pkg for pkg in RECOMMENDED_PYTHON_DEPS if not import_check(pkg)]
    sentinel = Path(repo_root) / "halo/libhalo_sentinel.so"
    has_sentinel = sentinel.is_file()
    ok = not missing_pkgs and has_sentinel
    parts = []
    if missing_pkgs:
        parts.append(f"missing python deps: {', '.join(missing_pkgs)}")
    else:
        parts.append("python deps importable")
    parts.append("libhalo_sentinel.so present" if has_sentinel else "halo/libhalo_sentinel.so missing")
    hints = []
    if missing_pkgs:
        hints.append(".venv/bin/python -m pip install -r requirements-halo.txt")
    if not has_sentinel:
        hints.append("make")
    return _result("python_runtime", ok, "recommended", "; ".join(parts), " && ".join(hints))


def _default_vm_detect():
    try:
        proc = subprocess.run(
            ["systemd-detect-virt", "--vm"],
            capture_output=True, text=True, timeout=2, check=False,
            env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    name = (proc.stdout or "").strip()
    if proc.returncode == 0 and name and name != "none":
        return name
    return None


def _check_virtualization(vm_detect):
    try:
        vm_name = vm_detect()
    except Exception:
        vm_name = None
    if isinstance(vm_name, str) and vm_name.strip() and vm_name.strip() != "none":
        return _result("virtualization", True, "recommended", f"virtual machine: {vm_name.strip()}")
    return _result("virtualization", True, "recommended", "physical machine")


def compute_demo_hint(verdict, in_vm):
    """Return user-facing guidance for running Demo Mode based on verdict and virtualization."""
    if in_vm:
        return (
            "This is a virtual machine: run `sudo halo-gateway demo` for Demo Mode "
            "(live Wi-Fi gateway mode needs a physical laptop)."
        )
    if verdict == VERDICT_LIVE:
        return "Demo Mode is also available inside an Ubuntu 24.04 VM: see docs/setup/DEMO_MODE.md."
    return (
        "Live mode is not possible on this laptop. "
        "Demo Mode runs inside an Ubuntu 24.04 virtual machine: see docs/setup/DEMO_MODE.md."
    )


def compute_verdict(checks):
    """Compute LIVE_CAPABLE, DEMO_ONLY, or NOT_READY from doctor check results."""
    by_id = {check["id"]: check for check in checks}
    for check in checks:
        if check["severity"] == "required" and check["id"] not in LIVE_ONLY_CHECKS and not check["ok"]:
            return VERDICT_NOT_READY
    if any(not by_id[cid]["ok"] for cid in LIVE_ONLY_CHECKS if cid in by_id):
        return VERDICT_DEMO
    return VERDICT_LIVE


def run_doctor(
    *,
    environ=None,
    os_release_path=Path("/etc/os-release"),
    sysfs_net=Path("/sys/class/net"),
    repo_root=common.ROOT,
    module_exists=None,
    which=None,
    nm_running=None,
    route_lookup=None,
    link_lookup=None,
    dns_lookup=None,
    radio_check=None,
    import_check=None,
    vm_detect=None,
):
    """Run all read-only host readiness checks and return structured report with verdict and exit_code."""
    env = os.environ if environ is None else environ
    uplink_check, _kind, need_concurrency = _check_uplink(env, sysfs_net, route_lookup, link_lookup, dns_lookup)
    vm_check = _check_virtualization(_default_vm_detect if vm_detect is None else vm_detect)
    checks = [
        _check_os(os_release_path),
        _check_modules(_default_module_exists if module_exists is None else module_exists),
        _check_commands(shutil.which if which is None else which),
        _check_network_manager(_default_nm_running if nm_running is None else nm_running),
        uplink_check,
        _check_radio(_default_radio_check if radio_check is None else radio_check, need_concurrency=need_concurrency),
        _check_ethernet(sysfs_net),
        _check_python_runtime(_default_import_check if import_check is None else import_check, repo_root),
        vm_check,
    ]
    verdict = compute_verdict(checks)
    in_vm = vm_check["detail"].startswith("virtual machine:")
    return {
        "verdict": verdict,
        "exit_code": VERDICT_EXIT[verdict],
        "demo_hint": compute_demo_hint(verdict, in_vm),
        "checks": checks,
    }


def format_report(report):
    """Render a readable summary table and verdict from a doctor report."""
    lines = [f"{'CHECK':<18} {'STATUS':<6} {'SEVERITY':<12} DETAIL", "-" * 72]
    hints = []
    for check in report["checks"]:
        status = "PASS" if check["ok"] else ("FAIL" if check["severity"] == "required" else "WARN")
        lines.append(f"{check['id']:<18} {status:<6} {check['severity']:<12} {check['detail']}")
        if not check["ok"] and check["fix_hint"]:
            hints.append(f"  - {check['id']}: {check['fix_hint']}")
    if hints:
        lines.extend(["", "Fix hints:", *hints])
    lines.extend(["", f"Verdict: {report['verdict']}"])
    if report.get("demo_hint"):
        lines.append(report["demo_hint"])
    return "\n".join(lines)
