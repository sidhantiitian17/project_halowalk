#!/usr/bin/env python3
"""Read S2/S2X run directories or trees of runs. Emit Markdown or CSV on stdout."""

import argparse
from collections import Counter, defaultdict
import csv
import json
import os
from pathlib import Path
import re
from statistics import median
import sys

if __package__:
    from . import analyze
    from .score_arms import ArmRun
else:
    import analyze
    from score_arms import ArmRun


SAMPLE_GAP_S = 0.15          # allow scheduling jitter within a 10 Hz sample interval
CALL_QUIET_S = 0.10
CALL_GAP_S = 0.03
STATIC = {"C0", "C1", "C1L"}
FIELDS = """
source run scenario config rep complete profile cap_old_mbps cap_new_mbps buffer_limit_bytes
step_command_s pre_median_ms detection_s detection_source vote_before_step first_cut_s first_cut_why
decision_s decision_clock enforcement_s apply_start_s apply_end_s apply_s first_rate_in_band_s
initial_call_last_high_s reopen_s reopen_why call_rebound_start_s call_rebound_last_high_s
call_rebound_peak_added_ms call_recovery_s low_phase_call_p99_added_ms
queue_samples queue_max_gap_s backlog_at_step_bytes backlog_at_step_packets drops_at_step
backlog_at_step_sample_s backlog_after_step_bytes backlog_after_step_sample_s
backlog_pre_command_bytes backlog_pre_command_sample_s
backlog_at_detection_bytes backlog_at_detection_sample_s backlog_after_detection_bytes backlog_after_detection_sample_s
peak_backlog_bytes peak_backlog_s drops_at_last_sample queue_threshold_bytes queue_recovery_s
backlog_before_reopen_bytes peak_backlog_after_reopen_bytes
physical_model_bound_s adapt_minus_model_s t_adapt_s t_adapt_note adapt_le_2s
rate_up_recovery_s changes_per_min
""".split()


def json_rows(path):
    if Path(path).is_file():
        with open(path, encoding="utf-8", errors="replace") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    yield row


def find_runs(roots):
    """Include diagnostic repetition numbers and flag aborted runs."""
    seen = set()
    for root in sorted({p.resolve() for p in roots}):
        files = [root / "meta.json"] if (root / "meta.json").is_file() else sorted(root.rglob("meta.json"))
        for path in files:
            run_dir = path.parent
            if len(run_dir.parts) < 4:
                continue
            scenario, config, rep = run_dir.parts[-3:]
            if scenario not in {"S2", "S2X"} or not re.fullmatch(r"r\d+", rep):
                continue
            # Reuse the existing S2X normalization and C2U SUMMARY reader.
            run = ArmRun(str(run_dir), "S2", config, int(rep[1:]))
            identity = (scenario, config, rep, run.t("start")) if run.t("start") else run_dir
            if identity in seen:
                continue
            seen.add(identity)
            yield run_dir.parents[2], scenario, rep, run


def upstream_diagnostics(run):
    log = run.meta.get("cake_autorate", {}).get("log_file")
    if not log or Path(log).name != log:
        return None, []
    votes, changes = [], []
    for filename in (log + ".old", log):
        path = Path(run.f(filename))
        if not path.is_file():
            continue
        with path.open(errors="replace") as stream:
            for line in stream:
                fields = line.strip().split(";")
                if fields[0] == "SUMMARY" and len(fields) == 13:
                    t = analyze.fnum(fields[2])
                    if t is not None and fields[9].strip().startswith("dl_"):
                        votes.append((t, fields[9].strip().endswith("_bb")))
                elif fields[0] == "SHAPER" and len(fields) == 4:
                    t = analyze.fnum(fields[2])
                    m = re.fullmatch(r"\s*tc qdisc change root dev lan0 cake bandwidth (\d+)Kbit", fields[3])
                    if t is not None and m:
                        changes.append((t, int(m[1]) / 1000))
    rates = sorted(set(changes))
    events = [dict(t=t, old=old, new=new, why="upstream SHAPER")
              for (_, old), (t, new) in zip(rates, rates[1:])]
    return analyze.np.asarray(sorted(set(votes))).T if votes else None, events


