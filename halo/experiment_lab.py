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
from scenarios import live_evidence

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
               "--verify-live-evidence", "--out-dir", str(arm_out)], ARM_TIMEOUT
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
            dirty = lifecycle.DIRTY.exists() or self.current["state"] == "cleanup_failed"
            if dirty and not request.dry_run:
                raise HTTPException(409, "experiment_cleanup_failed")
            details = {"scenario": request.scenario, "mode": request.mode, "dry_run": request.dry_run,
                       "rep": request.seed, "environment": "emulation"}
            if not request.dry_run and (reason := blocked_reason()):
                self.current = {**details, "state": "blocked_by_environment", "log_tail": []}
                return 409, {"accepted": False, **self.current, "blocked_reason": reason}
            if request.dry_run:
                validated = {**details, "state": "validated", "log_tail": [
                    f"Validated {request.scenario}, {', '.join(MODES[request.mode])}, replicate {request.seed}."
                ]}
                if dirty:
                    return 202, {"accepted": True, **validated}
                self.current = validated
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

    def _execute(self, command, timeout, log, fd, *, cleanup=False):
        proc = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True, **lifecycle.rig_command(fd))
        deadline = time.monotonic() + timeout
        cancelling = timed_out = forced = False
        try:
            while proc.poll() is None:
                stopping = not cleanup and self.cancel.is_set()
                if not cancelling and (stopping or time.monotonic() >= deadline):
                    timed_out = not stopping
                    proc.terminate()  # The scenario runner handles SIGTERM and verifies teardown.
                    cancelling = True
                    deadline = time.monotonic() + (2 if cleanup else CANCEL_TIMEOUT)
                elif cancelling and time.monotonic() >= deadline:
                    forced = True
                    break
                try:
                    proc.wait(timeout=0.2)
                except subprocess.TimeoutExpired:
                    continue
        except (OSError, subprocess.SubprocessError) as error:
            log.write(f"Runner wait failed: {error}\n")
            forced = True
        finally:
            # The leader may exit before its children. Never release the rig based solely on its exit.
            if group_signal(proc.pid, signal.SIGKILL):
                forced = True
            try:
                proc.wait(timeout=3)
            except (OSError, subprocess.SubprocessError) as error:
                log.write(f"Runner reap failed: {error}\n")
                forced = True
            stop_deadline = time.monotonic() + 2
            while group_signal(proc.pid, 0) and time.monotonic() < stop_deadline:
                time.sleep(0.05)
            stopped = not group_signal(proc.pid, 0)
        return proc.returncode, timed_out, forced, stopped

    def _run(self, request, output, fd, guard):
        code = None
        final = "failed"
        reason = None
        log_path = output / "runner.log"
        stopped = True
        try:
            with log_path.open("w") as log:
                for command, timeout in command_sequence(request, output):
                    if self.cancel.is_set():
                        final = "stopped"
                        break
                    stopped = False
                    code, timed_out, forced, stopped = self._execute(command, timeout, log, fd)
                    if forced or not stopped or code == lifecycle.CLEANUP_FAILURE or not lifecycle.rig_is_clean():
                        final = "cleanup_failed"
                        reason = "Runner teardown failed. See the rig log for details."
                        break
                    if timed_out:
                        final = "timed_out"
                        reason = "The experiment exceeded its time limit."
                        break
                    if self.cancel.is_set() and code in (0, lifecycle.CANCELLED, -signal.SIGTERM):
                        final = "stopped"
                        break
                    if command[1:3] == ["-m", "scenarios.run"] and code in (0, live_evidence.EVIDENCE_FAILURE):
                        arm = Path(command[-1])
                        live_evidence.validate_arm(arm, request.scenario, arm.name, request.seed)
                    if code != 0:
                        reason = f"{Path(command[2]).name} exited with status {code}. See the rig log."
                        break
                else:
                    final = "completed"
        except live_evidence.EvidenceError as error:
            final = "evidence_failed"
            reason = str(error)
        except (OSError, subprocess.SubprocessError) as error:
            reason = str(error)
        finally:
            # An unclean runner may have been killed before reaching its own teardown. Only clean
            # an identified rig, under the lifecycle lock, after its process group is confirmed gone.
            if not stopped:
                final = "cleanup_failed"
            try:
                if stopped and lifecycle.MANIFEST.exists():
                    final = "cleanup_failed"
                    with log_path.open("a") as log:
                        result = self._execute([str(ROOT / "rig" / "rig_down.sh")], 18, log, fd, cleanup=True)
                    if result != (0, False, False, True):
                        reason = "Fallback namespace teardown failed."
                if not lifecycle.rig_is_clean():
                    final = "cleanup_failed"
                    reason = "Namespace teardown could not be verified."
            except (OSError, subprocess.SubprocessError) as error:
                final = "cleanup_failed"
                reason = f"Could not verify namespace teardown: {error}"
            if final == "cleanup_failed":
                reason = reason or "Namespace teardown failed."
                try:
                    lifecycle.DIRTY.touch()
                except OSError as error:
                    reason += f" Could not persist the cleanup latch: {error}"
            try:
                with log_path.open("rb") as log:
                    log.seek(max(0, log_path.stat().st_size - 4096))
                    tail = log.read().decode(errors="replace").splitlines()[-12:]
            except OSError:
                tail = []
            with self.lock:
                self.current.update(state=final, returncode=code, finished_at=time.time(), log_tail=tail,
                                    failure_reason=reason)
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
            worker.join(timeout=CANCEL_TIMEOUT + 30)
