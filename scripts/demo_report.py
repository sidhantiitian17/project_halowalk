#!/usr/bin/env python3
"""Summarize the demo stage log and the existing score_packet outputs."""

import argparse
import csv
import json
from pathlib import Path


CALL = ("call_added_p99_ms", "Added call p99", "ms")
BULK = ("bulk_goodput_mbps", "Bulk goodput", "Mbit/s")
MEASUREMENTS = {
    "S1": (CALL, BULK),
    "S2": (
        ("low_phase_added_p99_ms", "Low-capacity added call p99", "ms"),
        ("t_adapt_s", "Adaptation", "s"),
        ("recovery_s", "Recovery", "s"),
        BULK,
    ),
    "S4": (
        ("s4_whole_p99_ms", "Whole-call p99", "ms"),
        ("s4_min_bulk_mbps", "Minimum one-second victim goodput", "Mbit/s"),
        ("s4_bulk_floor_mbps", "Victim goodput floor", "Mbit/s"),
        ("s4_expiry_s", "Kernel expiry after grant", "s"),
        ("s4_ttl_s", "Requested TTL", "s"),
    ),
    "S6": (
        ("rollback_restore_s", "Rollback restore", "s"),
        ("watchdog_safe_s", "Kill to verified SAFE", "s"),
        BULK,
    ),
    "S7": (CALL, BULK),
}
REQUIRED_METRICS = {
    scenario: {key for key, _, _ in measurements} - {"t_adapt_s", "recovery_s"}
    for scenario, measurements in MEASUREMENTS.items()
}
VERDICT = {True: "Pass", False: "Fail", None: "Pending"}


def admitted_lease(meta_path):
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        grant = next(event for event in meta["events"] if event["name"] == "lease_granted")
        response = json.loads(grant["resp"])
        return response["admitted"] is True and response["enforcing"] is True
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        return False


def measurement(value, label, unit):
    if value == "never":
        return f"{label} never reached"
    return f"{label} {float(value):.4g} {unit}"


def write_summary(run_dir):
    report = json.loads((run_dir / "report/report.json").read_text(encoding="utf-8"))
    with (run_dir / "report/per_run.csv").open(encoding="utf-8", newline="") as stream:
        rows = {(row["scenario"], row["config"]): row for row in csv.DictReader(stream) if row["rep"] == "1"}
    with (run_dir / "stages.tsv").open(encoding="utf-8", newline="") as stream:
        stages = list(csv.DictReader(stream, delimiter="\t"))
    lines = [
        "# HALO-Walk demonstration", "",
        "Emulated traffic, one repetition per selected arm. Head-to-head comparisons are descriptive.", "",
        "C0 is FIFO, C1 is static CAKE at 95% of plan, C2U is upstream cake-autorate, and C3 is HALO heuristic.", "",
        "[Evaluation packet](report/report.md) · [Measurements CSV](report/per_run.csv) · "
        "[Raw runs](results/raw/) · [Logs](logs/)", "",
        "| Scenario | Arm | Stage result | Observed measurements |", "|---|---|---|---|",
    ]
    success = bool(stages)
    for stage in stages:
        scenario, arm = stage["scenario"], stage["config"]
        status = stage["status"]
        row = rows.get((scenario, arm), {})
        if status == "Completed":
            if row.get("status") != "complete":
                status = row.get("status", "Missing raw run")
            else:
                missing = sorted(key for key in REQUIRED_METRICS[scenario] if not row.get(key))
                if missing:
                    status = f"Missing measurements ({', '.join(missing)})"
                elif scenario == "S4" and not admitted_lease(run_dir / "results" / row["run_path"] / "meta.json"):
                    status = "Missing enforced lease grant"
        success &= status == "Completed"
        values = [measurement(row[key], label, unit) for key, label, unit in MEASUREMENTS[scenario] if row.get(key)]
        lines.append(f"| {scenario} | {arm} | {status} | {'<br>'.join(values) or '—'} |")

    lines.extend(["", "## M1–M12 verdicts", "",
                  "Pending means the scorer needs more evidence. See the evaluation packet for all scopes and intervals.", "",
                  "| Criterion | Verdicts |", "|---|---|"])
    for number in range(1, 13):
        mid = f"M{number}"
        checks = [check for check in report["acceptance"] if check["id"] == mid]
        shown = [check for check in checks if check["pass"] is not None or
                 (mid == "M2" and check["scope"] == "S1 registered C3 vs C0")]
        verdicts = [
            f"{check['scope']}{' ' + check['arm'] if check['arm'] else ''} — {VERDICT[check['pass']]}"
            for check in shown
        ]
        lines.append(f"| {mid} | {'<br>'.join(verdicts) or 'Pending'} |")

    path = run_dir / "summary.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path, success


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    path, success = write_summary(args.run_dir)
    print(f"Demo summary: {path}")
    if not success:
        parser.exit(1, "One or more demo stages failed. See the summary and logs.\n")


if __name__ == "__main__":
    main()
