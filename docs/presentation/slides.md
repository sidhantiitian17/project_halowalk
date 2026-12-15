# HALO-Walk presentation

---

## HALO-Walk

*Case Study 3*

Intent-aware adaptive QoS for mixed home broadband traffic.

- **Protect interactive traffic**. Keep calls and gaming responsive when bulk downloads compete for the same link.
- **Adapt at the gateway**. Estimate available capacity, shape traffic with Linux CAKE and admit time-limited user intents.

The preregistered matrix used emulation (disposable KVM guest).

**Speaker notes**

The framing comes from the Case Study 3 PDF, pp. 2–3, as recorded in analysis/requirements.json. PLAN.md records the campaign platform and measurements.

---

## One link, different traffic needs

*Problem*

- **Calls, voice and gaming**. Interactive packets need low delay, low jitter and low loss.
- **Adaptive video**. Several TVs need enough sustained goodput to play without stalls.
- **Downloads, updates and backups**. Elastic traffic can use spare capacity and should keep making progress under load.

A full queue can keep the link busy while making the call unusable. Changing access capacity makes a fixed shaper rate drift from the real bottleneck.

**Speaker notes**

See CS3-BG-01 through BG-06, CS3-CH-01 and CS3-UC-01 through UC-03 for the clauses taken from the brief. The rig exercises generated calls, gaming, TVs and downloads. See the evidence report for coverage of voice, software updates, cloud backup and the composite household workload.

---

## From PDF requirements to evidence

*Requirements*

**Implementation and verification map**

| Clauses (team-assigned IDs) | Implementation and evidence |
| --- | --- |
| CH-01, DL-01/02, CN-01/02/03/05 | Metadata classification and correction, link estimator, CAKE/nftables, IPv4 and IPv6 scenarios |
| CH-02, CN-04/10, DL-05 | Admitted UDP leases, S4 bulk floor, rollback and verified SAFE |
| CH-03/04, DL-06 | Independent modules with documented interfaces, state transitions and failure handling |
| DL-03/04/07–09, CN-06–09 | Dashboard, experiments, setup and demo, limitations, licenses, run artifacts and environment credentials |
| CH-05 | Heuristic and optional ML path. The heuristic is the live C3 arm. |

**Official PDF traceability**

| VERIFIED (emulation) | PARTIAL | NOT MET | NOT APPLICABLE | DOCUMENTED |
| --- | --- | --- | --- | --- |
| 55 | 34 | 0 | 1 | 44 |

**Speaker notes**

Clause IDs are team-assigned and use the CS3 prefix. PDF modality distinguishes mandatory constraints, illustrative use cases and evaluation criteria. See docs/evidence/EVIDENCE.md for per-record implementation, modality and evidence status. NAT and routed IPv4 were exercised in integ-v1 and safe-integ1. IPv6 was exercised in integ3-v1 (S7).

---

## From household devices to decision and evidence

*Architecture*

LAN devices → Gateway → Emulated modem and ISP → WAN services and probe reflectors

- **Devices**. Laptop call, gaming client, TVs and bulk download share the gateway.
- **Edge**. Controller estimates, classifies and decides. CAKE and nftables enforce. Watchdog verifies SAFE.
- **Network**. The access bottleneck queues traffic. WAN reflectors support directional delay measurements.
- **Data**. Per-flow counters, probes, telemetry, events and kernel read-backs feed runtime snapshots and raw bundles.
- **Analytics**. The scorer pairs runs, reports registered tests and preserves run provenance.
- **User interface**. The LAN dashboard reads metrics and submits or revokes temporary intents.

**Speaker notes**

See docs/ARCHITECTURE_V2.md for interfaces and sequence diagrams. Upload shaping precedes the access bottleneck. Download CAKE runs on LAN egress after the modem queue.

---

## Classify by traffic behavior

*Control loop*

- **Observe**. Header samples, packet sizes, timing and conntrack counters describe the flow. The classifier consumes metadata.
- **Decide**. The heuristic handles broad traffic classes. Uncertain traffic falls back to Best Effort. Users can correct a classification.
- **Enforce**. The nftables gate enables flow marks and lease rules. CAKE uses the marks to select Bulk, Best Effort, Video or Voice.