def controller_metrics(run, row, t0, t1):
    tel = run.telemetry()
    ctl_events = run.ctl_events()
    ts, rs, _ = analyze.step_series(tel, ctl_events)
    if ts is not None and run.cfg not in STATIC:
        target = 0.95 * row["cap_new_mbps"]
        if abs(analyze.value_at(ts, rs, t0) - target) <= 0.10 * target:
            row["first_rate_in_band_s"] = 0.0
        else:
            within = ts[(ts >= t0) & (ts < t1) & (abs(rs - target) <= 0.10 * target)]
            if within.size:
                row["first_rate_in_band_s"] = float(within.min() - t0)
    votes = None
    if run.cfg == "C2U":
        votes, events = upstream_diagnostics(run)
        source = "upstream SUMMARY post-command"
    else:
        events = [e for e in ctl_events if e.get("kind") == "rate" and e.get("dir") == "dl"]
        source = "bloat_dl telemetry"
        if tel is not None and "bloat_dl" in tel:
            votes = tel["t"], tel["bloat_dl"]
    detect = None
    if votes is not None:
        t, bloat = votes
        before = t[(t < t0) & (t >= t0 - 0.4)]
        if before.size:
            row["vote_before_step"] = bool(analyze.value_at(t, bloat, t0 - 1e-6) >= 1)
        candidates = t[(t >= t0) & (t < t1) & (bloat >= 1)]
        if candidates.size:
            detect = float(candidates.min())
            row.update(detection_s=detect - t0, detection_source=source)
    changes = []
    for e in events:
        decision = analyze.fnum(e.get("decision_t"))
        logged = analyze.fnum(e.get("t"))
        t = logged if decision is None else decision
        old, new = analyze.fnum(e.get("old")), analyze.fnum(e.get("new"))
        if t is not None and t0 <= t < t1 and old is not None and new is not None and old != new:
            changes.append((t, old, new, e))
    changes.sort(key=lambda change: change[0])
    for i, (t, old, new, e) in enumerate(changes):
        if new >= old:
            continue
        row.update(first_cut_s=t - t0, first_cut_why=e.get("why"),
                   decision_clock=("decision_t" if e.get("decision_t") is not None else
                                   "upstream pre-command log" if run.cfg == "C2U" else "legacy post-apply log"))
        if detect is not None and (run.cfg != "C2U" or detect <= t):
            row["decision_s"] = t - detect
        start, end = (analyze.fnum(e.get(k)) for k in ("apply_start_t", "apply_end_t"))
        if start is not None and end is not None and t <= start <= end:
            row.update(enforcement_s=end - t, apply_start_s=start - t0, apply_end_s=end - t0, apply_s=end - start)
        first_up = next((e for _, old, new, e in changes[i + 1:] if new > old), None)
        if first_up:
            reopen = analyze.fnum(first_up.get("apply_end_t"))
            if reopen is None:
                reopen = analyze.fnum(first_up.get("t"))
            row.update(reopen_s=reopen - t0, reopen_why=first_up.get("why"))
        break
    # Upstream SUMMARY follows the command in a cut tick, so that observation
    # cannot establish the queue the controller inherited before the cut.
    if run.cfg == "C2U" and row.get("decision_s") is None:
        return None
    return detect


