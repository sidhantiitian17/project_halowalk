"""Live dashboard API and controller contracts with a fake kernel."""
import json
import subprocess
from pathlib import Path
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from halo import api, controller, experiment_status


ADMIN = {"Authorization": "Bearer test-admin"}
USER = {"Authorization": "Bearer test-user"}


@pytest.fixture
def live(state_dir, monkeypatch, fake_sh):
    monkeypatch.setattr(api.owner, "holds_lock", lambda record: record is not None)
    monkeypatch.setattr(api, "PRINCIPALS", {"test-admin": "admin", "test-user": "user"})
    monkeypatch.setattr(api, "ADMINS", {"admin"})
    monkeypatch.setattr(api, "OVR", str(Path(state_dir, "overrides.json")))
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
                               "heartbeat_status": "missing", "heartbeat_age_s": None, "fsm": None,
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


def publish_test_heartbeat(state_dir, fsm="STEADY"):
    started = time.time() - 1
    Path(state_dir, "owner.lock").write_text(json.dumps(
        {"epoch": "current", "pid": 1, "start_ticks": 1, "started": started}))
    Path(state_dir, "heartbeat").write_text(f"{time.time()} {fsm}")


def test_rollback_in_latched_safe_is_refused_before_publication(live, state_dir, monkeypatch, fake_sh):
    publish_test_heartbeat(state_dir, fsm="SAFE")
    Path(state_dir, "lkg.json").write_text('{"hash":"checkpoint"}')
    policy = Path(state_dir, "txn_request.json")
    policy.write_text('{"rate_dl":20}')
    monkeypatch.setattr(api, "poke_controller", Mock())

    state = live.get("/v1/state", headers=ADMIN).json()
    assert (state["fsm"], state["heartbeat_status"], state["lkg"]) == ("SAFE", "fresh", "checkpoint")
    assert live.post("/v1/rollback", headers=USER).status_code == 403
    response = live.post("/v1/rollback", headers=ADMIN)
    assert response.status_code == 409
    assert response.json() == {"detail": "controller_safe_restart_required"}
    assert not Path(state_dir, "recovery_request.json").exists()
    assert policy.read_text() == '{"rate_dl":20}'
    api.poke_controller.assert_not_called()

    # SAFE enforcement can still be reapplied by an administrator.
    assert live.post("/v1/safe-reset", headers=ADMIN).status_code == 202


@pytest.mark.parametrize("action", ["rollback", "safe-reset"])
def test_recovery_queue_is_consumed(live, state_dir, monkeypatch, action):
    path = Path(state_dir, "recovery_request.json")
    assert live.post(f"/v1/{action}", headers=ADMIN).status_code == 409
    assert not path.exists()
    publish_test_heartbeat(state_dir)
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


