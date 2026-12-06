"""M1–M12 thresholds and evidence rules from analyze.py, without plot generation."""

from collections import defaultdict
from fractions import Fraction
from math import comb, inf
from statistics import median

from . import analyze


def observations(rows, key):
    return [inf if row[key] == "never" else row[key] for row in rows if row.get(key) is not None]


def _display_number(value):
    if value == inf:
        return "+inf"
    if value == -inf:
        return "-inf"
    return value


def median_summary(values):
    """Exact equal-tailed (at least 95% coverage) sign-test interval for the median."""
    xs = sorted(values)
    n = len(xs)
    if not n:
        return {"n": 0, "median": None, "ci95": None}
    tail, k = 0, 0
    while k < n // 2:
        tail += comb(n, k)
        if Fraction(tail, 2 ** n) > Fraction(1, 40):
            break
        k += 1
    interval = (xs[k - 1], xs[n - k]) if k else (-inf, inf)
    return {"n": n, "median": _display_number(median(xs)),
            "ci95": list(map(_display_number, interval))}


def _all(verdicts):
    verdicts = list(verdicts)
    if False in verdicts:
        return False
    return True if verdicts and None not in verdicts else None


def _meets(values, predicate, aggregate=median):
    return bool(predicate(aggregate(values))) if values else None


def _m2(rows_for):
    # The registered M2 test is unpaired and Holm-adjusted across these
    # scenarios. The packet's exact paired results are reported independently.
    pvalues = {}
    for scenario, flow in (("S1", "call"), ("S1x32", "call"), ("S7", "call"), ("S5", "call"),
                           ("S2", "call"), ("S3", "game")):
        key = f"{flow}_added_p99_ms"
        a = observations(rows_for(scenario, "C3"), key)
        b = observations(rows_for(scenario, "C0"), key)
        if len(a) >= 2 and len(b) >= 2:
            _, pvalues[scenario] = analyze.Stats.mannwhitney(a, b)
    c3 = observations(rows_for("S1", "C3"), "call_added_p99_ms")
    c0 = observations(rows_for("S1", "C0"), "call_added_p99_ms")
    p = analyze.Stats.holm(pvalues).get("S1")
    valid = min(len(c3), len(c0)) >= analyze.MIN_REPS_TEST and p is not None
    passed = bool(median(c3) <= analyze.ADDED_THR and median(c3) < median(c0) and p < .05) if valid else None
    return passed, {"n_c3": len(c3), "n_c0": len(c0), "p_holm": p, "holm_m": len(pvalues)}


def _m9(rows_for):
    cells = {}
    for scenario, key in (("S1", "call_added_p99_ms"), ("S3", "game_added_p99_ms"),
                          ("S5", "call_added_p99_ms")):
        a = observations(rows_for(scenario, "C3"), key)
        b = observations(rows_for(scenario, "C4"), key)
        cell = {"C3": median_summary(a), "C4": median_summary(b)}
        if min(len(a), len(b)) >= analyze.MIN_REPS_TEST:
            _, lo, hi = analyze.Stats().boot_diff(a, b)
            cell["legacy_bootstrap_ci95"] = [lo, hi]
        cells[scenario] = cell
    intervals = [cell["legacy_bootstrap_ci95"] for cell in cells.values() if "legacy_bootstrap_ci95" in cell]
    outcome = "pending"
    if len(intervals) == len(cells):
        outcome = ("ML ships" if any(hi < 0 for _, hi in intervals) and all(lo <= 0 for lo, _ in intervals)
                   else "deterministic heuristic ships")
    return True if outcome != "pending" else None, {"outcome": outcome, "cells": cells}