def call_metrics(run, row, t0, t1, base):
    rt = run.rt("call")
    if rt is None or base is None:
        return
    # Use the packet arrival clock and the same baseline/threshold as s2_metrics.
    sel = (rt["t"] >= t0) & (rt["t"] < t1)
    times, added = rt["t"][sel] - t0, rt["owd"][sel] - base
    if not times.size:
        return
    high = added > analyze.ADDED_THR
    if times[0] <= SAMPLE_GAP_S and t1 - t0 - times[-1] <= SAMPLE_GAP_S:
        row["call_recovery_s"] = float(times[high][-1]) if high.any() else 0.0

    # A renewed excursion needs at least 100 ms of clean arrivals after the first high episode.
    episodes = []
    start = last = peak = clean = prev = None
    for t, delay, over in zip(times, added, high):
        if over:
            if start is None:
                start, peak = t, delay
            last, peak, clean = t, max(peak, delay), None
        elif start is not None:
            if clean is None or t - prev > CALL_GAP_S:
                clean = t
            if t - clean >= CALL_QUIET_S:
                episodes.append((start, last, peak))
                start = None
        prev = t
    if start is not None:
        episodes.append((start, last, peak))
    if episodes:
        row["initial_call_last_high_s"] = float(episodes[0][1])
    if row.get("reopen_s") is not None:
        for start, last, peak in episodes[1:]:
            if start >= row["reopen_s"]:
                row.update(call_rebound_start_s=float(start), call_rebound_last_high_s=float(last),
                           call_rebound_peak_added_ms=float(peak))
                break


def modem_ticks(run):
    ticks = []
    for row in json_rows(run.f("modem_tc.jsonl")):
        t = analyze.fnum(row.get("t"))
        end = analyze.fnum(row.get("t_end", t))
        qdiscs = row.get("qdisc")
        fifo = qdiscs.get("m-gw") if isinstance(qdiscs, dict) else None
        if (t is None or end is None or not 0 <= end - t <= SAMPLE_GAP_S
                or not isinstance(fifo, dict) or fifo.get("handle", "10:") != "10:"
                or fifo.get("kind", "bfifo") != "bfifo"):
            continue
        counters = [analyze.fnum(fifo.get(k)) for k in ("backlog", "qlen", "drops")]
        if all(x is not None and x >= 0 and x.is_integer() for x in counters):
            ticks.append((t, end, *map(int, counters)))
    return sorted(ticks)


def sample_before(ticks, when):
    return max((tick for tick in ticks if 0 <= when - tick[0] <= SAMPLE_GAP_S and tick[1] <= when),
               key=lambda tick: tick[1], default=None)


def sample_after(ticks, when):
    return next((tick for tick in ticks if when <= tick[0] and tick[1] - when <= SAMPLE_GAP_S), None)


def sample_offset(tick, t0):
    return (tick[0] + tick[1]) / 2 - t0


def queue_metrics(run, row, t0, t1, detect, cap):
    ticks = modem_ticks(run)
    before = sample_before(ticks, t0)
    after = sample_after(ticks, t0)
    if before:
        row.update(backlog_at_step_bytes=before[2], backlog_at_step_packets=before[3], drops_at_step=before[4],
                   backlog_at_step_sample_s=sample_offset(before, t0))
    if after:
        row.update(backlog_after_step_bytes=after[2], backlog_after_step_sample_s=sample_offset(after, t0))
    if row.get("step_command_s") is not None:
        pre_cmd = sample_before(ticks, t0 - row["step_command_s"])
        if pre_cmd:
            row.update(backlog_pre_command_bytes=pre_cmd[2], backlog_pre_command_sample_s=sample_offset(pre_cmd, t0))

    bytes_per_s = cap * 1e6 / 8
    threshold = bytes_per_s * analyze.ADDED_THR / 1000
    row["queue_threshold_bytes"] = threshold
    low = [((t + end) / 2, backlog, drops) for t, end, backlog, _, drops in ticks if t >= t0 and end < t1]
    row["queue_samples"] = len(low)
    if low:
        peak_t, peak, _ = max(low, key=lambda tick: tick[1])
        times = [t0, *(t for t, _, _ in low), t1]
        row.update(peak_backlog_bytes=peak, peak_backlog_s=peak_t - t0, drops_at_last_sample=low[-1][2],
                   queue_max_gap_s=max(t - prev for prev, t in zip(times, times[1:])))
        start = None
        prev = t0
        for t, backlog, _ in low:
            if t - prev > SAMPLE_GAP_S or backlog >= threshold:
                start = None
            if backlog < threshold:
                if start is None:
                    start = t
                if t - start >= analyze.SUSTAIN_S:
                    row["queue_recovery_s"] = start - t0
                    break
            prev = t

    if row.get("reopen_s") is not None:
        reopen = t0 + row["reopen_s"]
        prior = sample_before(ticks, reopen)
        if prior:
            row["backlog_before_reopen_bytes"] = prior[2]
        row["peak_backlog_after_reopen_bytes"] = max(
            (b for t, b, _ in low if reopen <= t <= reopen + 1.0), default=None
        )

    # Optimistic full-drain model given observed detection, measured inherited bytes and zero new inflow.
    if detect is None:
        return
    after_detection = sample_after(ticks, detect)
    if after_detection:
        row.update(backlog_after_detection_bytes=after_detection[2],
                   backlog_after_detection_sample_s=sample_offset(after_detection, t0))
    inherited = sample_before(ticks, detect)
    if inherited:
        bound = detect - t0 + max(0, inherited[2]) / bytes_per_s
        row.update(backlog_at_detection_bytes=inherited[2], backlog_at_detection_sample_s=sample_offset(inherited, t0),
                   physical_model_bound_s=bound)
        if row.get("t_adapt_s") is not None:
            row["adapt_minus_model_s"] = row["t_adapt_s"] - bound


