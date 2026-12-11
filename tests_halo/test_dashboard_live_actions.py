"""Live dashboard API and controller contracts with a fake kernel."""
import json
import subprocess
import sys
from pathlib import Path
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from halo import api, controller, experiment_lab
from rig import lifecycle
from scenarios import live_evidence, run


ADMIN = {"Authorization": "Bearer test-admin"}
USER = {"Authorization": "Bearer test-user"}


@pytest.fixture
def live(state_dir, monkeypatch):
    monkeypatch.setattr(api, "PRINCIPALS", {"test-admin": "admin", "test-user": "user"})
    monkeypatch.setattr(api, "ADMINS", {"admin"})
    monkeypatch.setattr(api, "OVR", str(Path(state_dir, "overrides.json")))
    monkeypatch.setattr(api, "_experiment_lab", experiment_lab.ExperimentLab())
    monkeypatch.setattr(api, "_note", Mock())
    return TestClient(api.app)


@pytest.mark.parametrize(("method", "path"), [
    ("delete", "/v1/overrides/10.0.0.2"),
    ("post", "/v1/rollback"),
    ("post", "/v1/safe-reset"),
    ("get", "/v1/experiments/status"),
    ("post", "/v1/experiments/run"),
    ("post", "/v1/experiments/stop"),
])
def test_live_actions_require_bearer(live, method, path):
    assert live.request(method, path).status_code == 401


@pytest.mark.parametrize("path", ["/v1/rollback", "/v1/safe-reset", "/v1/experiments/run", "/v1/experiments/stop"])
def test_administrative_live_actions_require_admin(live, path):
    assert live.post(path, headers=USER, json={}).status_code == 403


def test_state_degrades_if_cake_missing(live, monkeypatch):
    def read_rate(dev):
        if dev == api.WAN:
            raise RuntimeError("interface missing")
        return 20

    monkeypatch.setattr(api.enf, "read_rate", read_rate)
    response = live.get("/v1/state", headers=USER)
    assert response.status_code == 200
    assert response.json() == {"rate_dl": 20, "rate_ul": None, "lkg": None, "heartbeat": None,
                               "enforcer_available": False, "can_administer": False}


def test_override_undo_checks_ownership_and_compensates(live, monkeypatch):
    key = "fd00::2"
    api.save(api.OVR, {key: {"cls": "bulk", "until": time.time() + 20, "owner": "admin"}})
    remove = Mock()
    restore = Mock()
    monkeypatch.setattr(api.enf, "nft_batch", remove)
    monkeypatch.setattr(api.enf, "override_device", restore)
    assert live.delete("/v1/overrides/fd00::2", headers=USER).status_code == 403
    remove.assert_not_called()
    with monkeypatch.context() as fail:
        fail.setattr(api, "save", Mock(side_effect=OSError("disk failure")))
        response = live.delete("/v1/overrides/fd00:0000::2", headers=ADMIN)
        assert response.status_code == 503
        assert response.json()["detail"] == "override_registry_write_failed"
        assert restore.call_args.args[0] == key
        assert key in api.load(api.OVR, {})
    assert live.delete("/v1/overrides/fd00::2", headers=ADMIN).json() == {"removed": True, "device": key}
    assert live.delete("/v1/overrides/fd00::2", headers=ADMIN).status_code == 404
    assert api.load(api.OVR, None) == {}


