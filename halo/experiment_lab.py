"""Dashboard access to the existing namespace rig, for a dedicated lab VM."""
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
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


class ExperimentLab:
    def __init__(self):
        self.lock = threading.Lock()
        self.process = None
        self.worker = None
        self.current = {"state": "idle", "log_tail": []}

    def status(self):
        with self.lock:
            reason = blocked_reason()
            return {**self.current, "live_available": reason is None, "blocked_reason": reason}

    def run(self, request, state_dir):
        with self.lock:
            if self.worker is not None:
                raise HTTPException(409, "experiment_already_running")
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
                # All API processes targeting this lab host share the fixed namespace names.
                try:
                    rig_lock = open("/run/lock/halo-experiment-lab.lock", "a")
                except OSError:
                    raise HTTPException(503, "experiment_lock_unavailable")
                try:
                    fcntl.flock(rig_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    Path(state_dir).mkdir(mode=0o700, parents=True, exist_ok=True)
                    output = Path(tempfile.mkdtemp(prefix="experiment-", dir=state_dir))
                except BlockingIOError:
                    rig_lock.close()
                    raise HTTPException(409, "experiment_already_running")
                except OSError:
                    rig_lock.close()
                    raise HTTPException(503, "experiment_storage_unavailable")
                self.current = {**details, "state": "running", "started_at": time.time(), "log_tail": [],
                                "output": str(output)}
                self.worker = threading.Thread(target=self._run, args=(request, output, rig_lock), daemon=True)
                try:
                    self.worker.start()
                except RuntimeError:
                    self.worker = None
                    rig_lock.close()
                    self.current.update(state="failed", finished_at=time.time())
                    raise HTTPException(503, "experiment_start_failed")
            return 202, {"accepted": True, **self.current}

    def _run(self, request, output, rig_lock):
        code = None
        log_path = output / "runner.log"
        try:
            with log_path.open("w") as log:
                for config in MODES[request.mode]:
                    arm_out = output / config
                    env = {**os.environ, "HALO_STATE": str(arm_out / "state"),
                           "HALO_DATA_DIR": str(arm_out / "data"), "HALO_API_TOKENS": "",
                           "HALO_API_TOKEN": "", "HALO_DASHBOARD_AUTOLOGIN": "0"}
                    commands = (
                        [sys.executable, "-m", "scenarios.run", request.scenario, config, str(request.seed),
                         "--out-dir", str(arm_out)],
                        [sys.executable, str(ROOT / "scenarios" / "quick.py"), str(arm_out)],
                    )
                    for command in commands:
                        with self.lock:
                            if self.current["state"] == "stopping":
                                return
                            self.process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                                            stdin=subprocess.DEVNULL, env=env, pass_fds=(rig_lock.fileno(),))
                        code = self.process.wait()
                        if code:
                            return
        except OSError:
            code = None
        finally:
            try:
                with log_path.open("rb") as log:
                    log.seek(max(0, log_path.stat().st_size - 4096))
                    tail = log.read().decode(errors="replace").splitlines()[-12:]
            except OSError:
                tail = []
            with self.lock:
                state = "stopped" if self.current["state"] == "stopping" else "completed" if code == 0 else "failed"
                self.current.update(state=state, returncode=code, finished_at=time.time(), log_tail=tail)
                self.process = self.worker = None
                rig_lock.close()

    def stop(self):
        with self.lock:
            if self.worker is None:
                return {"stopped": False, "state": self.current["state"]}
            if self.current["state"] != "stopping":
                self.current["state"] = "stopping"
                if self.process is not None:
                    self.process.terminate()  # run.py handles SIGTERM through its rig teardown
            return {"stopped": False, "state": "stopping"}
