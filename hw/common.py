"""Command execution and process lifetime for the hardware runners."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
DEFAULT_WIFI_IF = "wlo1"


def _default_route_devs():
    try:
        proc = subprocess.run(
            ["ip", "-j", "-4", "route", "show", "default"],
            capture_output=True, text=True, timeout=2, check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return ()
        rows = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return ()
    if not isinstance(rows, list):
        return ()
    devs = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if isinstance(row.get("dev"), str):
            devs.append(row["dev"])
        for nh in row.get("nexthops") or ():
            if isinstance(nh, dict) and isinstance(nh.get("dev"), str):
                devs.append(nh["dev"])
    return tuple(devs)


def detect_wifi_if(environ=None, sysfs_net=Path("/sys/class/net"), route_lookup=None):
    """Return the uplink Wi-Fi interface: HALO_WIFI_IF, default-route wireless, first wireless, or wlo1."""
    env = os.environ if environ is None else environ
    override = str(env.get("HALO_WIFI_IF") or "").strip()
    if override:
        return override
    try:
        entries = sorted(Path(sysfs_net).iterdir(), key=lambda entry: entry.name)
    except OSError:
        return DEFAULT_WIFI_IF
    wireless = []
    for entry in entries:
        try:
            if (entry / "wireless").exists():
                wireless.append(entry.name)
        except OSError:
            continue
    if not wireless:
        return DEFAULT_WIFI_IF
    lookup = _default_route_devs if route_lookup is None else route_lookup
    try:
        routed = lookup()
    except Exception:
        routed = ()
    if isinstance(routed, str):
        candidates = (routed,) if routed else ()
    elif routed is None:
        candidates = ()
    else:
        candidates = tuple(dev for dev in routed if isinstance(dev, str) and dev)
    wireless_set = set(wireless)
    for dev in candidates:
        if dev in wireless_set:
            return dev
    return wireless[0]


LAN, WAN = "wlo1", "eno1"
WIFI_AP, WIFI_STA = "halo_ap", detect_wifi_if()
WIFI_PHYSICAL = "physical (Wi-Fi uplink, real gateway, real ISP)"
PHONE, PHONE_NET = "10.42.0.104", "10.42.0.0/24"
GATEWAY = "10.42.0.1"
ROUTER, INTERNET = "192.168.1.1", "1.1.1.1"
NS, VETH, PEER, IFB = "hwwan", "veth-host", "hw-peer", "hw-up"
VETH_ADDR = "198.18.170.1/29"
SERVERS = tuple(f"198.18.170.{i}" for i in range(2, 6))
ARMS = ("off", "static", "halo")
W19_REPS = (1, 2, 3)
W19_NATIVE = (
    ("S1", "C0"), ("S1", "C1"), ("S1", "C3"), ("S2", "C1"), ("S2", "C3"),
    ("S4", "C3"), ("S6", "C3"), ("S7", "C3"), ("CPU", "C1"), ("CPU", "C3"),
)
CLASSES = {"native": "native emulation", "hybrid": "hybrid (physical client)", "physical": "physical"}


FALLBACK_LOG = None   # set by long-running holds: where console text goes when stdout/stderr are gone


def emit(text, *, file=None, end="\n"):
    """Print, but never let a dead terminal (SIGHUP then EIO/EPIPE) abort cleanup; fall back to a log file."""
    stream = file or sys.stdout
    try:
        print(text, file=stream, end=end, flush=True)
        return
    except (OSError, ValueError):
        pass
    if FALLBACK_LOG is not None:
        try:
            with open(FALLBACK_LOG, "a") as fallback:
                fallback.write(str(text) + end)
        except OSError:
            pass


def read_json(path):
    return json.loads(path.read_text())


def write_json(path, value, *, durable=False):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as stream:
        stream.write(json.dumps(value, indent=2, sort_keys=True) + "\n")
        if durable:
            stream.flush()
            os.fsync(stream.fileno())
    tmp.replace(path)
    if durable:
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def root_only():
    if os.geteuid() != 0:
        raise RuntimeError("Run on the testbed as root, or use --dry-run.")


STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def on_signal(signum, _frame):
    raise SystemExit(128 + signum)


@contextmanager
def defer_signals():
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    pending = []
    saved = {sig: signal.signal(sig, lambda signum, frame: pending.append(signum)) for sig in STOP_SIGNALS}
    try:
        yield
    finally:
        for sig, handler in saved.items():
            signal.signal(sig, handler)
        if pending:
            signum = pending[0]
            handler = saved[signum]
            if callable(handler):
                handler(signum, None)
            elif handler == signal.SIG_DFL:
                signal.raise_signal(signum)


@contextmanager
def cleanup_signals():
    interrupted = isinstance(sys.exc_info()[1], (SystemExit, KeyboardInterrupt))
    try:
        with defer_signals():
            yield
    except Exception as error:
        if not interrupted:
            raise
        # Keep the original interrupt propagating so the campaign cannot resume.
        emit(f"Cleanup during shutdown failed: {error}", file=sys.stderr)


class Runner:
    def __init__(self, dry=False, *, quiet=False):
        self.dry = dry
        self.quiet = quiet
        self.env = {key: val for key, val in os.environ.items()
                    if not key.startswith(("HALO_", "RIG_", "PYTHON", "LD_"))}
        self.env.update(LC_ALL="C", PYTHONDONTWRITEBYTECODE="1")

    def log(self, command, *, env=None, out=None, stdin=None):
        if self.quiet:
            return
        line = shlex.join([str(arg) for arg in command])
        if env:
            credentials = {"HALO_API_TOKEN", "HALO_API_TOKENS", "HALO_API_ADMIN_TOKEN"}
            shown = (f"{key}={'[redacted]' if key in credentials else value}" for key, value in env.items())
            line = shlex.join(["env", *shown]) + " " + line
        if stdin:
            line += f" < {shlex.quote(str(stdin))}"
        if out:
            line += f" > {shlex.quote(str(out))}"
        emit("+ " + line, file=sys.stdout if self.dry else sys.stderr)

    def call(self, *command, env=None, payload=None, stdin=None, out=None, timeout=15, capture=False, check=None):
        self.log(command, env=env, out=out, stdin=stdin)
        if self.dry:
            return ""
        if stdin:
            payload = Path(stdin).read_text()
        with self.process(command, env) as proc:
            pending = payload or ""
            deadline = time.monotonic() + timeout
            while True:
                try:
                    remaining = max(0, deadline - time.monotonic())
                    stdout, stderr = proc.communicate(pending, timeout=min(1, remaining) if check else remaining)
                    break
                except subprocess.TimeoutExpired as error:
                    pending = None
                    try:
                        if time.monotonic() >= deadline or not check:
                            raise RuntimeError(f"{command[0]} timed out after {timeout}s") from error
                        check()
                    except BaseException:
                        stop(proc)
                        stdout, stderr = proc.communicate()
                        if out:
                            Path(out).write_text(stdout)
                            Path(str(out) + ".stderr").write_text(stderr)
                        raise
            if out:
                Path(out).write_text(stdout)
                if stderr:
                    Path(str(out) + ".stderr").write_text(stderr)
            if proc.returncode:
                raise RuntimeError(f"{shlex.join(map(str, command))} exited {proc.returncode}\n{stderr.strip()}")
            if stderr and not out:
                emit(stderr, file=sys.stderr, end="")
            if stdout and not (capture or out):
                emit(stdout, end="")
            return stdout

    @contextmanager
    def process(self, command, env=None, stream=None):
        proc = None
        try:
            with defer_signals():
                proc = subprocess.Popen(command, cwd=ROOT, env=self.env | (env or {}),
                                        stdin=subprocess.DEVNULL if stream else subprocess.PIPE,
                                        stdout=stream or subprocess.PIPE,
                                        stderr=subprocess.STDOUT if stream else subprocess.PIPE,
                                        text=True, start_new_session=True)
            yield proc
        finally:
            if proc is not None:
                with cleanup_signals():
                    stop(proc)

    @contextmanager
    def service(self, *command, log, env=None):
        self.log(command, env=env, out=log)
        if self.dry:
            yield None
            return
        with log.open("w") as stream, self.process(command, env, stream) as proc:
            yield proc


def stop(proc):
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        if proc.poll() is None:
            proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        pass
    except ProcessLookupError:
        proc.wait()
        return
    # A crashed leader can leave a child in the group that still changes host state.
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    finally:
        proc.wait()
