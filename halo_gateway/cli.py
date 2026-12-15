"""CLI for managing HALO-Walk gateway and demo runs."""

import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time

from halo_gateway import doctor, launcher
from halo_gateway.launcher import (
    ACTIVE_STATES,
    DASHBOARD_URL,
    POLL_INTERVAL_S,
    START_TIMEOUT_S,
    UNIT_NAME,
    build_systemd_run_cmd,
    journal_lines as _journal_lines,
    unit_state,
)
from hw import common, gateway, wifi_ap

STOP_TIMEOUT_S = 90.0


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
        repo_root, python_exe, rate=args.rate, mode=args.mode, uplink=args.uplink, environ=environ,
    )
    if args.dry_run:
        print(shlex.join(systemd_cmd), flush=True)
        dry_env = dict(environ)
        if args.rate is not None:
            dry_env["HALO_GATEWAY_RATE"] = str(args.rate)
        if args.mode is not None:
            dry_env["HALO_GATEWAY_MODE"] = args.mode
        if args.uplink is not None:
            dry_env["HALO_UPLINK"] = args.uplink
        proc = run_cmd([str(python_exe), "-B", "-m", "hw.gateway", "--dry-run"], env=dry_env, check=False)
        return proc.returncode

    root_check()

    def _confirm(report):
        print("The following host networking changes will be made while the gateway runs:")
        for item in launcher.change_list(report, uplink=args.uplink, environ=environ):
            print(f"  - {item}")
        if args.yes:
            return True
        try:
            answer = input_fn("Type 'yes' to start the gateway: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nAborted.", file=sys.stderr)
            return False
        if answer != "yes":
            print("Aborted.", file=sys.stderr)
            return False
        return True

    result = launcher.launch(
        args.rate,
        args.mode,
        uplink=args.uplink,
        doctor_fn=doctor_fn,
        run_cmd=run_cmd,
        repo_root=repo_root,
        python_exe=python_exe,
        environ=environ,
        now=now,
        wall_now=wall_now,
        sleep=sleep,
        confirm=_confirm,
    )
    if result.ok:
        print(result.ready_line)
        print(f"Dashboard: {result.dashboard_url or DASHBOARD_URL}")
        return 0
    if result.aborted:
        return 1
    if result.unit_failed or result.journal_tail:
        print(f"{result.error} Last 30 journal lines:", file=sys.stderr)
        for line in result.journal_tail:
            print(line, file=sys.stderr)
        return 1
    if result.report is not None and result.report.get("verdict") != doctor.VERDICT_LIVE:
        print(doctor.format_report(result.report), file=sys.stderr)
    print(result.error, file=sys.stderr)
    return result.returncode or 1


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


def cmd_demo(
    args,
    *,
    root_check=common.root_only,
    repo_root=common.ROOT,
    python_exe=sys.executable,
    environ=os.environ,
    exec_fn=os.execve,
    vm_detect=None,
    **_,
):
    passthrough = list(args.args)
    dry_or_help = "--dry-run" in passthrough or "-h" in passthrough or "--help" in passthrough
    has_i_know = "--i-know" in passthrough
    has_stages = any(arg == "--stages" or arg.startswith("--stages=") for arg in passthrough)

    if not dry_or_help and not has_i_know:
        detect = doctor._default_vm_detect if vm_detect is None else vm_detect
        try:
            in_vm = bool(detect())
        except Exception:
            in_vm = False
        if not in_vm:
            print("Demo Mode must run inside a virtual machine. See docs/setup/DEMO_MODE.md.", file=sys.stderr)
            return 2

    if not dry_or_help:
        root_check()

    if not has_stages and "-h" not in passthrough and "--help" not in passthrough:
        print(
            "Running the full Demo Mode (S1, S2, S4, S6, S7; about 7-10 minutes). Use --stages S1:C3 for a quick run.",
            flush=True,
        )

    script = str(Path(repo_root) / "scripts/demo.sh")
    demo_env = dict(environ)
    if not demo_env.get("PYTHON"):
        demo_env["PYTHON"] = str(python_exe)
    exec_fn(script, [script, *passthrough], demo_env)
    return 0


def cmd_setup(_args, **deps):
    from halo_gateway import wizard

    return wizard.serve_wizard(**deps)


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
    start_p.add_argument("--uplink", choices=wifi_ap.UPLINK_MODES, default=None, help="Uplink mode: auto, wifi, or ethernet.")
    start_p.set_defaults(handler=cmd_start)

    stop_p = subparsers.add_parser("stop", help="Stop the running gateway cleanly and verify host restore.")
    stop_p.set_defaults(handler=cmd_stop)

    status_p = subparsers.add_parser("status", help="Show halo-gateway unit state, control files, and dashboard URL.")
    status_p.set_defaults(handler=cmd_status)

    demo_p = subparsers.add_parser("demo", add_help=False, help="Run scripts/demo.sh with passed-through arguments.")
    demo_p.add_argument("args", nargs=argparse.REMAINDER)
    demo_p.set_defaults(handler=cmd_demo)

    setup_p = subparsers.add_parser("setup", help="Open a guided local setup wizard in your browser.")
    setup_p.set_defaults(handler=cmd_setup)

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
