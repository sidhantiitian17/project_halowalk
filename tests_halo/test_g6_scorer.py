"""G6L long-run stability scorer on small synthetic artifacts (no namespaces, no real measurements)."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("g6l_score", ROOT / "experiments/g6-stability/score.py")
g6 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g6)

T0 = 1_000_000.0
DOWN = g6.DOWN


def targets():
    return [0.9 * d for d in DOWN]


def steady_events(rates=None, jitter=None):
    """one rate event at each step moving to 0.9 x capacity (plus the first one from 45 to 0.9 x 50)"""
    rates = rates or targets()
    ev, old = [], 47.0
    for i, r in enumerate(rates):
        ev.append({"kind": "rate", "dir": "dl", "old": old, "new": r, "t": T0 + 120 * i + 2})
        old = r
    return ev


def make_run(tmp, events, *, steps=None, end=True, safe=(), trip=False, name="r1", with_events=True, with_meta=True):
    d = Path(tmp) / name
    (d / "ctl").mkdir(parents=True)
    if with_meta:
        steps = DOWN if steps is None else steps
        ev = [{"name": "start", "t": T0 - 12}, {"name": "load_on", "t": T0}]
        ev += [{"name": "capacity_step", "index": i, "down": s, "up": round(0.2 * s, 3), "t": T0 + 120 * i}
               for i, s in enumerate(steps)]
        if end:
            ev.append({"name": "end", "t": T0 + 1200 + 3})
        (d / "meta.json").write_text(json.dumps({"events": ev}))
    if with_events:
        rows = list(events) + [{"kind": "safe_state", "why": w, "verified": True, "t": T0 + 50} for w in safe]
        (d / "ctl" / "events.jsonl").write_text("\n".join(json.dumps(e) for e in rows) + "\n")
    if trip:
        (d / "watchdog_trip.json").write_text("{}")
    return d


def test_clean_run_passes(tmp_path):
    r = g6.score_run(make_run(tmp_path, steady_events()))
    assert r["errors"] == [] and r["a"]["pass"] and r["b"]["pass"] and r["c"]["pass"]
    assert r["overall"] == "PASS"
    assert len(r["c"]["phases"]) == 10 and r["c"]["phases"][3]["median"] == 9.0
    assert "PASS" in g6.line(r)


def test_a_safe_state_or_watchdog_trip_fails(tmp_path):
    r = g6.score_run(make_run(tmp_path, steady_events(), safe=("tc_failed",)))
    assert not r["a"]["pass"] and r["a"]["whys"] == ["tc_failed"] and r["overall"] == "FAIL"
    r = g6.score_run(make_run(tmp_path, steady_events(), trip=True, name="r2"))
    assert not r["a"]["pass"] and r["a"]["watchdog_trip"] and r["overall"] == "FAIL"


def zigzag(t_start, n, gap, base=40.0, amp=2.0):
    """n alternating changes every gap seconds around base"""
    ev, old = [], base
    for i in range(n):
        new = base + amp if i % 2 == 0 else base
        ev.append({"kind": "rate", "dir": "dl", "old": old, "new": new, "t": t_start + i * gap})
        old = new
    return ev


def test_b_oscillation_fails_but_not_just_after_a_step(tmp_path):
    rates = targets()
    base = steady_events(rates)
    # 5 changes 2 s apart inside phase 0 steady part: 4 reversals within 8 s -> bad window
    osc = zigzag(T0 + 60, 5, 2.0, base=rates[0] - 1.0, amp=1.0)
    ev = sorted(base + osc, key=lambda e: e["t"])
    r = g6.score_run(make_run(tmp_path, ev))
    assert not r["b"]["pass"] and r["b"]["bad_windows"] and r["overall"] == "FAIL"
    # slow zig-zag (every 6 s): 3 reversals span 12 s > 10 s window -> no oscillation
    slow = sorted(base + zigzag(T0 + 60, 5, 6.0, base=rates[0] - 1.0, amp=1.0), key=lambda e: e["t"])
    r2 = g6.score_run(make_run(tmp_path, slow, name="r2"))
    assert r2["b"]["pass"]


def test_b_windows_starting_within_10s_after_step_are_ignored():
    steps = [T0 + 120 * i for i in range(10)]
    s1 = T0 + 120
    # every window holding all three starts in [step, step + 10): ignored
    assert g6.oscillation_windows([s1 + 9.0, s1 + 9.5, s1 + 10.0], steps) == []
    # a window may start just before the step (step - 7 .. step + 1 here) and is counted: literal reading of the rule
    assert g6.oscillation_windows([s1 + 1.0, s1 + 2.0, s1 + 3.0], steps)
    # a window starting after step + 10 is counted
    assert g6.oscillation_windows([s1 + 11.0, s1 + 12.0, s1 + 13.0], steps)
    # the window can start exactly at step + 10 and still hold all three
    assert g6.oscillation_windows([s1 + 10.0, s1 + 12.0, s1 + 14.0], steps)
    # span above 10 s never fits one window
    assert g6.oscillation_windows([s1 + 20.0, s1 + 25.0, s1 + 30.5], steps) == []


def test_reversal_definition_ignores_zero_changes():
    ch = [(1, 10, 12), (2, 12, 12), (3, 12, 14), (4, 14, 13), (5, 13, 15)]
    assert g6.reversal_times(ch) == [4, 5]


def test_c_median_out_of_band_fails(tmp_path):
    rates = targets()
    rates[3] = 0.9 * DOWN[3] * 1.3                                   # phase 3 (10 Mbit/s) stuck 30 % too high
    r = g6.score_run(make_run(tmp_path, steady_events(rates)))
    assert not r["c"]["pass"] and not r["c"]["phases"][3]["median_ok"] and r["overall"] == "FAIL"
    rates = targets()
    rates[1] = 0.9 * DOWN[1] * 1.2                                   # 20 % high is inside the band
    assert g6.score_run(make_run(tmp_path, steady_events(rates), name="r2"))["c"]["pass"]
    rates[1] = 0.9 * DOWN[1] * 0.7                                   # 30 % low fails
    assert not g6.score_run(make_run(tmp_path, steady_events(rates), name="r3"))["c"]["pass"]


def test_c_too_many_changes_per_minute_fails(tmp_path):
    rates = targets()
    base = steady_events(rates)
    # 25 same-direction changes in the 90 s steady part of phase 4 -> 16.7 / min (monotone: no reversals)
    t4 = T0 + 120 * 4 + 31
    ev, old = [], rates[4]
    for i in range(25):
        ev.append({"kind": "rate", "dir": "dl", "old": old, "new": old + 0.001, "t": t4 + i * 3.0})
        old += 0.001
    r = g6.score_run(make_run(tmp_path, sorted(base + ev, key=lambda e: e["t"])))
    assert r["b"]["pass"] and not r["c"]["phases"][4]["rate_ok"] and r["c"]["phases"][4]["changes_per_min"] > 12
    assert r["overall"] == "FAIL"


def test_c_phase_without_rate_data_fails(tmp_path):
    r = g6.score_run(make_run(tmp_path, []))
    assert r["overall"] == "FAIL" and any("no dl rate" in e for e in r["errors"])
    other = [{"kind": "rate", "dir": "ul", "old": 9, "new": 8, "t": T0 + 5}]      # only upload events
    assert g6.score_run(make_run(tmp_path, other, name="r2"))["overall"] == "FAIL"


def test_missing_or_inconsistent_artifacts_fail(tmp_path):
    ev = steady_events()
    assert g6.score_run(make_run(tmp_path, ev, with_events=False, name="a"))["overall"] == "FAIL"
    assert g6.score_run(make_run(tmp_path, ev, with_meta=False, name="b"))["overall"] == "FAIL"
    assert g6.score_run(make_run(tmp_path, ev, steps=DOWN[:6], name="c"))["overall"] == "FAIL"
    assert g6.score_run(make_run(tmp_path, ev, end=False, name="d"))["overall"] == "FAIL"
    assert g6.score_run(tmp_path / "nonexistent")["overall"] == "FAIL"


def test_cli_prints_and_writes_json(tmp_path, capsys):
    run = make_run(tmp_path / "raw", steady_events())
    out = tmp_path / "res.json"
    assert g6.main([str(tmp_path / "raw"), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "-> PASS" in text and "1/1 runs PASS" in text
    assert json.loads(out.read_text())[0]["run"] == str(run)