@pytest.mark.parametrize("action", ["rollback", "safe-reset"])
def test_recovery_queue_is_consumed(live, state_dir, monkeypatch, action):
    path = Path(state_dir, "recovery_request.json")
    assert live.post(f"/v1/{action}", headers=ADMIN).status_code == 409
    assert not path.exists()
    monkeypatch.setattr(api.owner, "read", lambda: {"epoch": "current"})
    monkeypatch.setattr(api.owner, "heartbeat_age", lambda _: 0)
    checkpoint = {"hash": "checkpoint", "params": {"autorate": False, "promote_p": 0.9}}
    Path(state_dir, "lkg.json").write_text(json.dumps(checkpoint))
    response = live.post(f"/v1/{action}", headers=ADMIN)
    assert response.status_code == 202
    assert live.post(f"/v1/{action}", headers=ADMIN).status_code == 409
    instance = SimpleNamespace(enf=SimpleNamespace(lkg=checkpoint, rollback=Mock(return_value=(True, 0, checkpoint)),
                                                   rate={api.LAN: 20, api.WAN: 10}),
                               txn={}, fsm="VERIFYING", event=Mock(), enter_safe=Mock(),
                               est={"dl": SimpleNamespace(rate=50), "ul": SimpleNamespace(rate=30)})
    controller.Ctl.recover_from_dashboard(instance, path, time.time())
    assert not path.exists()
    if action == "rollback":
        assert instance.fsm == "STEADY" and instance.txn is None and not instance.autorate
        assert instance.est["dl"].rate == 20 and instance.est["ul"].rate == 10
        instance.event.assert_called_once_with("manual_rollback", lkg="checkpoint", verified=True, why="dashboard_requested")
        instance.enter_safe.assert_not_called()
    else:
        instance.enter_safe.assert_called_once_with("dashboard_requested")
        instance.enf.rollback.assert_not_called()


@pytest.mark.parametrize("epoch,checkpoint,ok", [("old", "first", True), ("current", "old", True),
                                                ("current", "first", False)])
def test_recovery_rejects_stale_request_and_latches_on_failure(state_dir, monkeypatch, epoch, checkpoint, ok):
    monkeypatch.setattr(api.owner, "read", lambda: {"epoch": "current"})
    path = Path(state_dir, "recovery_request.json")
    path.write_text(json.dumps({"action": "rollback", "epoch": epoch, "lkg_hash": checkpoint,
                                "expires_at": time.time() + 10}))
    instance = SimpleNamespace(enf=SimpleNamespace(lkg={"hash": "first"}, rollback=Mock(return_value=(ok, 0, {}))),
                               fsm="STEADY", event=Mock(), enter_safe=Mock())
    controller.Ctl.recover_from_dashboard(instance, path, time.time())
    assert not path.exists()
    if ok:
        instance.enf.rollback.assert_not_called()
        instance.enter_safe.assert_not_called()
    else:
        instance.enf.rollback.assert_called_once()
        instance.enter_safe.assert_called_once_with("manual_rollback_failed")


def test_experiment_validation_and_honest_unprivileged_status(live, monkeypatch):
    monkeypatch.setattr(experiment_lab, "has_capabilities", lambda: False)
    path = "/v1/experiments"
    assert live.get(f"{path}/status", headers=USER).json()["state"] == "idle"
    assert live.post(f"{path}/run", headers=ADMIN, json={"scenario": "unknown"}).status_code == 422
    dry = live.post(f"{path}/run", headers=ADMIN, json={"scenario": "S2X", "seed": 0})
    assert dry.status_code == 202
    assert dry.json()["state"] == "validated" and dry.json()["rep"] == 0
    blocked = live.post(f"{path}/run", headers=ADMIN, json={"dry_run": False})
    assert blocked.status_code == 409
    assert blocked.json()["state"] == "blocked_by_environment"
    status = live.get(f"{path}/status", headers=USER).json()
    assert not status["live_available"] and "CAP_NET_ADMIN" in status["blocked_reason"]
    assert live.post(f"{path}/stop", headers=ADMIN).json()["stopped"] is False


@pytest.mark.parametrize(("path", "status"), [
    ("rollback", 409), ("safe-reset", 409), ("experiments/run", 202), ("experiments/stop", 200),
])
def test_admin_credential_is_separate_from_autologin(live, monkeypatch, path, status):
    monkeypatch.setattr(api, "PRINCIPALS", {})
    monkeypatch.setattr(api, "TOKEN", "test-shared")
    monkeypatch.setattr(api, "ADMIN_TOKEN", "test-separate-admin")
    monkeypatch.setenv("HALO_DASHBOARD_AUTOLOGIN", "1")
    with TestClient(api.app, base_url="http://127.0.0.1", client=("127.0.0.1", 12345)) as local:
        session = local.get("/v1/session")
        assert session.status_code == 200 and session.json() == {"token": "test-shared"}
        shared = {"Authorization": "Bearer " + session.json()["token"]}
        assert local.get("/v1/experiments/status", headers=shared).json()["can_administer"] is False
        denied = local.post(f"/v1/{path}", headers=shared, json={})
        assert denied.status_code == 403 and denied.json()["detail"] == "admin_credential_required"
        separate = {"Authorization": "Bearer test-separate-admin"}
        assert local.post(f"/v1/{path}", headers=separate, json={}).status_code == status
        assert local.get("/v1/experiments/status", headers=separate).status_code == 401


