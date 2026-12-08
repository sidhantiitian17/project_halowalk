# HALO-Walk

**An adaptive QoS engine for a home broadband gateway (Tata Elxsi Case Study 3).**

## The problem

A home connection is shared by calls, games, video, downloads, updates and backups, and its real capacity changes over time.
When a big transfer fills the queue at the modem, every packet waits behind it, so calls and games stutter on a "fast" link (bufferbloat).
Static traffic shaping helps only if you know the real capacity, and in a real home you often don't.

## The idea: own the queue

HALO runs on the gateway. It shapes traffic just below the link's **currently estimated** capacity, so the queue forms
inside the gateway, where Linux CAKE schedules it fairly by traffic class and by device. It keeps that rate correct as
capacity changes, keeps calls and games in the fast lane using only packet headers, sizes and timing (no payload
decryption), and makes every policy change reversible, with automatic rollback and a watchdog safe state.

## Three headline results

1. **When the real capacity is below the plan rate, HALO keeps calls usable and static shaping does not.** With a real
   phone on real Wi-Fi under a download, echo latency p95 was **840 ms with static CAKE at the 20 Mbit/s plan rate and
   81 ms with HALO**. The path really delivered only about 10 Mbit/s, so static CAKE never became the bottleneck. In a
   pre-registered emulated drop from 100 to 20 Mbit/s, call latency p99 in the low phase was **101 ms with HALO**,
   599 ms with static CAKE and 133 ms with cake-autorate. HALO gave up some bulk throughput in exchange.
2. **On a stable link, HALO is as good as static CAKE and about 550× better than no QoS:** added call latency p99 was
   **1.09 ms** (HALO), 1.16 ms (static CAKE) and **599.57 ms** (plain FIFO).
3. **Safe and light:** a bad change was detected and rolled back in about 1.5 s, the safe state was reached in about
   0.05 s, and the controller used **0.37 % of one CPU core**.

![Real phone over real Wi-Fi: echo tail latency and goodput with no shaping, static CAKE and HALO](docs/images/readme-v4-hybrid.svg)

## Run the demo

