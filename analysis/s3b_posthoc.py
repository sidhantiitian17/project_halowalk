#!/usr/bin/env python3
"""Score completed, exploratory post-hoc S3B runs from their application logs."""

import argparse
import csv
import json
import math
from pathlib import Path
from statistics import fmean


STARVATION_MBPS = 0.1
PROGRESS_INTERVALS = 3  # three consecutive nominal one-second iperf receiver reports
MIN_OVERLAP_S = 45  # require at least 75% of the nominal 60-second load


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def nonnegative(value):
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"expected a finite nonnegative measurement, got {value!r}")
    return result


def percentile(samples, p):
    if not samples:
        return None
    pos = (len(samples) - 1) * p
    i = int(pos)
    return samples[i] + (pos - i) * (samples[math.ceil(pos)] - samples[i])


def workload(data):
    timing = data["workload"]
    start, end = nonnegative(timing["start_t"]), nonnegative(timing["end_t"])
    if end <= start:
        raise ValueError("invalid workload start/end timestamps")
    return start, end


def score_tv(path, duration, window=None, progress=None):
    rows = read_csv(path)
    if not rows:
        raise ValueError(f"{path.name} has no buffered segment records")
    rungs, total_bytes, stalls = [], 0, []
    lo, hi = window if window is not None else (0, duration)
    span = hi - lo
    prev_end, startup, started = 0.0, None, False
    for i, row in enumerate(rows):
        start, end, rung, count, stall = (
            nonnegative(row[field]) for field in ("start_s", "end_s", "rung_mbps", "bytes", "stall_s")
        )
        complete = row["complete"]
        if (not prev_end <= start <= end <= duration + 0.001 or rung == 0
                or stall > end - prev_end + 0.001 or complete not in ("0", "1")
                or (complete == "0" and i != len(rows) - 1)):
            raise ValueError(f"{path.name} has an invalid segment record")
        total_bytes += count
        overlap_stall = min(hi, end) - max(lo, end - stall)
        if overlap_stall > 1e-6:
            stalls.append(overlap_stall)
        if complete == "1":
            if lo <= end < hi:
                rungs.append(rung)
            if not started and lo <= end < hi:
                startup = end
            started = True
        prev_end = end
    if progress is None:
        progress = read_json(path.with_suffix(".csv.json"))
    window_s = nonnegative(progress["window_s"])
    counts = [nonnegative(value) for value in progress["received_bytes"]]
    if (not window_s or not counts or not (len(counts) - 1) * window_s - 0.001 < duration <= len(counts) * window_s + 0.001
            or sum(counts) != total_bytes):
        raise ValueError(f"{path.name} has inconsistent service windows")
    if window is not None:
        receives = [(nonnegative(t), nonnegative(size)) for t, size in progress["receives"]]
        if sum(size for _, size in receives) != total_bytes or any(t > duration + 0.001 for t, _ in receives):
            raise ValueError(f"{path.name} has inconsistent receive timestamps")
        counts = [0] * math.ceil(span / window_s)
        for t, size in receives:
            if lo <= t < hi:
                counts[int((t - lo) / window_s)] += size
        total_bytes = sum(counts)
    full_windows = counts[:int(span / window_s)] if span >= window_s else counts
    return {"goodput_mbps": total_bytes * 8e-6 / span,
            "min_window_goodput_mbps": min(full_windows) * 8e-6 / min(window_s, span),
            "mean_bitrate_mbps": fmean(rungs) if rungs else None, "completed_segments": len(rungs),
            "startup_s": startup, "stall_count": len(stalls), "stall_s": sum(stalls)}


def bulk_log(path):
    data = read_json(path)
    if data.get("error"):
        raise ValueError(f"{path.name} failed: {data['error']}")
    test = data["start"]["test_start"]
    if (test["protocol"] != "TCP" or test["reverse"] != 1 or test["num_streams"] != 1):
        raise ValueError(f"{path.name} must record one reverse TCP transfer")
    return data


def score_bulk(path, data, window, duration):
    intervals = []
    last_end = 0.0
    for row in data["intervals"]:
        item = row["sum"]
        start, end, count = (nonnegative(item[key]) for key in ("start", "end", "bytes"))
        if abs(start - last_end) > 0.05 or end <= start or item.get("sender") is not False or item.get("omitted"):
            raise ValueError(f"{path.name} has invalid receiver intervals")
        last_end = end
        intervals.append((start, end, count))
    if abs(last_end - duration) > 0.05:
        raise ValueError(f"{path.name} receiver intervals disagree with workload timing")
    lo, hi = window
    # Prorate the two boundary intervals for goodput; scan only whole
    # receiver intervals for starvation.
    byte_count = sum(count * max(0, min(end, hi) - max(start, lo)) / (end - start)
                     for start, end, count in intervals)
    intervals = [(start, end, count) for start, end, count in intervals if start >= lo and end <= hi]
    progress = []
    for i in range(len(intervals) - PROGRESS_INTERVALS + 1):
        group = intervals[i:i + PROGRESS_INTERVALS]
        if any(end - start < 0.8 for start, end, _ in group):
            continue
        elapsed = group[-1][1] - group[0][0]
        if elapsed >= 2.8:
            count = sum(row[2] for row in group)
            progress.append((count * 8e-6 / elapsed, count))
    if not progress:
        raise ValueError(f"{path.name} has no three-interval progress window")
    min_rate, bytes_at_min = min(progress)
    rate = byte_count * 8e-6 / (hi - lo)
    return {"goodput_mbps": rate, "min_progress_mbps": min_rate,
            "bytes_at_min_progress": int(bytes_at_min), "starved": min_rate < STARVATION_MBPS}