@pytest.fixture
def isolated_rig(tmp_path, monkeypatch):
    monkeypatch.setattr(lifecycle, "LOCK", tmp_path / "rig.lock")
    monkeypatch.setattr(lifecycle, "MANIFEST", tmp_path / "rig.manifest")
    monkeypatch.setattr(lifecycle, "DIRTY", tmp_path / "rig.dirty")
    monkeypatch.setattr(lifecycle, "NETNS", tmp_path / "netns")
    lifecycle.NETNS.mkdir()


def test_lab_comparison_uses_existing_runner_and_separate_outputs(tmp_path, monkeypatch, isolated_rig):
    lab = experiment_lab.ExperimentLab()
    lab.current["state"] = "running"
    for config in ("C1", "C3"):
        comparison_evidence(tmp_path / config, "S3B", config, 9)
    execute = Mock(return_value=(0, False, False, True))
    monkeypatch.setattr(lab, "_execute", execute)
    guard = Mock()
    request = experiment_lab.ExperimentRequest(scenario="S3B", seed=9, dry_run=False)
    lab._run(request, tmp_path, 4, guard)
    commands = [call.args[0] for call in execute.call_args_list]
    assert [command[1:8] for command in commands[::2]] == [
        ["-m", "scenarios.run", "S3B", "C1", "9", "--verify-live-evidence", "--out-dir"],
        ["-m", "scenarios.run", "S3B", "C3", "9", "--verify-live-evidence", "--out-dir"],
    ]
    assert [command[-1] for command in commands] == [str(tmp_path / arm) for arm in ("C1", "C1", "C3", "C3")]
    assert all(command[1:3] == ["-m", "scenarios.quick"] for command in commands[1::2])
    assert all(call.args[-1] == 4 for call in execute.call_args_list)
    assert lab.current["state"] == "completed"
    guard.close.assert_called_once()


def test_cleanup_failure_is_persistent_and_blocks_another_job(tmp_path, monkeypatch, isolated_rig):
    monkeypatch.setattr(experiment_lab, "blocked_reason", lambda: None)
    lab = experiment_lab.ExperimentLab()
    execute = Mock(return_value=(lifecycle.CLEANUP_FAILURE, False, False, True))
    monkeypatch.setattr(lab, "_execute", execute)
    request = experiment_lab.ExperimentRequest(dry_run=False)
    lab._run(request, tmp_path, 4, Mock())
    assert lab.status()["state"] == "cleanup_failed"
    assert execute.call_count == 1
    restarted = experiment_lab.ExperimentLab()
    assert restarted.status()["state"] == "cleanup_failed"
    from fastapi import HTTPException
    with pytest.raises(HTTPException, match="experiment_cleanup_failed"):
        restarted.run(request, tmp_path)


def test_lab_does_not_reuse_live_namespace_rig(tmp_path, isolated_rig, monkeypatch):
    monkeypatch.setattr(experiment_lab, "blocked_reason", lambda: None)
    (lifecycle.NETNS / "gw").touch()
    from fastapi import HTTPException
    with pytest.raises(HTTPException, match="experiment_rig_in_use"):
        experiment_lab.ExperimentLab().run(experiment_lab.ExperimentRequest(dry_run=False), tmp_path)
    assert (lifecycle.NETNS / "gw").is_file()


def test_lifecycle_lock_is_exclusive_and_accepts_the_same_inherited_fd(isolated_rig):
    with lifecycle.lifecycle_lock() as fd:
        with pytest.raises(BlockingIOError):
            with lifecycle.lifecycle_lock():
                pytest.fail("a second entry point acquired the active rig lock")
        with lifecycle.lifecycle_lock(str(fd)) as nested:
            assert nested == fd
    with lifecycle.lifecycle_lock():
        pass