On Linux, from the repository root:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-halo.txt httpx2
make
.venv/bin/python -m pytest tests_halo -q     # unit tests, no root needed
scripts/demo.sh --dry-run                    # print the demo plan
sudo scripts/demo.sh --stages S1             # live demo: run it only inside a disposable Linux VM
```

The live demo changes kernel networking, so run it only in a throwaway VM ([setup guide](docs/setup/SETUP.md)). The
dashboard is served at `/ui` by the gateway API.

## Limitations

- **Fast adaptation on deep drops at low rates is not solved:** at 50→10 Mbit/s the pre-registered 2 s adaptation test
  failed (median 2.4 s). Later runs passed 5 of 6.
- **Downloads are shaped after the access link**, so bursts can briefly refill the modem queue when shaping reopens.
- **Real hardware:** a real phone on real Wi-Fi with an emulated WAN showed the benefit above. A real cellular ISP run
  proved that HALO enforces on real traffic, but made no benefit claim. There has been no test on a real ISP router or
  embedded home-gateway hardware.
- **The ML classifier** did better offline but gave no live gain, so the simple heuristic ships. The optional
  natural-language front end is a convenience and does not improve QoS.

## Learn more

- [**Final report**](FINAL_REPORT.md): architecture, algorithms, all results by evidence class, and honest limitations.
- [**Index**](INDEX.md): where every piece of evidence lives.
- [Full limitations](docs/limitations/LIMITATIONS.md) · [Requirement mapping](docs/REQUIREMENTS_MAPPING.md) ·
  [Evidence report](docs/evidence/EVIDENCE.md)

---

# Technical detail

The sections below give the engineering record, including internal work-item references and run identifiers.

## Contents

- [Architecture and control loop](#architecture-and-control-loop)
- [Results by evidence class](#results-by-evidence-class)
- [Requirement mapping](#requirement-mapping)
- [Quick start](#quick-start)
- [Testing and replay](#testing-and-replay)
- [Detailed limitations](#detailed-limitations)
- [Repository map](#repository-map)
- [Provenance](#provenance)

HALO-Walk is an intent-aware Linux gateway prototype. It observes traffic and link conditions, adapts Linux CAKE shapers, and uses nftables to apply per-flow decisions and temporary device priority. Explicit policy changes go through a health check before the controller promotes a recovery checkpoint. [V2 architecture](docs/ARCHITECTURE_V2.md) · [Official brief citation](research/sources/README.md) · [Household workload](docs/evidence/EVIDENCE.md#day-01-household-workload)

## Architecture and control loop

![HALO-Walk current gateway architecture, control plane, kernel packet path and evidence pipeline](docs/images/readme-v4-architecture.svg)

The vector schematic shows the current v2 implementation. It uses a gateway controller, API and watchdog over a shared kernel data plane. The WAN egress shaper manages upload. LAN egress shapes download after packets cross the access link. The rig puts an HTB bottleneck and byte FIFO ahead of the gateway and uses netem for ISP delay. [Original diagram and test topologies](docs/architecture/architecture.md) · [Current implementation and sequence diagrams](docs/ARCHITECTURE_V2.md) · [Research design and alternatives](research/design.md)

1. **Observe.** The collector extracts bounded packet-prefix metadata and pairs it with timestamped directional conntrack byte and packet counters. IPv4 uploads use NFLOG before source NAT. Other sampled paths mirror bounded frame prefixes. Counter differences over a sampling interval yield rates as `8 × Δbytes / Δseconds` in bits per second. One-way probe replies provide direction-specific delay. [Controller](halo/controller.py) · [NFLOG](halo/nflog.py) · [Capture audit](docs/audits/CAPTURE_AUDIT.md)
2. **Classify.** The live heuristic uses packet sizes, timing and counter behavior to identify broad traffic classes. It returns a class, confidence and abstention, with a separate rolling rule for ambiguous UDP. Uncertain traffic goes to Best Effort. The optional two-stage XGBoost bundle starts from signed packet sizes and timing, then uses later counter features. The offline and live gate results scope use of the model. [Classifier](halo/classifier.py) · [Offline evaluation](results/classifier/README.md) · [M9 gate](docs/evidence/EVIDENCE.md#m9--ai-gate-c4-ml-vs-c3-heuristic)
3. **Estimate.** Each directional estimator subtracts a baseline from each reflector's observed one-way delay. It uses achieved rate and excess delay to detect queues and capacity changes. A suspected collapse starts a drain below estimated capacity, then delivery samples taken while queued inform the updated estimate. The controller reopens, settles at a fraction of the estimate and probes upward after a hold. The probe governor changes sampling cadence with link conditions. [Estimator](halo/estimator.py) · [Probe governor](halo/probe_gov.py) · [Earlier SLoPS analysis](research/m2_link_estimator.md)
4. **Decide.** The policy clamps proposed shaper rates to configured ranges and applies slew and timing bounds. It uses class, confidence, override state and traffic demand to choose a tin. Priority admission accounts for estimated traffic against directional budgets. Leases are bounded by TTL and concurrency checks, and metered in the kernel. [Policy](halo/policy.py) · [Intent sequence](docs/ARCHITECTURE_V2.md#intent-request-lease-and-kernel-expiry)
5. **Enforce.** The nftables gate enables priority marking after read-back. Per-flow maps, device entries and metered lease rules select packet marks. Conntrack carries marks across reply paths, and CAKE maps the low mark bits to Bulk, Best Effort, Video and Voice. CAKE host isolation separates competing senders or receivers. A lease reports the API interval as TTL and installs the kernel timeout as `max(1, TTL - 1)` seconds. [Enforcer](halo/enforcer.py) · [Kernel enforcement](docs/ARCHITECTURE_V2.md#edge-control-and-kernel-enforcement)
6. **Verify.** An explicit policy request first runs a bounded scratch-namespace check. The controller tentatively applies the candidate, reads back both shapers and compares before/after one-way delay, loss and throughput. The verifier bootstraps the change in p95 delay, and checks for loss growth or a throughput collapse. Only measured neutral or improved health promotes the last-known-good checkpoint. Routine autorate uses the shielded direct-apply path. [Verifier](halo/verifier.py) · [W26 contract](experiments/w27/W27_REPORT.md#final-w26-guest-follow-up)
7. **Roll back and watch.** Regression or insufficient health evidence after apply triggers restoration and read-back. A failed restore falls through to SAFE. Independently, a stale heartbeat lets the watchdog fence the controller's ownership epoch, close the marking gate and restore configured fallback shapers. It verifies gate wiring and both CAKE rates and records the outcome. [Controller](halo/controller.py) · [Watchdog](halo/watchdog.py) · [SAFE design](research/experiments/safe_state/DESIGN.md)

## Results by evidence class

### Preregistered KVM emulation

The registered tests use paired seed blocks and exact signed-rank tests where specified. Walsh bounds and Bonferroni thresholds govern paired comparisons, including harm guards. S1 found an improvement over FIFO. S2X found lower low-phase call p99 than static CAKE and upstream cake-autorate, with a bulk-goodput penalty against both. S3 found game-latency equivalence against static CAKE and inconclusive TV fairness. Jain fairness is `(Σx)² / (n × Σx²)` for observed rates. The absolute M4 criterion passed for 100→20 Mbit/s and failed for 50→10. Median C3 process CPU was 0.3748% of one core. Six C3 S9 trials met all seven household activity thresholds. [Registered questions and results](docs/evidence/EVIDENCE.md#primary-questions) · [CPU](docs/evidence/EVIDENCE.md#cpu) · [Household workload](docs/evidence/EVIDENCE.md#day-01-household-workload) · [Statistics](analysis/stats_core.py)

![Registered KVM medians and exact intervals for S1 call delay and M4 adaptation](docs/images/readme-v4-kvm.svg)

### KVM follow-ups and native namespaces

At 50→10 Mbit/s later KVM revisions met M4 in **5/6** combined W22 and W26 repetitions. W26 also verified rollback and SAFE in **3/3** S6 trials. The W17/W26 evidence contains **14** receipts meeting the corrected lease timing contract. In a separate native run on revision `4217aa9`, the modeled namespace rig met M4 in **3/3** repetitions at 50→10 Mbit/s. [W26 and W22 source ledger](experiments/w27/W27_REPORT.md#final-w26-guest-follow-up) · [Lease receipts](experiments/w27/W27_REPORT.md#lease-timing-and-diagnostic-switches) · [Native scores](docs/evidence/hardware/native-4217aa9-frozen-s2.txt)

![Follow-up KVM adaptation per S2 repetition with the M4 limit](docs/images/readme-v4-follow-ups.svg)

### Hybrid Wi-Fi and emulated WAN

The final hybrid cohort verified **9/9** trials. Median download UDP-echo RTT p95 was **81.22 ms** with HALO, **840.23 ms** with static CAKE and **862.42 ms** with shaping off. The inner checkpoint mismatch left the stage **INCOMPLETE**. The outer host snapshot verified separately. [Hybrid campaign](docs/evidence/hardware/20261206T082959.527331Z/W23_RESULTS.md) · [Restoration record](docs/evidence/hardware/FAILURE_RESTORATION.md)

![Hybrid cohort UDP echo tail latency and transfer goodput under download and upload load](docs/images/readme-v4-hybrid.svg)

### Physical IPv4

The final physical cohort verified **9/9** trials on a phone, gateway and cellular USB tether. Path counters and CAKE tin deltas establish traversal and enforcement. The chart shows gateway ICMP RTT and transfer goodput from the physical summary. The campaign's scope is traversal and enforcement. [Physical campaign](docs/evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md) · [Physical measurement limits](docs/limitations/LIMITATIONS.md#measurement-environment)

![Physical cohort gateway ICMP tail latency and transfer goodput under download and upload load](docs/images/readme-v4-physical.svg)

### Presentation and interfaces

Open the offline deck at its [title](docs/presentation/index.html#slide-1), [architecture](docs/presentation/index.html#slide-4), [S1 call results](docs/presentation/index.html#slide-10) or [SAFE recovery](docs/presentation/index.html#slide-13). The rendered [evidence traceability excerpt](docs/images/evidence-traceability.png) shows how the evidence report breaks the official text into individual clauses. [Full evidence traceability](docs/evidence/EVIDENCE.md#pdf-requirement-traceability)

<details>
<summary>Dashboard and explainer</summary>

The `ui/` app is the project's single interface. One codebase builds two targets: the **explainer site** (a scroll story
of every Case Study 3 requirement, with AI-generated illustration videos, 3D models and the recorded results, each
number linked to its source and labelled with its evidence class) and the **gateway dashboard** served by the API at
`/ui` (live metrics, intents, classifier corrections and events; it can also show the recorded results). Recorded
numbers are generated by `scripts/build_ui_evidence.py`, which checks each one against its source file. [UI source and
build](ui/README.md)

![Live HALO dashboard rendering archived guest telemetry from the final S6 run](docs/images/dashboard-guest-s6.png)

*Historical screenshot of the earlier dashboard page (`halo/dashboard.html`, since replaced by `ui/`, 2026-12-06) rendering the archived `/v1/metrics` snapshot from the final KVM guest run `final-w28` S6/C3 r971 (emulation, disposable KVM guest), served offline. It shows the controller STEADY, the enforcement gate open, the per-tin CAKE counters, queue depth, Jain fairness and the verified rollback event detected in 1.524 s.*

[View the original presentation title slide screenshot](docs/images/presentation-title.png).

[Image sources](docs/images/SOURCES.md)

</details>

<details>
<summary>Historical analyzer panels from QEMU TCG</summary>

The historical run and rig checks predate the registered matrix. [Archived fidelity checks](docs/evidence/EVIDENCE.md#archived-fidelity-and-classifier-evaluation) · [Panel sources](docs/images/SOURCES.md)

![Historical M1 rig fidelity panel](docs/images/historical-m01.png)

![Historical S1 C3 r03 analyzer dashboard panel](docs/images/historical-s1-dashboard.png)

</details>

## Requirement mapping

The full mapping has one row per official ID and links the implementation, test pointers, exact run coordinates or hardware campaigns, and scoped verdict. [Full requirement mapping](docs/REQUIREMENTS_MAPPING.md) · [Reconciled status ledger](research/requirements/REQUIREMENT_STATUS.json)

| Group | IDs | VERIFIED | PARTIAL | DOCUMENTED | N/A |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Background](docs/REQUIREMENTS_MAPPING.md#background) | 27 | 13 | 0 | 13 | 1 |
| [Constraints](docs/REQUIREMENTS_MAPPING.md#constraints) | 24 | 16 | 4 | 4 | 0 |
| [Challenge](docs/REQUIREMENTS_MAPPING.md#challenge) | 22 | 10 | 6 | 6 | 0 |
| [Use cases](docs/REQUIREMENTS_MAPPING.md#use-cases) | 10 | 7 | 3 | 0 | 0 |
| [Deliverables](docs/REQUIREMENTS_MAPPING.md#deliverables) | 34 | 15 | 1 | 18 | 0 |
| [Evaluation](docs/REQUIREMENTS_MAPPING.md#evaluation) | 17 | 8 | 8 | 1 | 0 |
| **Total** | **134** | **69** | **22** | **42** | **1** |

<details>
<summary>Mandatory and evaluation requirements</summary>

| Official ID | Requirement | Final status |
| --- | --- | --- |
| [CS3-BG-01](docs/REQUIREMENTS_MAPPING.md#cs3-bg-01) | A residential connection must concurrently support video conferencing, interactive gaming, voice, adaptive video, downloads, software updates and cloud backup. | VERIFIED |
| [CS3-BG-01.1](docs/REQUIREMENTS_MAPPING.md#cs3-bg-01.1) | video conferencing | VERIFIED |
| [CS3-BG-01.2](docs/REQUIREMENTS_MAPPING.md#cs3-bg-01.2) | interactive gaming | VERIFIED |
| [CS3-BG-01.3](docs/REQUIREMENTS_MAPPING.md#cs3-bg-01.3) | voice | VERIFIED |
| [CS3-BG-01.4](docs/REQUIREMENTS_MAPPING.md#cs3-bg-01.4) | adaptive video | VERIFIED |
| [CS3-BG-01.5](docs/REQUIREMENTS_MAPPING.md#cs3-bg-01.5) | downloads | VERIFIED |
| [CS3-BG-01.6](docs/REQUIREMENTS_MAPPING.md#cs3-bg-01.6) | software updates | VERIFIED |
| [CS3-BG-01.7](docs/REQUIREMENTS_MAPPING.md#cs3-bg-01.7) | cloud backup | VERIFIED |
| [CS3-BG-04](docs/REQUIREMENTS_MAPPING.md#cs3-bg-04) | It should protect interactive applications while ensuring that bulk traffic continues to make reasonable progress. | VERIFIED |
| [CS3-BG-04.1](docs/REQUIREMENTS_MAPPING.md#cs3-bg-04.1) | protect interactive applications | VERIFIED |
| [CS3-BG-04.2](docs/REQUIREMENTS_MAPPING.md#cs3-bg-04.2) | bulk traffic continues to make reasonable progress | VERIFIED |
| [CS3-BG-05](docs/REQUIREMENTS_MAPPING.md#cs3-bg-05) | The objective is to create a technically credible reference implementation using openly documented interfaces and measurable experiments. | VERIFIED |
| [CS3-BG-05.1](docs/REQUIREMENTS_MAPPING.md#cs3-bg-05.1) | openly documented interfaces | DOCUMENTED |
| [CS3-BG-05.2](docs/REQUIREMENTS_MAPPING.md#cs3-bg-05.2) | measurable experiments | VERIFIED |
| [CS3-BG-06](docs/REQUIREMENTS_MAPPING.md#cs3-bg-06) | The team should clearly describe the boundary between the prototype and a production-scale solution, including security, performance, hardware and operational considerations. | DOCUMENTED |
| [CS3-BG-06.1](docs/REQUIREMENTS_MAPPING.md#cs3-bg-06.1) | security | DOCUMENTED |
| [CS3-BG-06.2](docs/REQUIREMENTS_MAPPING.md#cs3-bg-06.2) | performance | DOCUMENTED |
| [CS3-BG-06.3](docs/REQUIREMENTS_MAPPING.md#cs3-bg-06.3) | hardware | DOCUMENTED |
| [CS3-BG-06.4](docs/REQUIREMENTS_MAPPING.md#cs3-bg-06.4) | operational | DOCUMENTED |
| [CS3-CN-01](docs/REQUIREMENTS_MAPPING.md#cs3-cn-01) | Do not decrypt application traffic. | DOCUMENTED |
| [CS3-CN-02](docs/REQUIREMENTS_MAPPING.md#cs3-cn-02) | Use Linux traffic control or another open and inspectable enforcement mechanism. | VERIFIED |
| [CS3-CN-03](docs/REQUIREMENTS_MAPPING.md#cs3-cn-03) | Support IPv4 and, where available, IPv6. | VERIFIED |
| [CS3-CN-03.1](docs/REQUIREMENTS_MAPPING.md#cs3-cn-03.1) | Support IPv4 | VERIFIED |
| [CS3-CN-03.2](docs/REQUIREMENTS_MAPPING.md#cs3-cn-03.2) | where available, IPv6 | VERIFIED |
| [CS3-CN-04](docs/REQUIREMENTS_MAPPING.md#cs3-cn-04) | Provide policy rollback and prevent starvation of low-priority traffic. | VERIFIED |
| [CS3-CN-04.1](docs/REQUIREMENTS_MAPPING.md#cs3-cn-04.1) | policy rollback | VERIFIED |
| [CS3-CN-04.2](docs/REQUIREMENTS_MAPPING.md#cs3-cn-04.2) | prevent starvation of low-priority traffic | VERIFIED |
| [CS3-CN-05](docs/REQUIREMENTS_MAPPING.md#cs3-cn-05) | Classifiers must expose confidence and allow correction of misclassification. | VERIFIED |
| [CS3-CN-05.1](docs/REQUIREMENTS_MAPPING.md#cs3-cn-05.1) | expose confidence | VERIFIED |
| [CS3-CN-05.2](docs/REQUIREMENTS_MAPPING.md#cs3-cn-05.2) | allow correction of misclassification | VERIFIED |
| [CS3-CN-06](docs/REQUIREMENTS_MAPPING.md#cs3-cn-06) | The project must document third-party licenses and must not redistribute code, data or media contrary to its license. | PARTIAL |
| [CS3-CN-06.1](docs/REQUIREMENTS_MAPPING.md#cs3-cn-06.1) | document third-party licenses | DOCUMENTED |
| [CS3-CN-06.2](docs/REQUIREMENTS_MAPPING.md#cs3-cn-06.2) | must not redistribute code, data or media contrary to its license | PARTIAL |
| [CS3-CN-07](docs/REQUIREMENTS_MAPPING.md#cs3-cn-07) | Generated data and network impairment settings must be included so that evaluators can reproduce important results. | PARTIAL |
| [CS3-CN-08](docs/REQUIREMENTS_MAPPING.md#cs3-cn-08) | If a hardware capability is emulated, the report must label it as emulation and explain the model and its limitations. | DOCUMENTED |
| [CS3-CN-09](docs/REQUIREMENTS_MAPPING.md#cs3-cn-09) | Credentials, private keys and tokens must not be committed to source control. Example secrets must be clearly fictitious. | PARTIAL |
| [CS3-CN-09.1](docs/REQUIREMENTS_MAPPING.md#cs3-cn-09.1) | must not be committed to source control | VERIFIED |
| [CS3-CN-09.2](docs/REQUIREMENTS_MAPPING.md#cs3-cn-09.2) | Example secrets must be clearly fictitious | DOCUMENTED |
| [CS3-CN-10](docs/REQUIREMENTS_MAPPING.md#cs3-cn-10) | Automated remediation must be bounded, observable and reversible; failure must return the system to a known safe state. | VERIFIED |
| [CS3-CN-10.1](docs/REQUIREMENTS_MAPPING.md#cs3-cn-10.1) | bounded | VERIFIED |
| [CS3-CN-10.2](docs/REQUIREMENTS_MAPPING.md#cs3-cn-10.2) | observable | VERIFIED |
| [CS3-CN-10.3](docs/REQUIREMENTS_MAPPING.md#cs3-cn-10.3) | reversible | VERIFIED |
| [CS3-CN-10.4](docs/REQUIREMENTS_MAPPING.md#cs3-cn-10.4) | failure must return the system to a known safe state | VERIFIED |
| [CS3-CH-01](docs/REQUIREMENTS_MAPPING.md#cs3-ch-01) | Create an intent-aware QoS controller that classifies broad traffic categories without reading private payloads, estimates link capacity, applies queueing and shaping policies, and verifies whether the policy improved user experience. | PARTIAL |
| [CS3-CH-01.1](docs/REQUIREMENTS_MAPPING.md#cs3-ch-01.1) | intent-aware QoS controller | VERIFIED |
| [CS3-CH-01.2](docs/REQUIREMENTS_MAPPING.md#cs3-ch-01.2) | classifies broad traffic categories | PARTIAL |
| [CS3-CH-01.3](docs/REQUIREMENTS_MAPPING.md#cs3-ch-01.3) | without reading private payloads | PARTIAL |
| [CS3-CH-01.4](docs/REQUIREMENTS_MAPPING.md#cs3-ch-01.4) | estimates link capacity | VERIFIED |
| [CS3-CH-01.5](docs/REQUIREMENTS_MAPPING.md#cs3-ch-01.5) | applies queueing | VERIFIED |
| [CS3-CH-01.6](docs/REQUIREMENTS_MAPPING.md#cs3-ch-01.6) | shaping policies | VERIFIED |
| [CS3-CH-01.7](docs/REQUIREMENTS_MAPPING.md#cs3-ch-01.7) | verifies whether the policy improved user experience | PARTIAL |
| [CS3-CH-02](docs/REQUIREMENTS_MAPPING.md#cs3-ch-02) | The controller should support a temporary user intent such as prioritizing a work call while retaining fairness. | VERIFIED |
| [CS3-CH-02.1](docs/REQUIREMENTS_MAPPING.md#cs3-ch-02.1) | temporary user intent | VERIFIED |
| [CS3-CH-02.2](docs/REQUIREMENTS_MAPPING.md#cs3-ch-02.2) | prioritizing a work call | VERIFIED |
| [CS3-CH-02.3](docs/REQUIREMENTS_MAPPING.md#cs3-ch-02.3) | retaining fairness | VERIFIED |
| [CS3-CH-03](docs/REQUIREMENTS_MAPPING.md#cs3-ch-03) | The solution should be decomposed into independently testable modules. | VERIFIED |
| [CS3-CH-04](docs/REQUIREMENTS_MAPPING.md#cs3-ch-04) | Teams should define inputs, outputs, state transitions, failure handling and success conditions for each module. | DOCUMENTED |
| [CS3-CH-04.1](docs/REQUIREMENTS_MAPPING.md#cs3-ch-04.1) | inputs | DOCUMENTED |
| [CS3-CH-04.2](docs/REQUIREMENTS_MAPPING.md#cs3-ch-04.2) | outputs | DOCUMENTED |
| [CS3-CH-04.3](docs/REQUIREMENTS_MAPPING.md#cs3-ch-04.3) | state transitions | DOCUMENTED |
| [CS3-CH-04.4](docs/REQUIREMENTS_MAPPING.md#cs3-ch-04.4) | failure handling | DOCUMENTED |
| [CS3-CH-04.5](docs/REQUIREMENTS_MAPPING.md#cs3-ch-04.5) | success conditions | DOCUMENTED |
| [CS3-CH-05](docs/REQUIREMENTS_MAPPING.md#cs3-ch-05) | Where AI is used, the project should compare it with a deterministic baseline and show that the model improves a measurable outcome rather than merely adding a conversational interface. | PARTIAL |
| [CS3-CH-05.1](docs/REQUIREMENTS_MAPPING.md#cs3-ch-05.1) | compare it with a deterministic baseline | VERIFIED |
| [CS3-CH-05.2](docs/REQUIREMENTS_MAPPING.md#cs3-ch-05.2) | show that the model improves a measurable outcome | PARTIAL |
| [CS3-DL-01](docs/REQUIREMENTS_MAPPING.md#cs3-dl-01) | Traffic-class and link-capacity estimator. | PARTIAL |
| [CS3-DL-02](docs/REQUIREMENTS_MAPPING.md#cs3-dl-02) | Dynamic QoS policy engine and enforcement module. | VERIFIED |
| [CS3-DL-03](docs/REQUIREMENTS_MAPPING.md#cs3-dl-03) | Dashboard for latency, jitter, loss, throughput, queue depth and fairness. | VERIFIED |
| [CS3-DL-03.1](docs/REQUIREMENTS_MAPPING.md#cs3-dl-03.1) | latency | VERIFIED |
| [CS3-DL-03.2](docs/REQUIREMENTS_MAPPING.md#cs3-dl-03.2) | jitter | VERIFIED |
| [CS3-DL-03.3](docs/REQUIREMENTS_MAPPING.md#cs3-dl-03.3) | loss | VERIFIED |
| [CS3-DL-03.4](docs/REQUIREMENTS_MAPPING.md#cs3-dl-03.4) | throughput | VERIFIED |
| [CS3-DL-03.5](docs/REQUIREMENTS_MAPPING.md#cs3-dl-03.5) | queue depth | VERIFIED |
| [CS3-DL-03.6](docs/REQUIREMENTS_MAPPING.md#cs3-dl-03.6) | fairness | VERIFIED |
| [CS3-DL-04](docs/REQUIREMENTS_MAPPING.md#cs3-dl-04) | Automated baseline-versus-optimized experiments. | VERIFIED |
| [CS3-DL-05](docs/REQUIREMENTS_MAPPING.md#cs3-dl-05) | API or user interface for temporary service intent. | VERIFIED |
| [CS3-DL-06](docs/REQUIREMENTS_MAPPING.md#cs3-dl-06) | Architecture diagram showing device, edge, network, data, analytics and user-interface components. | DOCUMENTED |
| [CS3-DL-06.1](docs/REQUIREMENTS_MAPPING.md#cs3-dl-06.1) | device | DOCUMENTED |
| [CS3-DL-06.2](docs/REQUIREMENTS_MAPPING.md#cs3-dl-06.2) | edge | DOCUMENTED |
| [CS3-DL-06.3](docs/REQUIREMENTS_MAPPING.md#cs3-dl-06.3) | network | DOCUMENTED |
| [CS3-DL-06.4](docs/REQUIREMENTS_MAPPING.md#cs3-dl-06.4) | data | DOCUMENTED |
| [CS3-DL-06.5](docs/REQUIREMENTS_MAPPING.md#cs3-dl-06.5) | analytics | DOCUMENTED |
| [CS3-DL-06.6](docs/REQUIREMENTS_MAPPING.md#cs3-dl-06.6) | user-interface | DOCUMENTED |
| [CS3-DL-07](docs/REQUIREMENTS_MAPPING.md#cs3-dl-07) | Setup guide containing prerequisites, exact versions, commands, configuration and verification steps. | DOCUMENTED |
| [CS3-DL-07.1](docs/REQUIREMENTS_MAPPING.md#cs3-dl-07.1) | prerequisites | DOCUMENTED |
| [CS3-DL-07.2](docs/REQUIREMENTS_MAPPING.md#cs3-dl-07.2) | exact versions | DOCUMENTED |
| [CS3-DL-07.3](docs/REQUIREMENTS_MAPPING.md#cs3-dl-07.3) | commands | DOCUMENTED |
| [CS3-DL-07.4](docs/REQUIREMENTS_MAPPING.md#cs3-dl-07.4) | configuration | DOCUMENTED |
| [CS3-DL-07.5](docs/REQUIREMENTS_MAPPING.md#cs3-dl-07.5) | verification steps | DOCUMENTED |
| [CS3-DL-08](docs/REQUIREMENTS_MAPPING.md#cs3-dl-08) | Automated or scripted demonstration that can reset the environment, introduce the selected condition, collect evidence and generate a result report. | VERIFIED |
| [CS3-DL-08.1](docs/REQUIREMENTS_MAPPING.md#cs3-dl-08.1) | reset the environment | VERIFIED |
| [CS3-DL-08.2](docs/REQUIREMENTS_MAPPING.md#cs3-dl-08.2) | introduce the selected condition | VERIFIED |
| [CS3-DL-08.3](docs/REQUIREMENTS_MAPPING.md#cs3-dl-08.3) | collect evidence | VERIFIED |
| [CS3-DL-08.4](docs/REQUIREMENTS_MAPPING.md#cs3-dl-08.4) | generate a result report | VERIFIED |
| [CS3-DL-09](docs/REQUIREMENTS_MAPPING.md#cs3-dl-09) | Known-limitations section explaining where real product hardware, certification, scale testing or proprietary integration would be required. | DOCUMENTED |
| [CS3-DL-09.1](docs/REQUIREMENTS_MAPPING.md#cs3-dl-09.1) | real product hardware | DOCUMENTED |
| [CS3-DL-09.2](docs/REQUIREMENTS_MAPPING.md#cs3-dl-09.2) | certification | DOCUMENTED |
| [CS3-DL-09.3](docs/REQUIREMENTS_MAPPING.md#cs3-dl-09.3) | scale testing | DOCUMENTED |
| [CS3-DL-09.4](docs/REQUIREMENTS_MAPPING.md#cs3-dl-09.4) | proprietary integration | DOCUMENTED |
| [CS3-EV-01](docs/REQUIREMENTS_MAPPING.md#cs3-ev-01) | Accuracy of classification and link estimation. | PARTIAL |
| [CS3-EV-01.1](docs/REQUIREMENTS_MAPPING.md#cs3-ev-01.1) | classification | PARTIAL |
| [CS3-EV-01.2](docs/REQUIREMENTS_MAPPING.md#cs3-ev-01.2) | link estimation | VERIFIED |
| [CS3-EV-02](docs/REQUIREMENTS_MAPPING.md#cs3-ev-02) | Reduction in interactive latency, jitter and packet loss. | VERIFIED |
| [CS3-EV-02.1](docs/REQUIREMENTS_MAPPING.md#cs3-ev-02.1) | latency | VERIFIED |
| [CS3-EV-02.2](docs/REQUIREMENTS_MAPPING.md#cs3-ev-02.2) | jitter | VERIFIED |
| [CS3-EV-02.3](docs/REQUIREMENTS_MAPPING.md#cs3-ev-02.3) | packet loss | VERIFIED |
| [CS3-EV-03](docs/REQUIREMENTS_MAPPING.md#cs3-ev-03) | Fairness and absence of starvation. | VERIFIED |
| [CS3-EV-03.1](docs/REQUIREMENTS_MAPPING.md#cs3-ev-03.1) | Fairness | VERIFIED |
| [CS3-EV-03.2](docs/REQUIREMENTS_MAPPING.md#cs3-ev-03.2) | absence of starvation | VERIFIED |
| [CS3-EV-04](docs/REQUIREMENTS_MAPPING.md#cs3-ev-04) | Adaptation speed and policy stability. | PARTIAL |
| [CS3-EV-04.1](docs/REQUIREMENTS_MAPPING.md#cs3-ev-04.1) | Adaptation speed | PARTIAL |
| [CS3-EV-04.2](docs/REQUIREMENTS_MAPPING.md#cs3-ev-04.2) | policy stability | PARTIAL |
| [CS3-EV-05](docs/REQUIREMENTS_MAPPING.md#cs3-ev-05) | CPU overhead, reproducibility and clarity of results. | PARTIAL |
| [CS3-EV-05.1](docs/REQUIREMENTS_MAPPING.md#cs3-ev-05.1) | CPU overhead | PARTIAL |
| [CS3-EV-05.2](docs/REQUIREMENTS_MAPPING.md#cs3-ev-05.2) | reproducibility | PARTIAL |
| [CS3-EV-05.3](docs/REQUIREMENTS_MAPPING.md#cs3-ev-05.3) | clarity of results | DOCUMENTED |

</details>

## Intent layer (implementation and post-hoc demo)

The `/ui` Devices panel (labels, priority timer with custom h/m/s, live countdown from the server deadline, atomic
adjust, cancel), `halo/autointent.py` (a service that asks for a short `source=auto` call lease through the same
`/v1/intents` path) and `client/laya_intent/` (a multilingual natural-language front end, evaluated against a
rule parser) are documented in [docs/INTENT_LAYER.md](docs/INTENT_LAYER.md). Evidence is unit tests on a fake kernel.
Post-hoc results: the S8 sudden-call scenario ran in KVM with N = 6 per arm; the intent layer added no practically
meaningful latency benefit over C3 alone (≤ 0.1 ms) and cost no throughput ([S8 results](experiments/s8-posthoc/RESULTS.md)).
On 227 labelled utterances (written by the implementer, not independent) the rule parser beat Laya 0.5.12 on action
accuracy, 0.749 vs 0.405 ([benchmark data](client/laya_intent/data)). Laya is kept as an optional multilingual front end.

## Quick start

Use Linux for the controller. Use a disposable Linux guest for the live demo and follow the kernel and package setup before running it. From the repository root:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-halo.txt httpx2
.venv/bin/python -m pip check
make
.venv/bin/python -m pytest tests_halo -q
scripts/demo.sh --dry-run
```

