"""Read-only host readiness checks for HALO-Walk live gateway and demo modes."""

import importlib
import os
from pathlib import Path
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


def _check_uplink(environ, sysfs_net, route_lookup, link_lookup):
    wifi_if = common.detect_wifi_if(environ=environ, sysfs_net=sysfs_net, route_lookup=route_lookup)
    ssid = wifi_ap.detect_venue_ssid(environ=environ, wifi_if=wifi_if, link_lookup=link_lookup)
    lookup = common._default_route_devs if route_lookup is None else route_lookup
    try:
        route_devs = _normalize_devs(lookup())
    except Exception:
        route_devs = ()
    has_default = wifi_if in route_devs
    ok = bool(wifi_if and ssid and has_default)
    detail = f"if={wifi_if}, ssid={ssid or '<none>'}, default_route={'yes' if has_default else 'no'}"
    hint = "" if ok else "Connect the Wi-Fi uplink with an IPv4 default route (or set HALO_WIFI_IF / HALO_VENUE_SSID)."
    return _result("uplink", ok, "required", detail, hint)


def _default_radio_check():
    wifi_ap.check_radio(common.Runner(quiet=True))


def _check_radio(radio_check):
    try:
        radio_check()
        return _result("radio_ap", True, "required", "simultaneous managed + AP supported")
    except (RuntimeError, OSError) as error:
        return _result(
            "radio_ap", False, "required",
            str(error),
            "Wi-Fi adapter must support simultaneous managed and AP modes (VM demo remains available).",
        )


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
    radio_check=None,
    import_check=None,
):
    """Run all read-only host readiness checks and return structured report with verdict and exit_code."""
    env = os.environ if environ is None else environ
    checks = [
        _check_os(os_release_path),
        _check_modules(_default_module_exists if module_exists is None else module_exists),
        _check_commands(shutil.which if which is None else which),
        _check_network_manager(_default_nm_running if nm_running is None else nm_running),
        _check_uplink(env, sysfs_net, route_lookup, link_lookup),
        _check_radio(_default_radio_check if radio_check is None else radio_check),
        _check_ethernet(sysfs_net),
        _check_python_runtime(_default_import_check if import_check is None else import_check, repo_root),
    ]
    verdict = compute_verdict(checks)
    return {
        "verdict": verdict,
        "exit_code": VERDICT_EXIT[verdict],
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
    return "\n".join(lines)