IPv4 reply marks are restored from conntrack before download shaping. IPv6 has its own address rules.

**Speaker notes**

CS3-CH-01 and CS3-CN-01/02/03/05. Bounded packet prefixes can extend beyond a short header. Only derived header and flow features are retained. Optional calibrated ML uses sizes, timing and counters. NAT and routed checks ran in integ-v1 and safe-integ1. The IPv6 demo ran in integ3-v1/S7.

---

## Re-estimate capacity as the link changes

*Control loop*

- **Measure**. Reflector probes estimate excess directional delay. WAN counters show achieved rate.
- **Detect and cut**. Combine delay and delivery evidence under load. Shield the rate change and lower the shaper rate to drain queues.
- **Reopen and settle**. Reopen in stages after the drop. Settle below the estimated capacity to leave headroom.

M4 measures when the shaper is in band and sustained call delay has recovered.

**Speaker notes**

See halo/estimator.py and halo/controller.py. W01 diagnostic and paired runs include integ-v1, w01-base2 and w01-cand2. The frozen analysis/analyze.py definition also checks recovery after capacity returns and rate-change stability.

---

## Give a device a temporary priority budget

*Control loop*

A LAN user selects a device and requests a time-limited call or gaming lease through the authenticated UI or API.

- **Admission**. Check device identity, class, quota and TTL. Use IP/MAC entries for both traffic directions.
- **Budget**. Meter eligible interactive traffic. Excess traffic retains its ordinary classification.
- **Expiry**. Kernel timeouts end the boost even if the controller stops. S4 measures bulk progress and lease expiry.

**Speaker notes**

CS3-CH-02, CS3-CN-04, CS3-DL-05. S4 checks the registered bulk floor and kernel expiry under lease abuse. Exploratory S4 in integ3-v1 met M7 with call p99 19–22 ms. See also safe-integ1 for S4.

---

## A shared rig for four baselines

*Evaluation*

Linux namespaces emulate LAN devices, the gateway, a modem with a rate-limited FIFO and ISP delay. The rig applies the same workloads and link impairments across arms.

**Experiment arms**

| Arm | Configuration |
| --- | --- |
| C0 | FIFO without gateway shaping |
| C1 | Static CAKE at the plan-based rate |
| C1L | Static CAKE given the low-phase capacity in advance |
| C2U | Upstream cake-autorate, with the same plan-based ceiling as C1 |
| C3 | HALO with the deterministic heuristic |

**Speaker notes**

C1L is a low-rate oracle for the S2 trade-off. The fair C2U configuration was checked in c2u-fair1. See confirm/PREREG.md for the KVM guest configuration.

---

## Freeze the questions before the runs

*Evaluation*

- **Design**. Fresh seeds, 12 planned repetitions per main cell and randomized arm order within each block.
- **Comparisons**. Exact paired Wilcoxon tests with Bonferroni within scenario, Hodges–Lehmann shifts and Walsh intervals.
- **Acceptance**. Team-defined M1–M12 criteria, frozen before the runs, and exact sign-test median intervals. Publish invalid and missing runs and retain adverse and inconclusive results.

Primary questions cover S1 call delay, S2X post-drop delay and bulk goodput, S3 gaming and TV fairness, and the team-defined M4, M7, M11 and M12 checks. The brief sets no numeric thresholds.

**Speaker notes**

See .orchestra/runs/impl/confirm/PREREG.md and confirm_v2.json. Pair only matching repetitions and seeds. The scorer withholds decisions when planned blocks are incomplete. M2 retains its registered Mann–Whitney/Holm rule. Frozen matrix inputs are confirm2-c1, confirm2-c2, confirm2-c3 and confirm2-c4. See the evidence packet for run inventory.

---

## A download starts during a call

*UC-01 · S1*

**Confirmatory medians**

