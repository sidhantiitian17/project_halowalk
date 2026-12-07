#!/usr/bin/env python3
"""POST-HOC scorer for the S8 "sudden call" emulation runs (arms S8N, S8A, S8U, S8L; config C3).

NOT part of the pre-registered analysis. It reads completed run directories and never modifies analysis/analyze.py or
analysis/stats_core.py (read helpers are imported; the paired tests are stats_core's exact signed-rank functions).

  python3 -m analysis.s8_posthoc RUN_DIR [RUN_DIR ...] --out results.json [--md RESULTS.md]

RUN_DIR is a run directory (<raw>/<ARM>/C3/r<REP>/) or a raw/ directory (all runs below it are scored).

Per-run files read: meta.json (events, control_addresses), call.csv + call.csv.json (call one-way delay, sender t0),
bulk.json (iperf3 -J per-second intervals, reverse = download), ctl/events.jsonl (intent events written by the API and
by halo.autointent). Scenario geometry (scenarios/s8.py, run.py): 20 Mbit/s downlink, 8-flow bulk from 0 s, a 30 s call
on UDP/443 from about 10 s, optional intent request at call + 15 s.

Definitions (exact):
  call delay        call.csv one-way delay (ms) of downlink packets, analysis.analyze.rt_metrics definitions (p99 by
                    numpy percentile, RFC 3550 jitter as the mean of the running J over the window).
  call_first30      packets arriving in [t0, t0 + 30 s], t0 = call.csv.json "t0" (sender start).
  call_whole        analysis.analyze.windows_for default for these scenarios: [t0 + 1 s, last packet] (1 s socket warm-up
                    skipped). The call lasts 30 s, so first30 and whole differ only by that warm-up and the tail.
  call_pre / call_post  [t0, t0 + 15 s) and [t0 + 15 s, end]: before and after the S8U/S8L intent time.
  added_p99_ms      p99 minus the run's own minimum observed call delay (propagation floor). There is NO unloaded
                    window in S8 (bulk is running before the call), so the registered pre-median is undefined; this
                    floor is a post-hoc proxy, comparable across arms only.
  bulk goodput      iperf3 sum_received mean (Mbit/s) over the whole bulk test.
  min bulk share    minimum over the 1-s iperf intervals fully inside [t0, t0 + 30 s] of interval Mbit/s divided by the
                    20 Mbit/s downlink; also reported in Mbit/s (starvation check).
  wrongful leases   admitted lease events (event admit/adjust/renew) with source auto whose device differs from the
                    call device (meta control_addresses.device). Only the laptop runs a call, so any auto lease on
                    another device is wrongful. Arms other than S8A are expected to have 0.
  time to protection  first admitted lease event on the call device (ctl/events.jsonl, kind intent, event admit,
                    lease granted_at) minus t0. The API admits only after the enforcer has applied and verified the
                    lease, so granted_at is when the kernel lease took effect as far as these logs show; no kernel
                    set dump is taken in S8 runs and none is read. Runs with no lease report null (unprotected).
Paired tests: per rep d = arm - S8N (value quantized to 0.001 as stats_core.exact), exact Wilcoxon signed-rank
(stats_core.p_lower / p_upper: one-sided p for arm < S8N / arm > S8N), two-sided p = min(1, 2 min), Hodges-Lehmann
shift. Complete reps only (all of S8N and the arm present with a finite value). With N = 6 the smallest possible
one-sided p is 1/64.
"""
import argparse
import glob
import json
import math
import os
import re
import statistics
import subprocess
import sys
from fractions import Fraction

import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from analysis import analyze, stats_core as sc

ARMS = ("S8N", "S8A", "S8U", "S8L")
LINK_DL_MBPS = 20.0
CALL_DUR_S = 30.0
INTENT_DELAY_S = 15.0
LEASE_EVENTS = ("admit", "adjust", "renew")
METRICS = ("first30_added_p99_ms", "first30_p99_ms", "first30_jitter_ms", "whole_added_p99_ms", "whole_p99_ms",
           "whole_jitter_ms", "post_p99_ms", "bulk_goodput_mbps", "min_bulk_share", "time_to_protection_s")


def _window(rt, lo, hi, floor):
    t, owd = rt["t"], rt["owd"]
    sel = (t >= lo) & (t <= hi)
    n = int(sel.sum())
    out = {"n": n, "p99_ms": None, "jitter_ms": None, "added_p99_ms": None}
    if n < 20:
        return out
    m = analyze.rt_metrics(rt, None, (lo, hi))
    out["p99_ms"] = m.get("p99_ms")
    out["jitter_ms"] = m.get("jitter_ms")
    if out["p99_ms"] is not None:
        out["added_p99_ms"] = out["p99_ms"] - floor
    return out


