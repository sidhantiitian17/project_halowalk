"""Offline checks for the modem sampler, controller timing and M4 decomposition."""
import csv
import json
from types import SimpleNamespace

import pytest

from analysis import analyze, m4_decompose
from halo import controller, enforcer
from halo.estimator import DirEstimator, EstParams
from halo.policy import Limits
from rig import sample_modem


QDISC = """qdisc htb 1: dev m-gw root refcnt 2 r2q 10
 Sent 1000000 bytes 688 pkt (dropped 0, overlimits 123 requeues 0)
 backlog 9000b 6p requeues 0
qdisc bfifo 10: dev m-gw parent 1:1 limit 1500000b
 Sent 1000000 bytes 688 pkt (dropped 4, overlimits 0 requeues 0)
 backlog 8700b 6p requeues 0
qdisc bfifo 10: dev m-isp parent 1:1 limit 1500000b
 Sent 2000 bytes 2 pkt (dropped 0, overlimits 0 requeues 0)
 backlog 0b 0p requeues 0
"""
CLASS = """class htb 1:1 root leaf 10: prio 0 rate 10Mbit ceil 10Mbit
 Sent 1000 bytes 1 pkt (dropped 0, overlimits 1 requeues 0)
 backlog 0b 0p requeues 0
"""


@pytest.mark.parametrize("variant", ["json", "empty", "text", "mixed", "wrong-shape"])
def test_modem_samples_fifo_and_keeps_first_bad_stdout(tmp_path, monkeypatch, variant):
    json_qdisc = json.dumps(sample_modem.parse_text(QDISC), indent=2)
    raw = {"json": json_qdisc, "empty": "\n", "text": QDISC, "mixed": json_qdisc + "\nqdisc junk\n",
           "wrong-shape": '{"error": "not a qdisc dump"}'}[variant]
    outputs = iter((raw, "bad second qdisc query"))
    calls = []

    def tc(cmd, **kwargs):
        calls.append(cmd)
        if "qdisc" in cmd:
            return next(outputs) if "-j" in cmd else QDISC
        if "-j" in cmd:
            return json.dumps(sample_modem.parse_text(CLASS)) if variant == "json" else "unsupported class JSON\n"
        return CLASS

    monkeypatch.setattr(sample_modem.subprocess, "check_output", tc)
    debug = tmp_path / "modem_tc_raw_debug.txt"
    row = sample_modem.sample(debug)
    fifo = row["qdisc"]["m-gw"]
    assert 0 < row["t"] <= row["t_end"]
    assert (fifo["backlog"], fifo["qlen"], fifo["drops"]) == (8700, 6, 4)
    assert row["class"]["m-isp"]["handle"] == "1:1"
    if variant == "json":
        assert not debug.exists()
        assert all("-j" in cmd for cmd in calls)
    else:
        assert ["tc", "-s", "qdisc", "show"] in calls
        assert ["tc", "-s", "class", "show", "dev", "m-gw"] in calls
        assert sample_modem.sample(debug)["qdisc"]["m-gw"] == fifo
        assert debug.read_text() == raw


def test_missing_htb_class_does_not_discard_fifo(monkeypatch):
    def tc(cmd, **kwargs):
        return json.dumps(sample_modem.parse_text(QDISC)) if "qdisc" in cmd else "[]"

    monkeypatch.setattr(sample_modem.subprocess, "check_output", tc)
    row = sample_modem.sample()
    assert row["qdisc"]["m-gw"]["backlog"] == 8700
    assert set(row["class_errors"]) == {"m-gw", "m-isp"}


def test_text_backlog_with_scaled_size():
    qdisc = sample_modem.parse_text(QDISC.replace("8700b", "8.5Kb"))[1]
    assert (qdisc["backlog"], qdisc["qlen"]) == (8704, 6)


