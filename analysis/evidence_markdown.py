"""Render the evidence package and answer the four registered questions."""

from . import analyze


MISSING = "—"
M4_COLUMNS = (
    ("detection_s", "Detect, s"),
    ("decision_s", "Decision delay, s"),
    ("enforcement_s", "Enforce, s"),
    ("backlog_at_detection_bytes", "Queue at detection, B"),
    ("queue_recovery_s", "Queue recovery, s"),
    ("backlog_at_recovery_bytes", "Queue at recovery, B"),
    ("physical_model_bound_s", "Full-drain bound, s"),
    ("first_rate_in_band_s", "Rate in band, s"),
    ("reopen_s", "Reopen, s"),
    ("peak_backlog_after_reopen_bytes", "Queue peak after reopen, B"),
    ("call_rebound_start_s", "Call rebound, s"),
    ("t_adapt_s", "T_adapt, s"),
    ("adapt_minus_model_s", "Residual, s"),
)


def display(value):
    if value is None:
        return MISSING
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value)


def interval(bounds):
    return "[" + ", ".join(map(display, bounds)) + "]" if bounds is not None else MISSING


def table(lines, headers, rows):
    def row(values):
        return "| " + " | ".join(display(value).replace("|", r"\|").replace("\n", "<br>")
                                for value in values) + " |"

    lines.extend([row(headers), row(["---"] * len(headers)), *(row(values) for values in rows), ""])


def verdict(check):
    return {True: "PASS", False: "FAIL", None: "PENDING"}[check["pass"]]


def questions(matrix):
    comparisons = matrix["scenarios"]

    def answer(scenario, baseline, metric, label):
        key = f"C3 vs {baseline}"
        result = comparisons.get(scenario, {}).get("comparisons", {}).get(key, {}).get("metrics", {}).get(metric)
        decision = result["decision"] if result else "pending"
        if decision.startswith(("withheld", "descriptive")) or result is None:
            text = "Pending. The available blocks do not support a registered decision."
        else:
            text = {
                "superior": f"C3 improved {label} versus {baseline} under the registered rule.",
                "equivalent": f"C3 and {baseline} were equivalent on {label} within the registered band.",
                "non-inferior": f"C3 was non-inferior to {baseline} on {label} within the registered margin.",
                "harm demonstrated": f"C3 performed worse than {baseline} on {label} under the registered harm test.",
                "possible harm (veto)": "Inconclusive, with a harm veto. The comparison cannot support a benefit claim.",
                "inconclusive": f"Inconclusive. The registered tests did not establish an improvement in {label}.",
            }[decision]
        return {"scenario": scenario, "comparison": key, "metric": metric, "decision": decision, "answer": text}

    absolute = []
    for check in matrix["acceptance"]:
        mid, arm, scope = check["id"], check["arm"], check["scope"]
        if mid in {"M4", "M7", "M11", "M12"} and arm in {"C3", "C4"}:
            status = verdict(check)
            coverage = ""
            if check["planned_runs"] and check["complete_runs"] < check["planned_runs"]:
                coverage = f" on {check['complete_runs']}/{check['planned_runs']} planned runs so far"
            absolute.append({"id": mid, "scope": scope, "arm": arm, "verdict": status,
                             "answer": f"{mid} {scope} {arm} is {status}{coverage} under the frozen criterion."})
    return {
        "Q1": [answer("S1", "C0", "call_added_p99_ms", "added call p99")],
        "Q2": [answer("S2X", baseline, metric, label)
               for baseline in ("C1", "C2U")
               for metric, label in (("low_phase_added_p99_ms", "low-phase added call p99"),
                                     ("bulk_goodput_mbps", "bulk goodput"))],
        "Q3": [answer("S3", "C1", "game_added_p99_ms", "added game p99"),
               answer("S3", "C1", "tv_jain", "TV Jain fairness")],
        "Q4": absolute,
    }


