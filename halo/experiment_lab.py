"""Dashboard access to the existing namespace rig, for a dedicated lab VM."""
from contextlib import ExitStack
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from rig import lifecycle

ROOT = Path(__file__).resolve().parent.parent
ARM_TIMEOUT = 240
REPORT_TIMEOUT = 30
CANCEL_TIMEOUT = 30

MODES = {"baseline": ("C1",), "optimized": ("C3",), "comparison": ("C1", "C3")}


class ExperimentRequest(BaseModel):
    scenario: Literal["S1", "S2X", "S3B"] = "S1"
    mode: Literal["baseline", "optimized", "comparison"] = "comparison"
    dry_run: bool = True
    seed: int = Field(42, ge=0, le=999999)


def has_capabilities():
    """The rig creates namespaces and qdiscs, including when launched as root."""
    try:
        caps = next(line.split()[1] for line in Path("/proc/self/status").read_text().splitlines()
                    if line.startswith("CapEff:"))
        required = (1 << 12) | (1 << 21)  # CAP_NET_ADMIN and CAP_SYS_ADMIN
        return int(caps, 16) & required == required
    except (OSError, StopIteration, ValueError):
        return False


def blocked_reason():
    if not has_capabilities():
        return "Live experiments require CAP_NET_ADMIN and CAP_SYS_ADMIN."
    if os.environ.get("HALO_EXPERIMENT_LAB") != "1":
        return "Enable HALO_EXPERIMENT_LAB=1 only inside the dedicated experiment VM."
    return None


def command_sequence(request, output):
    for config in MODES[request.mode]:
        arm_out = output / config
        yield [sys.executable, "-m", "scenarios.run", request.scenario, config, str(request.seed),
               "--out-dir", str(arm_out)], ARM_TIMEOUT
        yield [sys.executable, "-m", "scenarios.quick", str(arm_out)], REPORT_TIMEOUT


def group_signal(pid, signum):
    try:
        os.killpg(pid, signum)
    except ProcessLookupError:
        return False
    return True


