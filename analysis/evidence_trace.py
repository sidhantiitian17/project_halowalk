"""Map official PDF clauses to concrete implementation and evidence."""

from collections import Counter, defaultdict
import json
import math
import re

from . import analyze, packet_metrics, score_arms


VERIFIED = "VERIFIED (emulation)"
PARTIAL = "PARTIAL"
NOT_MET = "NOT MET"
DOCUMENTED = "DOCUMENTED"
NA = "NOT APPLICABLE"


def household_evidence(repo, runs):
    plan = packet_metrics.S9_PLAN
    raws = {repo / "results/raw", runs, runs / "raw", runs / "results/raw",
            runs / "cb/results/raw", *runs.glob("*/cb/results/raw")}
    rows, seen = [], set()
    planned = {(arm, rep) for arm in plan["scenarios"]["S9"] for rep in plan["reps"]}
    for raw in sorted(raws):
        for path, scenario, arm, rep in packet_metrics.discover(raw):
            if scenario != "S9" or (arm, rep) not in planned or path.resolve() in seen:
                continue
            seen.add(path.resolve())
            metrics = {}
            try:
                run = score_arms.ArmRun(str(path), scenario, arm, rep)
                if run.complete and all(run.meta.get(key) == value for key, value in
                                        (("scenario", scenario), ("config", arm), ("rep", rep))):
                    metrics = packet_metrics.s9_metrics(run)
            except (AttributeError, KeyError, TypeError, ValueError, ArithmeticError):
                pass
            missing, failed = packet_metrics.s9_decision(metrics)
            base = runs if path.is_relative_to(runs) else repo
            rows.append({"path": path.relative_to(base).as_posix(), "arm": arm, "rep": rep,
                         "metrics": metrics, "missing": missing, "failed": failed})
    by_rep = defaultdict(list)
    for row in rows:
        if row["arm"] == "C3":
            by_rep[row["rep"]].append(row)
    passed = [rep for rep, block in by_rep.items() if len(block) == 1 and not (block[0]["failed"] or block[0]["missing"])]
    breaches = sorted({metric for block in by_rep.values() if len(block) == 1 for metric in block[0]["failed"]})
    if breaches:
        status = NOT_MET
        reason = "Registered C3 repetitions exceed thresholds for " + ", ".join(breaches) + "."
    elif len(passed) == len(plan["reps"]):
        status = VERIFIED
        reason = f"All seven activities met their registered thresholds in all {len(passed)} C3 runs."
    else:
        status = PARTIAL if rows else NOT_MET
        reason = (f"{len(passed)} of {len(plan['reps'])} C3 repetitions passed all S9 thresholds. "
                  "Absent, incomplete or duplicate repetitions withhold verification.")
    return {"status": status, "reason": reason, "thresholds": "analysis/plans/s9_thresholds.json", "runs": rows}


def _cake_mbps(path):
    qdiscs = analyze.load_json(path) or []
    return next((q["options"]["bandwidth"] * 8 / 1e6 for q in qdiscs
                 if q.get("kind") == "cake" and q.get("root") is True), None)