def question_sections(lines, items):
    titles = {
        "Q1": "S1 call latency during a download (UC-01)",
        "Q2": "S2X 100→20 Mbit/s call latency and bulk goodput (UC-02)",
        "Q3": "S3 game latency and TV fairness (UC-03)",
        "Q4": "C3 absolute M4, M7, M11 and M12 criteria",
    }
    lines.extend(["## Primary questions", ""])
    for key, results in items.items():
        lines.extend([f"### {key} · {titles[key]}", ""])
        if key == "Q4":
            lines.extend(f"- {item['answer']}" for item in results)
        else:
            lines.extend(f"- {item['comparison']} · `{item['metric']}` · {item['answer']}" for item in results)
        lines.append("")


def matrix_section(lines, matrix):
    lines.extend([
        "## Confirmatory matrix", "",
        f"**{matrix['status'].capitalize()}** · {matrix['scored_runs']}/{matrix['planned_runs']} planned runs are "
        "marked complete by the scorer. A complete run can have an unavailable endpoint.", "",
        "The plan fixes the arms and repetition blocks. EST20 and EST100 use the six C2 repetitions registered in "
        "PREREG.md. The archive section lists the earlier fidelity and classifier checks.", "",
        "C0 is FIFO, C1 is static CAKE at 95% of plan, C1L is static CAKE set below the known low capacity, "
        "C2 is the in-tree unclassified estimator arm, C2U is upstream cake-autorate and C3 is HALO heuristic.", "",
        "The arm tables show endpoint N, median and exact 95% median interval. Paired tests use exact p-values, "
        "within-scenario Bonferroni correction for each metric and Walsh bounds at one-sided α/m per tail. "
        "Negative paired differences favor the candidate. The JSON includes individual blocks and drop reasons.", "",
    ])
    table(lines, ("Export", "Raw bundles", "Source commit"), (
        (c["id"], c["raw_runs"], c["source_commit"]) for c in matrix["chunks"]
    ))
    for scenario, data in matrix["scenarios"].items():
        lines.extend([f"### {scenario}", ""])
        table(lines, ("Arm", "Complete / planned", "Endpoint", "N", "Median", "95% median interval"), (
            (arm, f"{data['complete_runs'][arm]}/{data['planned_runs'][arm]}", metric, summary["n"], summary["median"],
             interval(summary["ci95"]))
            for arm, summaries in data["endpoint_summaries"].items() for metric, summary in summaries.items()
        ))
        if not data["comparisons"]:
            lines.extend(["The registered cell has a single arm.", ""])
            continue
        lines.extend([f"Comparison family size {data['m']}. α/m = {data['alpha_per_comparison']}.", ""])
        table(lines, ("Comparison", "Metric", "Paired N", "HL", "Walsh interval", "Margin", "Band",
                      "p (superiority)", "p (equivalence)", "p (harm)", "Decision"), (
            (label, metric, f"{v['n']}/{v['n_frozen']}", v["hl"], interval(v["walsh_interval"]),
             matrix["metric_rules"][metric]["margin"], matrix["metric_rules"][metric]["band"],
             v["p_superiority"], v["p_equivalence"], v["p_harm"], v["decision"])
            for label, comp in data["comparisons"].items() for metric, v in comp["metrics"].items()
        ))
    lines.extend(["### Invalid, missing and other run issues", "",
                  "INVALID denotes a nonzero harness return with missing data. Duplicate bundles with the same "
                  "planned cell are withheld. Endpoint-level omissions and seed mismatches are itemized in the paired "
                  "blocks in the JSON.", ""])
    issue_table(lines, matrix["issues"])
    if matrix["notes"]:
        lines.extend(["### Frozen scorer notes", "", *(f"- {note}" for note in matrix["notes"]), ""])


def issue_table(lines, issues):
    if not issues:
        lines.extend(["No run issues recorded.", ""])
        return
    table(lines, ("Run", "Export", "Status", "Run rc", "Reason", "Raw path relative to vmlab"), (
        (item["run"], item["chunk"], item["status"], item["rc"], item["reason"], item["path"]) for item in issues
    ))


def check_metrics(check):
    return ", ".join(f"{k} ({v['n']}, {display(v['median'])}, {interval(v['ci95'])})"
                     for k, v in check["summaries"].items() if v["n"]) or MISSING


