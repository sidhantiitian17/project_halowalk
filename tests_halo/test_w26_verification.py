import json
from pathlib import Path
from subprocess import TimeoutExpired
from types import SimpleNamespace

import pytest

from analysis import coverage_evidence
from halo import controller, dashboard_metrics, verifier
from test_m6_enforcer import _ctl, _events


@pytest.mark.parametrize(("empty_after_grant", "expected"), [
    (15.015, True), (15.063, True), (15.041, True), (15.034, True), (15.037, True), (15.014, True),
    (15.054, True), (15.020, True), (15.050, True), (15.042, True), (15.032, True), (15.069, True),
    (14.899, False), (16.101, False),
])
def test_lease_expiry_uses_kernel_timeout_and_api_deadline(tmp_path, monkeypatch, empty_after_grant, expected):
    device = "10.0.0.10"
    grant, ttl = 108.0, 16
    receipt = {"admitted": True, "enforcing": True, "device": device, "ips": [device],
               "lease_id": "lease-mac", "granted_at": grant, "expires_at": grant + ttl}
    events = {"lease_granted": {"t": grant, "ttl": ttl, "resp": json.dumps(receipt)},
              "lease_expired_in_kernel": {"t": grant + empty_after_grant + 0.008,
                                          "after_grant_s": empty_after_grant}}
    marks = {"start": 100.0, "lease_call_start": 110.0, "controller_killed": 117.0}
    run = SimpleNamespace(scn="S4", ev=events, t=marks.get, rt=lambda _: {"side": {"t0": 110.0}})
    plan = {"lease": {"call_launch_s": 10, "call_window_s": [1, 6], "max_launch_lateness_s": 1}}
    for name, key in (("intent_mac", "lease-mac"), ("intent_v4", device)):
        (tmp_path / f"{name}_before_call.txt").write_text(f"elements = {{ {key} }}")
        (tmp_path / f"{name}_expired.txt").write_text(f"set {name} {{ }}")
    monkeypatch.setattr(coverage_evidence, "_traffic", lambda *_: (device, None))
    monkeypatch.setattr(coverage_evidence.analyze, "rt_metrics", lambda *_: {"p99_ms": 20, "loss_load": 0})
    monkeypatch.setattr(coverage_evidence.analyze, "s4_metrics", lambda _: {
        "goodput_ok": True, "min_1s_mbps": 1.0, "thr": 0.95,
    })

    row = coverage_evidence._lease(run, tmp_path, plan, {})

    assert row["admitted"] is True
    assert row["expired"] is expected
    assert row["bulk_floor_ok"] is True


def test_shadow_timeout_kills_group_and_retains_checkpoint(tmp_path, fake_sh, state_dir, monkeypatch):
    ctl = _ctl(tmp_path, fake_sh, state_dir, shadow_timeout_s=0.25)
    checkpoint = Path(state_dir) / "lkg.json"
    previous = checkpoint.read_bytes()
    kills = []

    class StalledShadow:
        pid = 12345

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def communicate(self, timeout):
            assert 0 < timeout <= 0.25
            raise TimeoutExpired("unshare", timeout)

    def popen(command, *, start_new_session, **_):
        assert command[:4] == ["unshare", "-n", "sh", "-c"]
        assert start_new_session is True
        return StalledShadow()

    monkeypatch.setattr(controller, "subprocess", SimpleNamespace(
        Popen=popen, PIPE=-1, TimeoutExpired=TimeoutExpired,
    ))
    monkeypatch.setattr(controller, "threading", SimpleNamespace(
        Thread=lambda target, **_: SimpleNamespace(start=target),
    ))
    monkeypatch.setattr(controller.os, "killpg", lambda pid, sig: kills.append((pid, sig)))
    ctl.start_txn({"rate_dl": 60.0, "autorate": 0}, controller.time.time())
    ctl.finish_txn(controller.time.time())

    assert kills == [(StalledShadow.pid, controller.signal.SIGKILL)]
    assert ctl.txn is None and ctl.fsm == "STEADY"
    assert checkpoint.read_bytes() == previous
    assert ctl.enf.rates_now()[controller.LAN] == 95.0 and ctl.autorate == 1
    assert not fake_sh.matching(r"tc qdisc change")
    event = _events(ctl)[-1]
    assert event["kind"] == "rollback" and event["verdict"] == "INSUFFICIENT_EVIDENCE"
    assert event["why"] == "shadow_timeout"
    assert event["checkpoint_retained"] is True and event["rolled_back"] is False
    dashboard, = dashboard_metrics._events(Path(ctl.ev.name), controller.time.time() + 1)
    assert dashboard["why"] == "shadow_timeout" and dashboard["checkpoint_retained"] is True


@pytest.mark.parametrize("outcome", ["too_few_samples", "verifier_error", "measured_neutral"])
def test_explicit_policy_health_controls_checkpoint(tmp_path, fake_sh, state_dir, monkeypatch, outcome):
    ctl = _ctl(tmp_path, fake_sh, state_dir)
    checkpoint = Path(state_dir) / "lkg.json"
    previous = checkpoint.read_bytes()
    sample_count = 5 if outcome == "too_few_samples" else 8
    ctl.window = lambda *_: {"owd": [20.0] * sample_count, "loss": 0.0, "tput": 10.0}
    if outcome == "verifier_error":
        def fail(*_):
            raise RuntimeError("health calculation failed")

        monkeypatch.setattr(verifier, "verdict", fail)
    ctl.txn = {"stage": "SHADOW", "req": {"rate_dl": 60.0, "autorate": 0},
               "cand": {controller.LAN: 60.0, controller.WAN: 19.0}, "res": (True, "")}
    ctl.finish_txn(controller.time.time())
    assert ctl.txn["stage"] == "HEALTH"
    assert ctl.enf.rates_now()[controller.LAN] == 60.0 and ctl.autorate is False
    ctl.finish_txn(ctl.txn["t"] + ctl.a.health_s)

    assert ctl.txn is None and ctl.fsm == "STEADY"
    event = _events(ctl)[-1]
    if outcome == "measured_neutral":
        assert event["kind"] == "commit" and event["verdict"] == "NEUTRAL"
        assert json.loads(checkpoint.read_bytes())["rate"][controller.LAN] == 60.0
    else:
        assert checkpoint.read_bytes() == previous
        assert ctl.enf.rates_now()[controller.LAN] == 95.0 and ctl.autorate == 1
        assert event["kind"] == "rollback" and event["verdict"] == "INSUFFICIENT_EVIDENCE"
        assert event["why"] == outcome and event["verified"] is True and event["restored"] == "previous"
        dashboard, = dashboard_metrics._events(Path(ctl.ev.name), controller.time.time() + 1)
        assert dashboard["why"] == outcome and dashboard["rolled_back"] is True
