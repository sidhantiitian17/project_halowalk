"""Live dashboard API and controller contracts with a fake kernel."""
import json
from pathlib import Path
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from halo import api, controller, experiment_lab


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
                               "enforcer_available": False}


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


def test_lab_comparison_uses_existing_runner_and_separate_outputs(tmp_path, monkeypatch):
    lab = experiment_lab.ExperimentLab()
    lab.current["state"] = "running"
    proc = Mock()
    proc.wait.return_value = 0
    spawn = Mock(return_value=proc)
    monkeypatch.setattr(experiment_lab.subprocess, "Popen", spawn)
    lock = Mock()
    request = experiment_lab.ExperimentRequest(scenario="S3B", seed=9, dry_run=False)
    lab._run(request, tmp_path, lock)
    commands = [call.args[0] for call in spawn.call_args_list]
    assert [command[1:7] for command in commands[::2]] == [
        ["-m", "scenarios.run", "S3B", "C1", "9", "--out-dir"],
        ["-m", "scenarios.run", "S3B", "C3", "9", "--out-dir"],
    ]
    assert [command[-1] for command in commands] == [str(tmp_path / arm) for arm in ("C1", "C1", "C3", "C3")]
    assert all(Path(command[1]).name == "quick.py" for command in commands[1::2])
    assert spawn.call_args_list[0].kwargs["env"]["HALO_STATE"] == str(tmp_path / "C1" / "state")
    assert lab.current["state"] == "completed"
    lock.close.assert_called_once()
