"""CLI for managing HALO-Walk gateway and demo runs."""

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

from halo_gateway import doctor
from hw import common, gateway, wifi_ap

UNIT_NAME = "halo-gateway"
DASHBOARD_URL = "http://10.43.0.1:8080/ui/"
ACTIVE_STATES = {"active", "activating", "reloading", "deactivating"}
START_TIMEOUT_S = 120.0
STOP_TIMEOUT_S = 90.0
POLL_INTERVAL_S = 0.5


def build_systemd_run_cmd(repo_root, python_exe, *, rate=None, mode=None, environ=os.environ):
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
    for key in ("HALO_WIFI_IF", "HALO_VENUE_SSID"):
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


def _journal_lines(run_cmd=subprocess.run, *, since=None):
    cmd = ["journalctl", "-u", UNIT_NAME, "-o", "cat", "--no-pager"]
    if since is not None:
        cmd.extend(["--since", f"@{since:.6f}"])
    try:
        proc = run_cmd(cmd, capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return []
    return (proc.stdout or "").splitlines()


def _extract_dashboard_url(ready_line):
    match = re.search(r"https?://\S+", ready_line)
    return match.group(0) if match else DASHBOARD_URL


def _read_optional_file(path):
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return None


def cmd_doctor(args, *, doctor_fn=doctor.run_doctor, **_):
    report = doctor_fn()
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(doctor.format_report(report))
    return report["exit_code"]


def cmd_start(
    args,
    *,
    doctor_fn=doctor.run_doctor,
    root_check=common.root_only,
    run_cmd=subprocess.run,
    repo_root=common.ROOT,
    python_exe=sys.executable,
    environ=os.environ,
    input_fn=input,
    now=time.monotonic,
    wall_now=time.time,
    sleep=time.sleep,
    **_,
):
    systemd_cmd = build_systemd_run_cmd(
        repo_root, python_exe, rate=args.rate, mode=args.mode, environ=environ,
    )
    if args.dry_run:
        print(shlex.join(systemd_cmd), flush=True)
        dry_env = dict(environ)
        if args.rate is not None:
            dry_env["HALO_GATEWAY_RATE"] = str(args.rate)
        if args.mode is not None:
            dry_env["HALO_GATEWAY_MODE"] = args.mode
        proc = run_cmd([str(python_exe), "-B", "-m", "hw.gateway", "--dry-run"], env=dry_env, check=False)
        return proc.returncode

    root_check()
    report = doctor_fn()
    if report["verdict"] != doctor.VERDICT_LIVE:
        print(doctor.format_report(report), file=sys.stderr)
        print(f"Refusing to start: host verdict is {report['verdict']} (need {doctor.VERDICT_LIVE}).", file=sys.stderr)
        return 1

    state = unit_state(run_cmd)
    if state in ACTIVE_STATES:
        print(f"Refusing to start: {UNIT_NAME} is already {state}.", file=sys.stderr)
        return 1

    uplink_detail = next((c["detail"] for c in report["checks"] if c["id"] == "uplink"), "")
    print("The following host networking changes will be made while the gateway runs:")
    print(f"  - Create Wi-Fi AP interface {common.WIFI_AP} with SSID {wifi_ap.SSID} on the uplink channel ({uplink_detail})")
    print("  - Install nftables tables 'halo' and 'halo_wifi_nat'")
    print("  - Enable IPv4 forwarding sysctl (net.ipv4.ip_forward=1)")
    print(f"  - Install CAKE qdiscs on {common.WIFI_AP} and the Wi-Fi uplink")
    print("  - All host changes are snapshotted before start and restored/verified on stop.")

    if not args.yes:
        try:
            answer = input_fn("Type 'yes' to start the gateway: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nAborted.", file=sys.stderr)
            return 1
        if answer != "yes":
            print("Aborted.", file=sys.stderr)
            return 1

    started_at = wall_now()
    proc = run_cmd(systemd_cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        print(f"Failed to start {UNIT_NAME}: {detail}", file=sys.stderr)
        return proc.returncode or 1

    deadline = now() + START_TIMEOUT_S
    while True:
        lines = _journal_lines(run_cmd, since=started_at)
        ready = next((line for line in lines if line.startswith("GATEWAY READY:")), None)
        if ready is not None:
            print(ready)
            print(f"Dashboard: {_extract_dashboard_url(ready)}")
            return 0
        state = unit_state(run_cmd)
        if state in ("failed", "inactive"):
            print(f"{UNIT_NAME} failed to start (state: {state}). Last 30 journal lines:", file=sys.stderr)
            for line in lines[-30:]:
                print(line, file=sys.stderr)
            return 1
        if now() >= deadline:
            print(f"Timed out waiting for {UNIT_NAME} readiness. Last 30 journal lines:", file=sys.stderr)
            for line in lines[-30:]:
                print(line, file=sys.stderr)
            return 1
        sleep(POLL_INTERVAL_S)


def cmd_stop(
    _args,
    *,
    root_check=common.root_only,
    ctl_dir=gateway.CTL,
    run_cmd=subprocess.run,
    now=time.monotonic,
    wall_now=time.time,
    sleep=time.sleep,
    **_,
):
    root_check()
    ctl = Path(ctl_dir)
    stopped_at = wall_now()
    if ctl.exists():
        (ctl / "stop").touch()
    else:
        state = unit_state(run_cmd)
        if state in ACTIVE_STATES:
            ctl.mkdir(mode=0o700, parents=True, exist_ok=True)
            (ctl / "stop").touch()
        else:
            print(f"{UNIT_NAME} is not active (state: {state}).")
            return 0

    deadline = now() + STOP_TIMEOUT_S
    state = unit_state(run_cmd)
    while state in ACTIVE_STATES and now() < deadline:
        sleep(POLL_INTERVAL_S)
        state = unit_state(run_cmd)

    lines = _journal_lines(run_cmd, since=stopped_at)
    restore_lines = [line for line in lines if "restore" in line.lower()]
    for line in restore_lines[-10:]:
        print(line)

    if state in ACTIVE_STATES:
        print(f"Timed out waiting for {UNIT_NAME} to stop (state: {state}).", file=sys.stderr)
        return 1
    if state == "failed":
        print(f"{UNIT_NAME} stopped in failed state.", file=sys.stderr)
        return 1
    return 0


def cmd_status(_args, *, ctl_dir=gateway.CTL, run_cmd=subprocess.run, **_):
    state = unit_state(run_cmd)
    ctl = Path(ctl_dir)
    rate = _read_optional_file(ctl / "rate")
    mode = _read_optional_file(ctl / "mode")
    print(f"Unit: {UNIT_NAME} ({state})")
    if rate:
        print(f"Plan rate: {rate} Mbit/s")
    if mode:
        print(f"Mode: {mode}")
    if state == "active":
        print(f"Dashboard: {DASHBOARD_URL}")
    return 0


def cmd_demo(args, *, root_check=common.root_only, repo_root=common.ROOT, exec_fn=os.execv, **_):
    passthrough = list(args.args)
    if "--dry-run" not in passthrough and "-h" not in passthrough and "--help" not in passthrough:
        root_check()
    script = str(Path(repo_root) / "scripts/demo.sh")
    exec_fn(script, [script, *passthrough])
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="halo-gateway", description="Manage the HALO-Walk gateway.")
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    doc_p = subparsers.add_parser("doctor", help="Check host readiness without changing the system.")
    doc_p.add_argument("--json", action="store_true", help="Emit JSON output.")
    doc_p.set_defaults(handler=cmd_doctor)

    start_p = subparsers.add_parser("start", help="Start the live gateway as a transient systemd unit.")
    start_p.add_argument("--yes", "-y", action="store_true", help="Skip confirmation prompt.")
    start_p.add_argument("--dry-run", action="store_true", help="Print systemd-run command and run dry-run plan.")
    start_p.add_argument("--rate", type=gateway.parse_rate, default=None, help="Initial plan rate in Mbit/s (1..1000).")
    start_p.add_argument("--mode", type=gateway.parse_mode, default=None, help="Initial mode: halo or static.")
    start_p.set_defaults(handler=cmd_start)

    stop_p = subparsers.add_parser("stop", help="Stop the running gateway cleanly and verify host restore.")
    stop_p.set_defaults(handler=cmd_stop)

    status_p = subparsers.add_parser("status", help="Show halo-gateway unit state, control files, and dashboard URL.")
    status_p.set_defaults(handler=cmd_status)

    demo_p = subparsers.add_parser("demo", add_help=False, help="Run scripts/demo.sh with passed-through arguments.")
    demo_p.add_argument("args", nargs=argparse.REMAINDER)
    demo_p.set_defaults(handler=cmd_demo)

    return parser


def main(argv=None, **deps):
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "demo":
        try:
            return cmd_demo(argparse.Namespace(args=raw_argv[1:]), **deps)
        except (OSError, RuntimeError, ValueError) as error:
            print(error, file=sys.stderr)
            return 1
    parser = build_parser()
    args = parser.parse_args(raw_argv)
    try:
        return args.handler(args, **deps)
    except (OSError, RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