@pytest.mark.parametrize("backend", ["tc", "rtnl", "fallback"])
def test_apply_timing_brackets_the_successful_rate_command(monkeypatch, state_dir, backend):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(enforcer, "time", SimpleNamespace(time=lambda: clock.now))
    monkeypatch.setattr(enforcer, "_fast_ok", lambda: backend != "tc")
    commands = []

    def rtnl(rates):
        commands.append(rates)
        clock.now += 0.125
        if backend == "fallback":
            raise OSError("no fast path")

    def sh(cmd):
        commands.append(cmd)
        clock.now += 0.25

    monkeypatch.setattr(enforcer, "rtnl_set_rates", rtnl)
    monkeypatch.setattr(enforcer, "sh", sh)
    enf = enforcer.Enforcer()
    timing = enf.set_rate(enforcer.LAN, 9.5)
    assert enf.rate[enforcer.LAN] == 9.5
    expected_start = 100.125 if backend == "fallback" else 100.0
    assert timing == {"apply_start_t": expected_start, "apply_end_t": clock.now,
                      "apply_s": clock.now - expected_start}
    tc_cmd = "tc qdisc change dev lan0 root cake bandwidth 9500kbit"
    expected = {"tc": [tc_cmd], "rtnl": [{"lan0": 9.5}], "fallback": [{"lan0": 9.5}, tc_cmd]}
    assert commands == expected[backend]


def test_rate_timing_preserves_rate_and_tin_decisions(monkeypatch, state_dir):
    clock = SimpleNamespace(now=0.0)
    fake_time = SimpleNamespace(time=lambda: clock.now)
    monkeypatch.setattr(controller, "time", fake_time)
    monkeypatch.setattr(enforcer, "time", fake_time)
    monkeypatch.setattr(enforcer, "_fast_ok", lambda: False)

    def replay(log_timing):
        commands, marks, events = [], [], []
        ctl = controller.Ctl.__new__(controller.Ctl)
        ctl.est = {"dl": DirEstimator(EstParams(r_min=2, r_max=38), rate=38)}
        ctl.dev, ctl.last_action = {"dl": "lan0"}, {"dl": 0.0}
        ctl.lim = Limits(r_min_dl=2, r_max_dl=40)
        ctl.fsm, ctl.autorate, ctl.vid_on = "STEADY", True, False
        ctl.enf = enforcer.Enforcer()
        ctl.event = lambda kind, **fields: events.append((kind, fields))

        def sh(cmd):
            commands.append(cmd)
            clock.now += 0.02

        def mark(now, draining, voice_budget=None):
            marks.append((now, draining, voice_budget))
            clock.now += 0.03
            if len(marks) == 1:  # retry the initial mark before applying the selected cut
                return False
            ctl.vid_on = draining
            return True

        ctl._set_drain = mark
        monkeypatch.setattr(enforcer, "sh", sh)
        real_set = ctl.enf.set_rate

        def old_set_rate(*args):
            real_set(*args)

        if not log_timing:  # pre-instrumentation return contract
            ctl.enf.set_rate = old_set_rate
        for i in range(80):
            clock.now = now = 100 + i / 10
            congested = 10 <= i < 35
            for reflector in (0, 1):
                ctl.est["dl"].on_probe(reflector, 110 if congested else 20, now)
            ctl._rate_step("dl", now, 12 if congested else 32)
        return commands, marks, ctl.est, ctl.last_action, ctl.fsm, events

    before, after = replay(False), replay(True)
    assert before[:-1] == after[:-1]
    # Captured by replaying the same trace against the pre-instrumentation controller. The first cut is
    # deep_drain_behind x 12 Mbit/s evidence: 7200 kbit since 2026-12-08 (was 3600 at deep drain 0.30).
    assert after[0] == [f"tc qdisc change dev lan0 root cake bandwidth {kbps}kbit"
                        for kbps in (7200, 8400, 10800)]
    assert after[1] == [(101.2, True, None), (101.3, True, None), (103.9, False, 2.7)]
    timing_keys = {"decision_t", "apply_start_t", "apply_end_t", "apply_s"}
    assert before[-1] == [(kind, {k: v for k, v in fields.items() if k not in timing_keys})
                          for kind, fields in after[-1]]
    cut = next(e for kind, e in after[-1] if kind == "rate" and e["why"] == "bloat_fast_down")
    assert cut["decision_t"] == after[1][0][0]
    assert cut["decision_t"] < cut["apply_start_t"] < cut["apply_end_t"]
    assert cut["apply_s"] == pytest.approx(0.02)


