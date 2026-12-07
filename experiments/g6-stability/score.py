#!/usr/bin/env python3
"""POST-HOC scorer for G6L (scenarios/run.py G6L C3 REP): long-run stability under a stepped access capacity.
Read-only on run artifacts; not part of the pre-registered analysis.

  python3 experiments/g6-stability/score.py RUN_DIR [RUN_DIR ...] [--out results.json]

Files read: meta.json (events: `capacity_step` with index, down, up, t; `end`), ctl/events.jsonl (controller events),
watchdog_trip.json (copied from /run/halo by the scenario; exists only if the watchdog fenced the controller).
Rate events: kind == "rate", dir == "dl", fields old, new (Mbit/s; halo/controller.py event("rate", ...)). A change is
new != old. SAFE: kind == "safe_state" (halo/controller.py enter_safe), any `why`, or a watchdog_trip.json.

Profile (fixed): 10 phases of 120 s, down Mbit/s = 50 20 35 10 50 30 15 50 25 50, up = 0.2 x down.
Criteria (all of a, b, c required for overall PASS; missing or inconsistent data is a FAIL):
  a  no SAFE / watchdog entry: no safe_state event, no watchdog_trip.json.
  b  no oscillation: no 10 s window (closed, [s, s + 10]) holds >= 3 direction reversals of the download shaper rate
     (reversal = sign change between consecutive non-zero changes, timed at the later change). Windows whose start s
     lies in [step, step + 10) after any capacity step are ignored.
  c  per phase, steady part [step + 30 s, next step): median download shaper rate (the step function sampled at 1 Hz)
     within +-25 % of 0.9 x phase capacity, and download rate changes per minute <= 12. The last phase ends at
     its step + 120 s.
"""
import argparse, json, statistics, sys
from pathlib import Path

DOWN = (50, 20, 35, 10, 50, 30, 15, 50, 25, 50)
PHASE_S, SETTLE_S, IGNORE_S, WINDOW_S = 120.0, 30.0, 10.0, 10.0
TARGET_FRAC, TOL, MAX_CHANGES_PER_MIN, MIN_REVERSALS = 0.9, 0.25, 12.0, 3


def _json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def _events(path):
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return None
    out = []
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue                               # a truncated last line must not hide earlier data
        if isinstance(e, dict):
            out.append(e)
    return out


def rate_changes(events):
    """[(t, old, new)] for dl rate events with a change, time ordered"""
    rows = []
    for e in events:
        if e.get("kind") == "rate" and e.get("dir") == "dl":
            try:
                t, old, new = float(e["t"]), float(e["old"]), float(e["new"])
            except (KeyError, TypeError, ValueError):
                continue
            rows.append((t, old, new))
    rows.sort()
    return rows


def reversal_times(changes):
    prev, out = 0, []
    for t, old, new in changes:
        d = new - old
        if d == 0:
            continue
        sign = 1 if d > 0 else -1
        if prev and sign != prev:
            out.append(t)
        prev = sign
    return out


def oscillation_windows(reversals, step_ts):
    """window starts [lo, hi] (closed) with >= 3 reversals that are not inside an ignored [step, step + 10) interval"""
    bad = []
    k = MIN_REVERSALS
    for i in range(len(reversals) - k + 1):
        first, last = reversals[i], reversals[i + k - 1]
        if last - first > WINDOW_S:
            continue
        lo, hi = last - WINDOW_S, first               # window starts s with first >= s and last <= s + 10
        cands = [lo, hi] + [st + IGNORE_S for st in step_ts if lo <= st + IGNORE_S <= hi]
        for s in cands:
            if lo <= s <= hi and not any(st <= s < st + IGNORE_S for st in step_ts):
                bad.append((round(first, 3), round(last, 3)))
                break
    return bad


def rate_at(changes, t):
    value = None
    for ct, old, new in changes:
        if ct <= t:
            value = new
        else:
            if value is None:
                value = old
            break
    if value is None and changes:
        value = changes[0][1]
    return value


