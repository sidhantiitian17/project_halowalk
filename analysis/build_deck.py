"""Generate the offline HALO-Walk presentation from the evidence packet."""

import argparse
from dataclasses import dataclass
from html import escape
import json
from pathlib import Path
from string import Template


PENDING = "pending"
BASE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Table:
    caption: str
    headers: tuple
    rows: tuple


@dataclass(frozen=True)
class Cards:
    entries: tuple


@dataclass(frozen=True)
class Command:
    text: str


@dataclass(frozen=True)
class Slide:
    section: str
    title: str
    blocks: tuple
    notes: str


def mapping(value):
    return value if isinstance(value, dict) else {}


def items(value):
    return value if isinstance(value, list) else []


def display(value):
    if value is None or value == "":
        return PENDING
    if isinstance(value, float):
        return f"{value:.4g}"
    return str(value)


def interval(value):
    if not isinstance(value, list) or len(value) != 2 or None in value:
        return PENDING
    return f"[{display(value[0])}, {display(value[1])}]"


def rows(value):
    """Read object records from a JSON list or keyed object."""
    if isinstance(value, dict):
        value = value.values()
    elif not isinstance(value, list):
        return []
    return [entry for entry in value if isinstance(entry, dict)]


def objects(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from objects(child)


class Evidence:
    def __init__(self, data):
        self.confirmatory = mapping(data.get("confirmatory"))
        # The campaign packet can wrap the scorer report with inventory and provenance.
        self.scoring = next(
            (record for record in objects(self.confirmatory) if "scenarios" in record and "acceptance" in record),
            self.confirmatory,
        )
        self.scenarios = mapping(self.scoring.get("scenarios"))
        self.acceptance = rows(self.scoring.get("acceptance"))
        self.diagnostics = data.get("m4_diagnostics", data.get("m4_decomposition"))
        self.traceability = data.get("requirements", data.get("traceability"))
        self.exploratory = data.get("exploratory")
        self.validation = mapping(data.get("validation"))

    def results(self, scenario, arms, metrics):
        data = mapping(self.scenarios.get(scenario))
        endpoints = mapping(data.get("endpoint_summaries"))
        all_summaries = mapping(data.get("metric_summaries"))
        primary = mapping(data.get("primary_summaries"))
        counts = mapping(data.get("complete_runs"))
        body = []
        for arm in arms:
            values = []
            for key, _ in metrics:
                summary = (mapping(mapping(endpoints.get(arm)).get(key))
                           or mapping(mapping(all_summaries.get(key)).get(arm)))
                if not summary and key == data.get("primary_metric"):
                    summary = mapping(primary.get(arm))
                if not summary:
                    for check in self.acceptance:
                        if check.get("scope") == scenario and check.get("arm") == arm:
                            summary = mapping(mapping(check.get("summaries")).get(key))
                            if summary:
                                break
                if summary.get("median") is None:
                    values.append(PENDING)
                else:
                    values.append(f"{display(summary['median'])} (n={display(summary.get('n'))})")
            body.append((arm, display(counts.get(arm)), *values))
        return Table("Confirmatory medians", ("Arm", "Complete runs", *(label for _, label in metrics)), tuple(body))

    def paired(self, scenario, baselines, metric):
        comparisons = mapping(mapping(self.scenarios.get(scenario)).get("comparisons"))
        body = []
        for arm in baselines:
            comparison = mapping(comparisons.get(f"C3 vs {arm}"))
            result = mapping(mapping(comparison.get("metrics")).get(metric))
            body.append((
                f"C3 vs {arm}", display(result.get("n")), display(result.get("hl")),
                interval(result.get("walsh_interval")), display(result.get("p_superiority")),
                display(result.get("decision")),
            ))
        return Table(
            "Paired added p99 delay in ms",
            ("Contrast", "Pairs", "HL shift", "Walsh interval", "Exact p (superiority)", "Decision"),
            tuple(body),
        )

    def check(self, measurement, scenario, arm="C3"):
        for check in self.acceptance:
            if check.get("id") == measurement and check.get("scope") == scenario and check.get("arm") == arm:
                return check
        return {}

    def verdict(self, measurement, scenario):
        check = self.check(measurement, scenario)
        value = check.get("pass")
        if value is True:
            return "PASS"
        if value is False:
            return "FAIL"
        return display(check.get("status"))

    def acceptance_median(self, measurement, scenario, key):
        summaries = mapping(self.check(measurement, scenario).get("summaries"))
        return display(mapping(summaries.get(key)).get("median"))

    def trace_table(self):
        trace = mapping(self.traceability)
        counts = mapping(trace.get("counts_by_status"))
        if not counts:
            counts = {}
            for record in objects(self.traceability):
                status = record.get("status")
                if str(record.get("id", "")).startswith("CS3-") and isinstance(status, str):
                    counts[status] = counts.get(status, 0) + 1
        statuses = ("VERIFIED (emulation)", "PARTIAL", "NOT MET", "NOT APPLICABLE", "DOCUMENTED")
        return Table(
            "Official PDF traceability", statuses,
            (tuple(display(counts.get(status, 0)) if counts else PENDING for status in statuses),),
        )

    def decomposition(self):
        profiles = [
            record for record in objects(self.diagnostics)
            if "profile" in record and ("summaries" in record or any(key.endswith("_median") for key in record))
        ]
        fields = (
            ("detection_s", "Detection (s)"), ("decision_s", "Decision (s)"),
            ("enforcement_s", "Enforcement (s)"), ("backlog_at_detection_bytes", "Queue at detection (B)"),
            ("queue_recovery_s", "Queue recovery (s)"), ("physical_model_bound_s", "Full-drain model (s)"),
            ("t_adapt_s", "Registered adaptation (s)"), ("adapt_minus_model_s", "Adaptation minus model (s)"),
        )
        columns = []
        for profile in ("50->10", "30->6"):
            row = next((
                row for row in profiles
                if str(row.get("profile", "")).replace("→", "->").replace(" ", "") == profile
                and row.get("config", row.get("arm")) == "C3"
                and "m4diag1" in Path(row.get("source") or "m4diag1").parts
            ), {})
            summaries = mapping(row.get("summaries"))
            columns.append({
                key: mapping(summaries.get(key)).get("median", row.get(f"{key}_median"))
                for key, _ in fields
            })
        return Table(
            "Instrumented C3 medians",
            ("Measure", "50→10 Mbit/s", "30→6 Mbit/s"),
            tuple((label, *(display(column[key]) for column in columns)) for key, label in fields),
        )

    def exploratory_caption(self):
        section = mapping(self.exploratory)
        entries = rows(section.get("observations", self.exploratory))
        if entries:
            noun = "entry" if len(entries) == 1 else "entries"
            return f"The evidence packet records {len(entries)} exploratory {noun}."
        if section.get("cohorts"):
            return "See the evidence report for exploratory cohorts and their run paths."
        return "The evidence packet’s exploratory section is " + (
            display(section.get("status")) if section else PENDING
        ) + "."

    def confirmatory_notes(self):
        run_ids = items(self.confirmatory.get("run_ids"))
        if run_ids and all(isinstance(run, str) for run in run_ids):
            return "Confirmatory VM runs " + ", ".join(run_ids) + "."
        return "Frozen matrix inputs are confirm2-c1, confirm2-c2, confirm2-c3 and confirm2-c4. See the evidence packet for run inventory."


def build_slides(e):
    call = ("call_added_p99_ms", "Added call p99 (ms)")
    drop = ("low_phase_added_p99_ms", "Low-phase added call p99 (ms)")
    game = ("game_added_p99_ms", "Added game p99 (ms)")
    bulk = ("bulk_goodput_mbps", "Bulk goodput (Mbit/s)")
    fairness = ("tv_jain", "Demand-normalized TV Jain")
    confirm = e.confirmatory_notes()
    vm = mapping(e.validation.get("vm"))
    vm_followup = ""
    if vm.get("class") and vm.get("summary"):
        vm_followup = f" {vm['class']}. {vm['summary']} See docs/evidence/hardware/README.md for follow-up provenance."
    w26 = mapping(e.validation.get("vm_w26"))
    w26_note = (" Final-w26 guest follow-up: S6 verified rollback in 3/3 runs with regression detection "
                "in 1.525–1.527 s and kill to SAFE in 0.048–0.054 s. See the raw citations in the evidence report."
                if w26 else "")
    m4_followup = (" Post-registration 50→10 results were 3/3 in final-w22 and 2/3 in final-w26, "
                   "5/6 within the Team-defined 2 s target; the other run took 2.40 s. See W27_REPORT.md for per-run scores."
                   if w26 and vm else vm_followup)
    hardware = [mapping(e.validation.get(key)) for key in ("physical", "hybrid")]
    hardware_slides = ()
    if all(entry.get("summary") and entry.get("class") for entry in hardware):
        hardware_slides = (Slide("Hardware validation", "Phone traffic through the HALO gateway", (
            Cards(tuple((entry["class"], entry["summary"]) for entry in hardware)),
            hardware[1].get("detail", ""),
        ), " ".join(
            "Sources " + ", ".join(f"docs/evidence/hardware/{path}" for path in items(entry.get("sources"))) + "."
            for entry in hardware
        )),)
    return (
        Slide("Case Study 3", "HALO-Walk", (
            "Intent-aware adaptive QoS for mixed home broadband traffic.",
            Cards((
                ("Protect interactive traffic", "Keep calls and gaming responsive when bulk downloads compete for the same link."),
                ("Adapt at the gateway", "Estimate available capacity, shape traffic with Linux CAKE and admit time-limited user intents."),
            )),
            "The preregistered matrix used emulation (disposable KVM guest).",
        ), "The framing comes from the Case Study 3 PDF, pp. 2–3, as recorded in analysis/requirements.json. PLAN.md records the campaign platform and measurements."),
        Slide("Problem", "One link, different traffic needs", (
            Cards((
                ("Calls, voice and gaming", "Interactive packets need low delay, low jitter and low loss."),
                ("Adaptive video", "Several TVs need enough sustained goodput to play without stalls."),
                ("Downloads, updates and backups", "Elastic traffic can use spare capacity and should keep making progress under load."),
            )),
            "A full queue can keep the link busy while making the call unusable. Changing access capacity makes a fixed shaper rate drift from the real bottleneck.",
        ), "See CS3-BG-01 through BG-06, CS3-CH-01 and CS3-UC-01 through UC-03 for the clauses taken from the brief. The rig exercises generated calls, gaming, TVs and downloads. See the evidence report for coverage of voice, software updates, cloud backup and the composite household workload."),
        Slide("Requirements", "From PDF requirements to evidence", (
            Table("Implementation and verification map", ("Clauses (team-assigned IDs)", "Implementation and evidence"), (
                ("CH-01, DL-01/02, CN-01/02/03/05", "Metadata classification and correction, link estimator, CAKE/nftables, IPv4 and IPv6 scenarios"),
                ("CH-02, CN-04/10, DL-05", "Admitted UDP leases, S4 bulk floor, rollback and verified SAFE"),
                ("CH-03/04, DL-06", "Independent modules with documented interfaces, state transitions and failure handling"),
                ("DL-03/04/07–09, CN-06–09", "Dashboard, experiments, setup and demo, limitations, licenses, run artifacts and environment credentials"),
                ("CH-05", "Heuristic and optional ML path. The heuristic is the live C3 arm."),
            )),
            e.trace_table(),
        ), "Clause IDs are team-assigned and use the CS3 prefix. PDF modality distinguishes mandatory constraints, illustrative use cases and evaluation criteria. See docs/evidence/EVIDENCE.md for per-record implementation, modality and evidence status. NAT and routed IPv4 were exercised in integ-v1 and safe-integ1. IPv6 was exercised in integ3-v1 (S7)."),
        Slide("Architecture", "From household devices to decision and evidence", (
            "LAN devices → Gateway → Emulated modem and ISP → WAN services and probe reflectors",
            Cards((
                ("Devices", "Laptop call, gaming client, TVs and bulk download share the gateway."),
                ("Edge", "Controller estimates, classifies and decides. CAKE and nftables enforce. Watchdog verifies SAFE."),
                ("Network", "The access bottleneck queues traffic. WAN reflectors support directional delay measurements."),
                ("Data", "Per-flow counters, probes, telemetry, events and kernel read-backs feed runtime snapshots and raw bundles."),
                ("Analytics", "The scorer pairs runs, reports registered tests and preserves run provenance."),
                ("User interface", "The LAN dashboard reads metrics and submits or revokes temporary intents."),
            )),
        ), "See docs/ARCHITECTURE_V2.md for interfaces and sequence diagrams. Upload shaping precedes the access bottleneck. Download CAKE runs on LAN egress after the modem queue."),
        Slide("Control loop", "Classify by traffic behavior", (
            Cards((
                ("Observe", "Header samples, packet sizes, timing and conntrack counters describe the flow. The classifier consumes metadata."),
                ("Decide", "The heuristic handles broad traffic classes. Uncertain traffic falls back to Best Effort. Users can correct a classification."),
                ("Enforce", "The nftables gate enables flow marks and lease rules. CAKE uses the marks to select Bulk, Best Effort, Video or Voice."),
            )),
            "IPv4 reply marks are restored from conntrack before download shaping. IPv6 has its own address rules.",
        ), "CS3-CH-01 and CS3-CN-01/02/03/05. Bounded packet prefixes can extend beyond a short header. Only derived header and flow features are retained. Optional calibrated ML uses sizes, timing and counters. NAT and routed checks ran in integ-v1 and safe-integ1. The IPv6 demo ran in integ3-v1/S7."),
        Slide("Control loop", "Re-estimate capacity as the link changes", (
            Cards((
                ("Measure", "Reflector probes estimate excess directional delay. WAN counters show achieved rate."),
                ("Detect and cut", "Combine delay and delivery evidence under load. Shield the rate change and lower the shaper rate to drain queues."),
                ("Reopen and settle", "Reopen in stages after the drop. Settle below the estimated capacity to leave headroom."),
            )),
            "M4 measures when the shaper is in band and sustained call delay has recovered.",
        ), "See halo/estimator.py and halo/controller.py. W01 diagnostic and paired runs include integ-v1, w01-base2 and w01-cand2. The frozen analysis/analyze.py definition also checks recovery after capacity returns and rate-change stability."),
        Slide("Control loop", "Give a device a temporary priority budget", (
            "A LAN user selects a device and requests a time-limited call or gaming lease through the authenticated UI or API.",
            Cards((
                ("Admission", "Check device identity, class, quota and TTL. Use IP/MAC entries for both traffic directions."),
                ("Budget", "Meter eligible interactive traffic. Excess traffic retains its ordinary classification."),
                ("Expiry", "Kernel timeouts end the boost even if the controller stops. S4 measures bulk progress and lease expiry."),
            )),
        ), "CS3-CH-02, CS3-CN-04, CS3-DL-05. S4 checks the registered bulk floor and kernel expiry under lease abuse. Exploratory S4 in integ3-v1 met M7 with call p99 19–22 ms. See also safe-integ1 for S4."),
        Slide("Evaluation", "A shared rig for four baselines", (
            "Linux namespaces emulate LAN devices, the gateway, a modem with a rate-limited FIFO and ISP delay. The rig applies the same workloads and link impairments across arms.",
            Table("Experiment arms", ("Arm", "Configuration"), (
                ("C0", "FIFO without gateway shaping"),
                ("C1", "Static CAKE at the plan-based rate"),
                ("C1L", "Static CAKE given the low-phase capacity in advance"),
                ("C2U", "Upstream cake-autorate, with the same plan-based ceiling as C1"),
                ("C3", "HALO with the deterministic heuristic"),
            )),
        ), "C1L is a low-rate oracle for the S2 trade-off. The fair C2U configuration was checked in c2u-fair1. See confirm/PREREG.md for the KVM guest configuration."),
        Slide("Evaluation", "Freeze the questions before the runs", (
            Cards((
                ("Design", "Fresh seeds, 12 planned repetitions per main cell and randomized arm order within each block."),
                ("Comparisons", "Exact paired Wilcoxon tests with Bonferroni within scenario, Hodges–Lehmann shifts and Walsh intervals."),
                ("Acceptance", "Team-defined M1–M12 criteria, frozen before the runs, and exact sign-test median intervals. Publish invalid and missing runs and retain adverse and inconclusive results."),
            )),
            "Primary questions cover S1 call delay, S2X post-drop delay and bulk goodput, S3 gaming and TV fairness, and the team-defined M4, M7, M11 and M12 checks. The brief sets no numeric thresholds.",
        ), "See .orchestra/runs/impl/confirm/PREREG.md and confirm_v2.json. Pair only matching repetitions and seeds. The scorer withholds decisions when planned blocks are incomplete. M2 retains its registered Mann–Whitney/Holm rule. " + confirm),
        Slide("UC-01 · S1", "A download starts during a call", (
            e.results("S1", ("C0", "C1", "C3"), (call, bulk)),
            e.paired("S1", ("C0", "C1"), call[0]),
            "Exploratory demo runs measured 600 ms added call p99 on FIFO, 1.1–1.2 ms on static CAKE and 1.06–1.08 ms on HALO.",
        ), "CS3-UC-01, PDF p. 2. The exploratory values come from two demo repetitions in integ3-v1. Added p99 is load-window p99 one-way delay minus the pre-load median. " + confirm),
        Slide("UC-02 · S2X", "Access capacity drops from 100 to 20 Mbit/s", (
            e.results("S2X", ("C1", "C2U", "C3"), (drop, bulk, ("t_adapt_s", "Adaptation (s)"))),
            e.paired("S2X", ("C1", "C2U"), drop[0]),
            f"Registered S2X median adaptation (s): {e.acceptance_median('M4', 'S2X', 't_adapt_s')}. Exploratory builds adapted within the Team-defined 2 s target in 9/9 runs at this drop size.",
        ), "CS3-UC-02, PDF p. 2. Exploratory runs include integ-v1, w01-cand2 and w06-cand. W06 was an experimental branch. Low-phase added call p99 covers the step-down phase. Bulk goodput is for the full transfer. The 100→20 illustration uses S2X and the 50→10 M4 check uses S2. " + confirm),
        Slide("UC-03 · S3", "Three streaming TVs share a link with gaming", (
            e.results("S3", ("C1", "C3"), (game, fairness)),
            e.paired("S3", ("C1",), game[0]),
            f"The TV Jain metric compares each TV’s achieved media rate with its demand-based fair share. Confirmatory M6 is {e.verdict('M6', 'S3')}.",
        ), "CS3-UC-03, PDF p. 2. The exploratory integ-v1 run met M6. TV fairness here is the analyzer's demand-normalized Jain index. Exact design pairs C3 with C1 on the same seeded workload. " + confirm),
        Slide("Safety · S4 and S6", "Kill the controller and verify SAFE", (
            Cards((
                ("Explicit policy change", "Bounded shadow check, apply and read back. Regression or insufficient health evidence after apply restores the last known good policy."),
                ("Controller death", "The watchdog fences ownership, closes the marking gate, flushes priority state and restores configured SAFE CAKE rates."),
                ("Kernel verification", "Read back the closed gate and both shapers before recording SAFE. The Best Effort path stays available."),
            )),
            Table("Confirmatory safety checks", ("Bulk floor + expiry (M7)", "Rollback + SAFE (M11)", "Median kill to SAFE (s)"), (
                (e.verdict("M7", "S4"), e.verdict("M11", "S6"), e.acceptance_median("M11", "S6", "watchdog_safe_s")),
            )),
            "Exploratory SIGKILL → verified SAFE took 0.06–0.09 s in the demo runs.",
        ), "CS3-CN-04 and CS3-CN-10. The exploratory demo timing comes from integ3-v1 (S6). In safe-integ1, SIGKILL → SAFE was 0.08 s. Measured restore is timed from the regression verdict. " + confirm + w26_note),
        Slide("Dashboard and demo", "Inspect the gateway while traffic runs", (
            Cards((
                ("Live telemetry", "See link state, probe latency, jitter and loss, CAKE tin throughput and backlog, and device bytes."),
                ("Fairness and intents", "Read the Jain index of raw per-device download throughput. Grant or revoke an intent and inspect kernel expiry."),
                ("Scripted evidence", "Reset the rig, run selected conditions, collect traces and generate a scored report."),
            )),
            "Open /ui from the rig LAN and load metrics with the API bearer token. The full demo exercises S1, S2, S4, S6 and IPv6 S7.",
        ), "CS3-DL-03/05/08. integ3-v1 ran the demo twice and verified live probe metrics. integ4-v1 verified that fairness populated after devices accumulated traffic. The dashboard fairness and S3 demand-normalized TV fairness measure different quantities."),
        Slide("Limitations · M4", "Frozen adaptation results on smaller links", (
            f"Registered S2 (50→10) median adaptation (s): {e.acceptance_median('M4', 'S2', 't_adapt_s')}. Exploratory runs took 2.39–2.59 s at 50→10 (integ4-v1) and 2.19–2.79 s at 30→6 (w06-base, w06-cand). Team-defined target: 2 s.",
            e.decomposition(),
            "Archive replay showed a delay rebound after reopening at 50→10. At 30→6, a physical drain limit was plausible. Instrumented queue samples test that explanation.",
        ), "50→10 took longer than the Team-defined 2 s target in integ4-v1; 30→6 did too in w06-base and w06-cand. Archive replay found 0.28–0.34 s detection and about 0.10 s vote-to-cut. At 50→10, renewed delay after reopen supports a controller contribution. At 30→6, a physical drain limit was plausible and archive modem occupancy was unavailable because the sampler could not parse the output. Instrumented run m4diag1 tests that hypothesis. The optimistic zero-new-inflow full-drain model includes observed detection time and inherited backlog divided by the new link rate. Its residual includes everything outside the model, including ongoing arrivals and the latency window. The registered result uses the frozen, team-defined M4 scoring." + m4_followup),
        Slide("Limitations · trade-offs", "Traffic onset and bulk goodput still matter", (
            "With 32 simultaneous TCP slow starts, whole-call p99 reached 201–207 ms on static CAKE and 205–206 ms on HALO. The modem buffer sits ahead of the gateway’s download shaper.",
            Table("Exploratory 50→10 S2 trade-off", ("Arm", "Whole-transfer bulk (Mbit/s)", "Low-phase added call p99 (ms)"), (
                ("C1L", "7.2", "2.5"),
                ("C3", "24.6", "123–130"),
                ("C2U", "29.5", "170–175"),
                ("C1", "32.3", "1199"),
            )),
            "HALO traded roughly 5 Mbit/s of bulk goodput for lower tail delay versus cake-autorate. cake-autorate also recovered faster after the rate rose.",
        ), "The onset measurements come from s1x32-main and integ-v1. The M3 steady-load window excludes onset. The S2 trade-off uses c2u-fair1, w03-base and integ-v1. C1 has one observation in that comparison. The faster C2U recovery was measured in integ3-v1. " + e.exploratory_caption()),
        *hardware_slides,
        Slide("Product work", "Qualify production gateways and household workloads", (
            Cards((
                ("Gateway and access link", "Package for specific gateway targets. Measure sustained forwarding, offload interaction, Wi-Fi and DOCSIS, GPON or DSL behavior."),
                ("Scale and workloads", "Test flow churn, diverse household applications, memory and CPU on physical CPE. Validate classification on consented real traffic."),
                ("Operational controls", "Authenticate transport, rotate credentials, define roles and test ISP provisioning. Qualify and certify the finished device."),
            )),
            f"Registered controller CPU (median, % of one core): {e.acceptance_median('M12', 'CPU', 'cpu_pct_of_core')}. Guest CPU measurements describe the emulation platform.",
        ), "CS3-BG-06, CS3-CN-08 and CS3-DL-09. See docs/LIMITATIONS.md. The earlier integ-v1 exploratory measurement was 0.27% of one core across two guest runs. " + confirm),
        Slide("Reproduce", "Run the demo, score the evidence, rebuild the deck", (
            "Follow docs/SETUP.md for prerequisites, versions and kernel checks. Preview the demo locally and run the live command as root in a disposable Linux guest.",
            Command("scripts/demo.sh --dry-run\nscripts/demo.sh"),
            "Follow docs/REPLAY.md to extract and verify the replay archive and rebuild the report against its SHA-256 digests.",
            Command("python3 -m analysis.build_deck --evidence docs/evidence/evidence.json --out docs/presentation"),
            "Open index.html offline. Use the arrow keys to present and the browser print dialog to save a PDF.",
        ), "The demo produces summary.md, report/report.json, report/per_run.csv and report/report_digest.txt in its run directory. The frozen matrix and diagnostics come from the campaign archive. " + confirm + " The M4 diagnostic run is m4diag1."),
    )


def html_block(block):
    if isinstance(block, Table):
        header = "".join(f'<th scope="col">{escape(cell)}</th>' for cell in block.headers)
        body = "".join(
            "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>" for row in block.rows
        )
        return (
            f'<div class="table-wrap"><table><caption>{escape(block.caption)}</caption>'
            f"<thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>"
        )
    if isinstance(block, Cards):
        return '<div class="cards">' + "".join(
            f'<div class="card"><h2>{escape(heading)}</h2><p>{escape(body)}</p></div>'
            for heading, body in block.entries
        ) + "</div>"
    if isinstance(block, Command):
        return f"<pre><code>{escape(block.text)}</code></pre>"
    return f"<p>{escape(block)}</p>"


def render_html(slides):
    sections = []
    for number, slide in enumerate(slides, start=1):
        content = "\n".join(html_block(block) for block in slide.blocks)
        slide_id = f"slide-{number}"
        sections.append(
            f'<section class="slide" id="{slide_id}" aria-labelledby="{slide_id}-title">\n'
            '<div class="frame">\n'
            f'<p class="section">{escape(slide.section)}</p>\n'
            f'<h1 id="{slide_id}-title">{escape(slide.title)}</h1>\n'
            f'<div class="content">\n{content}\n</div>\n'
            f'<p class="folio">HALO-Walk <span>{number:02d} / {len(slides):02d}</span></p>\n'
            "</div>\n"
            f'<aside class="notes"><h2>Speaker notes</h2><p>{escape(slide.notes)}</p></aside>\n'
            "</section>"
        )
    template = Template((BASE / "deck_template.html").read_text(encoding="utf-8"))
    return template.substitute(slides="\n".join(sections))


def markdown_cell(value):
    return escape(value, quote=False).replace("|", "\\|").replace("\n", " ")


def markdown_block(block):
    if isinstance(block, Table):
        lines = [f"**{block.caption}**", ""]
        for row in (block.headers, ("---",) * len(block.headers), *block.rows):
            lines.append("| " + " | ".join(map(markdown_cell, row)) + " |")
        return "\n".join(lines)
    if isinstance(block, Cards):
        return "\n".join(f"- **{heading}**. {body}" for heading, body in block.entries)
    if isinstance(block, Command):
        return "\n".join(("```bash", block.text, "```"))
    return escape(block, quote=False)


def render_markdown(slides):
    sections = ["# HALO-Walk presentation"]
    for slide in slides:
        sections.append("\n\n".join((
            f"## {slide.title}",
            f"*{slide.section}*",
            *(markdown_block(block) for block in slide.blocks),
            "**Speaker notes**",
            escape(slide.notes, quote=False),
        )))
    return "\n\n---\n\n".join(sections) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, default=Path("docs/evidence/evidence.json"))
    parser.add_argument("--out", type=Path, default=Path("docs/presentation"))
    args = parser.parse_args(argv)

    try:
        data = json.loads(args.evidence.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    except (UnicodeError, ValueError) as error:
        parser.error(f"cannot parse {args.evidence} ({error})")
    if not isinstance(data, dict):
        parser.error(f"{args.evidence} must contain a JSON object")

    slides = build_slides(Evidence(data))
    html = render_html(slides)
    markdown = render_markdown(slides)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "index.html").write_text(html, encoding="utf-8", newline="\n")
    (args.out / "slides.md").write_text(markdown, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
