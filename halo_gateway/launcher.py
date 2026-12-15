"""Reusable preflight, change-list, and systemd-run launcher for HALO-Walk gateway."""

from dataclasses import dataclass
import os
import re
import subprocess
import sys
import time

from halo_gateway import doctor
from hw import common, wifi_ap

UNIT_NAME = "halo-gateway"
DASHBOARD_URL = "http://10.43.0.1:8080/ui/"
ACTIVE_STATES = {"active", "activating", "reloading", "deactivating"}
START_TIMEOUT_S = 120.0
POLL_INTERVAL_S = 0.5


@dataclass(frozen=True)
class LaunchResult:
    """Outcome of starting and waiting for the halo-gateway systemd unit."""

    ok: bool
    ready_line: str | None = None
    dashboard_url: str | None = None
    journal_tail: tuple[str, ...] = ()
    error: str = ""
    returncode: int = 0
    aborted: bool = False
    unit_failed: bool = False
    report: dict | None = None


def build_systemd_run_cmd(repo_root, python_exe, *, rate=None, mode=None, uplink=None, environ=os.environ):
    """Build the transient systemd-run argv for hw.gateway."""
    cmd = [
        "systemd-run",
        f"--unit={UNIT_NAME}",
        "--collect",
        f"--working-directory={repo_root}",
        "--property=KillSignal=SIGTERM",
        "--property=TimeoutStopSec=90",
        f"--setenv=HALO_PYTHON={python_exe}",
    ]
    if rate is not None:
        cmd.append(f"--setenv=HALO_GATEWAY_RATE={rate}")
    if mode is not None:
        cmd.append(f"--setenv=HALO_GATEWAY_MODE={mode}")
    if uplink is not None:
        cmd.append(f"--setenv=HALO_UPLINK={uplink}")
    # systemd-run does not inherit the caller's environment: every gateway option must be passed explicitly
    pass_keys = ("HALO_WIFI_IF", "HALO_VENUE_SSID", "HALO_AP_CHANNEL", "HALO_IPV6", "HALO_RTT_REFLECTORS",
                 "HALO_GATEWAY_MAX_S") + (() if uplink is not None else ("HALO_UPLINK",))
    for key in pass_keys:
        value = environ.get(key)
        if value:
            cmd.append(f"--setenv={key}={value}")
    cmd.extend([str(python_exe), "-B", "-m", "hw.gateway"])
    return cmd