def _remediation_checks(path, *, detailed=False):
    run = analyze.Run(str(path), "S6", "C3", 0)
    request, kill, end = (analyze.fnum(run.t(name)) for name in ("bad_policy", "kill9", "end"))
    logged = run.ctl_events()
    if not logged or None in (request, kill, end) or not request < kill < end:
        return {"S6 timeline and controller event log"}
    mode = next(event["mode"] for event in logged if event["kind"] == "start")
    req = run.ev["bad_policy"]["req"]
    txn = [event for event in logged if request <= event["t"] < kill
           and event["kind"] in ("txn_prepare", "txn_applied", "rollback", "commit")]
    if [event["kind"] for event in txn] != ["txn_prepare", "txn_applied", "rollback"]:
        return {"ordered prepare, apply and rollback events"}
    prepare, applied, rollback = txn
    gaps = set()
    restored = _cake_mbps(path / "tc_lan0_after_rollback.json")
    if (prepare["req"] != req or prepare["shadow_check"] != "ok" or applied["readback_mismatch"] != []
            or rollback["verdict"] != "REGRESSED" or rollback["ok"] is not True
            or not prepare["lkg"] or rollback["lkg"] != prepare["lkg"]
            or restored is None or restored <= req["rate_dl"]
            or _cake_mbps(path / "tc_wan0_after_rollback.json") is None):
        gaps.add("verified last-known-good rollback")
    restore_s = rollback["rollback_s"]
    if (not 0 <= restore_s <= analyze.RB_MAX or not 0 < mode["health_s"]
            or not request <= prepare["t"] <= applied["t"] <= rollback["t"]
            or not 0 <= rollback["detect_s"] <= mode["health_s"]
            or rollback["t"] - request > mode["health_s"] + analyze.RB_MAX):
        gaps.add("rollback within the recorded health window and M11 restore budget")

    trip = analyze.load_json(path / "watchdog_trip.json") or {}
    safe = analyze.load_json(path / "safe.json") or {}
    nft_path = path / "nft_after_safe.txt"
    gate = re.search(r"map gate\s*\{([^{}]*)\}", nft_path.read_text() if nft_path.is_file() else "")
    if (trip.get("verified") is not True or trip.get("fenced") is not True or trip.get("errors") != []
            or not all(safe.get(key) is True for key in ("verified", "gate_closed", "shapers_ok"))
            or safe.get("errors") != [] or not safe.get("epoch") or gate is None or "elements" in gate[1]
            or any(safe.get(f"rate_{direction}") != mode[f"safe_{direction}"]
                   or _cake_mbps(path / f"tc_{device}_after_safe.json") != mode[f"safe_{direction}"]
                   for direction, device in (("dl", "lan0"), ("ul", "wan0")))):
        gaps.add("verified SAFE receipt and closed-gate shaper readbacks")
    elif not kill <= trip["t_detect"] <= safe["t"] <= trip["t_safe"] <= min(end, kill + analyze.SAFE_MAX):
        gaps.add("SAFE within the M11 deadline")

    # The dashboard renders rollback from the authenticated /v1/metrics event list.
    # A same-run response must show this event. A route definition or API startup log is insufficient.
    response = analyze.load_json(path / "dashboard_metrics.json") or {}
    event = next((event for event in response.get("events") or []
                  if isinstance(event, dict) and event.get("kind") == "rollback"
                  and (timestamp := analyze.fnum(event.get("t"))) is not None
                  and math.isclose(timestamp, rollback["t"], rel_tol=0, abs_tol=0.001)), None)
    if event is None:
        gaps.add("matching /v1/metrics rollback event for the dashboard")
    elif detailed:
        sampled = analyze.fnum(response.get("sampled_at"))
        captured = analyze.fnum(run.t("dashboard_metrics_captured"))
        detected, restored_at, recovery = (analyze.fnum(event.get(k)) for k in
                                            ("detected_at", "restored_at", "recovery_s"))
        fields = ("detected_at", "restored_at", "detect_s", "rollback_s", "recovery_s",
                  "rolled_back", "restored", "verified", "lkg", "verdict")
        if (None in (sampled, captured, detected, restored_at, recovery)
                or not applied["t"] <= detected <= restored_at <= event["t"] <= sampled <= captured <= kill
                or event.get("rolled_back") is not True or event.get("verified") is not True
                or event.get("restored") != "previous" or not 0 <= recovery <= analyze.RB_MAX
                or not math.isclose(recovery, restored_at - detected, rel_tol=0, abs_tol=0.001)
                or any(event.get(k) != rollback.get(k) for k in fields)):
            gaps.add("complete in-run rollback receipt with verified restoration and timings")
    return gaps


def remediation_evidence(runs, coverage=None):
    if coverage is None:
        paths = sorted(path for path in runs.glob("confirm2-c*/cb/results/raw/S6/C3/r[0-9]*") if path.is_dir())
        expected = len(paths)
    else:
        panel = [row for row in coverage["runs"] if row["scenario"] == "S6" and row["arm"] == "C3"]
        paths = [runs / row["paths"][0] for row in panel if row["status"] == "complete"]
        expected = len(panel)
    if not paths:
        return PARTIAL, [], "S6 evidence for bounded rollback, API event observation and verified SAFE is pending."
    gaps = Counter()
    if len(paths) < expected:
        gaps["missing or invalid registered repetitions"] = expected - len(paths)
    for path in paths:
        try:
            gaps.update(_remediation_checks(path, detailed=coverage is not None))
        except (StopIteration, AttributeError, IndexError, KeyError, TypeError, ValueError, OSError):
            gaps["readable recovery artifacts"] += 1
    evidence = [path.relative_to(runs).as_posix() for path in paths]
    if gaps:
        details = ", ".join(f"{gap} ({count}/{expected})" for gap, count in sorted(gaps.items()))
        return PARTIAL, evidence, "S6 evidence is incomplete for " + details + "."
    return VERIFIED, evidence, "S6 records rollback within its time budget, the same rollback through the dashboard API, and verified SAFE after controller kill."