class ExperimentLab:
    def __init__(self):
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.worker = None
        self.current = {"state": "idle", "log_tail": []}

    def status(self):
        with self.lock:
            reason = blocked_reason()
            dirty = lifecycle.DIRTY.exists() or self.current["state"] == "cleanup_failed"
            if dirty:
                reason = "Rig cleanup failed. Verify teardown before restarting the lab."
            elif reason is None and self.worker is None:
                try:
                    with lifecycle.lifecycle_lock():
                        if not lifecycle.rig_is_clean():
                            reason = "An existing namespace rig must be torn down first."
                except BlockingIOError:
                    reason = "The namespace rig is in use."
                except OSError:
                    reason = "The namespace rig lock is unavailable."
            return {**self.current, "state": "cleanup_failed" if dirty else self.current["state"],
                    "live_available": reason is None and self.worker is None, "blocked_reason": reason}

    def run(self, request, state_dir):
        with self.lock:
            if self.worker is not None:
                raise HTTPException(409, "experiment_already_running")
            if lifecycle.DIRTY.exists() or self.current["state"] == "cleanup_failed":
                raise HTTPException(409, "experiment_cleanup_failed")
            details = {"scenario": request.scenario, "mode": request.mode, "dry_run": request.dry_run,
                       "rep": request.seed, "environment": "emulation"}
            if not request.dry_run and (reason := blocked_reason()):
                self.current = {**details, "state": "blocked_by_environment", "log_tail": []}
                return 409, {"accepted": False, **self.current, "blocked_reason": reason}
            if request.dry_run:
                self.current = {**details, "state": "validated", "log_tail": [
                    f"Validated {request.scenario}, {', '.join(MODES[request.mode])}, replicate {request.seed}."
                ]}
            else:
                self._start(request, state_dir, details)
            return 202, {"accepted": True, **self.current}

    def _start(self, request, state_dir, details):
        guard = ExitStack()
        try:
            fd = guard.enter_context(lifecycle.lifecycle_lock())
            if not lifecycle.rig_is_clean():
                raise HTTPException(409, "experiment_rig_in_use")
            Path(state_dir).mkdir(mode=0o700, parents=True, exist_ok=True)
            output = Path(tempfile.mkdtemp(prefix="experiment-", dir=state_dir))
            self.current = {**details, "state": "running", "started_at": time.time(), "log_tail": [],
                            "output": str(output)}
            self.cancel.clear()
            self.worker = threading.Thread(target=self._run, args=(request, output, fd, guard), daemon=True)
            self.worker.start()
        except (OSError, RuntimeError, HTTPException) as error:
            guard.close()
            self.worker = None
            if isinstance(error, HTTPException):
                raise
            if isinstance(error, BlockingIOError):
                raise HTTPException(409, "experiment_rig_in_use") from error
            self.current.update(state="failed", finished_at=time.time())
            raise HTTPException(503, "experiment_start_failed") from error

    def _execute(self, command, timeout, log, fd):
        proc = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True, **lifecycle.rig_command(fd))
        deadline = time.monotonic() + timeout
        cancelling = timed_out = forced = False
        try:
            while proc.poll() is None:
                if not cancelling and (self.cancel.is_set() or time.monotonic() >= deadline):
                    timed_out = not self.cancel.is_set()
                    proc.terminate()  # The scenario runner handles SIGTERM and verifies teardown.
                    cancelling = True
                    deadline = time.monotonic() + CANCEL_TIMEOUT
                elif cancelling and time.monotonic() >= deadline:
                    forced = True
                    break
                try:
                    proc.wait(timeout=0.2)
                except subprocess.TimeoutExpired:
                    continue
        finally:
            # The leader may exit before its children. Never release the rig based solely on its exit.
            if group_signal(proc.pid, signal.SIGKILL):
                forced = True
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                forced = True
        return proc.returncode, timed_out, forced

    def _run(self, request, output, fd, guard):
        code = None
        final = "failed"
        log_path = output / "runner.log"
        try:
            with log_path.open("w") as log:
                for command, timeout in command_sequence(request, output):
                    if self.cancel.is_set():
                        final = "stopped"
                        break
                    code, timed_out, forced = self._execute(command, timeout, log, fd)
                    if forced or code == lifecycle.CLEANUP_FAILURE or not lifecycle.rig_is_clean():
                        final = "cleanup_failed"
                        break
                    if timed_out:
                        final = "timed_out"
                        break
                    if self.cancel.is_set():
                        if code in (0, lifecycle.CANCELLED, -signal.SIGTERM):
                            final = "stopped"
                        break
                    if code != 0:
                        break
                else:
                    final = "completed"
        except OSError:
            pass
        finally:
            # Also verify on launch errors or cancellation before the first command.
            try:
                if not lifecycle.rig_is_clean():
                    final = "cleanup_failed"
                if final == "cleanup_failed":
                    lifecycle.DIRTY.touch()
            except OSError:
                final = "cleanup_failed"
            try:
                with log_path.open("rb") as log:
                    log.seek(max(0, log_path.stat().st_size - 4096))
                    tail = log.read().decode(errors="replace").splitlines()[-12:]
            except OSError:
                tail = []
            with self.lock:
                self.current.update(state=final, returncode=code, finished_at=time.time(), log_tail=tail)
                self.worker = None
                guard.close()

    def stop(self):
        with self.lock:
            if self.worker is None:
                return {"stopped": False, "state": self.current["state"]}
            self.cancel.set()
            self.current["state"] = "stopping"
            return {"stopped": False, "state": "stopping"}

    def shutdown(self):
        with self.lock:
            worker = self.worker
            self.cancel.set()
        if worker is not None:
            worker.join(timeout=CANCEL_TIMEOUT + 5)