def decompose(source, scenario, rep, run, harness):
    down, up = (run.ev.get(step, {}) for step in ("rate_down", "rate_up"))
    t0, t1 = analyze.fnum(down.get("t")), analyze.fnum(up.get("t"))
    high, low = analyze.fnum(up.get("down") or run.meta.get("down")), analyze.fnum(down.get("down"))
    profile = f"{high:g}→{low:g}" if high is not None and low is not None else "unavailable"
    row = dict(source=os.path.relpath(source), run=f"{scenario}/{run.cfg}/{rep}", scenario=scenario,
               config=run.cfg, rep=run.rep, complete=run.complete, profile=profile, cap_old_mbps=high,
               cap_new_mbps=low, buffer_limit_bytes=run.meta.get("modem_buffer_bytes"))
    if t0 is None or t1 is None or t1 <= t0 or low is None or low <= 0:
        return row
    start = analyze.fnum(down.get("apply_start_t"))
    if start is not None and start <= t0:
        row["step_command_s"] = t0 - start
    # Keep aborted bundles visible as diagnostics without giving them a frozen outcome.
    if run.complete:
        score = analyze.s2_metrics(run, harness) or {}
        adapt = score.get("t_adapt_s")
        row.update(t_adapt_s=adapt, t_adapt_note=score.get("t_adapt_note"),
                   rate_up_recovery_s=score.get("recovery_s"), changes_per_min=score.get("changes_per_min"))
        if adapt is not None:
            row["adapt_le_2s"] = adapt <= analyze.T_ADAPT_MAX
        elif run.cfg not in STATIC and score.get("t_adapt_note") == "not reached before rate_up":
            row["adapt_le_2s"] = False
    base = analyze.fnum((analyze.call_metrics(run, "call", harness) or {}).get("pre_median_ms"))
    row["pre_median_ms"] = base
    if base is not None:
        rt = run.rt("call")
        low_owd = rt["owd"][(rt["t"] >= t0) & (rt["t"] <= t1)]
        if low_owd.size > 20:
            row["low_phase_call_p99_added_ms"] = float(analyze.np.percentile(low_owd, 99) - base)
    detect = controller_metrics(run, row, t0, t1)
    call_metrics(run, row, t0, t1, base)
    queue_metrics(run, row, t0, t1, detect, low)
    return row


SUMMARY = """
detection_s first_cut_s decision_s enforcement_s first_rate_in_band_s backlog_at_step_bytes peak_backlog_bytes queue_recovery_s
call_recovery_s reopen_s call_rebound_start_s t_adapt_s physical_model_bound_s adapt_minus_model_s
""".split()


