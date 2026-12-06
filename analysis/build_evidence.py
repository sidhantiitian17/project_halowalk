"""Build the Case Study 3 evidence package from read-only vmlab exports."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from scenarios.matrix import load_plan

from . import analyze, coverage_evidence, evidence_markdown, evidence_trace, m4_decompose, score_packet
from .packet_acceptance import acceptance, median_summary, observations
from .packet_metrics import comparison_metrics, discover, extract, harness_for
from .score_arms import ArmRun


REPO = Path(__file__).resolve().parents[1]
PROJECT = Path.home() / "halowalk"
CHUNKS = tuple(f"confirm2-c{number}" for number in range(1, 5))
DIAGNOSTIC = "m4diag1"
RAW = Path("cb/results/raw")
ESTIMATORS = {"EST20": ["C2"], "EST100": ["C2"]}
EST_REPS = tuple(range(401, 407))
DIAG_CELLS = {
    ("S2", "C3"): range(501, 507),
    ("S2", "C1L"): range(501, 504),
    ("S2", "C2U"): range(501, 504),
    ("S2X", "C3"): (511, 512, 513, 521, 522, 523, 531, 532, 533),
}
DIAG_METRICS = (
    "detection_s", "decision_s", "enforcement_s", "backlog_at_detection_bytes",
    "queue_recovery_s", "backlog_at_recovery_bytes", "physical_model_bound_s",
    "first_rate_in_band_s", "reopen_s", "peak_backlog_after_reopen_bytes",
    "call_rebound_start_s", "t_adapt_s", "adapt_minus_model_s",
)
RUN_RC = re.compile(r"(\w+)_([A-Z0-9]+)_r(\d+) run_rc=(-?\d+)")
JOB_RC = re.compile(r"job=\[(?:sh .* one )?(\S+) (\S+) (\d+)\] rc=(-?\d+)")
JOBS = re.compile(r"^(\S+) (\S+) (\d+)$", re.MULTILINE)
PARSE_ERRORS = (KeyError, TypeError, ValueError, ArithmeticError, IndexError, AttributeError)
NUMERIC_COLUMNS = set(score_packet.METRIC_COLUMNS) | {"rep", "seed"}


def read(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def registration(directory, log):
    records = [json.loads(line) for line in read(log).splitlines() if "Pre-registration hashes" in line]
    entries = [r for r in records if r.get("text", "").startswith("Pre-registration hashes")]
    hashes = {}
    for name in ("PREREG.md", "confirm_v2.json"):
        prefix = next((match[1] for record in reversed(entries)
                       if (match := re.search(rf"\b([a-f0-9]{{16,64}})={re.escape(name)}\b", record["text"]))), None)
        actual = sha256((directory / name).read_bytes()).hexdigest()
        if prefix and not actual.startswith(prefix):
            raise ValueError(f"{name} SHA-256 disagrees with the pre-registration memory log")
        hashes[name] = {"sha256": actual, "recorded_prefix": prefix}
    return {"files": hashes, "log_entry": entries[-1]["text"].strip() if entries else None,
            "log_time": entries[-1].get("t") if entries else None,
            "verified": all(item["recorded_prefix"] for item in hashes.values())}


def cell(match):
    scenario, arm, rep = match.group(1, 2, 3)
    return scenario, arm, int(rep)


def run_id(key):
    scenario, arm, rep = key
    return f"{scenario}/{arm}/r{rep:02d}"


def planned_runs(plan, directory):
    expected = {(s, a, r): None for s, arms in plan["scenarios"].items() for a in arms for r in plan["reps"]}
    # PREREG.md registers the two six-repetition C2 estimator cells separately from the JSON matrix.
    if "EST20/EST100 {C2} x6" in read(directory / "PREREG.md"):
        if not set(EST_REPS).issubset(plan["reps"]):
            raise ValueError("the registered C2 estimator repetitions are outside the matrix repetition range")
        expected.update({(s, a, r): None for s, arms in ESTIMATORS.items() for a in arms for r in EST_REPS})
    for index, chunk in enumerate(CHUNKS, 1):
        for match in JOBS.finditer(read(directory / f"chunk{index}.jobs")):
            key = cell(match)
            if key in expected:
                expected[key] = chunk
    return expected


def return_codes(export):
    codes = {}
    for name, pattern in (("host/jobs_rc.txt", JOB_RC), ("out/runs.txt", RUN_RC)):
        for line in read(export / name).splitlines():
            match = pattern.match(line)
            if match:
                codes[cell(match)] = int(match[4])
    return codes


def parse_csv_value(key, value):
    if not value:
        return None
    if key == "rig_mode" and value.startswith("{"):
        return json.loads(value)
    if key in NUMERIC_COLUMNS:
        try:
            return json.loads(value)
        except ValueError:
            if value in {"True", "False"}:
                return value == "True"
    return value


def has_required_data(row):
    # Treat measured non-recovery and explicit failed checks as data.
    scenario, arm = row["scenario"], row["config"]
    required = {
        "S1": ("call_added_p99_ms", "bulk_goodput_mbps"),
        "S2": ("low_phase_added_p99_ms", "bulk_goodput_mbps"),
        "S2X": ("low_phase_added_p99_ms", "bulk_goodput_mbps"),
        "S3": ("game_added_p99_ms", "tv_jain"),
        "S4": ("s4_goodput_ok", "s4_expiry_ok", "s4_whole_p99_ms"),
        "S6": ("rollback_restore_s", "watchdog_safe_s"),
    }.get(scenario, comparison_metrics(scenario)[:1])
    if scenario in {"S2", "S2X"} and arm not in m4_decompose.STATIC:
        required += ("t_adapt_s", "recovery_s", "changes_per_min")
    return all(row.get(field) is not None for field in required)


def malformed_events(path):
    # The scorer handles missing metadata and many parse failures. Guard
    # unusable event names before Run builds its event-name dictionary.
    meta = analyze.load_json(path / "meta.json")
    events = meta.get("events") if isinstance(meta, dict) else None
    return isinstance(events, list) and any(
        isinstance(event, dict) and not isinstance(event.get("name"), str) for event in events
    )


def issue(key, chunk, path, rc, status, reason):
    return dict(run=run_id(key), chunk=chunk, path=path, rc=rc, status=status, reason=reason)


def confirmatory(runs, directory, staging):
    plan = load_plan(directory / "confirm_v2.json")
    expected = planned_runs(plan, directory)
    score_plan = {**plan, "scenarios": {**{
        s: arms for s, arms in ESTIMATORS.items() if (s, arms[0], EST_REPS[0]) in expected
    }, **plan["scenarios"]}}
    merged, scored = staging / "results", staging / "scored"
    (merged / "raw").mkdir(parents=True)
    candidates, job_results, chunks = defaultdict(list), defaultdict(dict), []
    for chunk in CHUNKS:
        export = runs / chunk
        codes = return_codes(export)
        for key, rc in codes.items():
            job_results[key][chunk] = rc
        found = list(discover(export / RAW))
        chunks.append({"id": chunk, "raw_runs": len(found),
                       "source_commit": read(export / "host/source_commit.txt").strip() or None})
        for path, scenario, arm, rep in found:
            key = scenario, arm, rep
            candidates[key].append((chunk, path, codes.get(key)))

    issues, linked = [], {}
    for key in sorted(expected.keys() | candidates.keys() | job_results.keys()):
        found = candidates[key]
        if not found:
            codes = job_results[key]
            attempts = [(c, rc) for c, rc in sorted(codes.items()) if rc != 0]
            if attempts:
                issues.extend(issue(key, chunk, None, rc, "INVALID", "Nonzero harness return and no raw export")
                              for chunk, rc in attempts)
            elif key in expected:
                chunk = next(iter(codes), expected[key])
                issues.append(issue(key, chunk, None, codes.get(chunk), "missing", "No raw export"))
            continue
        for chunk, rc in sorted(job_results[key].items()):
            if rc != 0 and all(entry[0] != chunk for entry in found):
                issues.append(issue(key, chunk, None, rc, "INVALID", "Nonzero harness return and no raw export"))
        for chunk, path, rc in found:
            rel_path = path.relative_to(runs).as_posix()
            if key not in expected:
                issues.append(issue(key, chunk, rel_path, rc, "outside registered cells", "Export was outside the registered cells"))
            elif len(found) > 1:
                issues.append(issue(key, chunk, rel_path, rc, "duplicate", "Multiple raw exports for this registered replicate"))
            elif malformed_events(path):
                status = "INVALID" if rc not in (None, 0) else "incomplete"
                issues.append(issue(key, chunk, rel_path, rc, status, "Malformed metadata event names"))
            else:
                target = merged / "raw" / run_id(key)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.symlink_to(path, target_is_directory=True)
                linked[key] = target, chunk, rel_path, rc

    def score():
        report = score_packet.score_packet(merged, scored, score_plan)
        with (scored / "per_run.csv").open(newline="", encoding="utf-8") as stream:
            rows = [{key: parse_csv_value(key, value) for key, value in row.items()} for row in csv.DictReader(stream)]
        return report, rows

    report, rows = score()
    excluded = False
    for row in rows:
        key = row["scenario"], row["config"], row["rep"]
        target, chunk, rel_path, rc = linked[key]
        detail = row["status"]
        if rc not in (None, 0) and (detail != "complete" or not has_required_data(row)):
            issues.append(issue(key, chunk, rel_path, rc, "INVALID",
                                detail if detail != "complete" else "Nonzero harness return and missing required measurements"))
            target.unlink()
            excluded = True
        elif detail != "complete":
            issues.append(issue(key, chunk, rel_path, rc, "incomplete", detail))
        elif not has_required_data(row):
            issues.append(issue(key, chunk, rel_path, rc, "missing measurements",
                                "One or more required endpoints are unavailable"))
    if excluded:
        report, rows = score()

    by_scenario = defaultdict(lambda: defaultdict(list))
    for row in rows:
        target, chunk, rel_path, rc = linked[row["scenario"], row["config"], row["rep"]]
        row.update(chunk=chunk, run_path=rel_path, rc=rc,
                   meta_sha256=sha256((target / "meta.json").read_bytes()).hexdigest()
                   if (target / "meta.json").is_file() else None)
        if row["status"] == "complete":
            by_scenario[row["scenario"]][row["config"]].append(row)
    planned_counts = Counter(key[:2] for key in expected)
    for scenario, summary in report["scenarios"].items():
        summary["planned_runs"] = {arm: planned_counts[scenario, arm]
                                   for arm in summary["complete_runs"]}
        summary["endpoint_summaries"] = {
            arm: {key: median_summary(observations(by_scenario[scenario][arm], key))
                  for key in comparison_metrics(scenario)}
            for arm in summary["complete_runs"]
        }
    for check in report["acceptance"]:
        coverage = report["scenarios"].get(check["scope"], {}).get("planned_runs", {}).get(check["arm"])
        check["planned_runs"] = coverage
        check["complete_runs"] = len(by_scenario[check["scope"]][check["arm"]]) if coverage else None

    # Some parser notes can carry temporary filenames.
    report["notes"] = [note.replace(str(merged) + "/", "") for note in report["notes"]]
    report.update(
        status="pending" if issues and any(item["status"] != "outside registered cells" for item in issues) else "complete",
        planned_runs=len(expected), scored_runs=sum(row["status"] == "complete" for row in rows),
        chunks=chunks, issues=sorted(issues, key=lambda item: (item["run"], item["chunk"] or "", item["status"])),
        runs=rows, preregistered_plan=plan,
    )
    return report


def demos(runs):
    for campaign in ("integ3-v1", "integ4-v1"):
        for demo in sorted((runs / campaign / "out").glob("demo-runs*/*")):
            if (demo / "results/raw").is_dir():
                yield demo


def get_backlog_at_recovery(row, run):
    when = row.get("queue_recovery_s")
    if when is not None:
        t0 = run.t("rate_down")
        return next((tick[2] for tick in m4_decompose.modem_ticks(run)
                     if m4_decompose.sample_offset(tick, t0) == when), None)
    return None


def diagnostics(runs):
    root = runs / DIAGNOSTIC / RAW
    diag_expected = {(s, a, r) for (s, a), reps in DIAG_CELLS.items() for r in reps}
    harness = harness_for(REPO / "results")
    # Give instrumented runs priority if an archived export contains a copy.
    archives = [p / RAW for p in sorted(runs.glob("*")) if p.name != DIAGNOSTIC]
    archives.extend(demo / "results/raw" for demo in demos(runs))
    roots = [root, *archives, REPO / "results/raw"]
    seen, rows, issues = set(), [], []
    codes = return_codes(runs / DIAGNOSTIC)
    for raw in roots:
        for path, scenario, arm, rep in discover(raw):
            if scenario not in {"S2", "S2X"}:
                continue
            key = scenario, arm, rep
            if raw == root:
                diag_expected.discard(key)
            source_path = path.relative_to(runs).as_posix() if path.is_relative_to(runs) else (
                "worktree/" + path.relative_to(REPO).as_posix()
            )
            try:
                found = next(m4_decompose.find_runs([path]), None)
                if not found:
                    raise ValueError("missing or invalid metadata")
                source, _, rep_name, run = found
                start = analyze.fnum(run.t("start"))
                identity = (*key, start) if start is not None else path
                if identity in seen and raw != root:
                    continue
                row = m4_decompose.decompose(source, scenario, rep_name, run, harness)
                row["backlog_at_recovery_bytes"] = get_backlog_at_recovery(row, run)
                seen.add(identity)
            except PARSE_ERRORS as error:
                row = {"run": run_id(key), "scenario": scenario, "config": arm, "rep": rep,
                       "complete": False, "profile": "unavailable", "error": type(error).__name__}
            row.update(source=source_path.rsplit("/", 3)[0], path=source_path, instrumented_campaign=(raw == root))
            if raw == root and not row["complete"]:
                rc = codes.get(key)
                issues.append(issue(key, DIAGNOSTIC, source_path, rc,
                                    "INVALID" if rc not in (None, 0) else "incomplete",
                                    "Missing or incomplete diagnostic trace"))
            rows.append(row)

    for key in sorted(diag_expected):
        rc = codes.get(key)
        issues.append(issue(key, DIAGNOSTIC, None, rc, "INVALID" if rc not in (None, 0) else "missing",
                            "No raw export"))
    groups = defaultdict(list)
    for row in rows:
        groups[row["source"], row["profile"], row["config"]].append(row)
    profiles = []
    for (source, profile, arm), group in sorted(groups.items()):
        complete = [row for row in group if row["complete"]]
        target = Counter(row.get("adapt_le_2s") for row in complete)
        profiles.append(dict(source=source, profile=profile, arm=arm, runs=len(group), complete=len(complete),
                             at_most_2s=target[True], over_2s_or_unreached=target[False], unavailable=target[None],
                             model_over_2s=sum(row["physical_model_bound_s"] > analyze.T_ADAPT_MAX for row in complete
                                               if row.get("physical_model_bound_s") is not None),
                             summaries={key: median_summary(observations(complete, key)) for key in DIAG_METRICS}))
    return {"status": "pending" if issues else "complete", "issues": issues, "profiles": profiles,
            "source_commit": read(runs / DIAGNOSTIC / "host/source_commit.txt").strip() or None, "runs": rows}


def exploratory(runs):
    roots = [(runs / campaign / RAW, scenario) for campaign, scenario in (
        ("s4cmp-main", {"S4"}), ("s4cmp-branch", {"S4"}), ("c2u-rerun", None),
        ("c2u-fair1", None), ("s1x32-main", {"S1x32"})
    )]
    roots.extend((demo / "results/raw", None) for demo in demos(runs))
    roots.append((REPO / "results/raw", {"S1", "S1x32", "S3", "S5", "CPU", *ESTIMATORS, "EST10", "EST50"}))

    def source_path(path):
        return path.relative_to(runs).as_posix() if path.is_relative_to(runs) else path.relative_to(REPO).as_posix()

    reports, seen = [], set()
    for raw, selected in roots:
        groups = defaultdict(list)
        for path, scenario, arm, rep in discover(raw):
            if selected and scenario not in selected:
                continue
            try:
                run = ArmRun(str(path), scenario, arm, rep)
                identity = scenario, arm, rep, run.t("start")
                if run.complete and identity not in seen:
                    metrics = extract(run, harness_for(raw.parent))
                    groups[scenario, arm].append(dict(metrics, path=source_path(path)))
                    if identity[-1] is not None:
                        seen.add(identity)
            except PARSE_ERRORS:
                continue
        summary = raw.parents[1] / "summary.md"
        demo_summary = source_path(summary) if raw.parents[2].name.startswith("demo-runs") and summary.is_file() else None
        if groups:
            campaign = runs / source_path(raw).split("/", 1)[0] if raw.is_relative_to(runs) else None
            stages = [line.split("|")[3].strip() for line in read(summary).split("\n## M1–M12", 1)[0].splitlines()
                      if re.match(r"^\| S\d+ \| C[A-Z0-9]+ \|", line)] if demo_summary else []
            reports.append({
                "source": source_path(raw),
                "source_commit": (read(campaign / "host/source_commit.txt").strip() or None) if campaign else None,
                "demo_report": demo_summary,
                "demo_completed": bool(stages) and all(stage == "Completed" for stage in stages),
                "cells": [{"scenario": scenario, "arm": arm, "runs": [r["path"] for r in rows],
                           "summaries": {key: median_summary(observations(rows, key))
                                         for key in comparison_metrics(scenario)},
                           "endpoint_runs": {key: [r["path"] for r in rows if r.get(key) is not None]
                                             for key in comparison_metrics(scenario)}}
                          for (scenario, arm), rows in sorted(groups.items())],
            })
    ancillary_inputs = []
    earlier = [check for check in acceptance(REPO / "results", {}, {}, ancillary_inputs)
               if check["id"] in {"M1", "M8"}]
    return {"cohorts": reports, "archived_checks": earlier,
            "archived_inputs": [path.relative_to(REPO).as_posix() for path in ancillary_inputs]}


def build(runs, out, prereg_dir, requirements, memory_log, hardware_dir=None):
    runs = runs.resolve()
    hardware_dir = hardware_dir or REPO / "docs/evidence/hardware"
    provenance = registration(prereg_dir, memory_log)
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".build-evidence-", dir=out) as temp:
        matrix = confirmatory(runs, prereg_dir, Path(temp).resolve())
    report = {
        "schema_version": 1,
        "platform": "The preregistered matrix used emulation (disposable KVM guest) with Linux network namespaces. "
                    "The rig uses HTB and a byte FIFO for the access bottleneck and netem for ISP delay.",
        "registration": provenance,
        "confirmatory": matrix,
        "m4_diagnostics": diagnostics(runs),
        "exploratory": exploratory(runs),
        "coverage": coverage_evidence.score(runs, REPO, return_codes),
        "validation": json.loads((hardware_dir / "validation.json").read_text(encoding="utf-8")),
    }
    report["primary_questions"] = evidence_markdown.questions(matrix)
    report["requirements"] = evidence_trace.trace(requirements, REPO, runs, report)
    for name, data in (
        ("evidence.json", json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"),
        ("EVIDENCE.md", evidence_markdown.render(report)),
    ):
        score_packet._write(out / name, data.encode("utf-8"))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, required=True, help="vmlab run export directory")
    parser.add_argument("--out", type=Path, required=True, help="destination for EVIDENCE.md and evidence.json")
    parser.add_argument("--prereg-dir", type=Path, help="directory containing PREREG.md and confirm_v2.json")
    parser.add_argument("--requirements", type=Path, default=PROJECT / "analysis/requirements.json")
    parser.add_argument("--memory-log", type=Path, help="memory log containing the registered SHA-256 prefixes")
    parser.add_argument("--hardware-dir", type=Path, help="directory containing hardware validation.json")
    args = parser.parse_args(argv)
    local = args.runs.parent / "impl/confirm"
    default = PROJECT / ".orchestra/runs/impl/confirm"
    prereg_dir = args.prereg_dir or (local if local.is_dir() else default)
    memory_log = args.memory_log or (prereg_dir / "../../../memory/log.jsonl").resolve()
    try:
        build(args.runs, args.out, prereg_dir, args.requirements, memory_log, args.hardware_dir)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