@pytest.mark.parametrize(("path", "status"), [
    ("rollback", 409), ("safe-reset", 409), ("experiments/run", 409), ("experiments/stop", 409),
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
        result = local.post(f"/v1/{path}", headers=separate, json={})
        assert result.status_code == status
        if path.startswith("experiments/"):
            assert result.json() == {"detail": "experiment_launch_disabled"}
        assert local.get("/v1/experiments/status", headers=separate).status_code == 401


def test_shared_credential_cannot_be_aliased_to_named_admin(live, monkeypatch):
    monkeypatch.setattr(api, "TOKEN", "test-admin")
    assert live.get("/v1/experiments/status", headers=ADMIN).json()["can_administer"] is False
    response = live.post("/v1/experiments/run", headers=ADMIN, json={})
    assert response.status_code == 403 and response.json()["detail"] == "admin_credential_required"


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


def test_recovery_publication_failure_preserves_previously_accepted_policy(live, monkeypatch, state_dir):
    publish_test_heartbeat(state_dir)
    Path(state_dir, "lkg.json").write_text('{"hash":"checkpoint"}')
    assert live.post("/v1/policy", headers=ADMIN, json={"rate_dl": 40}).status_code == 202
    before = Path(state_dir, "txn_request.json").read_bytes()
    monkeypatch.setattr(api.owner, "write_json", Mock(side_effect=OSError("disk error")))
    result = live.post("/v1/rollback", headers=ADMIN)
    assert result.status_code == 503 and result.json()["detail"] == "recovery_queue_write_failed"
    assert Path(state_dir, "txn_request.json").read_bytes() == before
    assert not Path(state_dir, "recovery_request.json").exists()


@pytest.mark.parametrize("later", [False, True])
def test_committed_recovery_record_handles_deferred_policy_unlink(live, monkeypatch, state_dir, later):
    publish_test_heartbeat(state_dir)
    checkpoint = {"hash": "checkpoint", "params": {"autorate": False, "promote_p": 0.9}}
    Path(state_dir, "lkg.json").write_text(json.dumps(checkpoint))
    path = Path(state_dir, "txn_request.json")
    assert live.post("/v1/policy", headers=ADMIN, json={"rate_dl": 40}).status_code == 202
    revision = api.owner.file_revision(path)
    assert live.post("/v1/rollback", headers=ADMIN).status_code == 202
    assert json.loads(path.read_text()) == {"rate_dl": 40.0}
    request = Path(state_dir, "recovery_request.json")
    assert json.loads(request.read_text())["supersedes_policy"] == revision
    if later:
        assert live.post("/v1/policy", headers=ADMIN, json={"rate_dl": 50}).status_code == 202
    instance = SimpleNamespace(enf=SimpleNamespace(lkg=checkpoint, rollback=Mock(return_value=(True, 0, checkpoint)),
                                                   rate={api.LAN: 20, api.WAN: 10}),
                               fsm="STEADY", event=Mock(),
                               est={"dl": SimpleNamespace(rate=50), "ul": SimpleNamespace(rate=30)})
    if not later:
        with monkeypatch.context() as fault:
            fault.setattr(controller.os, "unlink", Mock(side_effect=PermissionError("deferred unlink")))
            controller.Ctl.recover_from_dashboard(instance, request, time.time())
        assert request.exists() and path.exists()
        instance.enf.rollback.assert_not_called()
    controller.Ctl.recover_from_dashboard(instance, request, time.time())
    assert not request.exists()
    if later:
        assert json.loads(path.read_text()) == {"rate_dl": 50.0}
    else:
        assert not path.exists()
    instance.enf.rollback.assert_called_once()


@pytest.mark.parametrize(("path", "payload"), [
    ("run", {"dry_run": False, "scenario": "S1"}),
    ("run", {"dry_run": True, "scenario": "S2X"}),
    ("stop", {}),
])
def test_admin_cannot_launch_or_stop_an_experiment(live, monkeypatch, path, payload):
    popen = Mock(side_effect=AssertionError("Experiment endpoint tried to spawn a process"))
    monkeypatch.setattr(subprocess, "Popen", popen)
    reply = live.post(f"/v1/experiments/{path}", headers=ADMIN, json=payload)
    assert reply.status_code == 409
    assert reply.json() == {"detail": "experiment_launch_disabled"}
    popen.assert_not_called()


def test_experiment_status_reads_cli_namespace_identity(live, tmp_path, monkeypatch):
    manifest = tmp_path / "manifest"
    gateway = tmp_path / "gw"
    monkeypatch.setattr(experiment_status, "RIG_MANIFEST", manifest)
    monkeypatch.setattr(experiment_status, "GATEWAY_NAMESPACE", gateway)
    popen = Mock(side_effect=AssertionError("Experiment status tried to spawn a process"))
    monkeypatch.setattr(subprocess, "Popen", popen)
    endpoint = "/v1/experiments/status"

    assert live.get(endpoint, headers=USER).json() == {"state": "idle", "can_administer": False}
    gateway.touch()
    info = gateway.stat()
    manifest.write_text(f"sw 5:42\ngw {info.st_dev}:{info.st_ino}\n")
    assert live.get(endpoint, headers=USER).json()["state"] == "rig_active"
    manifest.write_text(f"gw {info.st_dev}:{info.st_ino + 1}\n")
    stale = manifest.read_bytes()
    assert live.get(endpoint, headers=USER).json()["state"] == "unavailable"
    assert manifest.read_bytes() == stale
    popen.assert_not_called()


def test_rollback_queued_before_safe_cannot_consume_policy(live, state_dir):
    publish_test_heartbeat(state_dir)
    checkpoint = {"hash": "checkpoint"}
    api.save(str(Path(state_dir, "lkg.json")), checkpoint)
    assert live.post("/v1/policy", headers=ADMIN, json={"rate_dl": 40}).status_code == 202
    policy = Path(state_dir, "txn_request.json")
    original = policy.read_bytes()
    assert live.post("/v1/rollback", headers=ADMIN).status_code == 202
    path = Path(state_dir, "recovery_request.json")
    instance = SimpleNamespace(fsm="SAFE", enf=SimpleNamespace(lkg=checkpoint, rollback=Mock()), event=Mock())
    controller.Ctl.recover_from_dashboard(instance, path, time.time())
    assert policy.read_bytes() == original and not path.exists()
    instance.enf.rollback.assert_not_called()
    instance.event.assert_called_once_with("recovery_rejected", why="checkpoint_unavailable_or_changed")