def intent_events(run):
    return [e for e in run.ctl_events() if e.get("kind") == "intent"]


def lease_events(run):
    return [e for e in intent_events(run) if e.get("event") in LEASE_EVENTS and e.get("granted_at") is not None]


def score_run(path):
    path = os.path.normpath(path)
    rep_s, cfg, scn = (os.path.basename(path), os.path.basename(os.path.dirname(path)),
                       os.path.basename(os.path.dirname(os.path.dirname(path))))
    run = analyze.Run(path, scn, cfg, int(re.sub(r"\D", "", rep_s)))
    out = {"run": "%s/%s/%s" % (scn, cfg, rep_s), "arm": scn, "rep": run.rep, "complete": run.complete, "errors": []}
    rt = run.rt("call")
    if rt is None:
        out["errors"].append("no call.csv")
    else:
        t0 = analyze.fnum(rt["side"].get("t0")) or float(rt["t"][0])
        tend = float(rt["t"][-1])
        floor = float(np.min(rt["owd"]))
        out.update(call_t0=t0, call_floor_ms=floor, call_packets=int(len(rt["t"])))
        w1 = _window(rt, t0, t0 + CALL_DUR_S, floor)
        pre, load = analyze.windows_for(run, "call")
        ww = _window(rt, load[0], load[1], floor) if load else _window(rt, t0, tend, floor)
        wpost = _window(rt, t0 + INTENT_DELAY_S, tend, floor)
        wpre = _window(rt, t0, t0 + INTENT_DELAY_S, floor)
        out.update(first30_added_p99_ms=w1["added_p99_ms"], first30_p99_ms=w1["p99_ms"], first30_jitter_ms=w1["jitter_ms"],
                   whole_added_p99_ms=ww["added_p99_ms"], whole_p99_ms=ww["p99_ms"], whole_jitter_ms=ww["jitter_ms"],
                   pre_p99_ms=wpre["p99_ms"], post_p99_ms=wpost["p99_ms"], post_jitter_ms=wpost["jitter_ms"])
        loss = analyze.window_loss(rt, analyze.send_model(rt), t0, t0 + CALL_DUR_S - 0.2)
        out["first30_loss"] = analyze.fnum(loss)
        # bulk
        ip = run.iperf("bulk")
        if ip is None:
            out["errors"].append("no bulk.json intervals")
        else:
            out["bulk_goodput_mbps"] = ip["mean_mbps"]
            sel = (ip["ts"] >= t0) & (ip["te"] <= t0 + CALL_DUR_S + 0.5)
            if sel.any():
                mn = float(np.min(ip["mbps"][sel]))
                out["min_bulk_mbps"] = mn
                out["min_bulk_share"] = mn / LINK_DL_MBPS
            else:
                out["errors"].append("no bulk intervals inside the call window")
        # intent / protection
        dev = (run.meta.get("control_addresses") or {}).get("device")
        leases = lease_events(run)
        out["lease_events"] = len(leases)
        out["wrongful_auto_leases"] = sum(1 for e in leases if e.get("source") == "auto" and e.get("device") != dev)
        out["auto_leases_on_call_device"] = sum(1 for e in leases if e.get("source") == "auto" and e.get("device") == dev)
        mine = [e for e in leases if e.get("device") == dev]
        if mine:
            first = min(mine, key=lambda e: e["granted_at"])
            out["time_to_protection_s"] = float(first["granted_at"]) - t0
            out["first_lease_source"] = first.get("source")
        else:
            out["time_to_protection_s"] = None
            out["first_lease_source"] = None
        out["rejects"] = sum(1 for e in intent_events(run) if e.get("event") == "reject")
    return out


def find_runs(paths):
    found = []
    for p in paths:
        p = os.path.abspath(p)
        if os.path.exists(os.path.join(p, "meta.json")):
            found.append(p)
        else:
            found += sorted(glob.glob(os.path.join(p, "*", "*", "r[0-9]*")) + glob.glob(os.path.join(p, "*", "r[0-9]*")))
    return sorted(set(d for d in found if os.path.exists(os.path.join(d, "meta.json"))))


def _med(xs):
    xs = [x for x in xs if x is not None and math.isfinite(x)]
    return statistics.median(xs) if xs else None


