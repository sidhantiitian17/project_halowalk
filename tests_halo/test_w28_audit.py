import json
from types import SimpleNamespace

import pytest

from analysis import coverage_evidence
from halo import controller
from test_m6_enforcer import _ctl, _events


@pytest.mark.parametrize(("mac_timeout", "ip_timeout", "first_empty", "timeout_ok", "expired"), [
    ("15s", "15s", 15.04, True, True),
    ("16s", "15s", 15.04, False, True),
    ("15s", "14s", 15.04, False, True),
    ("15s", "", 15.04, False, True),
    ("15s", "15s", 16.08, True, False),
])
def test_lease_checks_installed_timeouts_separately_from_poll_timing(
    tmp_path, monkeypatch, mac_timeout, ip_timeout, first_empty, timeout_ok, expired,
):
    device, mac, grant = "10.0.0.10", "02:00:00:00:00:01", 108.0
    receipt = {"admitted": True, "enforcing": True, "device": device, "ips": [device],
               "lease_id": mac, "granted_at": grant, "expires_at": grant + 16}
    events = {"lease_granted": {"t": grant, "ttl": 16, "resp": json.dumps(receipt)},
              "lease_expired_in_kernel": {"t": grant + first_empty + 0.008, "after_grant_s": first_empty}}
    marks = {"start": 100.0, "lease_call_start": 110.0, "controller_killed": 117.0}
    run = SimpleNamespace(scn="S4", ev=events, t=marks.get, rt=lambda _: {"side": {"t0": 110.0}})
    plan = {"lease": {"call_launch_s": 10, "call_window_s": [1, 6], "max_launch_lateness_s": 1}}
    for name, key, timeout in (("intent_mac", mac, mac_timeout), ("intent_v4", device, ip_timeout)):
        entry = f"{key} timeout {timeout} expires 12s" if timeout else key
        (tmp_path / f"{name}_before_call.txt").write_text(
            f"set {name} {{ flags timeout; elements = {{ {entry} }} }}"
        )
        (tmp_path / f"{name}_expired.txt").write_text(f"set {name} {{ }}")
    monkeypatch.setattr(coverage_evidence, "_traffic", lambda *_: (device, None))
    monkeypatch.setattr(coverage_evidence.analyze, "rt_metrics", lambda *_: {"p99_ms": 20, "loss_load": 0})
    monkeypatch.setattr(coverage_evidence.analyze, "s4_metrics", lambda _: {"goodput_ok": True})

    row = coverage_evidence._lease(run, tmp_path, plan, {})
    assert row["kernel_timeout_ok"] is timeout_ok
    assert row["expired"] is expired
    assert all(row[key] for key in coverage_evidence.LEASE_CHECKS) is (timeout_ok and expired)


@pytest.mark.parametrize(("size_acts", "no_ctpoll"), [(False, None), (True, "1"), (True, "0")])
def test_controller_start_records_effective_diagnostics(tmp_path, fake_sh, state_dir, monkeypatch,
                                                        size_acts, no_ctpoll):
    monkeypatch.setattr(controller, "HEUR_SIZE_ACTS", size_acts)
    if no_ctpoll is None:
        monkeypatch.delenv("HALO_DEBUG_NO_CTPOLL", raising=False)
    else:
        monkeypatch.setenv("HALO_DEBUG_NO_CTPOLL", no_ctpoll)

    ctl = _ctl(tmp_path, fake_sh, state_dir)
    start = _events(ctl)[0]
    assert start["kind"] == "start"
    assert start["diagnostics"] == {"HALO_HEUR_SIZE_ACTS": size_acts,
                                    "HALO_DEBUG_NO_CTPOLL": no_ctpoll == "1"}