| Arm | Complete runs | Added call p99 (ms) | Bulk goodput (Mbit/s) |
| --- | --- | --- | --- |
| C0 | 12 | 599.6 (n=12) | 17.46 (n=12) |
| C1 | 12 | 1.158 (n=12) | 16.05 (n=12) |
| C3 | 12 | 1.094 (n=12) | 16.05 (n=12) |

**Paired added p99 delay in ms**

| Contrast | Pairs | HL shift | Walsh interval | Exact p (superiority) | Decision |
| --- | --- | --- | --- | --- | --- |
| C3 vs C0 | 12 | -598.46125 | [-598.5035, -598.393] | 1/4096 | superior |
| C3 vs C1 | 12 | -0.05925 | [-0.087, 0.015] | 1 | equivalent |

Exploratory demo runs measured 600 ms added call p99 on FIFO, 1.1–1.2 ms on static CAKE and 1.06–1.08 ms on HALO.

**Speaker notes**

CS3-UC-01, PDF p. 2. The exploratory values come from two demo repetitions in integ3-v1. Added p99 is load-window p99 one-way delay minus the pre-load median. Frozen matrix inputs are confirm2-c1, confirm2-c2, confirm2-c3 and confirm2-c4. See the evidence packet for run inventory.

---

## Access capacity drops from 100 to 20 Mbit/s

*UC-02 · S2X*

**Confirmatory medians**

| Arm | Complete runs | Low-phase added call p99 (ms) | Bulk goodput (Mbit/s) | Adaptation (s) |
| --- | --- | --- | --- | --- |
| C1 | 12 | 599.5 (n=12) | 66.21 (n=12) | +inf (n=12) |
| C2U | 12 | 132.5 (n=12) | 60.52 (n=12) | 4.85 (n=12) |
| C3 | 12 | 101.3 (n=12) | 51.64 (n=12) | 1.6 (n=12) |

**Paired added p99 delay in ms**

| Contrast | Pairs | HL shift | Walsh interval | Exact p (superiority) | Decision |
| --- | --- | --- | --- | --- | --- |
| C3 vs C1 | 12 | -500.3105 | [-504.017, -496.18] | 1/4096 | superior |
| C3 vs C2U | 12 | -33.1645 | [-37.751, -28.993] | 1/4096 | superior |

Registered S2X median adaptation (s): 1.6. Exploratory builds adapted within the Team-defined 2 s target in 9/9 runs at this drop size.

**Speaker notes**

CS3-UC-02, PDF p. 2. Exploratory runs include integ-v1, w01-cand2 and w06-cand. W06 was an experimental branch. Low-phase added call p99 covers the step-down phase. Bulk goodput is for the full transfer. The 100→20 illustration uses S2X and the 50→10 M4 check uses S2. Frozen matrix inputs are confirm2-c1, confirm2-c2, confirm2-c3 and confirm2-c4. See the evidence packet for run inventory.

---

## Three streaming TVs share a link with gaming

*UC-03 · S3*

**Confirmatory medians**

| Arm | Complete runs | Added game p99 (ms) | Demand-normalized TV Jain |
| --- | --- | --- | --- |
| C1 | 12 | 1.118 (n=12) | 1 (n=12) |
| C3 | 12 | 0.7459 (n=12) | 1 (n=12) |

**Paired added p99 delay in ms**

| Contrast | Pairs | HL shift | Walsh interval | Exact p (superiority) | Decision |
| --- | --- | --- | --- | --- | --- |
| C3 vs C1 | 12 | -0.2085 | [-0.6305, 0.2705] | 1 | equivalent |

The TV Jain metric compares each TV’s achieved media rate with its demand-based fair share. Confirmatory M6 is PASS.

**Speaker notes**

CS3-UC-03, PDF p. 2. The exploratory integ-v1 run met M6. TV fairness here is the analyzer's demand-normalized Jain index. Exact design pairs C3 with C1 on the same seeded workload. Frozen matrix inputs are confirm2-c1, confirm2-c2, confirm2-c3 and confirm2-c4. See the evidence packet for run inventory.

---

## Kill the controller and verify SAFE

*Safety · S4 and S6*