@pytest.mark.parametrize("phase", ["setup", "traffic", "report"])
def test_lab_cancel_waits_for_verified_teardown(tmp_path, monkeypatch, isolated_rig, phase):
    """Exercise actual process supervision with inert stand-ins for all three phases."""
    monkeypatch.setattr(experiment_lab, "blocked_reason", lambda: None)
    ready, cleaned = tmp_path / "ready", tmp_path / "cleaned"
    source = """
from pathlib import Path
import signal, sys, time
from subprocess import Popen
phase, ready, cleaned, ns = sys.argv[1:]
child = None
def stop(*_):
    if child is not None:
        child.terminate()
        child.wait(timeout=2)
        Path(ns).unlink()
    Path(cleaned).write_text(phase)
    sys.exit(130)
signal.signal(signal.SIGTERM, stop)
if phase != "report":
    child = Popen([sys.executable, "-c", "import time; time.sleep(40)"])
    Path(ns).touch()
Path(ready).touch()
time.sleep(40)
"""
    command = [sys.executable, "-c", source, phase, str(ready), str(cleaned), str(lifecycle.NETNS / "gw")]
    monkeypatch.setattr(experiment_lab, "command_sequence", lambda *_: [(command, 30)])
    lab = experiment_lab.ExperimentLab()
    _, result = lab.run(experiment_lab.ExperimentRequest(dry_run=False), tmp_path)
    assert result["state"] == "running"
    worker = lab.worker
    try:
        deadline = time.monotonic() + 5
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert ready.exists()
        assert lab.stop()["state"] == "stopping"
        worker.join(timeout=8)
        assert not worker.is_alive() and lab.status()["state"] == "stopped"
        assert cleaned.read_text() == phase and lifecycle.rig_is_clean()
    finally:
        lab.shutdown()


def test_lab_early_child_exit_with_leftover_namespace_is_cleanup_failed(tmp_path, isolated_rig, monkeypatch):
    lab = experiment_lab.ExperimentLab()
    command = [sys.executable, "-c", "from pathlib import Path; import sys; Path(sys.argv[1]).touch()",
               str(lifecycle.NETNS / "gw")]
    monkeypatch.setattr(experiment_lab, "command_sequence", lambda *_: [(command, 5)])
    monkeypatch.setattr(experiment_lab, "blocked_reason", lambda: None)
    lab.run(experiment_lab.ExperimentRequest(dry_run=False), tmp_path)
    worker = lab.worker
    if worker is not None:
        worker.join(timeout=6)
    assert lab.status()["state"] == "cleanup_failed"
    assert lifecycle.DIRTY.exists()


def test_job_readiness_requires_private_fresh_heartbeat(tmp_path, monkeypatch):
    state = tmp_path / "job state"
    state.mkdir()
    monkeypatch.setattr(run, "RUN_ENV", {"HALO_STATE": str(state)})
    local_api = Mock(return_value='{"controller_heartbeat_age_s": 0.1, "safe_state": null}')
    monkeypatch.setattr(run, "_api", local_api)
    process = SimpleNamespace(poll=lambda: None)
    with pytest.raises(RuntimeError, match="job-local"):
        run.wait_ready(process, process, "10.0.0.1", timeout=0.01)
    local_api.assert_not_called()
    (state / "heartbeat").write_text("1.0 STEADY")
    run.wait_ready(process, process, "10.0.0.1", timeout=0.2)
    local_api.assert_called_once()


def test_generator_uses_job_paths_as_argv(tmp_path, monkeypatch):
    out = str(tmp_path / "job with spaces" / "call.csv")
    label = str(tmp_path / "job with spaces" / "generator-labels.jsonl")
    monkeypatch.setattr(run, "RUN_ENV", {"HALO_LABELS": label})
    monkeypatch.setattr(run, "GLOG", [None, 0])
    monkeypatch.setattr(run, "procs", [])
    spawn = Mock()
    monkeypatch.setattr(run.subprocess, "Popen", spawn)
    run.call("laptop", 10, out)
    assert spawn.call_args.args[0][-2:] == ["--out", out]
    assert spawn.call_args.kwargs["env"]["HALO_LABELS"] == label
    assert not spawn.call_args.kwargs.get("shell", False)