The guest API serves the dashboard at `/ui` from the prebuilt bundle in `halo/ui_dist/` (no Node.js needed on the gateway). To rebuild it, or to build the explainer site, run `npm ci && npm run build` in `ui/`. [Kernel, guest, API and hardware setup](docs/setup/SETUP.md) · [UI build](ui/README.md)

## Testing and replay

| Evidence | Command and result |
| --- | --- |
| Unit suite | `.venv/bin/python -m pytest tests_halo -q`. W24 integrated guest recorded 649 passed and 2 xfailed. W26 recorded 667 passed and 2 xfailed. Host run on 2026-12-07 at the post-hoc merge `340bf57`: 880 passed, 1 skipped, 1 xfailed. [W24 unit log](docs/evidence/hardware/final-w24u-unit.txt) · [W26 unit provenance](experiments/w27/W27_REPORT.md#final-w26-guest-follow-up) |
| Preregistered KVM | Generate the matrix jobs with `python3 -m scenarios.matrix --plan "$inputs/registration/confirm_v2.json" --out "$replay_dir/confirm.jobs"` after extracting the archive. The registered EST20 and EST100 repetitions are listed separately in the evidence report. In the prepared KVM guest the per-job runner is `sudo .venv/bin/python -m scenarios.run "$scenario" "$arm" "$rep"`. The archived cohort was scored with the frozen source via the exact `python3 -m analysis.build_evidence` invocation in the replay guide. [Registered matrix](docs/evidence/EVIDENCE.md#confirmatory-matrix) · [Archive and frozen scoring commands](docs/setup/REPLAY.md) |
| Follow-up KVM | Use the per-job runner for the documented S1, S2, S4 and S6 repetitions on their recorded revisions. The W27 ledger gives run IDs, score extracts and raw inputs. [W26 and W22 sources](experiments/w27/W27_REPORT.md#final-w26-guest-follow-up) |
| Native host namespaces | `sudo env HW_PYTHON="$PWD/.venv/bin/python" hw/native_rig.sh --w19` runs the native workload. The separate `4217aa9` S2 score covers its three repetitions. [Native runner](hw/native_rig.sh) · [Native evidence](docs/evidence/hardware/README.md) |
| Hybrid and physical | The setup guide gives the exact `hw/run_venue_hybrid.sh` and `hw/run_usb_physical.sh` invocations and restore procedure. Offline rescoring uses `python3 -m analysis.score_hw --w23 "$inputs/hardware-w23/$id"` with the two campaign IDs and expected return codes in the replay guide. [Hardware setup](docs/setup/SETUP.md) · [Hardware replay](docs/setup/REPLAY.md#rescore-the-final-hardware-campaigns) |
| Audits | `python3 scripts/capture_audit.py`, `python3 scripts/credential_audit.py` and `.venv/bin/python scripts/license_audit.py --check`. See the dated final audit and re-audit for reviewed scope and later verification. [Audit index](docs/audits/README.md) · [W28 closeout](experiments/w28/W28_REPORT.md) |
| Documentation | `python3 scripts/make_requirement_mapping.py --check`, `python3 scripts/check_links.py` and `.venv/bin/python -m pytest tests_halo -q -k "hygiene or doc or link"`. [W30 verification](experiments/W30_REPORT.md) |

For the W23 commands below, supply the venue and handset account through the shell variables described in the setup guide. Run from the repository root on the configured gateway. [Hardware setup and restoration](docs/setup/SETUP.md)

```sh
hw/run_venue_hybrid.sh --dry-run
sudo env HALO_PYTHON="$PWD/.venv/bin/python" HALO_VENUE_SSID="$HALO_VENUE_SSID" HALO_PHONE_USER="$HALO_PHONE_USER" hw/run_venue_hybrid.sh
hw/run_usb_physical.sh --dry-run
sudo env HALO_PYTHON="$PWD/.venv/bin/python" HALO_VENUE_SSID="$HALO_VENUE_SSID" HALO_PHONE_USER="$HALO_PHONE_USER" hw/run_usb_physical.sh
```

## Detailed limitations

- The gateway shapes downloads after the access queue. TCP bursts can refill that queue during a reopen or simultaneous starts.
- Classifier accuracy depends on the traffic corpus. The online gate retained the heuristic. Physical performance across access technologies, embedded CPU cost and production CPE qualification remain open.
- CAKE isolation and metered leases support measured bulk progress under tested workloads. Overrides have a bounded TTL and share admission quotas with leases. The wider starvation claim remains partial. [Override and policy authorization](docs/ARCHITECTURE_V2.md#override-and-policy-authorization)
- The submitted hybrid campaign verified 9/9 trials with its stage INCOMPLETE (inner restoration checkpoint defect). A post-hoc re-run after the fix verified 9/9 trials and the stage (COMPLETE). [Re-run](docs/evidence/hardware/20261207T112945.008092Z/W23_RESULTS.md) [Full limitations](docs/limitations/LIMITATIONS.md) · [Rejected candidates and failure records](experiments/README.md)

## Repository map

| Location | Contents |
| --- | --- |
| [halo/](halo/) | Controller, estimation, classification, enforcement, API, dashboard and watchdog |
| [rig/](rig/) · [scenarios/](scenarios/) · [hw/](hw/) | Modeled bottleneck, scenario matrix and hardware harnesses |
| [analysis/](analysis/) · [tests_halo/](tests_halo/) | Frozen scorers, evidence builder and test suite |
| [docs/](docs/) · [research/](research/) · [experiments/](experiments/) | Setup, diagrams, presentation, audits, requirement registry, design research and campaign records |
| [ui/](ui/) · [scripts/](scripts/) | Explainer site and gateway dashboard, demo, audit and documentation tooling |

## Provenance

The status ledger is authoritative for official requirement verdicts. The evidence ledger records the preregistration hashes, campaign IDs and test scope. The replay instructions specify the two Release archive inputs and verify the frozen report output digests. W30 documentation figures identify their source and evidence class in the image ledger. [Master index](INDEX.md) · [Submission provenance](PROVENANCE.md) · [Evidence and replay](docs/setup/REPLAY.md) · [Image sources](docs/images/SOURCES.md)