def score(run):
    meta = read_json(run / "meta.json")
    if meta.get("scenario") != "S3B" or meta.get("post_hoc") is not True:
        raise ValueError(f"{run} is not a post-hoc S3B run")
    if meta["config"] not in ("C0", "C1", "C3"):
        raise ValueError(f"{run} has an unsupported S3B arm")
    profile = meta["s3b"]
    if not any(event["name"] == "end" for event in meta["events"]):
        raise ValueError(f"{run} is incomplete")
    tv_ids, bulk_ids = profile["tv_ids"], profile["bulk_ids"]
    if (not 2 <= len(set(tv_ids)) == len(tv_ids) <= 3 or not 1 <= len(set(bulk_ids)) == len(bulk_ids) <= 2
            or len({"game", *tv_ids, *bulk_ids}) != 1 + len(tv_ids) + len(bulk_ids)
            or any(not name.isascii() or not name.isalnum() for name in (*tv_ids, *bulk_ids))):
        raise ValueError(f"{run} has invalid flow IDs")
    game_times = workload(read_json(run / "game.csv.json"))
    tv_logs = {name: read_json(run / f"{name}.csv.json") for name in tv_ids}
    bulk_logs = {name: bulk_log(run / f"{name}.json") for name in bulk_ids}
    windows = [game_times, *map(workload, tv_logs.values()), *map(workload, bulk_logs.values())]
    lo = max(start for start, _ in windows)
    hi = min(end for _, end in windows)
    if hi - lo < MIN_OVERLAP_S:
        raise ValueError(f"{run} has {max(0, hi - lo):.3f} s overlap; requires at least {MIN_OVERLAP_S} s")
    samples = sorted(nonnegative(row["owd_ms"]) for row in read_csv(run / "game.csv")
                     if lo <= nonnegative(row["t"]) < hi)
    tvs, bulk = {}, {}
    for name, data in tv_logs.items():
        began, ended = workload(data)
        tvs[name] = score_tv(run / f"{name}.csv", ended - began, (lo - began, hi - began), data)
    for name, data in bulk_logs.items():
        began, ended = workload(data)
        bulk[name] = score_bulk(run / f"{name}.json", data, (lo - began, hi - began), ended - began)
    tv_rates = [tv["goodput_mbps"] for tv in tvs.values()]
    sum_squares = sum(rate * rate for rate in tv_rates)
    bitrates = [tv["mean_bitrate_mbps"] for tv in tvs.values() if tv["mean_bitrate_mbps"] is not None]
    return {
        "label": "post-hoc", "scenario": "S3B", "arm": meta["config"], "rep": meta["rep"],
        "overlap_start_t": lo, "overlap_end_t": hi, "overlap_duration_s": hi - lo,
        "game_down_owd_p95_ms": percentile(samples, 0.95),
        "game_down_owd_p99_ms": percentile(samples, 0.99),
        "game_down_received": len(samples),
        "tv_jain": sum(tv_rates)**2 / (len(tv_rates) * sum_squares) if sum_squares else None,
        "tv_min_goodput_mbps": min(tv_rates),
        "tv_min_window_goodput_mbps": min(tv["min_window_goodput_mbps"] for tv in tvs.values()),
        "abr_mean_bitrate_mbps": fmean(bitrates) if bitrates else None,
        "abr_stall_count": sum(tv["stall_count"] for tv in tvs.values()),
        "abr_stall_s": sum(tv["stall_s"] for tv in tvs.values()),
        "tvs": tvs,
        "bulk_goodput_mbps": sum(flow["goodput_mbps"] for flow in bulk.values()),
        "bulk_min_progress_mbps": min(flow["min_progress_mbps"] for flow in bulk.values()),
        "bulk_starvation_threshold_mbps": STARVATION_MBPS,
        "bulk_starvation": any(flow["starved"] for flow in bulk.values()),
        "bulk": bulk,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, help="output JSON file (default: stdout)")
    args = parser.parse_args()
    try:
        results = {"label": "post-hoc", "runs": [score(run) for run in args.runs]}
        if len({(row["arm"], row["rep"]) for row in results["runs"]}) != len(results["runs"]):
            raise ValueError("duplicate S3B arm and repetition")
        rendered = json.dumps(results, indent=2, allow_nan=False) + "\n"
        if args.out:
            args.out.write_text(rendered, encoding="utf-8")
        else:
            print(rendered, end="")
    except (ValueError, TypeError, KeyError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
