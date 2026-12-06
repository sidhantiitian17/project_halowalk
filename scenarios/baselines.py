"""Static CAKE and the upstream cake-autorate adapter for the rig."""

from decimal import Decimal
import math
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "rig" / "vendor" / "cake-autorate"
GW = ("ip", "netns", "exec", "gw")
REFLECTORS = tuple(f"10.9.0.{i}" for i in range(2, 7))
CONFIG_NAME = "config.halowalk.sh"
LOG_NAME = "cake-autorate.halowalk.log"
CONSOLE_NAME = "cake-autorate.console.log"
TOOLS = ("bash", "tc", "sysctl", "grep", "sed", "awk", "wc", "cat", "chmod", "mkdir", "rm", "rmdir")


def install_static(down, up):
    # Share C1's interface, diffserv and fairness options through the enforcer CLI.
    cmd = [*GW, sys.executable, "-m", "halo.enforcer", "static", str(down), str(up)]
    subprocess.run(cmd, cwd=ROOT, check=True)


def install_static_kbps(down, up):
    def as_mbit(kbps):
        # The enforcer CLI multiplies by 1000 and truncates. Correct float underflow
        # so a whole-kbit rate such as 16150 survives that conversion.
        mbit = kbps / 1000
        return math.nextafter(mbit, math.inf) if int(mbit * 1000) < kbps else mbit

    install_static(as_mbit(down), as_mbit(up))


def oracle_static(min_dl, min_ul):
    down, up = (int(Decimal(str(rate)) * 950) for rate in (min_dl, min_ul))
    if min(down, up) < 1:
        raise ValueError("C1L requires a shaped rate of at least 1 kbit/s in both directions")
    install_static_kbps(down, up)
    return {"rate_dl_kbps": down, "rate_ul_kbps": up}


def guest_pinger():
    check_tools = r"""
missing=0
for tool do
    if ! command -v "$tool" >/dev/null 2>&1; then
        printf 'missing required tool in gw: %s\n' "$tool" >&2
        missing=1
    fi
done
[ "$missing" -eq 0 ] || exit 1
if ! bash -c '(( BASH_VERSINFO[0] >= 5 ))'; then
    echo 'Bash 5 or newer is required in gw' >&2
    exit 1
fi
if command -v fping >/dev/null 2>&1; then
    echo fping
elif command -v ping >/dev/null 2>&1; then
    echo ping
else
    echo 'missing required pinger in gw: install fping or iputils-ping' >&2
    exit 1
fi
"""
    result = subprocess.run([*GW, "sh", "-c", check_tools, "c2u-preflight", *TOOLS],
                            capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"C2U preflight failed: {result.stderr.strip()}")
    return result.stdout.strip()


def upstream_config(out, pinger, base_dl, base_ul):
    # Fair baseline (orchestrator, 2026-12-02): floor well below every tested capacity (S2 10, S2X down to 6 Mbit/s);
    # a floor at the post-step capacity leaves a standing queue in the modem upstream of gateway shaping.
    min_dl, min_ul = base_dl // 10, base_ul // 10
    if min(min_dl, min_ul) < 1:
        raise ValueError("C2U requires plan rates of at least 5 kbit/s in both directions")
    return (
        "dl_if=lan0\n"
        "ul_if=wan0\n"
        f"min_dl_shaper_rate_kbps={min_dl}\n"
        f"base_dl_shaper_rate_kbps={base_dl}\n"
        f"max_dl_shaper_rate_kbps={base_dl}\n"
        f"min_ul_shaper_rate_kbps={min_ul}\n"
        f"base_ul_shaper_rate_kbps={base_ul}\n"
        f"max_ul_shaper_rate_kbps={base_ul}\n"
        # The upstream default is 2000 kbit/s and must not exceed either floor.
        f"connection_active_thr_kbps={min(2000, min_dl, min_ul)}\n"
        f"pinger_binary={pinger}\n"
        f"reflectors=({' '.join(REFLECTORS)})\n"
        f"no_pingers={len(REFLECTORS)}\n"
        "randomize_reflectors=0\n"
        "output_summary_stats=1\n"
        "output_cake_changes=1\n"
        "log_to_file=1\n"
        f"log_file_path_override={shlex.quote(str(out))}\n"
    )


def check_running(proc, out, phase):
    status = proc.poll()
    if status is not None:
        raise RuntimeError(
            f"C2U exited {phase} (status {status}); see {out / LOG_NAME} and {out / CONSOLE_NAME}"
        )


def wait_for_reply(proc, out):
    log = out / LOG_NAME
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        check_running(proc, out, "during startup")
        # Upstream emits SUMMARY only after processing a reflector response.
        if log.exists() and any(line.startswith("SUMMARY;") for line in log.read_text().splitlines()):
            return
        time.sleep(0.1)
    raise RuntimeError(f"C2U received no reflector replies during startup; see {log} and {out / CONSOLE_NAME}")


def stop_upstream(proc):
    """Let upstream flush its log and reap its pingers, then remove any stragglers."""
    try:
        proc.terminate()
        proc.wait(timeout=6)
    finally:
        # A separate session keeps the fallback scoped to this particular run.
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=2)


def start_upstream(plan_dl, plan_ul, out, meta):
    out = Path(out).resolve()
    pinger = guest_pinger()
    base_dl, base_ul = (int(Decimal(str(rate)) * 950) for rate in (plan_dl, plan_ul))   # same 0.95 x plan ceiling as C1
    config_text = upstream_config(out, pinger, base_dl, base_ul)
    config_path = out / CONFIG_NAME
    config_path.write_text(config_text, encoding="utf-8")
    version, commit, source = (VENDOR / "VENDORED_FROM.txt").read_text().split(maxsplit=3)[:3]
    settings = {"CAKE_AUTORATE_SCRIPT_PREFIX": str(VENDOR), "CAKE_AUTORATE_CONFIG_PREFIX": str(out)}
    cmd = [*GW, "bash", str(VENDOR / "cake-autorate.sh"), str(config_path)]
    meta["cake_autorate"] = {
        "version": version, "commit": commit, "source": source, "pinger_binary": pinger,
        "config_file": CONFIG_NAME, "config": config_text, "log_file": LOG_NAME,
        "console_log": CONSOLE_NAME, "command": cmd, "env": settings,
    }
    install_static_kbps(base_dl, base_ul)
    with (out / CONSOLE_NAME).open("w") as console:
        proc = subprocess.Popen(cmd, stdout=console, stderr=subprocess.STDOUT,
                                env={**os.environ, **settings}, start_new_session=True)
    try:
        wait_for_reply(proc, out)
    except BaseException as exc:
        try:
            stop_upstream(proc)
        except subprocess.TimeoutExpired:
            exc.add_note("C2U needed forced shutdown during startup cleanup")
        raise
    return proc