def unit_state(run_cmd=subprocess.run):
    """Return the trimmed `systemctl is-active halo-gateway` state."""
    try:
        proc = run_cmd(
            ["systemctl", "is-active", UNIT_NAME],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return (proc.stdout or "").strip() or "unknown"


def journal_lines(run_cmd=subprocess.run, *, since=None):
    """Fetch journal lines for the gateway unit, optionally scoped with --since."""
    cmd = ["journalctl", "-u", UNIT_NAME, "-o", "cat", "--no-pager"]
    if since is not None:
        cmd.extend(["--since", f"@{since:.6f}"])
    try:
        proc = run_cmd(cmd, capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return []
    return (proc.stdout or "").splitlines()


def extract_dashboard_url(ready_line, *, default=None):
    """Extract the dashboard URL from a GATEWAY READY line."""
    match = re.search(r"https?://\S+", ready_line)
    return match.group(0) if match else default


def change_list(report, *, uplink=None, environ=None):
    """Return the list of temporary host networking changes displayed before launch."""
    uplink_detail = next((c["detail"] for c in report.get("checks", ()) if c.get("id") == "uplink"), "")
    parsed = doctor.parse_uplink_detail(uplink_detail)
    kind = parsed["kind"] if uplink in (None, "auto") else uplink
    if kind == "ethernet":
        eth_dev = parsed["interface"] if parsed["kind"] == "ethernet" and parsed["interface"] else "<ethernet>"
        uplink_label = f"Ethernet uplink {eth_dev}"
        if parsed["sta_associated"]:
            channel_note = f"on the associated Wi-Fi station channel ({uplink_detail})"
        else:
            ch, freq, *_ = wifi_ap.ap_channel_from_env(environ)
            channel_note = f"on channel {ch} ({freq} MHz)"
    else:
        wifi_dev = (parsed["interface"] if parsed["kind"] == "wifi" else "") or common.WIFI_STA
        uplink_label = f"Wi-Fi uplink {wifi_dev}"
        channel_note = f"on the same channel as {wifi_dev}"
    ipv6 = wifi_ap.ipv6_enabled(os.environ if environ is None else environ)
    return [
        f"Open the Wi-Fi network {wifi_ap.SSID} (interface {common.WIFI_AP}) {channel_note}",
        "Add firewall rules that let devices on it reach the internet through this laptop "
        "(nftables tables 'halo' and 'halo_wifi_nat')",
        "Turn on IPv4 forwarding (net.ipv4.ip_forward=1)",
        *((f"IPv6 (HALO_IPV6=on): add {wifi_ap.AP_ADDRESS6} to {common.WIFI_AP}, announce it to clients, "
           f"masquerade it out of the uplink and enable {wifi_ap.FORWARD6}=1",) if ipv6 else ()),
        f"Add traffic shaping (CAKE) to {common.WIFI_AP} and to the {uplink_label}",
        "Your current network settings are saved first, then restored and checked when you stop the gateway.",
    ]


def launch(
    rate=None,
    mode=None,
    *,
    uplink=None,
    doctor_fn=doctor.run_doctor,
    run_cmd=subprocess.run,
    repo_root=common.ROOT,
    python_exe=sys.executable,
    environ=os.environ,
    now=time.monotonic,
    wall_now=time.time,
    sleep=time.sleep,
    start_timeout_s=START_TIMEOUT_S,
    poll_interval_s=POLL_INTERVAL_S,
    confirm=None,
):
    """Run doctor/active gates, launch hw.gateway via systemd-run, and poll for GATEWAY READY."""
    report = doctor_fn()
    if report["verdict"] != doctor.VERDICT_LIVE:
        return LaunchResult(
            ok=False,
            error=f"Refusing to start: host verdict is {report['verdict']} (need {doctor.VERDICT_LIVE}).",
            returncode=1,
            report=report,
        )

    state = unit_state(run_cmd)
    if state in ACTIVE_STATES:
        return LaunchResult(
            ok=False,
            error=f"Refusing to start: {UNIT_NAME} is already {state}.",
            returncode=1,
            report=report,
        )

    if confirm is not None and not confirm(report):
        return LaunchResult(ok=False, aborted=True, returncode=1, report=report)

    systemd_cmd = build_systemd_run_cmd(
        repo_root, python_exe, rate=rate, mode=mode, uplink=uplink, environ=environ,
    )
    started_at = wall_now()
    proc = run_cmd(systemd_cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        return LaunchResult(
            ok=False,
            error=f"Failed to start {UNIT_NAME}: {detail}",
            returncode=proc.returncode or 1,
            report=report,
        )

    deadline = now() + start_timeout_s
    while True:
        lines = journal_lines(run_cmd, since=started_at)
        ready = next((line for line in lines if line.startswith("GATEWAY READY:")), None)
        if ready is not None:
            return LaunchResult(
                ok=True,
                ready_line=ready,
                dashboard_url=extract_dashboard_url(ready),
                journal_tail=tuple(lines[-30:]),
                returncode=0,
                report=report,
            )
        state = unit_state(run_cmd)
        if state in ("failed", "inactive"):
            return LaunchResult(
                ok=False,
                journal_tail=tuple(lines[-30:]),
                error=f"{UNIT_NAME} failed to start (state: {state}).",
                returncode=1,
                unit_failed=True,
                report=report,
            )
        if now() >= deadline:
            return LaunchResult(
                ok=False,
                journal_tail=tuple(lines[-30:]),
                error=f"Timed out waiting for {UNIT_NAME} readiness.",
                returncode=1,
                unit_failed=True,
                report=report,
            )
        sleep(poll_interval_s)
