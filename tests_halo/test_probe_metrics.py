"""Dashboard telemetry from existing probe replies and conntrack counters."""
import json
import threading
from collections import deque
from pathlib import Path
from types import SimpleNamespace

import pytest

from halo import controller, dashboard_metrics, enforcer, policy, probe_metrics, sentinel
from halo.estimator import DirEstimator, EstParams
from halo.probe_gov import ProbeGovernor
from halo.probe_metrics import MAX_OUTCOMES, ProbeMetrics


def test_nearest_rank_percentiles_and_window(tmp_path):
    stats = ProbeMetrics(tmp_path)
    stats.reply(39.9, 0, 900, 500, 400, 500, 400)
    for i in range(1, 101):
        stats.reply(40 + (i - 1) / 10, 0, 3 * i, i, 2 * i, i - 1, 2 * i - 2)
    latency = stats.snapshot(100)["latency"]

    assert latency["ul"] == {
        "owd_p50_ms": 50, "owd_p95_ms": 95, "owd_p99_ms": 99, "jitter_ms": 1,
        "excess_owd_p50_ms": 49, "excess_owd_p95_ms": 94, "excess_owd_p99_ms": 98,
    }
    assert latency["dl"]["owd_p99_ms"] == 198
    assert latency["dl"]["jitter_ms"] == 2
    assert latency["rtt_p99_ms"] == 297
    assert latency["excess_rtt_p99_ms"] == 294
    assert latency["rtt_jitter_ms"] == 3
    assert latency["loss_pct"] == 0
    expired = stats.snapshot(111)["latency"]
    assert expired["rtt_p50_ms"] is expired["ul"]["jitter_ms"] is expired["loss_pct"] is None


def test_out_of_order_replies_jitter_and_loss(tmp_path):
    stats = ProbeMetrics(tmp_path)
    stats.reply(95, 0, 50, 25, 25, 15, 5)
    stats.reply(92, 1, 200, 100, 100, 0, 0)
    stats.reply(90, 0, 30, 10, 20, 0, 0)
    stats.reply(96, 0, 1300, 300, 1000, 300, 1000)  # reply missed its 1 s deadline
    stats.timeout(97)
    stats.timeout(38.99)  # deadline falls just outside the window
    stats.reply(99.8, 1, 200, 100, 100, 0, 0)  # this send cohort is still open
    latency = stats.snapshot(100)["latency"]

    assert latency["rtt_jitter_ms"] == 10  # same-reflector deltas 20 and 0
    assert latency["ul"]["jitter_ms"] == 7.5
    assert latency["dl"]["jitter_ms"] == 2.5
    assert latency["rtt_p99_ms"] == 200
    assert latency["loss_pct"] == 40
    assert stats.snapshot(101)["latency"]["loss_pct"] == pytest.approx(100 / 3)


def test_rtt_fallback_and_bounded_history(tmp_path):
    stats = ProbeMetrics(tmp_path)
    for _ in range(MAX_OUTCOMES + 1):
        stats.reply(10, 0, 50, -2, 52, 0, 10)
        stats.timeout(12)
    assert len(stats.replies) == len(stats.timeouts) == MAX_OUTCOMES
    latency = stats.snapshot(12)["latency"]
    assert latency["ul"]["owd_p50_ms"] is latency["dl"]["owd_p50_ms"] is None
    assert latency["rtt_p50_ms"] == 50
    assert latency["excess_rtt_p50_ms"] == 10
    assert latency["rtt_jitter_ms"] == 0


def test_atomic_publication_and_rate_limit(tmp_path, monkeypatch):
    stats = ProbeMetrics(tmp_path)
    clock = SimpleNamespace(wall=100.0, steady=5.0)
    monkeypatch.setattr(probe_metrics, "time", SimpleNamespace(
        time=lambda: clock.wall, monotonic=lambda: clock.steady,
    ))
    stats.path.write_text('{"previous":true}')
    real_replace = probe_metrics.os.replace
    attempts = []

    def replace(src, dst):
        assert src.parent == dst.parent == tmp_path
        assert json.loads(dst.read_text()) == {"previous": True}
        attempts.append(json.loads(src.read_text()))
        if len(attempts) == 1:
            raise OSError("simulated rename failure")
        real_replace(src, dst)

    monkeypatch.setattr(probe_metrics.os, "replace", replace)
    stats.publish()
    assert json.loads(stats.path.read_text()) == {"previous": True}
    clock.wall += 5
    clock.steady += 0.9
    stats.publish()
    assert len(attempts) == 1
    clock.steady = 6.0
    stats.publish()
    assert json.loads(stats.path.read_text()) == attempts[-1]
    assert attempts[-1]["t"] == clock.wall
    assert not stats.tmp.exists()


