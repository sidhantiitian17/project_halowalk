# HALO-Walk submission index

> **Start here:** [Final research report and conclusion](FINAL_REPORT.md): the crux, final architecture, best solution, results and limitations in one document.

HALO-Walk addresses the Case Study 3 home gateway problem. A shared bottleneck needs to sustain calls, gaming, voice, adaptive video, downloads, updates and backup as available capacity changes. The prototype aims to protect delay-sensitive traffic, preserve bulk progress and make policy changes observable and reversible. [Official brief citation](research/sources/README.md) · [134-row requirement mapping](docs/REQUIREMENTS_MAPPING.md) · [Reconciled requirement verdicts](research/requirements/REQUIREMENT_STATUS.md)

## Architecture and algorithms

| Stage | Implementation and method |
| --- | --- |
| Observe | The gateway uses bounded packet prefixes, timing and conntrack counters. The deterministic classifier tags coarse traffic classes with confidence and abstention. The optional staged XGBoost bundle uses signed packet sizes, timing and counter features. Offline batch-held-out results favored ML, while the live gate retained the heuristic. [Classifier](halo/classifier.py) · [Capture audit](docs/audits/CAPTURE_AUDIT.md) · [Offline evaluation](results/classifier/README.md) |
| Estimate and shape | Per-reflector delay above a baseline and byte-counter rates feed the directional estimator. It drains below estimated capacity, reopens, settles near a fraction of the estimate and probes upward with a minimum hold. CAKE shapes upload before the access queue and download on LAN egress. [Estimator](halo/estimator.py) · [Probe governor](halo/probe_gov.py) · [Earlier SLoPS derivation](research/m2_link_estimator.md) · [Network diagrams](docs/architecture/architecture.md) |
| Apply intent | The policy bounds rate changes, meters admitted priority traffic, and uses CAKE host isolation and nftables marks. Temporary leases return an API interval of TTL seconds and install a kernel timeout of `max(1, TTL - 1)`. [Policy](halo/policy.py) · [Enforcement](halo/enforcer.py) · [API](halo/api.py) |
| Verify and recover | Explicit policy changes pass a bounded shadow check, tentative apply and kernel read-back, then compare pre/post p95 delay, loss and throughput. Measured neutral or improved health can promote the checkpoint. Regression or insufficient post-apply health triggers rollback. The watchdog fences stale ownership and verifies SAFE fallback shapers. [Verifier](halo/verifier.py) · [Watchdog](halo/watchdog.py) · [Architecture and sequences](docs/ARCHITECTURE_V2.md) |
| Measure | The harness uses scenario arms with paired seeds. Where preregistered, the pair differences feed exact signed-rank tests and Walsh-average bounds, with Bonferroni thresholds and explicit harm guards. Fairness uses Jain’s index `(sum x)^2 / (n * sum x^2)` on observed rates. [Scenarios](scenarios/run.py) · [Analyzer](analysis/analyze.py) · [Statistics](analysis/stats_core.py) · [Research and alternatives](research/README.md) |

## Results by evidence class

| Evidence class | Result |
| --- | --- |
| Preregistered KVM | 228/228 runs scored. S1 median added call p99 was 599.57 ms FIFO and 1.09 ms HALO. Six S9 HALO runs met all seven concurrent activity thresholds. Registered M4 passed at 100→20 Mbit/s and failed at 50→10. C3 process CPU median was 0.3748% of one core. [Registered evidence](docs/evidence/EVIDENCE.md) |
| KVM follow-ups | The 50→10 Mbit/s W22/W26 follow-up passed 5/6. Fourteen W17/W26 lease receipts met the corrected timing contract. W26 S6 restored and verified SAFE in 3/3 trials. [Scores and validation](docs/evidence/hardware/README.md) · [W28 verification](experiments/w28/W28_REPORT.md) |
| Native host-kernel namespaces | The separate `4217aa9` cohort passed M4 in 3/3 at 50→10 Mbit/s. Traffic and bottleneck used the modeled namespace rig. [Native score](docs/evidence/hardware/native-4217aa9-frozen-s2.txt) |
| Hybrid Wi-Fi and emulated WAN | 9/9 verified trials in the final cohort. Median download UDP-echo RTT p95 was 81.22 ms HALO, 840.23 static and 862.42 off. The inner restoration checkpoint left the stage **INCOMPLETE**. [Hybrid report](docs/evidence/hardware/20261206T082959.527331Z/W23_RESULTS.md). Post-hoc re-run after the harness fix (2026-12-07): 9/9, stage verified, **COMPLETE**; download p95 70.88 HALO / 842.67 static / 847.38 off. [Re-run report](docs/evidence/hardware/20261207T112945.008092Z/W23_RESULTS.md) |
| Physical IPv4 | 9/9 verified trials on a phone, gateway and cellular USB tether. Path counters and CAKE tin deltas establish traversal and enforcement. The campaign made no physical QoS benefit claim. [Physical report](docs/evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md) |

Hardware coverage, workload representativeness, CPU overhead and starvation guarantees remain scoped. Downstream shaping cannot directly drain a queue ahead of the gateway. [Limitations](docs/limitations/LIMITATIONS.md) · [Campaign and rejected candidates](experiments/README.md)

## Run, inspect and verify

| Deliverable | Entry point |
| --- | --- |
| Build, rig and guest demo | [Quick start](README.md) · [Setup and hardware recipes](docs/setup/SETUP.md) · [Troubleshooting](docs/setup/troubleshooting.md) · [Demo script](scripts/demo.sh) |
| Submission ZIP and SHA-256 checksum | [Build from a clean checkout](docs/setup/SETUP.md#build-the-submission-zip) · [Archive script](scripts/make_submission_zip.sh) |
| Interfaces and visuals | [Dashboard and explainer site](ui/README.md) · [API](halo/api.py) · [Recorded-number builder](scripts/build_ui_evidence.py) · [Offline slides and notes](docs/presentation/index.html) |
| Documentation figures and traceability | [Results figures](README.md#results-by-evidence-class) · [Image sources](docs/images/SOURCES.md) · [Mapping generator](scripts/make_requirement_mapping.py) · [Figure generator](scripts/make_readme_figures.py) |
| Evidence ledger and replay | [Report](docs/evidence/EVIDENCE.md) · [Machine-readable evidence](docs/evidence/evidence.json) · [Replay](docs/setup/REPLAY.md) · [Archive checksum](docs/evidence/ARCHIVE.sha256) · [Output digests](docs/evidence/DIGESTS.sha256) |
| Review and provenance | [Re-audit](docs/audits/AUDIT_FINAL2.md) · [W28 closeout](experiments/w28/W28_REPORT.md) · [Audit index](docs/audits/README.md) · [Manifest and exclusions](PROVENANCE.md) · [W29 verification report](W29_REPORT.md) · [W30 documentation report](experiments/W30_REPORT.md) |