def absolute_section(lines, checks):
    lines.extend(["## Frozen absolute criteria M1–M12", "",
                  "These are the frozen scorer verdicts using the available confirmatory evidence. A PASS or FAIL "
                  "with incomplete coverage describes the data received so far. M2 uses its registered Mann–Whitney "
                  "and Holm checks. M9 requires the full three-scenario gate.", ""])
    for mid, criterion in analyze.CRIT.items():
        lines.extend([f"### M{mid} · {analyze.NAMES[mid]}", "", criterion, ""])
        table(lines, ("Scope", "Arm", "Complete / planned", "Verdict", "Metrics (N, median, 95% interval)", "Detail"), (
            (check["scope"], check["arm"],
             f"{check['complete_runs']}/{check['planned_runs']}" if check["planned_runs"] is not None else MISSING,
             verdict(check), check_metrics(check), check_detail(check))
            for check in checks if check["id"] == f"M{mid}"
        ))


def check_detail(check):
    detail = check["detail"] or {}
    return ", ".join(f"{key}={display(value)}" for key, value in detail.items()
                     if not isinstance(value, dict)) or MISSING


def diag_section(lines, data):
    lines.extend([
        "## M4 decomposition", "",
        f"Instrumented campaign `m4diag1` is **{data['status']}**. "
        f"Source commit {display(data['source_commit'])}.", "",
        "**Physical limitations.** The gateway shapes downloads downstream of the emulated modem. With observed "
        "detection delay d, inherited backlog B and post-step capacity C in bytes/s, the optimistic full-drain bound "
        "is d + B/C under zero new inflow. Queue recovery begins at the first sample of a sustained interval "
        "below 15 ms × C. The bound uses full drain, while the frozen call criterion permits some residual queue. "
        "The bounds above 2 s column counts measured samples where the model alone exceeds the timing budget.", "",
        "**Controller timing.** Detection uses the first visible bloat vote. Decision delay runs from that vote to "
        "the first cut, using the post-apply log as a proxy on older runs. Enforcement runs from the recorded "
        "decision to acknowledged kernel apply. Rate-in-band timing and reopening help identify controller delays and "
        "refill. Residual T_adapt − bound also includes sender response, other queues and the frozen p95 window, so "
        "it cannot by itself isolate controller delay. A queue recovery sample and rebound timing remain visible where observed.", "",
        "The decomposition preserves the frozen M4 verdicts. Late or unreached T_adapt stays in the counts even when "
        "the physical bound is unavailable. The table shows complete-run medians, with endpoint N in parentheses.", "",
        "### Coverage and timings by profile", "",
    ])
    table(lines, ("Raw source", "Profile, Mbit/s", "Arm", "Complete / seen", "≤2 s / late or unreached / unavailable",
                  "Bounds above 2 s / measured",
                  *(label for _, label in M4_COLUMNS)), (
        (p["source"], p["profile"], p["arm"], f"{p['complete']}/{p['runs']}",
         f"{p['at_most_2s']} / {p['over_2s_or_unreached']} / {p['unavailable']}",
         f"{p['model_over_2s']}/{p['summaries']['physical_model_bound_s']['n']}"
         if p["summaries"]["physical_model_bound_s"]["n"] else MISSING,
         *(f"{display(v['median'])} ({v['n']})" if v["n"] else MISSING
           for key, _ in M4_COLUMNS for v in [p["summaries"][key]])) for p in data["profiles"]
    ))
    measured = [row for row in data["runs"] if row["instrumented_campaign"]]
    lines.extend(["### Instrumented runs", ""])
    if measured:
        table(lines, ("Run", "Profile, Mbit/s", "Complete", "Decision clock", "Adaptation note",
                      *(label for _, label in M4_COLUMNS)), (
            (r["run"], r["profile"], "yes" if r["complete"] else "no", r.get("decision_clock"), r.get("t_adapt_note"),
             *(r.get(key) for key, _ in M4_COLUMNS)) for r in measured
        ))
    else:
        lines.extend(["Pending. No instrumented raw bundles were exported.", ""])
    lines.extend(["### Missing or invalid diagnostic runs", ""])
    issue_table(lines, data["issues"])