def trace(registry, repo, runs, report):
    source = json.loads(registry.read_text(encoding="utf-8"))
    official = [r for r in source["requirements"] if r["origin"] == "OFFICIAL_PS"]
    matrix = report["confirmatory"]
    complete = [r for r in matrix["runs"] if r["status"] == "complete"]
    checks = {(r["id"], r["scope"], r["arm"]): r for r in matrix["acceptance"]}
    mapping = {}

    arch = "docs/ARCHITECTURE_V2.md"
    limits = "docs/LIMITATIONS.md"
    setup = "docs/SETUP.md"
    demo_files = "scripts/demo.sh scripts/demo_report.py"
    experiments = "scenarios/run.py scenarios/matrix.py analysis/score_packet.py"
    rig = "rig/rig_up.sh rig/set_rate.sh"
    ctl = "halo/controller.py"
    enforcer = "halo/enforcer.py"
    classifier = "halo/classifier.py"
    dashboard = "halo/dashboard.html halo/dashboard_metrics.py halo/api.py"
    intent = "halo/api.py halo/policy.py halo/enforcer.py"
    estimator = "halo/estimator.py halo/controller.py"
    recovery = "halo/verifier.py halo/watchdog.py halo/enforcer.py halo/controller.py"

    def add(id, status, files, evidence, reason):
        mapping["CS3-" + id] = (status, files.split(), list(evidence), reason)

    def doc(id, files, reason):
        add(id, DOCUMENTED, files, files.split(), reason)

    def paths(scenario, metric=None, arm="C3"):
        return [r["run_path"] for r in complete if r["scenario"] == scenario and r["config"] == arm
                and (metric is None or r.get(metric) is not None)]

    def observed(id, files, evidence, reason, *, verified=False):
        status = VERIFIED if evidence and verified else PARTIAL if evidence else NOT_MET
        add(id, status, files, evidence, reason if evidence else "Matching run evidence is pending.")

    def passed(mid, scope, metric=None, arm="C3"):
        check = checks.get((mid, scope, arm))
        return bool(check and check["pass"] and check["planned_runs"] and
                    check["complete_runs"] == check["planned_runs"] and (
                        metric is None or check["summaries"][metric]["n"] == check["planned_runs"]))

    def full(scenario, metric, arm="C3"):
        count = matrix["scenarios"].get(scenario, {}).get("planned_runs", {}).get(arm)
        return bool(count and len(paths(scenario, metric, arm)) == count)

    def superior(scenario, metric, baseline):
        comparison = matrix["scenarios"].get(scenario, {}).get("comparisons", {}).get(f"C3 vs {baseline}", {})
        return comparison.get("metrics", {}).get(metric, {}).get("decision") == "superior"

    def archived_paths(scenario, metric):
        return [path for cohort in report["exploratory"]["cohorts"]
                for cell in cohort["cells"] if cell["scenario"] == scenario
                for path in cell["endpoint_runs"].get(metric, [])]

    s1 = paths("S1", "call_added_p99_ms")
    s2 = paths("S2", "t_adapt_s")
    step = paths("S2X", "t_adapt_s")
    game = paths("S3", "game_added_p99_ms")
    tv = paths("S3", "tv_jain")
    s4 = paths("S4", "s4_goodput_ok")
    s7 = paths("S7", "call_added_p99_ms")
    bulk = paths("S1", "bulk_goodput_mbps")
    rollback = paths("S6", "rollback_restore_s")
    safe = paths("S6", "watchdog_safe_s")
    est = paths("EST20", "est_error", "C2") + paths("EST100", "est_error", "C2")
    cpu = paths("CPU", "cpu_pct_of_core") + paths("CPU", "cpu_pct_of_core", "C1")
    diag = [r["path"] for r in report["m4_diagnostics"]["runs"] if r["instrumented_campaign"] and r["complete"]
            and r["profile"] == "100→20" and r.get("queue_recovery_s") is not None]
    archived = report["exploratory"]["archived_inputs"]
    offline = ["results/classifier/eval.json"] if "results/classifier/eval.json" in archived else []
    demo = [c["demo_report"] for c in report["exploratory"]["cohorts"] if c["demo_report"]]
    override = paths("S5", "override_latency_s") + archived_paths("S5", "override_latency_s")
    latency_win = superior("S1", "call_added_p99_ms", "C0")
    fair_pass = passed("M6", "S3", "tv_jain") and full("S3", "game_added_p99_ms")
    lease_pass = passed("M7", "S4")
    rollback_pass = passed("M11", "S6")
    completed_demos = [c["demo_report"] for c in report["exploratory"]["cohorts"] if c["demo_completed"]]
    coverage = report.get("coverage")
    cov = coverage or {}
    cov_files = "analysis/coverage_evidence.py analysis/plans/cov_v1.json scenarios/cov_guest.jobs"

    def cov_paths(*scenarios, arms=None):
        return [path for row in cov.get("runs", []) if row["scenario"] in scenarios and row["status"] == "complete"
                and (arms is None or row["arm"] in arms) for path in row["paths"]]

    adaptation = cov.get("adaptation", {})
    adaptation_paths = cov_paths("S1", "S3", "S9", arms={"C1", "C3"})
    adaptation_outcomes = Counter(endpoint["status"] for scenario in adaptation.get("scenarios", {}).values()
                                  for endpoint in scenario.values())
    if adaptation_paths:
        breakdown = ", ".join(f"{result} {count}" for result, count in sorted(adaptation_outcomes.items()))
        adaptation_reason = f"The paired S1, S3 and S9 application endpoints report {breakdown}. "
        adaptation_reason += ("The S9 absolute guardrails passed." if adaptation.get("guardrails_pass")
                              else "The full S9 guardrail panel has no passing decision.")
    else:
        adaptation_reason = "Registered C3 versus C1 application comparisons in S1, S3 and S9 are pending."
    adaptation_pass = (bool(adaptation_outcomes) and set(adaptation_outcomes) == {"improved"}
                       and adaptation.get("guardrails_pass"))
    m5 = cov.get("m5", {})
    est += cov_paths(*m5)
    m5_pass = bool(m5) and all(cell["status"] == "pass" for cell in m5.values())
    m5_reason = ("Registered M5 C2 rate cells report " + ", ".join(f"{name} {cell['status']}" for name, cell in m5.items()) + "."
                 if m5 else "The original confirmatory C2 evidence covers two rates. The four-rate M5 panel is pending.")
    gate = cov.get("m9", {}).get("outcome")
    m9_paths = cov_paths("S1", "S3", "S5", arms={"C3", "C4"})
    m9_reason = (f"The complete C4 versus C3 live M9 gate selected: {gate}."
                 if gate else "The registered three-scenario live M9 comparison is pending.")
    lease = cov.get("lease", {})
    lease_paths = cov_paths("S4", "S4N")
    lease_loss = lease.get("call_loss", {}).get("median_delta")
    lease_benefit = (lease.get("call_p99", {}).get("status") == "improved"
                     and lease_loss is not None and lease_loss <= 0
                     and all(lease.get(key, {}).get("status") == "pass" for key in ("leased", "unleased")))
    lease_reason = ("The paired S4 lease versus no-lease panel met its call-delay, loss, admission, expiry and bulk criteria."
                    if lease_benefit else "The paired S4 lease versus no-lease panel has no passing decision.")
    m10 = cov.get("m10", {})
    v6_paths = cov_paths("S4V6", "S5V6")
    v6_pass = all(cell.get("status") == "pass" for cell in (lease.get("ipv6", {}), m10.get("S5V6", {})))
    v6_reason = ("Routed IPv6 guest runs observed the timed lease and the applied override in the kernel."
                 if v6_pass else "The registered routed IPv6 lease and override panel has no passing decision.")
    v4_override = m10.get("S5", {})
    current_override = cov_paths("S5", arms={"C3"})
    override_verified = (v4_override.get("status") == "pass" and v4_override["n_observed_misclassifications"] > 0)
    override_reason = (f"Current S5 C3 M10 timing is {v4_override['status']}, with "
                       f"{v4_override['n_observed_misclassifications']} observed prior misclassifications."
                       if v4_override else "Current S5 C3 timing with synchronized API and kernel evidence is pending.")

    household = household_evidence(repo, runs)
    s9_files = "halo/gen.py scenarios/run.py analysis/packet_metrics.py analysis/plans/s9_thresholds.json"
    household_paths = [row["path"] for row in household["runs"]]
    fallback = {1: s1, 2: game, 4: tv, 5: bulk}
    for suffix in ("", *(f".{i}" for i in range(1, 8))):
        if household_paths:
            add("BG-01" + suffix, household["status"], s9_files, household_paths, household["reason"])
        else:
            earlier = fallback.get(int(suffix[1:]), []) if suffix else s1 + game + tv + bulk
            add("BG-01" + suffix, PARTIAL if earlier else NOT_MET, s9_files, earlier,
                "S9 guest evidence for concurrent household activity is pending.")
    doc("BG-02", f"{limits} analysis/score_packet.py", "The benchmark reports delay and jitter alongside throughput.")
    for suffix, files, reason in (
        ("", f"{arch} {ctl} {enforcer}", "The architecture describes adaptive control from observations through enforcement."),
        (".1", f"{arch} {estimator}", "The architecture describes probes and directional counters."),
        (".2", f"{arch} {classifier}", "The architecture describes the flow metadata used for broad traffic categories."),
        (".3", f"{arch} {enforcer}", "The architecture describes CAKE host isolation and flow scheduling."),
        (".4", f"{arch} {ctl}", "The capacity-drop sequence describes drain, reopen and settle."),
    ):
        doc("BG-03" + suffix, files, reason)
    observed("BG-04", f"{intent} scenarios/run.py {cov_files}",
             s1 + s4 + lease_paths + cov_paths("S1", "S9", arms={"C1", "C3"}),
             "S1 measures call delay and S4 measures a bulk floor under a lease. " + lease_reason)
    observed("BG-04.1", f"{ctl} {enforcer}", s1, "S1 measures call protection against C0.", verified=latency_win)
    observed("BG-04.2", intent, s4, "S4 checks minimum per-second bulk progress under an active lease.",
             verified=lease_pass)
    observed("BG-05", f"{arch} {experiments}", s1 + step + game,
             "The Linux prototype has documented interfaces and measured guest scenarios.",
             verified=matrix["status"] == "complete")
    doc("BG-05.1", f"{arch} {setup}", "The guide and architecture document the Linux interfaces and API.")
    observed("BG-05.2", experiments, s1 + step + game, "Raw guest traces support repeatable scoring.",
             verified=matrix["status"] == "complete")
    for suffix, subject in (("", "security, performance, hardware and operations"), (".1", "API security"),
                            (".2", "performance scope and overhead"), (".3", "physical hardware and access links"),
                            (".4", "operational and provisioning limits")):
        doc("BG-06" + suffix, f"{limits} {setup}", f"The prototype limits describe {subject}.")
    add("BG-07", NA, "", (), "This line sets student project scope and has no implementation criterion.")
    doc("BG-08", f"{arch} {intent}", "Temporary service intent documents how a user can change priorities.")

    observed("CH-01", f"{ctl} {classifier} {enforcer} {intent} halo/verifier.py {cov_files}",
             s1 + s4 + est + rollback + adaptation_paths,
             adaptation_reason + " CH-01.3 records the measured header-only capture boundaries.")
    observed("CH-01.1", intent, s4, "S4 exercises intent admission, enforcement and expiry.",
             verified=lease_pass)
    observed("CH-01.2", f"{classifier} {cov_files}", offline + m9_paths,
             "Offline classification compares broad classes on generated traffic. M9 measures live QoE for calls and games.")
    canary = "w17-header-canary/out/w17-capture/canary.log"
    canary_sources = ["docs/CAPTURE_AUDIT.md"]
    if (runs / canary).is_file():
        canary_sources.append(canary)
    add("CH-01.3", PARTIAL, f"{ctl} {enforcer} halo/nflog.py halo/capture.py {classifier} scripts/capture_audit.py",
        canary_sources,
        "The classifier uses headers and metadata. The linked KVM and native canaries both recorded IPv4 NFLOG "
        "copies of 24, 28 and 64 bytes (IHL 5, 6 and 15) and a 58-byte IPv6 AF_PACKET mirror copy. "
        "The copies ended at the destination port in each tested case. The mirror supports TCP and UDP on "
        "untagged IPv4 and IPv6 without extension headers. The canaries cover the exercised inputs and kernel versions.")
    observed("CH-01.4", f"{estimator} {cov_files}", est, m5_reason, verified=m5_pass)
    observed("CH-01.5", enforcer, s1 + s7, "Guest traffic exercises Linux CAKE queuing.", verified=bool(s1 and s7))
    observed("CH-01.6", f"{estimator} {enforcer}", step, "S2X measures the joint rate and call-delay adaptation metric.",
             verified=passed("M4", "S2X", "t_adapt_s"))
    observed("CH-01.7", f"{ctl} halo/verifier.py {cov_files}", rollback + adaptation_paths,
             "S6 exercises transactional verification and rollback. " + adaptation_reason,
             verified=rollback_pass and adaptation_pass)
    for suffix, reason in (
        ("", "S4 checks a temporary service lease with a bulk progress floor. " + lease_reason),
        (".1", "S4 exercises admission and expiry of an expiring kernel lease."),
        (".2", lease_reason),
        (".3", "S4 checks bulk progress during a lease. A household-wide allocation guarantee is unmeasured."),
    ):
        new_paths = lease_paths if suffix in ("", ".2") else cov_paths("S4V6") if suffix == ".3" else []
        observed("CH-02" + suffix, f"{intent} {cov_files}" if suffix != ".1" else intent, s4 + new_paths, reason,
                 verified=(lease_pass and suffix == ".1") or (lease_benefit and suffix == ".2"))
    doc("CH-03", f"{arch} tests_halo", "Separate modules have dedicated tests for estimation, classification, API and rollback.")
    for suffix, subject in (("", "inputs, outputs, transitions, failure paths and key success conditions"),
                            (".1", "inputs such as probes, flow features, counters and API requests"),
                            (".2", "outputs such as marks, rates, snapshots and transaction results"),
                            (".3", "drain, reopen, lease expiry and SAFE transitions"),
                            (".4", "transaction rejection, rollback and watchdog handling"),
                            (".5", "the bounds, verification checks and frozen M1–M12 criteria")):
        doc("CH-04" + suffix, f"{arch} analysis/analyze.py", f"The module descriptions and criteria cover {subject}.")
    for suffix in ("", ".1", ".2"):
        observed("CH-05" + suffix, f"{classifier} analysis/train_classifier.py {cov_files}", offline + m9_paths,
                 m9_reason, verified=gate is not None if suffix == ".1" else gate == "ML ships")

    observed("UC-01", f"{experiments} {enforcer}", s1 + bulk,
             "S1 exercises the ISO-like download during a synthetic call. The complete paired evidence governs the latency claim.",
             verified=latency_win and full("S1", "bulk_goodput_mbps"))
    observed("UC-01.1", f"{enforcer} scenarios/run.py", bulk,
             "S1 records download goodput. A time series isolating the bulk queue during the onset is unavailable.")
    observed("UC-01.2", experiments, s1, "Q1 measures added call p99 during bulk load against C0.", verified=latency_win)
    observed("UC-02", f"{estimator} {rig} scenarios/run.py", step + diag,
             "S2X tests 100→20 Mbit/s. The call and shaping metrics cover adaptation, while modem occupancy depends on diagnostic sampling.",
             verified=passed("M4", "S2X", "t_adapt_s") and bool(diag))
    observed("UC-02.1", estimator, step, "S2X measures shaping adaptation after the 100→20 Mbit/s drop.",
             verified=passed("M4", "S2X", "t_adapt_s"))
    observed("UC-02.2", f"{estimator} rig/sample_modem.py", diag + paths("S2X", "low_phase_added_p99_ms"),
             "Call delay is an end-to-end indicator. The diagnostic section reports measured modem recovery where available.",
             verified=len(diag) == 3)
    observed("UC-03", experiments, game + tv, "S3 measures game delay and equal-demand TV throughput fairness in the same runs.",
             verified=fair_pass)
    observed("UC-03.1", "halo/gen.py scenarios/run.py", game, "S3 measures added game p99 under three TV streams.",
             verified=fair_pass)
    observed("UC-03.2", "halo/gen.py scenarios/run.py analysis/packet_metrics.py", tv,
             "S3 reports TV goodput balance. Player stalls and achieved quality are outside the registered criterion.")
    observed("UC-04", f"{experiments} halo/gen.py", s4 + safe + s7 + cpu + est,
             "The added guest scenarios use scripted synthetic traffic. Independent reproduction is pending.")

    doc("CN-01", f"{arch} {ctl} halo/nflog.py {classifier}", "The documented packet-observation and classification paths perform no application decryption.")
    observed("CN-02", enforcer, s1 + s7, "The guest runs use Linux CAKE and nftables enforcement.",
             verified=bool(s1 and s7))
    observed("CN-03", f"{ctl} {enforcer} {rig} {cov_files}", s1 + s7 + v6_paths,
             "IPv4 and routed IPv6 carry call and download traffic. " + v6_reason)
    observed("CN-03.1", f"{enforcer} {rig}", s1, "The default S1 rig exercises IPv4.", verified=bool(s1))
    observed("CN-03.2", f"{enforcer} {rig} {cov_files}", s7 + v6_paths,
             "S7 exercises routed IPv6 call and download. " + v6_reason, verified=bool(s7) and v6_pass)
    fault_tests = ["tests_halo/test_m6_enforcer.py", "tests_halo/test_safe_state.py"]
    lease_scope = ("CAKE host isolation and metered UDP leases support the measured S4 bulk floor for admitted leases. "
                   "Authenticated device overrides have no application-level TTL ceiling or lease quota. "
                   "Broader starvation prevention remains open.")
    w26 = report.get("validation", {}).get("vm_w26", {})
    w26_rollback = [path for path in w26.get("raw_sources", []) if "/S6/" in path]
    observed("CN-04", f"{recovery} {intent}", rollback + w26_rollback + s4 + fault_tests,
             "S6 exercises fault recovery. " + lease_scope)
    rollback_reason = "S6 measures last-known-good restoration after a policy fault"
    if w26_rollback:
        rollback_reason += ", including the W26 guest follow-up"
    observed("CN-04.1", recovery, rollback + w26_rollback, rollback_reason + ".",
             verified=rollback_pass)
    observed("CN-04.2", f"{intent} {cov_files}", s4 + cov_paths("S4", "S4V6", "S9", arms={"C3"}),
             lease_scope + " S4V6 also checks the lease floor, and S9 applies absolute download and backup guards.")

    snapshots = runs / "integ4-v1/out/dashboard"
    metrics, flows = [], []
    for path in sorted(snapshots.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if path.name.startswith("metrics") and isinstance(data, dict):
            metrics.append((path.relative_to(runs).as_posix(), data))
        if path.name.startswith("flows") and isinstance(data, dict) and any(
            isinstance(flow, dict) and flow.get("p") is not None for flow in data.get("flows", [])
        ):
            flows.append(path.relative_to(runs).as_posix())
    observed("CN-05", f"{classifier} {ctl} halo/api.py {cov_files}", flows + override + current_override,
             "Guest snapshots expose confidence. " + override_reason, verified=bool(flows) and override_verified)
    observed("CN-05.1", f"{classifier} {ctl} halo/api.py", flows, "Guest flow snapshots expose classification confidence.",
             verified=bool(flows))
    observed("CN-05.2", f"halo/api.py halo/controller.py {cov_files}", override + current_override,
             override_reason, verified=override_verified)
    notices = "THIRD_PARTY_LICENSES.md"
    audit = "docs/audits/LICENSE_AUDIT.md"
    doc("CN-06.1", notices, "The project publishes third-party license notices.")
    for suffix in ("", ".2"):
        if (repo / audit).is_file():
            doc("CN-06" + suffix, f"{notices} {audit} scripts/license_audit.py",
                "The audit cross-checks Python dependency notices and records the provenance of vendored source, model data and media.")
        else:
            add("CN-06" + suffix, PARTIAL, notices, (notices,), "The redistribution audit is pending.")
    observed("CN-07", f"{experiments} {rig} halo/gen.py {setup} analysis/reproduce_evidence.py scripts/make_evidence_archive.sh",
             s1 + step + demo + ["docs/REPLAY.md", "docs/evidence/DIGESTS.sha256"],
             "The replay guide rebuilds and compares digests from archived inputs. Independent live reproduction of the guest measurements remains open.")
    doc("CN-08", f"{limits} {arch} analysis/build_evidence.py",
        "The platform statement and limitations describe the modem, propagation delay and hardware boundary.")
    credential = "docs/CREDENTIAL_AUDIT.md"
    for suffix in ("", ".1"):
        add("CN-09" + suffix, PARTIAL, ".gitignore .env.example scripts/credential_audit.py",
            (credential, ".env.example"), "The regex audit covers the worktree, index and local Git history. See the audit for findings and its detection limits.")
    doc("CN-09.2", ".env.example", "The example file supplies placeholder values.")
    status, recovery_paths, reason = remediation_evidence(runs, coverage)
    observed("CN-10", f"{recovery} halo/policy.py", rollback + safe + s4 + recovery_paths + fault_tests,
             "S4 and S6 exercise bounded leases and recovery. Unit fixtures cover additional enforcement failures.")
    observed("CN-10.1", f"{intent} {recovery}", s4 + recovery_paths + fault_tests,
             "S4 tests timed leases. S6 checks recovery bounds and unit fixtures check SAFE command and attempt deadlines.")
    add("CN-10.2", status, f"{recovery} {dashboard} {cov_files}", recovery_paths, reason)
    observed("CN-10.3", recovery, rollback, "S6 measures reversibility by verified rollback.", verified=rollback_pass)
    observed("CN-10.4", recovery, safe, "S6 measures verified watchdog SAFE entry after process kill.",
             verified=rollback_pass)

    observed("DL-01", f"{classifier} {estimator} {cov_files}", offline + est + m9_paths,
             "The classifier has offline evidence. " + m5_reason)
    observed("DL-02", f"{ctl} halo/policy.py {enforcer}", s1 + step + s4 + safe,
             "The gateway exercises dynamic policy and Linux enforcement under guest workloads.",
             verified=bool(s1 and step and s4 and safe))
    dashboard_fields = [
        ("latency", lambda d: d.get("latency", {}).get("rtt_p95_ms") is not None, "probe RTT percentiles"),
        ("jitter", lambda d: d.get("latency", {}).get("rtt_jitter_ms") is not None, "probe jitter"),
        ("loss", lambda d: d.get("latency", {}).get("loss_pct") is not None, "probe loss"),
        ("throughput", lambda d: any(t.get("throughput_mbit") is not None for t in d.get("tins", {}).get("dl", [])),
         "per-tin download throughput"),
        ("queue depth", lambda d: any(t.get("backlog_bytes") is not None for t in d.get("tins", {}).get("dl", [])),
         "CAKE queue backlog"),
        ("fairness", lambda d: d.get("fairness", {}).get("jain_index") is not None, "Jain index of raw device rates"),
    ]
    ui = runs / "integ4-v1/out/dashboard_check.txt"
    ui_evidence = [ui.relative_to(runs).as_posix()] if ui.is_file() and "ui http=200" in ui.read_text() else []
    for number, (label, present, subject) in enumerate(dashboard_fields, 1):
        evidence = [p for p, data in metrics if present(data)]
        observed(f"DL-03.{number}", dashboard, evidence + (ui_evidence if evidence else []),
                 f"The guest served the dashboard and exported {subject}." if ui_evidence
                 else f"Guest snapshots include {subject}.", verified=bool(ui_evidence))
    observed("DL-03", dashboard, ui_evidence + [p for p, _ in metrics],
             "The guest served the dashboard and exported the live metric families.",
             verified=bool(ui_evidence) and all(any(present(data) for _, data in metrics)
                                                for _, present, _ in dashboard_fields))
    observed("DL-04", experiments, s1 + demo, "The scripts automate baseline and optimized arms and collect raw endpoints.",
             verified=matrix["status"] == "complete")
    observed("DL-05", f"{intent} halo/dashboard.html", s4, "The temporary intent API is exercised by S4.",
             verified=lease_pass)
    for suffix, subject in (("", "the devices, edge, network, data, analytics and UI paths"),
                            (".1", "household devices and the LAN switch"), (".2", "gateway control and shaping"),
                            (".3", "modem, ISP and WAN namespaces"), (".4", "raw evidence and runtime snapshots"),
                            (".5", "the offline scoring pipeline"), (".6", "the LAN browser and API")):
        doc("DL-06" + suffix, arch, f"The architecture diagram identifies {subject}.")
    doc("DL-07", f"{setup} VERSIONS.lock", "The setup guide gives prerequisites, versions, commands, configuration and verification.")
    for suffix, subject in ((".1", "requirements and prerequisites"), (".3", "copyable setup and run commands"),
                            (".4", "rig and API configuration"), (".5", "verification and troubleshooting steps")):
        doc("DL-07" + suffix, setup, f"The setup guide includes {subject}.")
    doc("DL-07.2", f"{setup} VERSIONS.lock requirements-halo.txt",
        "The guide records the validated environment and the version files pin the analysis dependencies.")
    for suffix, subject in (("", "reset, scenario runs, collection and reporting"), (".1", "the scoped reset step"),
                            (".2", "the scripted traffic conditions"), (".3", "the raw run collection"),
                            (".4", "the generated summary and result tables")):
        observed("DL-08" + suffix, demo_files, completed_demos or demo,
                 f"Guest demo reports cover {subject}.", verified=bool(completed_demos))
    for suffix, subject in (("", "hardware, certification, scale and proprietary integration"),
                            (".1", "OpenWrt targets, access links and Wi-Fi"), (".2", "device certification boundaries"),
                            (".3", "household scale, flow churn and high-throughput testing"),
                            (".4", "ISP provisioning and operational integration")):
        doc("DL-09" + suffix, limits, f"The limitations document covers {subject}.")

    observed("EV-01", f"{classifier} {estimator} analysis/train_classifier.py", offline + est,
             "Offline synthetic classification and fixed-rate estimates cover only part of the accuracy evaluation.")
    observed("EV-01.1", f"{classifier} analysis/train_classifier.py", offline,
             "The archive reports macro F1 and calibration on synthetic data.")
    observed("EV-01.2", f"{estimator} {cov_files}", est, m5_reason, verified=m5_pass)
    for suffix, metric, reason in (
        ("", "call_added_p99_ms", "Call p99, jitter and loss have separate endpoints and decisions in the S1 comparison."),
        (".1", "call_added_p99_ms", "S1 quantifies interactive latency versus the C0 baseline."),
        (".2", "call_jitter_ms", "S1 measures and compares call jitter versus C0."),
        (".3", "call_loss_load", "S1 measures and compares call loss under load versus C0."),
    ):
        observed("EV-02" + suffix, experiments, paths("S1", metric) + paths("S1", metric, "C0"), reason,
                 verified=superior("S1", metric, "C0") and (bool(suffix) or all(
                     superior("S1", key, "C0") for key in ("call_jitter_ms", "call_loss_load"))))
    observed("EV-03", f"{intent} {experiments}", tv + s4,
             "S3 tests TV goodput balance. " + lease_scope)
    observed("EV-03.1", experiments, tv, "S3 tests the registered TV Jain criterion.", verified=fair_pass)
    observed("EV-03.2", intent, s4, lease_scope)
    observed("EV-04", f"{estimator} analysis/packet_acceptance.py", s2 + step,
             "M4 reports adaptation, recovery and stability by profile. The 2 s adaptation criterion is profile-dependent.")
    observed("EV-04.1", estimator, s2 + step,
             "The measured adaptation times and unreached outcomes remain subject to the frozen 2 s criterion.",
             verified=all(passed("M4", field, "t_adapt_s") for field in ("S2", "S2X")))
    observed("EV-04.2", estimator, paths("S2", "changes_per_min") + paths("S2X", "changes_per_min"),
             "M4 measures changes per minute during stepped capacity, with longer-term stability unmeasured.")
    observed("EV-05", f"{experiments} {setup}", cpu + demo,
             "The matrix measures guest CPU and the demo documents replay. Physical CPU and independent replication remain open.")
    observed("EV-05.1", "halo/sentinel.py halo/probe_gov.py analysis/packet_acceptance.py", cpu,
             "M12 reports the guest CPU difference against C1. Physical CPE overhead and the C4 confirmatory result are unavailable.")
    observed("EV-05.2", f"{experiments} {setup} {demo_files}", demo,
             "Scripted guest demos have reproducible inputs and reports. An independent replication is unavailable.")
    doc("EV-05.3", "analysis/build_evidence.py analysis/evidence_markdown.py",
        "The report includes endpoints, uncertainty, verdicts, missing runs and requirement-level provenance.")

    audit_path = "analysis/plans/documented_audit.json"
    decisions = json.loads((repo / audit_path).read_text(encoding="utf-8"))
    if source.get("pdf_sha256") and source["pdf_sha256"] != decisions["pdf_sha256"]:
        raise ValueError("documentation audit refers to a different PDF revision")
    records, counts = [], defaultdict(Counter)
    hardware_rows = {
        "CS3-BG-06": ("native", "hybrid", "physical"),
        "CS3-BG-06.3": ("native", "hybrid", "physical"),
        "CS3-CH-01.5": ("physical",),
        "CS3-CN-02": ("physical",),
        "CS3-CN-08": ("vm", "native", "hybrid", "physical"),
        "CS3-DL-09": ("physical",),
        "CS3-DL-09.1": ("physical",),
    }
    validation = report.get("validation", {})
    for item in official:
        id = item["id"]
        if id not in mapping:
            raise ValueError(f"official requirement {id} has no traceability entry")
        status, paths_used, evidence, reason = mapping[id]
        decision = decisions["records"].get(id)
        if status == DOCUMENTED and item["pdf_modality"] == "mandatory" and decision is None:
            raise ValueError(f"mandatory requirement {id} has no documentation audit")
        if decision:
            if item["source"].get("page") is not None and (
                    item["source"]["page"], item.get("clause")) != (decision["page"], decision["clause"]):
                raise ValueError(f"documentation audit disagrees with the official clause for {id}")
            present = [path for path in decision["evidence"] if (repo / path).exists()]
            status = decision["status"] if len(present) == len(decision["evidence"]) else PARTIAL
            reason = decision["rationale"]
            if len(present) != len(decision["evidence"]):
                missing = [path for path in decision["evidence"] if path not in present]
                reason += " Missing evidence: " + ", ".join(missing) + "."
            paths_used = [*paths_used, *present]
            evidence = [*present, audit_path]
        for key in hardware_rows.get(id, ()):
            if entry := validation.get(key):
                evidence.extend(f"docs/evidence/hardware/{source}" for source in entry["sources"])
                reason += f" {entry['class']}. {entry['summary']}"
        files = [*paths_used, *(path.split(":", 1)[0].split(" (", 1)[0] for path in item.get("registry_impl", []))]
        implementation = sorted({path for path in files if (repo / path).exists()})
        record = dict(id=id, pdf_modality=item["pdf_modality"], quote=item["quote"],
                      clause=item.get("clause"), source=item["source"], implementation=implementation,
                      evidence=list(dict.fromkeys(evidence)), status=status, justification=reason)
        if decision:
            record["documentation_audit"] = decision["decision"]
        records.append(record)
        counts[item["pdf_modality"]][status] += 1
    return {"records": records, "counts_by_modality": {key: dict(counts[key]) for key in sorted(counts)},
            "pdf_sha256": source.get("pdf_sha256"),
            "day_01": {"status": NOT_MET if household["status"] == NOT_MET else PARTIAL,
                       "household_workload": household,
                       "reason": "The registered D6 impairment comparisons are pending."}}