def test_shared_credential_cannot_be_aliased_to_named_admin(live, monkeypatch):
    monkeypatch.setattr(api, "TOKEN", "test-admin")
    assert live.get("/v1/experiments/status", headers=ADMIN).json()["can_administer"] is False
    response = live.post("/v1/experiments/run", headers=ADMIN, json={})
    assert response.status_code == 403 and response.json()["detail"] == "admin_credential_required"


def test_generator_readiness_checks_transport_and_ports(monkeypatch):
    server = SimpleNamespace(poll=lambda: None)
    scan = Mock(return_value=SimpleNamespace(stdout="udp UNCONN 0 0 [::]:443 [::]:*\n"
                                                   "tcp LISTEN 0 8 *:5201 *:*\n"))
    monkeypatch.setattr(run.subprocess, "run", scan)
    run.wait_listeners([server], {("udp", 443), ("tcp", 5201)}, timeout=1)
    assert scan.call_args.args[0] == ["ip", "netns", "exec", "wan", "ss", "-H", "-lntu"]
    with pytest.raises(RuntimeError, match="expected listeners"):
        run.wait_listeners([server], {("tcp", 443)}, timeout=0.01)


def test_hardware_hold_issues_distinct_root_only_tokens(tmp_path, monkeypatch, capsys):
    from hw import hold
    from hw.common import Runner

    control = tmp_path / "hold"
    monkeypatch.setattr(hold, "CTL", control)
    dashboard, admin = hold._control()
    assert dashboard != admin
    assert (control.stat().st_mode & 0o777) == 0o700
    for name, value in (("token", dashboard), ("admin-token", admin)):
        path = control / name
        assert path.read_text().strip() == value
        assert (path.stat().st_mode & 0o777) == 0o600
    Runner(dry=True).log(["example"], env={"HALO_API_TOKEN": dashboard, "HALO_API_ADMIN_TOKEN": admin})
    output = capsys.readouterr().out
    assert dashboard not in output and admin not in output
    assert "HALO_API_ADMIN_TOKEN=[redacted]" in output


def comparison_evidence(arm, scenario, config, rep):
    """Synthetic evidence with the generator and sampler file formats."""
    arm.mkdir()
    rt = "game" if scenario == "S3B" else "call"
    names = ["start", "rate_down", "rate_up", "end"] if scenario == "S2X" else ["start", "load_on", "load_done", "end"]
    meta = {"scenario": scenario, "config": config, "rep": rep, "emulated": True,
            "client_exit_codes": dict.fromkeys(live_evidence.CLIENTS[scenario], 0),
            "events": [{"name": name, "t": index + 1000} for index, name in enumerate(names)]}

    def write(name, data):
        (arm / name).write_text(json.dumps(data))

    (arm / f"{rt}.csv").write_text("t,seq,owd_ms\n1001,1,2.3\n")
    write(f"{rt}.csv.json", {"sent_down": 1, "recv_down": 1})
    for name in ("bulk1", "bulk2") if scenario == "S3B" else ("bulk",):
        write(f"{name}.json", {"end": {"sum_received": {"bits_per_second": 50000}}})
    for dev in ("lan0", "wan0"):
        write(f"tc_{dev}_end.json", [{"kind": "cake", "tins": []}])
    write("modem_tc.jsonl", {"t": 1001, "qdisc": {"m-gw": {"kind": "bfifo"}}})
    if scenario == "S3B":
        for name in ("tv1", "tv2", "tv3"):
            (arm / f"{name}.csv").write_text("start_s,end_s,rung_mbps,bytes,complete,stall_s,buffer_s\n0,2,1.5,400,1,0,2\n")
            write(f"{name}.csv.json", {"received_bytes": [400]})
    if config == "C3":
        meta["controller_ready_at_collection"] = True
        write("flows.json", {"t": 1002, "flows": []})
        (arm / "nft_end.txt").write_text("table inet halo {\n}\n")
    write("meta.json", meta)
    return meta


