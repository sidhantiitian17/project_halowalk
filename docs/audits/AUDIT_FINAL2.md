[codex] Turn completed.
# HALO-Walk final independent re-audit

**Submission verdict: hold the evaluator package.** The core results survived re-audit. The corrected W17 lease results are supported by the raw kernel snapshots, W26 blocks checkpoint promotion when health evidence is insufficient, and the supplied archive rebuilds both evidence files byte for byte. The remaining release blocker is the evaluator handoff. The replay guide’s default command selects a filename that does not exist at final HEAD, the archive is excluded from Git, and its hardware portion contains reports without the raw inputs needed to rescore them.

I audited `impl/w22-wifi` at `d17b63f7486e5b19a002ff9496089656fef63f3c`. The competition PDF hash matches the evidence ledger. All **134 official IDs** are present, including **99 mandatory** and **17 evaluation** records, with matching wording, clause and modality. All **34 submission-index links** resolve in the audit checkout. All **320 distinct requirement-evidence references** resolve across the checkout and replay archive. I reran **83 focused tests**, rescored archived hardware trials, recomputed selected VM measurements and ran the demo and hardware wrappers in dry-run mode. I did not launch live network trials or rerun the full unit suite. Replay and test outputs went to scratch space outside the repository. The worktree remained clean. [Competition PDF](../../research/sources/README.md) · [Submission index](../../INDEX.md) · [Official traceability matrix](../evidence/EVIDENCE.md#pdf-requirement-traceability)

## Critical findings

None confirmed.

## Major findings

1. **OPEN · Evaluator replay works with an explicit local archive path, but the default handoff fails.** The guide says a successful check prints `OK` for both outputs and defaults to an archive named for the submitting checkout’s short HEAD. At `d17b63f` neither default filename exists. The supplied `halo-evidence-2827efd.tar.zst` is under ignored `dist/`, and the index links the guide and digests without identifying a downloadable archive. With the supplied archive explicitly selected, all member checksums passed and `EVIDENCE.md` and `evidence.json` matched the committed digests. The archive has **13,743 payload members** and SHA-256 `491e7a090965c1db7c88d555d4013d73270b680516ff66eb79d9b146b8bb071e`. The archived hardware directories contain rendered reports. I needed the original external trial directories to rescore hardware. **Minimal fix:** attach the archive to the release, pin its actual filename and SHA-256 in the guide and index, and state that the byte-identical replay covers the evidence report and JSON. Include sanitized hardware scorer inputs if the handoff is meant to support independent hardware rescoring. The missing CH-03 citation from the previous audit is corrected. [Replay guide](../setup/REPLAY.md) · [Submission index](../../INDEX.md) · [Archive input selection](../../scripts/evidence_archive.py) · [Output digests](../evidence/DIGESTS.sha256)

## Minor findings

1. **NEW · The lease scorer can pass a run without verifying the configured kernel timeout.** The W26 contract specifies `expires_at = granted_at + ttl` and kernel timeout `max(1, ttl - 1)`. The scorer verifies the API formula and post-kill emptiness, but its upper timing limit is `expires_at + 0.1 s` and it does not check the configured `timeout` in the active-set snapshots. In an in-memory variation of W17 `S4/C3/r801`, moving the first-empty receipt to **16.08 s** after a **16 s** grant still returned `expired=True`. The real results stand. I checked both active sets in all 12 W17 lease trials and both W26 S4 trials. Every snapshot records a **15 s** kernel timeout. **Minimal fix:** validate the configured timeout in both active-set snapshots and score the observed poll timing separately. Add a regression for an incorrect installed timeout. [Lease scorer](../../analysis/coverage_evidence.py) · [Timing tests](../../tests_halo/test_w26_verification.py) · [Lease contract](../ARCHITECTURE_V2.md)

2. **OPEN · The runtime diagnostic switches are disclosed, and their settings remain unverified for scored runs.** I found no scenario-name dispatch in the controller or enforcement path. `HALO_HEUR_SIZE_ACTS` and `HALO_DEBUG_NO_CTPOLL` still change the runtime behavior. Both default off. The W27 ledger states that the reviewed launch records do not establish their values for scored runs. **Minimal fix:** record the effective values in controller start telemetry and future run manifests. [Controller switches](../../halo/controller.py) · [Conntrack polling](../../halo/controller.py) · [W27 disclosure](../../experiments/w27/W27_REPORT.md)

3. **OPEN · The credential and redistribution statements exceed the documented evidence.** The notices say “No credentials are stored in the repository” and “No proprietary code, data, or media is redistributed.” The published credential scan is pinned to `6dc98f2`. I repeated the repository’s pattern checks on the permitted current checkout and local Git objects and found zero candidates. That result has the scanner’s stated detection limits. The tracked legacy training CSV still lacks a per-capture manifest. I found a provenance gap, with no confirmed licensing violation. **Minimal fix:** publish the scoped scan result for the submission revision, narrow the notices to what the audit establishes, and complete the legacy CSV provenance or exclude it from the distributed package. [Notices](../../THIRD_PARTY_LICENSES.md) · [Published scan](CREDENTIAL_AUDIT.md) · [Dataset provenance](LICENSE_AUDIT.md)

## Measurements and evidence classes

| Evidence | Re-audit result |
| --- | --- |
| **Preregistered KVM matrix** | **228/228** planned runs scored, with both registered hashes matching. In S1, FIFO → HALO median added call p99 was **599.567 → 1.094 ms**, jitter **0.7434 → 0.3294 ms**, and load loss **0.5942% → 0%**. The registered S1 call-p99 comparison with static CAKE was equivalent within its stated band. |
| **Registered M4, KVM** | At **50→10 Mbit/s**, median adaptation **2.40 s**, recovery **15.12 s**, and **0** steady-state download rate changes/min gave **FAIL**. At **100→20 Mbit/s**, **1.60 s**, **14.63 s**, and **0** gave **PASS**. Both recovery medians met the **30 s** threshold. The **30→6** misses belong to diagnostic and candidate cohorts. |
| **M4 follow-ups, KVM** | `final-w22` `r947–r949` at `c661358` passed **3/3**, with adaptation **1.70/1.80/1.80 s** and recovery **15.51/3.24/15.51 s**. `final-w26` `r966–r968` at `a124901` passed **2/3**, with adaptation **1.90/1.70/2.40 s** and recovery **2.25/15.31/1.74 s**. All six recorded zero steady-state changes/min. `r968` missed the adaptation threshold. |
| **M12, KVM** | The registered C3 controller-process median was **0.3748%** of one core. C1 runs no HALO controller and is assigned zero controller CPU. The `final-w22` samples independently recomputed to **0.3998%, 0.3498%, 0.3498%**. The tested C3 process passes the **2%** criterion. Confirmatory C4, total gateway overhead and physical CPU remain unverified. |
| **W17 leases, KVM** | **6/6 IPv4 and 6/6 IPv6** had a 16 s API interval, two active kernel entries with 15 s timeouts, post-kill emptiness and a passing bulk floor. First-empty polls were **15.014–15.069 s** after the harness grant. The IPv6 override evidence establishes kernel writes. S5/S5V6 recorded zero preceding misclassifications, leaving live correction efficacy partial. |
| **W26 regression and SAFE, KVM** | All **10 jobs** exited zero, all **9 scenario jobs** recorded clean guest restoration, and the guest suite recorded **667 passed, 2 xfailed**. S6 verified rollback in **3/3** trials. Detection took **1.525–1.527 s**, restore logged **0.000 s** at recorded precision, and kill to verified SAFE took **0.048–0.054 s**. These trials exercise regression rollback and process-kill SAFE. The focused tests cover shadow timeout and insufficient health evidence. |
| **W26 call and lease replay, KVM** | S4 `r964–r965` whole-call p99 was **39.6/41.5 ms**, and post-expiry p99 was **22.5/18.4 ms**. First-empty polls were **15.054/15.035 s** after grant. Minimum one-second bulk goodput was **3.146 Mbit/s** in each run against a **0.95 Mbit/s** floor. S1 `r969` whole-call p99 was **16.7 ms**. All three had **0%** whole-call loss. The p99 values here are absolute one-way delay. |
| **Native host-kernel namespaces** | Retained evidence records **30/30** in the earlier phase and a separate **3/3** M4 pass on `4217aa9`. The latter records **1.80/1.80/1.90 s** adaptation and **15.53–15.73 s** recovery. The bottleneck and endpoints are modeled in this class. |
| **Hybrid · `20261206T082959.527331Z`** | Raw rescoring reproduced **9/9 verified trials** and **stage INCOMPLETE**. The inner checkpoint records module-unload failures, and the outer restore diff is empty. Download UDP-echo RTT p95 medians were **81.22/840.23/862.42 ms**, and goodput medians were **8.96/9.48/10.39 Mbit/s**, in HALO/static/off order. These are descriptive results from three trials per arm over physical venue Wi-Fi with an emulated WAN. |
| **Physical · `20261206T081302.271358Z`** | Raw rescoring reproduced the complete report, **9/9 verified trials** and **327,213,623 USB bytes** through restoration. HALO/static median upload goodput was **2.35/2.37 Mbit/s**, with off-arm trials at **32.99–64.25 Mbit/s**. Path counters and CAKE tin deltas establish traversal and enforcement on the tested IPv4 topology. The submission explicitly disclaims a physical QoS benefit. |

[Registered evidence](../evidence/EVIDENCE.md) · [W26 raw VM export](../setup/REPLAY.md) · [W17 raw VM export](../setup/REPLAY.md) · [Follow-up score ledger](../../experiments/w27/W27_REPORT.md) · [Raw hardware evidence](../evidence/hardware/README.md)

## Code, deliverables and failure history

- **Observation and enforcement.** I found no application payload decryption in the HALO path. Classification uses protocol headers, sizes, timing, conntrack and kernel counters. IPv4 NFLOG and the Ethernet mirror truncate copies at the ports for supported headers. Archived KVM and native canaries cover IPv4 copies of **24/28/64 bytes** and a **58-byte** IPv6 mirror copy. The active filter excludes unsupported encapsulations and IPv6 extension chains. Linux `tc` CAKE and nftables provide inspectable enforcement, with IPv4 and routed IPv6 exercised in KVM. [Packet observation audit](CAPTURE_AUDIT.md) · [Kernel enforcement](../../halo/enforcer.py)

- **Verification and recovery.** The explicit-policy path uses a monotonic shadow deadline, process-group termination on timeout, tentative apply, kernel read-back and a health window. Measured `NEUTRAL` or `IMPROVED` can promote the checkpoint. Sparse data or a verifier error after apply invokes rollback. A failed restore escalates to SAFE, and the dashboard exposes the outcome. Routine autorate uses shielded direct application. CAKE host isolation and metered UDP admission support the observed S4 bulk floor. Authenticated device overrides have no application-level TTL ceiling or lease quota, so broader starvation prevention and boundedness remain partial. [Controller and verifier](../../halo/controller.py) · [Architecture contract](../ARCHITECTURE_V2.md) · [Override API](../../halo/api.py)

- **Deliverables.** The runtime, estimator, policy engine, dashboard and intent API, baseline harness, scripted demo, evidence report and JSON, setup guide, architecture and sequence diagrams, limitations, official matrix, and offline slide deck with speaker notes are present. The archived dashboard receipts cover all six requested metric families. The setup guide includes prerequisites, versions, commands, configuration and verification. The demo and both hardware wrappers completed their dry runs. [Submission index](../../INDEX.md) · [Setup and live-demo instructions](../setup/SETUP.md) · [Offline presentation](../presentation/index.html)

- **Failed experiments.** The W21 rejection is preserved at **5/24** M4 passes against the ledger’s **17/24** baseline, with CPU jobs stopped after the host-diff failure. The hardware notes retain the USB aborts, the regulatory-domain deviation, the failed concurrent STA/AP attempts on the tested RTL8852AE/`rtw89` combination, and the hybrid `INCOMPLETE` stage verdict. The `final-w22` unit failure (**6 failed, 643 passed, 2 xfailed**) remains in the campaign log alongside the separate `final-w24u` (**649 passed, 2 xfailed**) and W26 results. [Campaign log](../../experiments/PLAN.md) · [W21 scores](../evidence/hardware/w21_score_s2.txt) · [Hardware failure and restoration notes](../evidence/hardware/FAILURE_RESTORATION.md)

## Verdict by official requirement ID

IDs omit the common `CS3-` prefix. Ranges are inclusive. **V** means verified within the stated evidence class, **P** means partial, **D** means documented, and **N/A** means context only.

| IDs | Audit verdict and scope |
| --- | --- |
| BG-01, BG-01.1–.7 | **V**. All seven activities met their thresholds concurrently in six KVM C3 S9 runs. |
| BG-02, BG-03, BG-03.1–.4, BG-08 | **D**. Queueing context and the observe, schedule and adapt design are described. |
| BG-04 | **P**. Protection and bulk progress are workload-scoped. |
| BG-04.1–.2 | **V** for S1 call protection and measured S4 bulk progress. |
| BG-05, BG-05.2 | **V** for the inspectable implementation and measured experiments. |
| BG-05.1, BG-06, BG-06.1–.4 | **D** for open interfaces and prototype boundaries. |
| BG-07 | **N/A**. |
| CH-01, CH-01.2–.3, CH-01.7 | **P**. Classification accuracy is mainly synthetic, capture canaries cover exercised headers, and health verification covers explicit transactions. |
| CH-01.1, CH-01.4–.6 | **V** for intent-aware operation, capacity estimation, queueing and shaping in tested profiles. |
| CH-02, CH-02.3 | **P** for the broader fairness requirement. |
| CH-02.1–.2 | **V** for temporary intent and the paired W17 work-call workload. |
| CH-03 | **P**. Separate module suites exist and the missing evidence citation is fixed. |
| CH-04, CH-04.1–.5 | **D**. Inputs, outputs, states, failure handling and success conditions are described. |
| CH-05, CH-05.2 | **P**. Offline model accuracy improves, and the live gate retains the heuristic. |
| CH-05.1 | **V** for the deterministic baseline comparison. |
| UC-01, UC-01.2 | **V** for the KVM call-protection illustration. |
| UC-01.1 | **P**. The onset data does not isolate the bulk queue. |
| UC-02, UC-02.1–.2 | **V** within KVM. The registered 100→20 workflow shows recalculation and improved call delay, with lower bulk goodput. Direct modem queue recovery comes from the separate three-run diagnostic. |
| UC-03, UC-03.1 | **V** for the game and TV illustration and its game-latency endpoint. |
| UC-03.2, UC-04 | **P** for broader household service quality and independent live reproduction of additional scenarios. |
| CN-01 | **D**, with source inspection supporting the no-decryption constraint. |
| CN-02 | **V**. Inspectable CAKE and nftables enforcement, with separate physical IPv4 traversal and enforcement evidence. |
| CN-03 | **P** as a broad support claim. Both child requirements have scoped evidence. |
| CN-03.1–.2 | **V** in exercised IPv4 and routed IPv6 workloads, including the IPv6 lease and override writes. |
| CN-04, CN-04.2 | **P**. Bulk progress is measured under admitted leases. The broader override and saturation cases remain open. |
| CN-04.1 | **V** for S6 rollback. |
| CN-05, CN-05.2 | **P**. The override writes were verified without a preceding observed live misclassification. |
| CN-05.1 | **V** for exposed confidence. |
| CN-06, CN-06.2 | **P** for redistribution assurance. The matrix says **DOCUMENTED** and identifies the missing legacy provenance. |
| CN-06.1, CN-08, CN-09.2 | **D** for notices, emulation labeling and the fictitious example credential. |
| CN-07, CN-09, CN-09.1 | **P**. Offline report replay passed with an explicit archive path, evaluator handoff is open, and the credential scan has bounded coverage. |
| CN-10, CN-10.1 | **P** for overall boundedness, including overrides. |
| CN-10.2–.4 | **V** for observability, rollback and verified watchdog SAFE in the exercised recovery paths. |
| DL-01 | **P** for the combined traffic-class and capacity estimator evidence. |
| DL-02, DL-03, DL-03.1–.6, DL-04, DL-05 | **V** for dynamic enforcement, the dashboard and all six metric families, baseline automation and the intent API. |
| DL-06, DL-06.1–.6, DL-07, DL-07.1–.5 | **D**. The architecture and setup guide cover all requested elements. |
| DL-08, DL-08.1–.4 | **V** from archived guest demonstrations of reset, condition injection, collection and reporting. |
| DL-09, DL-09.1–.4 | **D** for hardware, certification, scale and proprietary-integration limitations. |
| EV-01, EV-01.1 | **P** for representative classification accuracy. |
| EV-01.2 | **V** for the tested fixed-rate emulated capacity cells. |
| EV-02, EV-02.1–.3 | **V** for registered S1 latency, jitter and loss reductions versus FIFO. |
| EV-03, EV-03.2 | **P** for fairness and starvation beyond the exercised workloads. |
| EV-03.1 | **V** for the registered S3 TV Jain criterion. |
| EV-04, EV-04.1–.2 | **P**. Adaptation depends on profile and revision. Stability evidence covers short stepped runs. |
| EV-05, EV-05.1–.2 | **P** overall. Measured C3 guest process CPU passes. Physical CPU, confirmatory C4, and independent live reproduction remain open. |
| EV-05.3 | **D**. The evidence classes, metrics and cohorts are explained. The archive handoff needs correction. |

## Previous finding closeout

| Previous finding | Status |
| --- | --- |
| Major 1 · Twelve false W17 lease failures | **RESOLVED.** All 12 receipts support the corrected outcome. The new scorer coverage gap is listed above. |
| Major 2 · Unverified promotion to last-known-good and unbounded shadow check | **RESOLVED.** Timeout and sparse/error paths retain or restore the checkpoint in focused tests. W26 S6 confirms measured regression rollback and watchdog SAFE. |
| Major 3 · Evidence replay and missing CH-03 citation | **OPEN.** The citation and byte-identical offline replay are fixed. Evaluator delivery, default filename and hardware replay scope still need correction. |
| Major 4 · M4 cohort misattribution | **RESOLVED.** The README, limitations and deck separate registered, diagnostic and follow-up cohorts. The ledger gives per-run adaptation, recovery and stability. |
| Major 5 · Overbroad starvation claim | **RESOLVED.** The claim is scoped to admitted leases and measured workloads. The broader requirements remain partial. |
| Major 6 · Legacy checklist presented as current | **RESOLVED.** Both historical documents and their index entries point readers to current acceptance evidence. |
| Minor · Nominal one-second lease margin | **RESOLVED.** The documentation accounts for acknowledgement timing and distinguishes pre-W24 receipts from the W26 live results. |
| Minor · Diagnostic runtime switches | **OPEN.** Disclosed. Effective values for scored runs remain unrecorded. |
| Minor · Credential and redistribution wording | **OPEN.** The permitted current scan found zero candidates. The published wording and legacy dataset provenance still need correction. |
| Minor · Historical CPU, NAT and capture wording, and hardware failure links | **RESOLVED.** The README dates the older gaps, describes the active copy boundaries and links the failure and restoration history. |

**Overall submission-readiness verdict: hold for the evaluator handoff.** The current package supports a scoped prototype submission, including the emulated QoS results and physical IPv4 traversal and enforcement. Release it with a judge-accessible archive, a replay command pinned to that artifact, and an explicit statement of which hardware evidence can be rescored from the delivered files.