- **Explicit policy change**. Bounded shadow check, apply and read back. Regression or insufficient health evidence after apply restores the last known good policy.
- **Controller death**. The watchdog fences ownership, closes the marking gate, flushes priority state and restores configured SAFE CAKE rates.
- **Kernel verification**. Read back the closed gate and both shapers before recording SAFE. The Best Effort path stays available.

**Confirmatory safety checks**

| Bulk floor + expiry (M7) | Rollback + SAFE (M11) | Median kill to SAFE (s) |
| --- | --- | --- |
| PASS | PASS | 0.07718 |

Exploratory SIGKILL → verified SAFE took 0.06–0.09 s in the demo runs.

**Speaker notes**

CS3-CN-04 and CS3-CN-10. The exploratory demo timing comes from integ3-v1 (S6). In safe-integ1, SIGKILL → SAFE was 0.08 s. Measured restore is timed from the regression verdict. Frozen matrix inputs are confirm2-c1, confirm2-c2, confirm2-c3 and confirm2-c4. See the evidence packet for run inventory. Final-w26 guest follow-up: S6 verified rollback in 3/3 runs with regression detection in 1.525–1.527 s and kill to SAFE in 0.048–0.054 s. See the raw citations in the evidence report.

---

## Inspect the gateway while traffic runs

*Dashboard and demo*

- **Live telemetry**. See link state, probe latency, jitter and loss, CAKE tin throughput and backlog, and device bytes.
- **Fairness and intents**. Read the Jain index of raw per-device download throughput. Grant or revoke an intent and inspect kernel expiry.
- **Scripted evidence**. Reset the rig, run selected conditions, collect traces and generate a scored report.

Open /ui from the rig LAN and load metrics with the API bearer token. The full demo exercises S1, S2, S4, S6 and IPv6 S7.

**Speaker notes**

CS3-DL-03/05/08. integ3-v1 ran the demo twice and verified live probe metrics. integ4-v1 verified that fairness populated after devices accumulated traffic. The dashboard fairness and S3 demand-normalized TV fairness measure different quantities.

---

## Frozen adaptation results on smaller links

*Limitations · M4*

Registered S2 (50→10) median adaptation (s): 2.4. Exploratory runs took 2.39–2.59 s at 50→10 (integ4-v1) and 2.19–2.79 s at 30→6 (w06-base, w06-cand). Team-defined target: 2 s.

**Instrumented C3 medians**

| Measure | 50→10 Mbit/s | 30→6 Mbit/s |
| --- | --- | --- |
| Detection (s) | 0.3363 | 0.3366 |
| Decision (s) | 0.1007 | 0.1006 |
| Enforcement (s) | 0.0009058 | 0.0008175 |
| Queue at detection (B) | 1.521e+05 | 114497 |
| Queue recovery (s) | 1.405 | 0.8974 |
| Full-drain model (s) | 0.4591 | 0.4966 |
| Registered adaptation (s) | 2.4 | 2.3 |
| Adaptation minus model (s) | 1.94 | 1.802 |

Archive replay showed a delay rebound after reopening at 50→10. At 30→6, a physical drain limit was plausible. Instrumented queue samples test that explanation.

**Speaker notes**

50→10 took longer than the Team-defined 2 s target in integ4-v1; 30→6 did too in w06-base and w06-cand. Archive replay found 0.28–0.34 s detection and about 0.10 s vote-to-cut. At 50→10, renewed delay after reopen supports a controller contribution. At 30→6, a physical drain limit was plausible and archive modem occupancy was unavailable because the sampler could not parse the output. Instrumented run m4diag1 tests that hypothesis. The optimistic zero-new-inflow full-drain model includes observed detection time and inherited backlog divided by the new link rate. Its residual includes everything outside the model, including ongoing arrivals and the latency window. The registered result uses the frozen, team-defined M4 scoring. Post-registration 50→10 results were 3/3 in final-w22 and 2/3 in final-w26, 5/6 within the Team-defined 2 s target; the other run took 2.40 s. See W27_REPORT.md for per-run scores.

---

## Traffic onset and bulk goodput still matter