def paired(runs, arm, metric, base="S8N"):
    """Seed-paired exact signed-rank comparison of arm against base over complete reps."""
    by = {a: {r["rep"]: r.get(metric) for r in runs if r["arm"] == a} for a in (arm, base)}
    reps = sorted(r for r in by[arm] if r in by[base])
    d, used = [], []
    for rep in reps:
        a, b = by[arm][rep], by[base][rep]
        if a is None or b is None or not (math.isfinite(a) and math.isfinite(b)):
            continue
        d.append(sc.exact(a) - sc.exact(b))
        used.append(rep)
    res = {"n_pairs": len(d), "reps": used}
    if not d:
        res.update(p_arm_lower=None, p_arm_higher=None, p_two_sided=None, hl_shift=None, median_diff=None)
        return res
    lo, hi = float(sc.p_lower(d)), float(sc.p_upper(d))
    res.update(p_arm_lower=lo, p_arm_higher=hi, p_two_sided=min(1.0, 2 * min(lo, hi)),
               hl_shift=float(sc.hodges_lehmann(d)), median_diff=float(statistics.median(d)),
               min_attainable_one_sided_p=float(Fraction(1, 2 ** len(d))))
    return res


def summarize(runs):
    arms = {}
    for a in ARMS:
        rs = [r for r in runs if r["arm"] == a]
        row = {"n_runs": len(rs), "reps": sorted(r["rep"] for r in rs)}
        for m in METRICS:
            row["median_" + m] = _med([r.get(m) for r in rs])
        row["wrongful_auto_leases_total"] = sum(r.get("wrongful_auto_leases") or 0 for r in rs)
        row["unprotected_runs"] = sum(1 for r in rs if r.get("time_to_protection_s") is None)
        row["median_min_bulk_mbps"] = _med([r.get("min_bulk_mbps") for r in rs])
        row["min_of_min_bulk_share"] = min([r["min_bulk_share"] for r in rs if r.get("min_bulk_share") is not None], default=None)
        arms[a] = row
    comps = {a: {m: paired(runs, a, m) for m in METRICS if m != "time_to_protection_s"}
             for a in ARMS if a != "S8N"}
    return arms, comps


def _f(x, nd=2):
    return "n/a" if x is None else ("%.*f" % (nd, x))


def markdown(res):
    arms, comps = res["arms"], res["paired_vs_S8N"]
    L = ["# S8 sudden-call: POST-HOC scorer output (emulation, not pre-registered)", "",
         "Runs scored: %d. Per-arm medians over reps; added p99 = p99 minus the run's own minimum call delay "
         "(no unloaded window exists in S8)." % len(res["runs"]), "",
         "| Arm | n | first-30 s added p99 ms | first-30 s p99 ms | first-30 s jitter ms | whole-call p99 ms | "
         "bulk goodput Mbit/s | min 1-s bulk share | wrongful auto-leases | unprotected runs | time to protection s |",
         "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for a in ARMS:
        r = arms[a]
        L.append("| %s | %d | %s | %s | %s | %s | %s | %s | %d | %d | %s |" % (
            a, r["n_runs"], _f(r["median_first30_added_p99_ms"]), _f(r["median_first30_p99_ms"]),
            _f(r["median_first30_jitter_ms"]), _f(r["median_whole_p99_ms"]), _f(r["median_bulk_goodput_mbps"]),
            _f(r["median_min_bulk_share"], 3), r["wrongful_auto_leases_total"], r["unprotected_runs"],
            _f(r["median_time_to_protection_s"])))
    L += ["", "## Paired comparisons vs S8N (seed-paired by rep, exact Wilcoxon signed-rank)", "",
          "d = arm - S8N. p(lower) is the one-sided exact p for arm < S8N; p(higher) for arm > S8N. "
          "Smallest attainable one-sided p is 1/2^N. Exploratory, no multiplicity correction.", "",
          "| Arm | metric | N | median d | HL shift | p(lower) | p(higher) | p(two-sided) |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for a, ms in comps.items():
        for m, c in ms.items():
            L.append("| %s | %s | %d | %s | %s | %s | %s | %s |" % (
                a, m, c["n_pairs"], _f(c["median_diff"], 3), _f(c["hl_shift"], 3), _f(c["p_arm_lower"], 4),
                _f(c["p_arm_higher"], 4), _f(c["p_two_sided"], 4)))
    return "\n".join(L) + "\n"


def revision():
    try:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip() or None
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--md", help="also write the markdown table here")
    a = ap.parse_args(argv)
    dirs = find_runs(a.runs)
    if not dirs:
        print("no run directories found", file=sys.stderr)
        return 2
    runs = [score_run(d) for d in dirs]
    arms, comps = summarize(runs)
    res = {"label": "POST-HOC exploratory (emulation); not pre-registered", "source_revision": revision(),
           "command": "python3 -m analysis.s8_posthoc " + " ".join(a.runs) + " --out " + a.out,
           "runs": runs, "arms": arms, "paired_vs_S8N": comps}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1, default=str)
    md = markdown(res)
    if a.md:
        with open(a.md, "w", encoding="utf-8") as f:
            f.write(md)
    print(md)
    bad = [r["run"] for r in runs if r["errors"] or not r["complete"]]
    if bad:
        print("INCOMPLETE/ERROR runs: " + ", ".join(bad), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