def score_phase(changes, idx, step_t, end_t):
    cap = DOWN[idx]
    lo = step_t + SETTLE_S
    target = TARGET_FRAC * cap
    r = {"phase": idx, "capacity_down": cap, "target": round(target, 3), "steady_from": lo, "steady_to": end_t,
         "median": None, "changes_per_min": None, "median_ok": False, "rate_ok": False}
    if not changes or end_t <= lo:
        return r
    samples = [rate_at(changes, lo + i) for i in range(int(end_t - lo))]
    samples = [v for v in samples if v is not None]
    if not samples:
        return r
    r["median"] = round(statistics.median(samples), 3)
    n = sum(1 for t, old, new in changes if new != old and lo <= t < end_t)
    r["changes_per_min"] = round(n / ((end_t - lo) / 60.0), 3)
    r["median_ok"] = abs(r["median"] - target) <= TOL * target
    r["rate_ok"] = r["changes_per_min"] <= MAX_CHANGES_PER_MIN
    return r


def score_run(run):
    run = Path(run)
    res = {"run": str(run), "errors": [], "a": {"pass": False}, "b": {"pass": False}, "c": {"pass": False, "phases": []},
           "overall": "FAIL"}
    meta = _json(run / "meta.json")
    events = _events(run / "ctl" / "events.jsonl")
    if not isinstance(meta, dict):
        res["errors"].append("meta.json missing or unreadable")
    if events is None:
        res["errors"].append("ctl/events.jsonl missing")
    if res["errors"]:
        return res
    steps = sorted((e for e in meta.get("events", []) if e.get("name") == "capacity_step"), key=lambda e: e.get("t", 0))
    got = [e.get("down") for e in steps]
    if got != list(DOWN) or any(abs(float(e.get("up", -1)) - 0.2 * float(e["down"])) > 1e-6 for e in steps):
        res["errors"].append("capacity_step events do not match the profile: %s" % got)
        return res
    step_ts = [float(e["t"]) for e in steps]
    ends = [e["t"] for e in meta["events"] if e.get("name") == "end"]
    end_t = step_ts[-1] + PHASE_S
    if not ends or float(ends[-1]) < end_t - 5:
        res["errors"].append("run ended before the last phase completed (no end event or too early)")
    changes = [c for c in rate_changes(events) if step_ts[0] <= c[0] < end_t]
    if not rate_changes(events):
        res["errors"].append("no dl rate events in ctl/events.jsonl")
    safe = [e for e in events if e.get("kind") == "safe_state"]
    trip = (run / "watchdog_trip.json").exists()
    res["a"] = {"safe_state_events": len(safe), "whys": sorted({str(e.get("why")) for e in safe}),
                "watchdog_trip": trip, "pass": not safe and not trip}
    osc = oscillation_windows(reversal_times(changes), step_ts)
    res["b"] = {"reversals": len(reversal_times(changes)), "bad_windows": osc, "pass": not osc}
    bounds = step_ts[1:] + [end_t]
    phases = [score_phase(rate_changes(events), i, step_ts[i], bounds[i]) for i in range(len(DOWN))]
    res["c"] = {"phases": phases, "pass": all(p["median_ok"] and p["rate_ok"] for p in phases)}
    ok = res["a"]["pass"] and res["b"]["pass"] and res["c"]["pass"] and not res["errors"]
    res["overall"] = "PASS" if ok else "FAIL"
    return res


def find_runs(paths):
    runs = []
    for p in map(Path, paths):
        runs.extend(sorted(m.parent for m in p.rglob("meta.json")) if not (p / "meta.json").exists() else [p])
    return runs


def line(r):
    ph = " ".join("%s:%s/%s(%s)" % (p["phase"], p["median"], p["target"], p["changes_per_min"]) for p in r["c"]["phases"])
    return "%s  a=%s b=%s c=%s -> %s%s  phases(median/target(chg/min)): %s" % (
        r["run"], *("PASS" if r[k]["pass"] else "FAIL" for k in "abc"), r["overall"],
        "  errors=%s" % r["errors"] if r["errors"] else "", ph or "n/a")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    results = [score_run(r) for r in find_runs(a.runs)]
    for r in results:
        print(line(r))
    print("overall: %d/%d runs PASS" % (sum(r["overall"] == "PASS" for r in results), len(results)))
    if a.out:
        Path(a.out).write_text(json.dumps(results, indent=1))
    return 0 if results else 1


if __name__ == "__main__":
    sys.exit(main())