def exploratory_section(lines, data):
    lines.extend(["## Exploratory and earlier results", "",
                  "These cohort-specific summaries cover the S4 branch comparison, C1L and C2U baselines and demo "
                  "runs. Values are descriptive, and the paired confirmatory analysis has its own run inventory.", ""])
    keys = ("s4_whole_p99_ms", "s4_whole_loss", "s4_after_expiry_p99_ms", "s4_min_bulk_mbps",
            "call_added_p99_ms", "low_phase_added_p99_ms", "t_adapt_s", "bulk_goodput_mbps",
            "game_added_p99_ms", "tv_jain", "rollback_restore_s", "watchdog_safe_s", "override_latency_s",
            "cpu_pct_of_core", "est_error")
    for cohort in data["cohorts"]:
        lines.extend([f"### `{cohort['source']}`", "", f"Source commit {display(cohort['source_commit'])}.", ""])
        if cohort["demo_report"]:
            lines.extend([f"Demo report `{cohort['demo_report']}`.", ""])
        table(lines, ("Scenario", "Arm", "Runs", "Available endpoint medians (N)"), (
            (c["scenario"], c["arm"], len(c["runs"]),
             ", ".join(f"{k}={display(c['summaries'][k]['median'])} ({c['summaries'][k]['n']})"
                       for k in keys if k in c["summaries"] and c["summaries"][k]["n"]) or MISSING)
            for c in cohort["cells"]
        ))
    if not data["cohorts"]:
        lines.extend(["Pending. No earlier guest cohort exports were found.", ""])
    lines.extend(["### Archived fidelity and classifier evaluation", "",
                  "Earlier artifacts distributed with the repository and copied into the guest exports.",
                  "", *(f"- `{path}`" for path in data["archived_inputs"]), ""])
    table(lines, ("Criterion", "Scope", "Verdict", "Metrics (N, median, 95% interval)", "Detail"), (
        (check["id"], check["scope"], verdict(check), check_metrics(check), check_detail(check))
        for check in data["archived_checks"]
    ))


def coverage_section(lines, data):
    registration = data["registration"]
    counts = {status: sum(row["status"] == status for row in data["runs"])
              for status in ("complete", "missing", "invalid")}
    lines.extend(["## W17 guest coverage", "",
                  f"`{registration['path']}` SHA-256 `{registration['sha256']}`.",
                  f"Raw attempts with complete metadata: {counts['complete']}. Missing: {counts['missing']}. "
                  f"Invalid: {counts['invalid']}. Individual endpoints can still be unavailable.", "",
                  "Run paths, missing endpoints and per-run observations are in the coverage section of `evidence.json`.", ""])
    table(lines, ("M5 cell", "Runs with data", "Median error", "95% CI", "Decision"), (
        (key, row["n"], row.get("median"), interval(row.get("ci95")), row["status"])
        for key, row in data["m5"].items()
    ))
    table(lines, ("M10 cell", "Verified writes", "Median, s", "95% CI", "Decision"), (
        (key, row["n"], row.get("median"), interval(row.get("ci95")), row["status"])
        for key, row in data["m10"].items()
    ))
    lines.extend([f"M9 gate outcome is **{data['m9']['outcome'] or 'pending'}**.", ""])
    table(lines, ("M9 scenario", "C3 runs", "C4 runs", "C4 − C3, ms", "95% CI", "Status"), (
        (key, row["n_c3"], row["n_c4"], row.get("median_c4_minus_c3_ms"),
         interval(row.get("ci95")), row["status"])
        for key, row in data["m9"]["scenarios"].items()
    ))
    lease = data["lease"]
    lines.extend([f"S4 lease checks are {lease['leased']['status']}, no-lease checks are "
                  f"{lease['unleased']['status']} and IPv6 lease checks are {lease['ipv6']['status']}. "
                  "The lease scorer checks the configured timeout in both active kernel sets separately "
                  "from the first empty poll, which must occur by the published deadline.", ""])
    table(lines, ("S4 paired endpoint", "Pairs", "Leased − unleased", "95% CI", "Decision"), (
        (label, len(lease[key]["pairs"]), lease[key].get("median_delta"),
         interval(lease[key].get("ci95")), lease[key]["status"])
        for label, key in (("Call p99, ms", "call_p99"), ("Call loss fraction", "call_loss"))
    ))
    table(lines, ("Scenario", "Application endpoint", "Pairs", "C3 − C1", "95% CI", "Decision"), (
        (scenario, key, len(row["pairs"]), row.get("median_delta"), interval(row.get("ci95")), row["status"])
        for scenario, endpoints in data["adaptation"]["scenarios"].items() for key, row in endpoints.items()
    ))