def test_decomposition_uses_measured_queue_and_frozen_m4(tmp_path):
    path = tmp_path / "S2X" / "C3" / "r501"
    (path / "ctl").mkdir(parents=True)
    metadata = {"events": [{"name": "start", "t": 10},
                           {"name": "rate_down", "t": 28, "apply_start_t": 27.98, "down": 10},
                           {"name": "rate_up", "t": 52, "down": 50},
                           {"name": "end", "t": 91}], "modem_buffer_bytes": 1500000}
    (path / "meta.json").write_text(json.dumps(metadata))
    with (path / "call.csv").open("w") as stream:
        writer = csv.writer(stream)
        writer.writerow(["t", "seq", "owd_ms"])
        for i in range(4200):
            t = 10 + i / 100
            writer.writerow([t, i, 60 if 28.05 <= t < 28.4 or 28.7 <= t < 28.83 else 10])
    (path / "ctl" / "telemetry.csv").write_text("t,r_dl,bloat_dl\n27.9,47.5,0\n28.2,47.5,1\n"
                                               "28.4,4,1\n28.6,9.5,0\n52.5,47.5,0\n90,47.5,0\n")
    events = [{"t": 28.39, "decision_t": 28.3, "apply_start_t": 28.35, "apply_end_t": 28.38,
               "kind": "rate", "dir": "dl", "old": 47.5, "new": 4},
              {"t": 28.6, "kind": "rate", "dir": "dl", "old": 4, "new": 9.5}]
    (path / "ctl" / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    samples = []
    for i in range(-1, 241):
        t = 28 + i / 10 - 0.015
        backlog = 2000 if i <= 0 else 450000 if i < 5 else 3000
        if i == 10:  # one missing sample invalidates the first attempted sustained clearance
            samples.append({"t": t, "error": "missed sample"})
            continue
        samples.append({"t": t, "qdisc": {"m-gw": {"backlog": backlog, "qlen": 3, "drops": 2}}})
    modem = path / "modem_tc.jsonl"
    modem.write_text("".join(json.dumps(s) + "\n" for s in samples))
    found, = m4_decompose.find_runs([tmp_path])
    row = m4_decompose.decompose(*found, {})
    assert row["scenario"] == "S2X" and row["rep"] == 501 and row["profile"] == "50→10"
    assert row["detection_s"] == pytest.approx(0.2)
    assert row["decision_s"] == pytest.approx(0.1)
    assert row["enforcement_s"] == pytest.approx(0.08)
    assert row["apply_s"] == pytest.approx(0.03)
    assert row["first_rate_in_band_s"] == pytest.approx(0.6)
    assert row["backlog_at_step_bytes"] == 2000
    assert row["backlog_after_step_bytes"] == row["backlog_at_detection_bytes"] == row["peak_backlog_bytes"] == 450000
    assert row["queue_recovery_s"] == pytest.approx(1.085)
    assert row["call_rebound_start_s"] == pytest.approx(0.7)
    assert row["call_recovery_s"] == pytest.approx(0.82)
    assert row["physical_model_bound_s"] == pytest.approx(0.56)
    assert row["t_adapt_s"] == analyze.s2_metrics(found[-1], {})["t_adapt_s"]

    modem.write_text('{"error":"old sampler failure"}\n')
    events[0] = {k: v for k, v in events[0].items() if k not in {"decision_t", "apply_start_t", "apply_end_t"}}
    (path / "ctl" / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    found, = m4_decompose.find_runs([tmp_path])
    old = m4_decompose.decompose(*found, {})
    assert old["t_adapt_s"] == row["t_adapt_s"]
    assert old["decision_s"] == pytest.approx(0.19)
    assert all(old.get(k) is None for k in ("enforcement_s", "queue_recovery_s", "physical_model_bound_s"))


def test_upstream_post_command_vote_is_visible_without_a_decision_latency(tmp_path):
    (tmp_path / "cake.log").write_text(
        "SHAPER; date; 10; tc qdisc change root dev lan0 cake bandwidth 47500Kbit\n"
        "SHAPER; date; 28.32; tc qdisc change root dev lan0 cake bandwidth 40000Kbit\n"
        "SUMMARY; date; 28.33; 0; 0; 3; 0; 0; 0; dl_high_bb; ul_low; 40000; 2000\n"
    )
    (tmp_path / "meta.json").write_text('{"cake_autorate":{"log_file":"cake.log"}}')
    run = m4_decompose.ArmRun(str(tmp_path), "S2", "C2U", 501)
    row = {"cap_new_mbps": 10}
    detect_for_bound = m4_decompose.controller_metrics(run, row, 28, 52)
    assert row["detection_s"] == pytest.approx(0.33)
    assert row["first_cut_s"] == pytest.approx(0.32)
    assert row["detection_source"] == "upstream SUMMARY post-command"
    assert row.get("decision_s") is detect_for_bound is None