@pytest.mark.parametrize(("scenario", "defect", "detail"), [
    ("S1", None, None),
    ("S2X", None, None),
    ("S3B", None, None),
    ("S1", "missing", "bulk.json"),
    ("S2X", "bad_client", "call client"),
    ("S3B", "invalid", "tc_lan0_end.json"),
    ("S1", "dead_controller", "controller not ready at collection"),
])
def test_dashboard_completion_checks_evidence_before_reporting(tmp_path, monkeypatch, isolated_rig,
                                                              scenario, defect, detail):
    monkeypatch.setattr(experiment_lab, "blocked_reason", lambda: None)
    request = experiment_lab.ExperimentRequest(scenario=scenario, dry_run=False, seed=3)
    lab = experiment_lab.ExperimentLab()
    calls = []

    def execute(command, *_):
        calls.append(command[2])
        if command[2] == "scenarios.run":
            arm = Path(command[-1])
            meta = comparison_evidence(arm, scenario, arm.name, request.seed)
            if arm.name == "C3":
                if defect == "missing":
                    (arm / "bulk.json").unlink()
                elif defect == "bad_client":
                    meta["client_exit_codes"]["call"] = 7
                elif defect == "invalid":
                    (arm / "tc_lan0_end.json").write_text("[]")
                elif defect == "dead_controller":
                    meta["controller_ready_at_collection"] = False
                (arm / "meta.json").write_text(json.dumps(meta))
        return 0, False, False, True

    # Replace only the privileged process, preserving real validation of files and statuses.
    monkeypatch.setattr(lab, "_execute", execute)
    lab.run(request, tmp_path)
    worker = lab.worker
    if worker is not None:
        worker.join(timeout=5)
    result = lab.status()
    if defect is None:
        assert result["state"] == "completed"
        assert calls == ["scenarios.run", "scenarios.quick"] * 2
    else:
        assert result["state"] == "evidence_failed"
        assert detail in result["failure_reason"]
        assert calls == ["scenarios.run", "scenarios.quick", "scenarios.run"]


def test_failed_client_is_recorded_by_the_workload_runner():
    meta = {}
    with subprocess.Popen([sys.executable, "-c", "raise SystemExit(7)"]) as client:
        with pytest.raises(live_evidence.EvidenceError, match="call client exited with status 7"):
            run.wait_clients({"call": client}, meta)
    assert meta["client_exit_codes"] == {"call": 7}


@pytest.mark.parametrize("tier", ["setup", "child"])
def test_teardown_is_attempted_and_verified_after_wait_timeout(monkeypatch, tier):
    setup = None
    child = Mock()
    child.poll.return_value = None
    child.wait.return_value = -9
    if tier == "setup":
        setup = Mock()
        setup.poll.return_value = None
        setup.wait.side_effect = [subprocess.TimeoutExpired("setup", 5), -9]
    else:
        child.wait.side_effect = subprocess.TimeoutExpired("child", 8)
    teardown = Mock()
    teardown.wait.return_value = 0
    start = Mock(return_value=teardown)
    verify = Mock(return_value=True)
    monkeypatch.setattr(run, "RIG_SETUP", setup)
    monkeypatch.setattr(run, "RIG_STARTED", True)
    monkeypatch.setattr(run, "procs", [child])
    monkeypatch.setattr(run, "run_rig", start)
    monkeypatch.setattr(lifecycle, "rig_is_clean", verify)
    with pytest.raises(run.CleanupFailed, match=f"wait for {'setup' if tier == 'setup' else 'rig child'}"):
        run.kill_all()
    start.assert_called_once_with("rig_down.sh")
    teardown.wait.assert_called_once_with(timeout=18)
    verify.assert_called_once()
    if setup is not None:
        setup.kill.assert_called_once()