def trace_section(lines, data):
    if day := data.get("day_01"):
        workload = day["household_workload"]
        lines.extend(["## DAY-01 household workload", "",
                      f"**S9 workload status** · {workload['status']}. {workload['reason']}",
                      "", day["reason"], "", f"Thresholds in `{workload['thresholds']}`.", ""])
        if workload["runs"]:
            table(lines, ("Run", "Arm", "Missing endpoints", "Threshold breaches"), (
                (run["path"], run["arm"], ", ".join(run["missing"]) or "None", ", ".join(run["failed"]) or "None")
                for run in workload["runs"]
            ))
    lines.extend(["## PDF requirement traceability", "",
                  f"{len(data['records'])} official records. Status applies to the scope of each record or subclause. "
                  "The PDF quote, modality and page come from the official requirement registry. Guest paths are "
                  "relative to the vmlab directory. Repository files are relative to the worktree.", ""])
    statuses = ("VERIFIED (emulation)", "PARTIAL", "NOT MET", "NOT APPLICABLE", "DOCUMENTED")
    table(lines, ("PDF modality", "Total", *statuses), (
        (key, sum(counts.values()), *(counts.get(status, 0) for status in statuses))
        for key, counts in data["counts_by_modality"].items()
    ))
    table(lines, ("ID", "PDF modality", "PDF quote", "Subclause", "Implementation", "Evidence", "Status", "Justification"), (
        (r["id"], r["pdf_modality"], ((f"p. {r['source']['page']} · " if r["source"].get("page") else "") + r["quote"]),
         r["clause"],
         ", ".join(f"`{path}`" for path in r["implementation"]) or MISSING,
         ", ".join(r["evidence"]) or MISSING, r["status"], r["justification"])
        for r in data["records"]
    ))


def render(report):
    lines = ["# HALO-Walk evidence · Case Study 3", "", report["platform"], "",
             "## Pre-registration", ""]
    registration = report["registration"]
    if registration["verified"]:
        lines.extend(["The full SHA-256 values match the prefixes recorded before the confirmatory runs "
                      "in the project memory log.", ""])
    else:
        lines.extend(["The project memory log did not supply both pre-registration hash prefixes.", ""])
    if registration["log_entry"]:
        when = f" · {registration['log_time']}" if registration["log_time"] else ""
        lines.extend([f"`.orchestra/memory/log.jsonl`{when} · {registration['log_entry']}", ""])
    table(lines, ("File", "SHA-256", "Logged prefix"), (
        (name, entry["sha256"], entry["recorded_prefix"]) for name, entry in registration["files"].items()
    ))
    question_sections(lines, report["primary_questions"])
    matrix_section(lines, report["confirmatory"])
    absolute_section(lines, report["confirmatory"]["acceptance"])
    diag_section(lines, report["m4_diagnostics"])
    exploratory_section(lines, report["exploratory"])
    if validation := report.get("validation"):
        lines.extend(["## Hardware and follow-up validation", ""])
        for entry in validation.values():
            links = ", ".join(f"[{source}](hardware/{source})" for source in entry["sources"])
            lines.extend([f"- **{entry['class']}.** {entry['summary']} {entry.get('detail', '')}".rstrip()
                          + f" {links}"])
            if raw_sources := entry.get("raw_sources"):
                lines.extend(f"  - `{path}`" for path in raw_sources)
        lines.extend(["", "[Archive provenance and failed experiments](hardware/README.md)", ""])
    if coverage := report.get("coverage"):
        coverage_section(lines, coverage)
    trace_section(lines, report["requirements"])
    return "\n".join(lines)