@pytest.mark.parametrize("native", [False, True], ids=["python-replies", "native-replay"])
def test_stats_export_leaves_controller_rate_and_tin_decisions_identical(tmp_path, monkeypatch, native):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(probe_metrics, "time", SimpleNamespace(
        time=lambda: clock.now, monotonic=lambda: clock.now,
    ))

    def run(stats):
        ctl = controller.Ctl.__new__(controller.Ctl)
        ctl.probe_metrics = stats
        ctl.probes = deque(maxlen=4000)
        ctl.gov = ProbeGovernor(20, 2, 0.1, 0.25, t0=100)
        ctl.est = {"dl": DirEstimator(EstParams(r_min=2, r_max=38), rate=38),
                   "ul": DirEstimator(EstParams(r_min=0.5, r_max=9.5), rate=9.5, behind=False)}
        ctl.dev = {"dl": "lan0", "ul": "wan0"}
        ctl.lim = policy.Limits(r_min_dl=2, r_max_dl=40, r_min_ul=0.5, r_max_ul=10)
        ctl.last_action = {"dl": 0.0, "ul": 0.0}
        ctl.fsm, ctl.autorate, ctl.vid_on, ctl.voice_dl = "STEADY", True, False, 0.0
        rates, tins, events = [], [], []
        ctl.enf = SimpleNamespace(set_rate=lambda *args: rates.append((clock.now, *args)))
        ctl.event = lambda kind, **details: events.append((kind, details))

        def mark(now, draining, voice_budget=None):
            tins.append((now, draining))
            ctl.vid_on = draining
            return True

        ctl._set_drain = mark
        received = []
        ctl.sent = SimpleNamespace(ack_alert=lambda: 0, drain=lambda: received)
        for i in range(80):
            clock.now = now = 100 + i / 10
            congested = 10 <= i < 35
            up, down = 10, 110 if congested else 20
            if native:
                received[:] = [(sentinel.EV_PROBE, now, up, down, ri) for ri in (0, 1)]
                if i == 20:
                    received.append((sentinel.EV_LOST, now, 1001, 0, 2))
                ctl.sent_collect(now, {}, {}, calm=False)
            else:
                for ri in (0, 1):
                    ctl._probe_reply(ri, now, up, down, up + down)
            ctl._rate_step("dl", now, 12 if congested else 32)
            ctl._rate_step("ul", now, 4)
            if stats is not None:
                stats.publish()
        return rates, tins, events, ctl.est

    baseline = run(None)
    assert baseline[0] and baseline[1]
    assert any(kind == "rate" and event["why"] == "bloat_fast_down" for kind, event in baseline[2])
    assert run(ProbeMetrics(tmp_path)) == baseline
    data = json.loads((tmp_path / probe_metrics.PROBE_METRICS_FILE).read_text())["latency"]
    assert data["ul"]["owd_p95_ms"] == 10
    assert data["dl"]["owd_p99_ms"] == 110
    assert (data["loss_pct"] > 0) == native


def test_dashboard_receives_probe_values_and_conntrack_totals(fake_sh, state_dir, tmp_path, monkeypatch):
    state = Path(state_dir)
    stats = ProbeMetrics(state)
    now = 100.0
    clock = SimpleNamespace(time=lambda: now, monotonic=lambda: now)
    monkeypatch.setattr(probe_metrics, "time", clock)
    monkeypatch.setattr(dashboard_metrics, "time", clock)
    metrics = dashboard_metrics.DashboardMetrics(state, tmp_path, enforcer.Enforcer())
    assert metrics.snapshot()["latency"]["rtt_p95_ms"] is None

    now += 2
    stats.reply(now - 4, 0, 30, 10, 20, 0, 0)
    stats.reply(now - 2, 0, 36, 14, 22, 4, 2)
    stats.timeout(now - 3)
    stats.publish()
    ctl = controller.Ctl.__new__(controller.Ctl)
    ctl.a = SimpleNamespace(classifier="none")
    ctl.flock = threading.Lock()
    ctl.model = ctl.raw = None
    ctl.promote_p = 0.9
    ctl.enf = enforcer.Enforcer()
    ctl.est, ctl.lim = {}, policy.Limits()
    ctl._flows_json = (0.0, None)
    ctl.flows = {}
    for device, remote, port, rate, totals in (
        ("fd00::2", "fd00:9::2", 1, 2, (100, 800)),
        ("fd00::2", "fd00:9::2", 2, 0, (20, 200)),
        ("10.0.0.2", "10.9.0.2", 1, 1, None),
        ("10.0.0.3", "10.9.0.2", 1, None, None),
    ):
        key = ("tcp", device, port, remote, 443)
        ctl.flows[key] = {"proto": "tcp", "t0": now - 5, "seen": now, "cls": "other", "ovr": None,
                          "p": 0.0, "abstain": True, "stage": 0, "tin": 2, "tot": totals}
        if rate is not None:
            ctl.flows[key]["rate"] = (0, rate)
    ctl.classify(now)
    rows = json.loads((state / "flows.json").read_text())["flows"]
    rates = {(row["key"][1], row["key"][2]): row["rate_dn"] for row in rows}
    assert rates[("fd00::2", 2)] == 0
    assert rates[("10.0.0.3", 1)] is None
    data = metrics.snapshot()
    latency = data["latency"]
    assert latency["rtt_p95_ms"] == 36
    assert latency["rtt_jitter_ms"] == 6
    assert latency["loss_pct"] == pytest.approx(100 / 3)
    assert latency["ul"]["owd_p99_ms"] == 14
    assert latency["dl"]["jitter_ms"] == 2
    assert latency["dl"]["excess_owd_p50_ms"] == 0
    assert [device["download_bytes"] for device in data["devices"]] == [1000, None]
    assert [device["upload_bytes"] for device in data["devices"]] == [120, None]
    assert data["fairness"]["active_hosts"] == 2
    assert data["fairness"]["jain_index"] == pytest.approx(0.9)

    now += dashboard_metrics.PROBE_MAX_AGE_S + 1
    stale = metrics.snapshot()["latency"]
    assert stale["loss_pct"] is stale["rtt_p50_ms"] is stale["ul"]["jitter_ms"] is None