def display(value):
    if value is None:
        return "unavailable"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return f"{value:.4f}" if isinstance(value, float) else str(value)


def write_csv(rows, fields, stream):
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows({field: display(row.get(field)) for field in fields} for row in rows)


def profile_rows(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["source"], row["profile"], row["config"]].append(row)
    for (source, profile, config), runs in sorted(groups.items()):
        complete = [r for r in runs if r["complete"]]
        target = Counter(r.get("adapt_le_2s") for r in complete)
        summary = dict(source=source, profile=profile, config=config, runs=len(runs), complete=len(complete),
                       adapt_le_2s=target[True], adapt_over_or_unreached=target[False], adapt_unavailable=target[None])
        for key in SUMMARY:
            values = [r[key] for r in complete if r.get(key) is not None]
            summary[key + "_n"] = len(values)
            if values:
                for stat in (min, median, max):
                    summary[key + "_" + stat.__name__] = stat(values)
        yield summary


def markdown(rows):
    def table(headers, body):
        for cells in (headers, ["---"] * len(headers), *body):
            print("| " + " | ".join(display(cell).replace("|", "\\|") for cell in cells) + " |")

    print("# M4 download-step decomposition\n")
    print("Times are seconds. Queue occupancy is in bytes. The full-drain bound is a model.")
    print("T_adapt comes from the frozen scorer. Counts at 2 s refer to the adaptation component.\n")
    keys = ("detection_s", "first_cut_s", "decision_s", "enforcement_s", "first_rate_in_band_s", "backlog_at_step_bytes", "peak_backlog_bytes",
            "queue_recovery_s", "reopen_s", "call_rebound_start_s", "call_recovery_s",
            "t_adapt_s", "physical_model_bound_s", "adapt_minus_model_s")
    labels = ("Detection", "First cut", "Decision delay", "Enforcement", "Rate in band", "Queue at step", "Peak queue", "Queue recovery",
              "Reopen", "Call rebound", "Call recovery", "T_adapt", "Model bound", "Adapt minus model")
    print("## By input, profile and configuration\n")
    print("Medians use available complete runs. Full coverage counts and ranges are in the profile CSV.\n")
    table(("Input", "Profile", "Config", "Complete", "Runs", "T_adapt ≤2 s", *labels), [
        (g["source"], g["profile"], g["config"], g["complete"], g["runs"], g["adapt_le_2s"],
         *(g.get(k + "_median") for k in keys)) for g in profile_rows(rows)
    ])
    print("\n## By run\n")
    by_source = defaultdict(list)
    for row in rows:
        by_source[row["source"]].append(row)
    for source, entries in by_source.items():
        print(f"### {source}\n")
        table(("Run", "Profile", "Complete", "Decision clock", *labels), [
            (r["run"], r["profile"], r["complete"], r.get("decision_clock"), *(r.get(k) for k in keys))
            for r in entries
        ])
        print()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, nargs="+")
    parser.add_argument("--format", choices=("markdown", "csv", "profile-csv"), default="markdown")
    args = parser.parse_args()
    for path in args.run_dir:
        if not path.is_dir():
            parser.error(f"directory not found: {path}")
    harness = analyze.parse_harness(Path(__file__).resolve().parents[1])
    rows = [decompose(*found, harness) for found in find_runs(args.run_dir)]
    if not rows:
        parser.error("no S2/S2X run directories found")
    if args.format == "csv":
        write_csv(rows, FIELDS, sys.stdout)
    elif args.format == "profile-csv":
        fields = "source profile config runs complete adapt_le_2s adapt_over_or_unreached adapt_unavailable".split()
        write_csv(profile_rows(rows), fields + [f"{k}_{stat}" for k in SUMMARY for stat in ("n", "min", "median", "max")],
                  sys.stdout)
    else:
        markdown(rows)


if __name__ == "__main__":
    main()