def acceptance(root, groups, arms_by_scenario, input_paths):
    checks = []

    def rows_for(scenario, arm):
        return groups.get(scenario, {}).get(arm, ())

    def arms_for(scenario, default):
        return arms_by_scenario.get(scenario, default)

    def add(mid, scope, arm, passed, values=None, detail=None):
        checks.append({"id": f"M{mid}", "scope": scope, "arm": arm, "pass": passed,
                       "criterion": analyze.CRIT[mid], "summaries": {
                           key: median_summary(samples) for key, samples in (values or {}).items()
                       }, "detail": detail})

    fidelity = defaultdict(list)
    fields = ("rate_err_pct", "dev_p99_us", "mtu_time_us")
    for path in sorted((root / "fidelity").glob("fid_*.json")):
        if not path.is_file():
            continue
        input_paths.append(path)
        data = analyze.load_json(path)
        if isinstance(data, dict) and analyze.fnum(data.get("rate")) is not None:
            row = {key: analyze.fnum(data.get(key)) for key in fields}
            if None not in row.values():
                fidelity[float(data["rate"])].append(row)
    adopted = []
    for rate in sorted(set(fidelity) | {20, 50, 100}):
        values = {key: observations(fidelity[rate], key) for key in fields}
        err, dev, mtu = (values[key] for key in fields)
        passed = _all([_meets(err, lambda x: abs(x) <= analyze.FID_RATE_ERR),
                       _meets(dev, lambda x: x <= analyze.FID_DEV_P99_US)])
        strict = median(dev) <= median(mtu) if dev else None
        if rate in (20, 50, 100):
            adopted.append(passed)
        add(1, f"{rate:g} Mbit/s", None, passed, values, {"strict_pass": strict})
    add(1, "20, 50 and 100 Mbit/s", None, _all(adopted))

    passed, detail = _m2(rows_for)
    add(2, "S1 registered C3 vs C0", "C3", passed, detail=detail)
    for mid, scenario, threshold in ((2, "S1", analyze.ADDED_THR), (3, "S1x32", analyze.X32_THR)):
        key = "call_added_p99_ms"
        for arm in arms_for(scenario, ("C3",)):
            vals = observations(rows_for(scenario, arm), key)
            scope = "S1 absolute delay component" if mid == 2 else scenario
            add(mid, scope, arm, _meets(vals, lambda x: x <= threshold), {key: vals})

    for scenario in ("S2", "S2X"):
        for arm in arms_for(scenario, ("C3",)):
            limits = {"t_adapt_s": analyze.T_ADAPT_MAX, "recovery_s": analyze.RECOVERY_MAX,
                      "changes_per_min": analyze.CHANGES_MAX}
            vals = {key: observations(rows_for(scenario, arm), key) for key in limits}
            verdicts = [_meets(vals[key], lambda x: x <= limit) for key, limit in limits.items()]
            add(4, scenario, arm, _all(verdicts), vals)

    est_arms = sorted({arm for scn, arms in arms_by_scenario.items() if scn.startswith("EST") for arm in arms})
    for arm in est_arms or ["C3"]:
        rate_checks = []
        for rate in analyze.EST_RATES:
            vals = [value for scn in arms_by_scenario if scn.startswith("EST") and analyze.fnum(scn[3:]) == rate
                    for value in observations(rows_for(scn, arm), "est_error")]
            passed = _meets(vals, lambda x: x <= analyze.EST_ERR_MAX)
            rate_checks.append(passed)
            add(5, f"EST{rate}", arm, passed, {"est_error": vals})
        add(5, "10, 20, 50 and 100 Mbit/s", arm, _all(rate_checks))

    for arm in arms_for("S3", ("C3",)):
        rows = rows_for("S3", arm)
        delay = observations(rows, "game_added_p99_ms")
        jain = observations(rows, "tv_jain")
        add(6, "S3", arm, _all([_meets(delay, lambda x: x <= analyze.ADDED_THR),
                               _meets(jain, lambda x: x >= analyze.JAIN_MIN)]),
            {"game_added_p99_ms": delay, "tv_jain": jain})

    for arm in arms_for("S4", ("C3", "C4")):
        rows = rows_for("S4", arm)
        vals = {key: observations(rows, key) for key in
                ("s4_min_bulk_mbps", "s4_bulk_floor_mbps", "s4_expiry_s", "s4_ttl_s")}
        verdicts = [_all([row.get("s4_goodput_ok"), row.get("s4_expiry_ok")]) for row in rows]
        add(7, "S4", arm, _all(verdicts), vals,
            {"runs_checked": len(rows), "runs_passed": verdicts.count(True), "runs_failed": verdicts.count(False)})

    classifier = root / "classifier" / "eval.json"
    if classifier.is_file():
        input_paths.append(classifier)
    data = analyze.load_json(classifier)
    if not isinstance(data, dict):
        data = {}
    fields = ("ece_chosen", "macro_f1_no_ttl", "macro_f1_heuristic")
    ece, f1, baseline = (analyze.fnum(data.get(key)) for key in fields)
    passed = bool(ece <= analyze.ECE_MAX and f1 > baseline) if None not in (ece, f1, baseline) else None
    add(8, "Classifier evaluation", None, passed,
        {key: [value] if value is not None else [] for key, value in zip(fields, (ece, f1, baseline))})

    passed, detail = _m9(rows_for)
    add(9, "S1, S3 and S5 gate", "C4 vs C3", passed, detail=detail)

    for arm in arms_for("S5", ("C3",)):
        vals = observations(rows_for("S5", arm), "override_latency_s")
        add(10, "S5", arm, _meets(vals, lambda x: x <= analyze.OVR_MAX), {"override_latency_s": vals})

    for arm in arms_for("S6", ("C3",)):
        rows = rows_for("S6", arm)
        restore = observations(rows, "rollback_restore_s")
        safe = observations(rows, "watchdog_safe_s")
        verdicts = [_meets(restore, lambda x: x <= analyze.RB_MAX, max),
                    _meets(safe, lambda x: x <= analyze.SAFE_MAX, max)]
        if len(restore) < len(rows) or len(safe) < len(rows):
            verdicts.append(None)
        add(11, "S6", arm, _all(verdicts), {"rollback_restore_s": restore, "watchdog_safe_s": safe,
                                          "rollback_detect_s": observations(rows, "rollback_detect_s")})

    key = "cpu_pct_of_core"
    base = observations(rows_for("CPU", "C1"), key)
    for arm in arms_for("CPU", ("C3", "C4")):
        vals = observations(rows_for("CPU", arm), key)
        delta = median(vals) - median(base) if vals and base else None
        passed = bool(delta <= analyze.CPU_MAX) if delta is not None else None
        add(12, "CPU", arm, passed, {key: vals, "C1_cpu_pct_of_core": base},
            {"median_minus_C1": delta})
    return checks