def test_teardown_verification_io_error_still_persists_latch(tmp_path, monkeypatch, isolated_rig):
    lab = experiment_lab.ExperimentLab()
    monkeypatch.setattr(lifecycle, "rig_is_clean", Mock(side_effect=OSError("verification IO failed")))
    monkeypatch.setattr(lab, "_execute", Mock(return_value=(0, False, False, True)))
    lab._run(experiment_lab.ExperimentRequest(dry_run=False), tmp_path, 4, Mock())
    assert lifecycle.DIRTY.is_file()
    assert experiment_lab.ExperimentLab().status()["state"] == "cleanup_failed"
    assert lab.status()["failure_reason"] == "Could not verify namespace teardown: verification IO failed"


def test_recovery_publication_failure_preserves_previously_accepted_policy(live, monkeypatch, state_dir):
    monkeypatch.setattr(api.owner, "read", lambda: {"epoch": "current"})
    monkeypatch.setattr(api.owner, "heartbeat_age", lambda _: 0)
    Path(state_dir, "lkg.json").write_text('{"hash":"checkpoint"}')
    assert live.post("/v1/policy", headers=ADMIN, json={"rate_dl": 40}).status_code == 202
    before = Path(state_dir, "txn_request.json").read_bytes()
    monkeypatch.setattr(api.owner, "write_json", Mock(side_effect=OSError("disk error")))
    result = live.post("/v1/rollback", headers=ADMIN)
    assert result.status_code == 503 and result.json()["detail"] == "recovery_queue_write_failed"
    assert Path(state_dir, "txn_request.json").read_bytes() == before
    assert not Path(state_dir, "recovery_request.json").exists()


def test_lab_attempts_fallback_teardown_after_forced_group_shutdown(tmp_path, monkeypatch, isolated_rig):
    lab = experiment_lab.ExperimentLab()
    execute = Mock(side_effect=[(-9, False, True, True), (0, False, False, True)])
    lifecycle.MANIFEST.write_text("gw 7:91\n")
    monkeypatch.setattr(lab, "_execute", execute)
    lab._run(experiment_lab.ExperimentRequest(dry_run=False), tmp_path, 4, Mock())
    fallback = execute.call_args_list[1]
    assert fallback.args[0][0].endswith("/rig/rig_down.sh")
    assert fallback.kwargs["cleanup"] is True
    assert lifecycle.DIRTY.is_file()
    assert lab.status()["state"] == "cleanup_failed"


@pytest.mark.parametrize("later", [False, True])
def test_committed_recovery_record_handles_deferred_policy_unlink(live, monkeypatch, state_dir, later):
    monkeypatch.setattr(api.owner, "read", lambda: {"epoch": "current"})
    monkeypatch.setattr(api.owner, "heartbeat_age", lambda _: 0)
    checkpoint = {"hash": "checkpoint", "params": {"autorate": False, "promote_p": 0.9}}
    Path(state_dir, "lkg.json").write_text(json.dumps(checkpoint))
    path = Path(state_dir, "txn_request.json")
    assert live.post("/v1/policy", headers=ADMIN, json={"rate_dl": 40}).status_code == 202
    revision = api.owner.file_revision(path)
    with monkeypatch.context() as fault:
        fault.setattr(Path, "unlink", Mock(side_effect=PermissionError("deferred unlink")))
        assert live.post("/v1/rollback", headers=ADMIN).status_code == 202
    request = Path(state_dir, "recovery_request.json")
    assert json.loads(request.read_text())["supersedes_policy"] == revision
    if later:
        assert live.post("/v1/policy", headers=ADMIN, json={"rate_dl": 50}).status_code == 202
    instance = SimpleNamespace(enf=SimpleNamespace(lkg=checkpoint, rollback=Mock(return_value=(True, 0, checkpoint)),
                                                   rate={api.LAN: 20, api.WAN: 10}),
                               fsm="STEADY", event=Mock(),
                               est={"dl": SimpleNamespace(rate=50), "ul": SimpleNamespace(rate=30)})
    controller.Ctl.recover_from_dashboard(instance, request, time.time())
    assert not request.exists()
    if later:
        assert json.loads(path.read_text()) == {"rate_dl": 50.0}
    else:
        assert not path.exists()
    instance.enf.rollback.assert_called_once()