*Limitations · trade-offs*

With 32 simultaneous TCP slow starts, whole-call p99 reached 201–207 ms on static CAKE and 205–206 ms on HALO. The modem buffer sits ahead of the gateway’s download shaper.

**Exploratory 50→10 S2 trade-off**

| Arm | Whole-transfer bulk (Mbit/s) | Low-phase added call p99 (ms) |
| --- | --- | --- |
| C1L | 7.2 | 2.5 |
| C3 | 24.6 | 123–130 |
| C2U | 29.5 | 170–175 |
| C1 | 32.3 | 1199 |

HALO traded roughly 5 Mbit/s of bulk goodput for lower tail delay versus cake-autorate. cake-autorate also recovered faster after the rate rose.

**Speaker notes**

The onset measurements come from s1x32-main and integ-v1. The M3 steady-load window excludes onset. The S2 trade-off uses c2u-fair1, w03-base and integ-v1. C1 has one observation in that comparison. The faster C2U recovery was measured in integ3-v1. See the evidence report for exploratory cohorts and their run paths.

---

## Phone traffic through the HALO gateway

*Hardware validation*

- **physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether)**. 9/9 trials verified, campaign COMPLETE. Phone traffic traversed the gateway and kernel enforcement was verified. The run establishes traversal and enforcement only.
- **hybrid (physical phone over venue Wi-Fi, emulated WAN)**. 9/9 trials verified, stage INCOMPLETE. The inner checkpoint tried to unload nft_nat and nft_ct while the outer guard still used them. Host restoration was verified against the outer snapshot.

Median download UDP echo p95 RTT was 81.2 ms (HALO), 840.2 ms (static CAKE) and 862.4 ms (off). Median download goodput in the same order was 8.96, 9.48 and 10.39 Mbit/s. Each arm had three repetitions. These are descriptive observations.

**Speaker notes**

Sources docs/evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md, docs/evidence/hardware/w23_physical_summary.txt. Sources docs/evidence/hardware/20261206T082959.527331Z/W23_RESULTS.md, docs/evidence/hardware/w23_hybrid_summary.txt, docs/evidence/hardware/README.md.

---

## Qualify production gateways and household workloads

*Product work*

- **Gateway and access link**. Package for specific gateway targets. Measure sustained forwarding, offload interaction, Wi-Fi and DOCSIS, GPON or DSL behavior.
- **Scale and workloads**. Test flow churn, diverse household applications, memory and CPU on physical CPE. Validate classification on consented real traffic.
- **Operational controls**. Authenticate transport, rotate credentials, define roles and test ISP provisioning. Qualify and certify the finished device.

Registered controller CPU (median, % of one core): 0.3748. Guest CPU measurements describe the emulation platform.

**Speaker notes**

CS3-BG-06, CS3-CN-08 and CS3-DL-09. See docs/LIMITATIONS.md. The earlier integ-v1 exploratory measurement was 0.27% of one core across two guest runs. Frozen matrix inputs are confirm2-c1, confirm2-c2, confirm2-c3 and confirm2-c4. See the evidence packet for run inventory.

---

## Run the demo, score the evidence, rebuild the deck

*Reproduce*

Follow docs/SETUP.md for prerequisites, versions and kernel checks. Preview the demo locally and run the live command as root in a disposable Linux guest.

```bash
scripts/demo.sh --dry-run
scripts/demo.sh
```

Follow docs/REPLAY.md to extract and verify the replay archive and rebuild the report against its SHA-256 digests.

```bash
python3 -m analysis.build_deck --evidence docs/evidence/evidence.json --out docs/presentation
```

Open index.html offline. Use the arrow keys to present and the browser print dialog to save a PDF.

**Speaker notes**

The demo produces summary.md, report/report.json, report/per_run.csv and report/report_digest.txt in its run directory. The frozen matrix and diagnostics come from the campaign archive. Frozen matrix inputs are confirm2-c1, confirm2-c2, confirm2-c3 and confirm2-c4. See the evidence packet for run inventory. The M4 diagnostic run is m4diag1.
