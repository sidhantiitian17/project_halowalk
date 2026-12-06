"""Regressions for W17 recovery telemetry and held-out evidence admission."""

from collections import deque
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from analysis import coverage_evidence, evidence_trace
from halo import controller, dashboard_metrics
from scenarios.matrix import job_lines, load_plan


REPO = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("outcome", "safe_ok", "restored"), [
    ("previous", False, "previous"),
    ("readback_failed", True, "SAFE"),
    ("exception", False, None),
])
def test_rollback_event_preserves_verified_recovery(outcome, safe_ok, restored, monkeypatch, tmp_path):
    monkeypatch.setattr(controller, "STATE_DIR", str(tmp_path))
    monkeypatch.setattr(controller, "boost_priority", lambda _: None)
    monkeypatch.setattr(controller, "restore_priority", lambda _: None)

    def rollback():
        if outcome == "exception":
            raise RuntimeError("restore failed")
        return outcome == "previous", 0, {"hash": "checkpoint"}

    rates = {controller.LAN: 19, controller.WAN: 3.8}
    ctl = SimpleNamespace(txn={"stage": "HEALTH", "bad": ["readback"], "pre": {},
                               "saved": (True, 0.9), "t": controller.time.time() - 0.01},
                          window=lambda *_: {}, enf=SimpleNamespace(rollback=rollback, rate=rates),
                          est={"dl": SimpleNamespace(), "ul": SimpleNamespace()}, rollbacks=deque())
    ctl.enter_safe = lambda _: setattr(ctl, "_safe_verified", safe_ok)
    path = tmp_path / "events.jsonl"
    with path.open("w") as ctl.ev:
        ctl.event = lambda kind, **details: controller.Ctl.event(ctl, kind, **details)
        controller.Ctl.finish_txn(ctl, controller.time.time())
    event, = dashboard_metrics._events(path, controller.time.time() + 1)
    assert event["rolled_back"] is (outcome == "previous")
    assert event["restored"] == restored
    assert event["verified"] is (restored is not None)
    assert event["detect_s"] >= 0 and 0 <= event["rollback_s"] <= event["recovery_s"]
    if restored:
        assert event["detected_at"] <= event["restored_at"] <= event["t"]
    else:
        assert event["restored_at"] is None


def test_jobs_include_interleaved_lease_control_and_missing_evidence_is_pending(tmp_path):
    plan = load_plan(REPO / "analysis/plans/cov_v1.json")
    jobs = list(job_lines(plan))
    assert "".join(jobs) == (REPO / "scenarios/cov_guest.jobs").read_text()
    for index, rep in enumerate(plan["reps"]):
        assert set(jobs[2 * index:2 * index + 2]) == {f"S4 C3 {rep}\n", f"S4N C3 {rep}\n"}
    report = coverage_evidence.score(tmp_path, REPO, lambda _: {})
    assert all(row["status"] == "missing" for row in report["runs"])
    assert report["m9"]["outcome"] is None
    assert evidence_trace.remediation_evidence(tmp_path, report)[0] == evidence_trace.PARTIAL


def test_ipv6_override_requires_observed_device_mark(tmp_path):
    def write_mark(value):
        entry = [{"elem": {"val": "fd00:0::10", "timeout": 120000}}, value]
        mapping = {"name": "dev6", "family": "inet", "table": "halo", "elem": [entry]}
        (tmp_path / "override_map.json").write_text(json.dumps({"nftables": [{"map": mapping}]}))

    write_mark(4)
    assert coverage_evidence._kernel_override(tmp_path, "fd00::10")
    assert not coverage_evidence._kernel_override(tmp_path, "fd00::11")
    write_mark(2)
    assert not coverage_evidence._kernel_override(tmp_path, "fd00::10")


def test_application_comparison_withholds_mismatched_block():
    reps = [801, 802, 803]
    control = {rep: {"metrics": {"endpoint": 5.0}, "block": {"seed": rep}} for rep in reps}
    active = {rep: {"metrics": {"endpoint": 1.0}, "block": {"seed": rep}} for rep in reps}
    assert coverage_evidence._paired(active, control, "endpoint", reps)["status"] == "improved"
    active[803]["block"]["seed"] = 804
    outcome = coverage_evidence._paired(active, control, "endpoint", reps)
    assert outcome == {"status": "pending", "pairs": [801, 802]}


def test_modern_s6_requires_verified_recovery_in_metrics(tmp_path):
    raw = tmp_path / "w17-cov/cb/results/raw/S6/C3/r801"
    (raw / "ctl").mkdir(parents=True)

    def write(name, value):
        (raw / name).write_text(json.dumps(value))

    request = {"rate_dl": 2}
    timeline = {"bad_policy": 10, "dashboard_metrics_captured": 14, "kill9": 20, "end": 30}
    write("meta.json", {"events": [dict(name=name, t=t, req=request) for name, t in timeline.items()]})
    rollback = {"kind": "rollback", "t": 12, "lkg": "checkpoint", "verdict": "REGRESSED",
                "ok": True, "rolled_back": True, "restored": "previous", "verified": True,
                "detected_at": 11.9, "restored_at": 12, "detect_s": 1.7, "rollback_s": 0.1, "recovery_s": 0.1}
    events = [
        {"kind": "start", "t": 1, "mode": {"health_s": 5, "safe_dl": 8, "safe_ul": 1.6}},
        {"kind": "txn_prepare", "t": 10.1, "req": request, "shadow_check": "ok", "lkg": "checkpoint"},
        {"kind": "txn_applied", "t": 10.2, "readback_mismatch": []},
        rollback,
    ]
    (raw / "ctl/events.jsonl").write_text("".join(json.dumps(event) + "\n" for event in events))
    write("safe.json", {"verified": True, "shapers_ok": True, "gate_closed": True, "epoch": "current",
                        "rate_dl": 8, "rate_ul": 1.6, "t": 21, "errors": []})
    write("watchdog_trip.json", {"verified": True, "fenced": True, "t_detect": 20.5,
                                "t_safe": 21.1, "errors": []})
    (raw / "nft_after_safe.txt").write_text("map gate { type mark : verdict; }")
    for tag, rates in (("after_rollback", [19, 3.8]), ("after_safe", [8, 1.6])):
        for dev, rate in zip(("lan0", "wan0"), rates):
            write(f"tc_{dev}_{tag}.json", [{"root": True, "kind": "cake", "options": {"bandwidth": rate * 125000}}])

    write("dashboard_metrics.json", {"sampled_at": 13, "events": [rollback]})
    assert evidence_trace._remediation_checks(raw, detailed=True) == set()
    write("dashboard_metrics.json", {"sampled_at": 13, "events": [dict(rollback, restored="SAFE")]})
    assert "complete in-run rollback receipt with verified restoration and timings" in (
        evidence_trace._remediation_checks(raw, detailed=True))
