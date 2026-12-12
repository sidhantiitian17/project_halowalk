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
<summary>Actual dashboard and simulator screenshots</summary>

![Live HALO dashboard rendering archived guest telemetry from the final S6 run](docs/images/dashboard-guest-s6.png)

*Screenshot of the live dashboard (`halo/dashboard.html`, 2026-12-06) rendering the archived `/v1/metrics` snapshot from the final KVM guest run `final-w28` S6/C3 r971 (emulation, disposable KVM guest), served offline. It shows the controller STEADY, the enforcement gate open, the per-tin CAKE counters, queue depth, Jain fairness and the verified rollback event detected in 1.524 s.*

[View the original presentation title slide screenshot](docs/images/presentation-title.png).

![HALO-Walk 3D packet-diagnostics visualizer](docs/images/visualizer.png)

*Screenshot of the visualizer built from `visualizer/` (2026-12-06).* The visualizer simulates packet motion. The gateway dashboard reads state and measurements from the API. [Interactive visualizer](ui/README.md) · [Gateway dashboard](halo/ui_dist/) · [Image sources](docs/images/SOURCES.md)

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

The guest API serves the dashboard at `/ui`. The visualizer runs its own simulation and can be built separately with `npm ci && npm run build` in `visualizer/`. [Kernel, guest, API and hardware setup](docs/setup/SETUP.md) · [Visualizer setup](ui/README.md)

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
| [ui/](ui/) · [scripts/](scripts/) | Interactive simulator, demo, audit and documentation tooling |

## Provenance

The status ledger is authoritative for official requirement verdicts. The evidence ledger records the preregistration hashes, campaign IDs and test scope. The replay instructions specify the two Release archive inputs and verify the frozen report output digests. W30 documentation figures identify their source and evidence class in the image ledger. [Master index](INDEX.md) · [Submission provenance](PROVENANCE.md) · [Evidence and replay](docs/setup/REPLAY.md) · [Image sources](docs/images/SOURCES.md)

---

## Set up and test HALO-Walk, step by step

Four levels, from a 10-minute check on any Linux laptop to a live test with a real Android phone. Do them in order:
each level assumes the previous one. Levels 1 and 2 need **no root** and change nothing on your machine.

| Level | What you get | Needs | Time |
| --- | --- | --- | --- |
| [1. Install and run the test suite](#level-1-install-and-run-the-test-suite) | The full unit and integration suite (1,078 tests) | Linux, Python 3.12, gcc | ~10 min |
| [2. Open the dashboard and the Laya prompt](#level-2-open-the-dashboard-and-the-laya-prompt-no-root) | The real gateway dashboard, every requirement, recorded results, the natural-language prompt | Level 1 | ~5 min |
| [3. Live QoS demo in a disposable VM](#level-3-live-qos-demo-in-a-disposable-vm-root) | HALO shaping real TCP and UDP traffic against FIFO and static CAKE, with a capacity drop, rollback and IPv6 | Ubuntu 24.04 VM with root | ~30 min |
| [4. Real phone test](#level-4-real-android-phone-test-root-dedicated-laptop) | HALO controlling a real Android phone on real Wi-Fi, driven live from the dashboard | Dedicated Linux laptop with Wi-Fi, Android phone with Termux | ~45 min |

> **Safety.** Levels 3 and 4 change kernel networking (qdiscs, nftables, forwarding). Run Level 3 only inside a
> throwaway VM and Level 4 only on a laptop you can dedicate to the test. Every hardware run takes a snapshot of the
> host network state first and verifies the restore at the end.

### Level 1: install and run the test suite

Verified on 2026-12-08 on a fresh clone (Ubuntu, Linux 7.0, Python 3.12.3): `pip check` clean, `make` built the
library and the suite reported **1078 passed, 1 skipped, 1 xfailed**.

1. Install the system packages (Ubuntu or Debian):

   ```sh
   sudo apt-get update
   sudo apt-get install -y git build-essential python3.12 python3.12-venv
   ```

2. Clone the repository and enter it:

   ```sh
   git clone https://github.com/sidhantiitian17/project_halowalk.git
   cd project_halowalk
   ```

3. Create a virtual environment and install the pinned Python packages (`httpx2` is needed by the API test client):

   ```sh
   python3.12 -m venv .venv
   .venv/bin/python -m pip install -r requirements-halo.txt httpx2
   .venv/bin/python -m pip check          # expect: No broken requirements found.
   ```

4. Build the small C library used by the controller's calm-mode fast path:

   ```sh
   make                                   # expect: halo/libhalo_sentinel.so
   ```

5. Run the whole test suite:

   ```sh
   .venv/bin/python -m pytest tests_halo -q
   ```

   Expect `1078 passed, 1 skipped, 1 xfailed` (one known warning from `runpy` is harmless). The tests use a fake
   kernel, so nothing on your machine is changed. Useful subsets:

   | Area | Command |
   | --- | --- |
   | Capacity estimator and adaptation (M3, M4) | `.venv/bin/python -m pytest tests_halo -q -k "m3 or m4"` |
   | Classifier and privacy (headers only) | `.venv/bin/python -m pytest tests_halo -q -k "classifier or privacy"` |
   | Intents, leases, timer, Laya prompt API | `.venv/bin/python -m pytest tests_halo -q -k "intent or nl_parse"` |
   | Safety: shield, watchdog, rollback, SAFE | `.venv/bin/python -m pytest tests_halo -q -k "safe or watchdog or verifier"` |
   | Dashboard serving and its security headers | `.venv/bin/python -m pytest tests_halo -q -k dashboard` |

### Level 2: open the dashboard and the Laya prompt (no root)

The gateway API serves the dashboard at `/ui/` from the prebuilt bundle in `halo/ui_dist/`, so Node.js is not needed.
Without a running controller the live numbers show `n/a`; everything else works.

1. Start the API on your own machine only, with a throwaway token and private state folders:

   ```sh
   mkdir -p /tmp/halo-demo
   HALO_API_TOKEN=judge-demo-token HALO_API_BIND=127.0.0.1 HALO_DASHBOARD_AUTOLOGIN=1 \
   HALO_STATE=/tmp/halo-demo/state HALO_CTL_OUT=/tmp/halo-demo/ctl HALO_DATA_DIR=/tmp/halo-demo/data \
     .venv/bin/python -m halo.api
   ```

2. Open **http://127.0.0.1:8080/ui/** in a browser (or **http://127.0.0.1:8080/** for the explainer website with the
   same live dashboard, once it is built as shown below).
3. Switch to **Recorded** (top right) to browse every measured result with its environment and source file:
   - **Requirements**: all 134 official Case Study 3 lines with their status (69 verified, 42 documented,
     22 partial, 1 not applicable), scope, evidence class and implementation files. Filter by section or status.
   - **Experiments**: every recorded number, filterable by environment (emulation, native, hybrid, physical).
   - **Overview, Link, Queues, Devices, Intents, Classifier, Safety**: the recorded run replays.
4. The dashboard opens in **Live** and connects by itself (green "Connected"): no token to type. A browser on the
   machine running HALO is signed in automatically because the command above sets `HALO_DASHBOARD_AUTOLOGIN=1`
   (off by default; use it only on a single-user test machine, since any local program can then read the token).
   Another device on the network still needs the token (see the troubleshooting table). Open **Intents & Laya** and type a request into **Ask in your own words**:
   - `Prioritise my Zoom call for 45 minutes`, `Gaming ko 1 ghanta priority do` (Hinglish) or
     `Slow down the TV downloads for 2 hours`.
   - Press **Understand**. The gateway proposes the action, traffic class, device and timer. Nothing is applied until
     you press **Apply**. With no LAN devices on your laptop, Apply asks you to choose a device. Level 4 applies it
     to a real phone.
5. The same parser from the command line:

   ```sh
   curl -s -H 'Authorization: Bearer judge-demo-token' -H 'content-type: application/json' \
     -d '{"text":"Prioritise my Zoom call for 45 minutes"}' http://127.0.0.1:8080/v1/intents/parse
   ```

   Expect `"action":"boost","cls":"call","duration_s":2700`. The default parser is the deterministic rule parser
   (75 % action accuracy on the 227-utterance benchmark). The optional Laya model (41 %) can be chosen with
   `"parser":"laya"` after installing it on the gateway with `pip install -r client/requirements-laya-client.txt`
   (about 1 GB of downloads, including PyTorch and the model).
6. Stop the API with Ctrl+C.

**Optional: the explainer website on the same address** (scroll story, videos, 3D models and the live dashboard).
Needs Node.js 22. Build it once, then restart the API from step 1: the gateway serves it at **http://127.0.0.1:8080/**,
and its dashboard opens in Live and connects by itself.

```sh
cd ui
npm ci
npm run build:site            # writes ../../halowalk-site/ (outside the repository), which the API serves at /
cd ..
```

The build stays outside the repository; set `HALO_SITE_OUT` (build) and `HALO_SITE_DIR` (API) to use another folder.
Hosted as plain static files (for example GitHub Pages), the same build shows recorded results, and its **Live ↗**
button opens the gateway at http://127.0.0.1:8080/ui/.

Use `npm run dev` in `ui/` for a hot-reloading development server, and `npm run build:router` to rebuild the
dashboard bundle in `halo/ui_dist/`.

### Level 3: live QoS demo in a disposable VM (root)

This runs the real controller, CAKE and nftables against real TCP and UDP traffic in network namespaces that
emulate a home: a LAN client, the HALO gateway, a modem with a 20/4 Mbit/s bottleneck and an ISP.

1. Create a throwaway Ubuntu 24.04 VM (for example with `virt-manager`, Multipass or VirtualBox; 2 vCPU, 4 GB RAM),
   then do Level 1 inside it.
2. Install the networking tools and load the kernel modules:

   ```sh
   sudo apt-get install -y "linux-modules-extra-$(uname -r)" iproute2 nftables iperf3 conntrack \
     iputils-ping fping ethtool curl kmod procps util-linux
   sudo modprobe -a sch_cake sch_htb sch_netem ifb act_ctinfo act_mirred \
     nf_tables nf_conntrack nf_conntrack_netlink nfnetlink_log veth bridge
   ```

3. Check the emulated home link (a root shell in the VM, repository root):

   ```sh
   sudo rig/rig_up.sh 20 4 10       # expect: rig up: down=20mbit up=4mbit delay=10ms/dir
   sudo rig/rig_down.sh
   ```

4. Preview, then run the S1 scenario (a call starts, then a big download joins) with HALO:

   ```sh
   scripts/demo.sh --dry-run
   sudo scripts/demo.sh --stages S1:C3
   ```

   While it runs, in a second root shell:

   ```sh
   sudo ip netns exec gw tc -s qdisc show dev lan0                                  # CAKE installed by HALO
   sudo ip netns exec laptop curl -fsS http://10.0.0.1:8080/v1/health                # controller heartbeat
   ```

5. Run the full demonstration (about 7-10 minutes): S1 (FIFO vs static CAKE vs HALO), S2 (capacity drop:
   static CAKE vs cake-autorate vs HALO), S4 (priority-lease abuse and expiry), S6 (bad change rolled back, controller
   killed, SAFE state) and S7 (IPv6):

   ```sh
   sudo scripts/demo.sh
   ```

   Each run writes `demo/runs/<UTC time>/summary.md` and `report/report.md` with the per-criterion (M1-M12)
   decisions. A single repetition is descriptive; the registered multi-run results are in the
   [evidence report](docs/evidence/EVIDENCE.md).

More detail: [setup guide](docs/setup/SETUP.md) (recorded versions, manual controller and API launch, configuration).

### Level 4: real Android phone test (root, dedicated laptop)

The laptop becomes the phone's QoS gateway. Results are labelled **hybrid**: real phone, real Wi-Fi radio and real
TCP, with the WAN bottleneck emulated inside the laptop so that capacity can be changed on purpose.

**What you need:** a Linux laptop on a home Wi-Fi network (it stays connected throughout), an Android phone on the same
Wi-Fi, and Levels 1 and 3 step 2 done on the laptop (plus `iw`, `openssh-client` and NetworkManager, present on
Ubuntu desktop).

1. **Phone: install Termux and start SSH.** Install Termux from F-Droid, then in Termux:

   ```sh
   pkg install -y openssh python iperf3 curl
   passwd                 # set a password for the first key copy
   whoami                 # note the user name, for example u0_a123
   sshd                   # SSH server on port 8022
   ```

2. **Laptop: give the harness an SSH key for the phone** (the harness uses `~/.ssh/halo_oppo` for the desktop user):

   ```sh
   ssh-keygen -t ed25519 -f ~/.ssh/halo_oppo -N ''
   ssh-copy-id -i ~/.ssh/halo_oppo -p 8022 <termux-user>@<phone-ip>
   ssh -i ~/.ssh/halo_oppo -p 8022 <termux-user>@<phone-ip> 'iperf3 --version'    # must work without a password
   ```

   Find `<phone-ip>` in Android Wi-Fi settings (network details) or with `ip neigh` on the laptop.

3. **Laptop: write your settings** into `.env` in the repository root (never committed; see `.env.example`):

   ```sh
   cat > .env <<'CONF'
   HALO_VENUE_SSID="<exact name of your Wi-Fi network>"
   HALO_PHONE_USER=<termux-user>
   HALO_PHONE_IP=<phone-ip>
   CONF
   ```

4. **Run the scored campaign** (about 7 minutes; 3 repetitions each of no QoS, static CAKE at the plan rate and HALO;
   in every trial the emulated WAN drops from 20 to 5 Mbit/s after 10 s):

   ```sh
   hw/run_venue_hybrid.sh --dry-run
   sudo env HALO_PYTHON="$PWD/.venv/bin/python" hw/run_venue_hybrid.sh
   ```

   Expect `Host configuration restored and verified against …` after every trial and a result folder
   `hw/results/<run-id>/`. Score it (the results are root-owned):

   ```sh
   sudo .venv/bin/python -B -m analysis.score_hw --w23 hw/results/<run-id>
   ```

   Expect `Verified trials 9/9.` and a table of latency percentiles and goodput per arm. Recorded on 2026-12-08
   (OPPO K13 Turbo Pro, Android 16): download probe p95 about 840-900 ms with no QoS or static CAKE and about
   83 ms with HALO.

5. **Drive HALO live from the dashboard with the phone.** Start the hold mode, which brings up the same hybrid setup
   with the HALO controller, watchdog and API and keeps it running (up to 4 hours):

   ```sh
   set -a; . ./.env; set +a
   sudo env HALO_PYTHON="$PWD/.venv/bin/python" HALO_VENUE_SSID="$HALO_VENUE_SSID" \
     HALO_PHONE_USER="$HALO_PHONE_USER" HALO_PHONE_IP="$HALO_PHONE_IP" "$PWD/.venv/bin/python" -B -m hw.hold
   ```

   Wait for `HOLD READY: http://<laptop-ip>:8080/ui/`. In another terminal:

   ```sh
   ssh -i ~/.ssh/halo_oppo -p 8022 <termux-user>@<phone-ip> \
     'iperf3 -c <laptop-ip> -p 5201 -R -t 180'         # a 3-minute download on the phone through HALO
   ```

   Open the printed URL on the laptop. The dashboard connects by itself in **Live**. Try each feature:

   | Feature (Case Study 3) | Where | What you should see |
   | --- | --- | --- |
   | Per-device fairness and live rates | Devices & Fairness | The phone with its download rate; Jain index |
   | Header-only classification | Devices, Classifier | The iperf transfer classified as `bulk`, Best Effort tin |
   | Natural-language intent | Intents & Laya | `Gaming ko 2 minute priority do`, choose the phone, Apply: "Done: gaming priority … for 2 min" |
   | Custom timer | Intents & Laya, device row | Set hours, minutes and seconds, then Prioritise; the countdown ticks each second |
   | Extend and cancel | device row | **+5 min** adds time; **Cancel** removes the priority |
   | Automatic expiry | device row | When the timer reaches zero the priority disappears |
   | Capacity adaptation | Link & Capacity, Safety & Events | Run `echo 8 \| sudo tee /run/halo-hold/rate` (emulated WAN to 8 Mbit/s): HALO cuts within about 1 s and settles about 2 s later; `echo 20 \| sudo tee /run/halo-hold/rate` recovers within about 7 s |
   | Queue per traffic class | Queues (CAKE) | Backlog and drops per CAKE tin |
   | Every PDF requirement | Requirements | All 134 records with status and evidence |

   To check enforcement in the kernel while a priority runs:
   `sudo nft list ruleset | grep -A1 '<phone-ip> timeout'` shows the phone's address with the remaining timeout.

6. **Stop and restore:**

   ```sh
   sudo touch /run/halo-hold/stop
   ```

   Expect three `Host configuration restored and verified against …` lines. Afterwards `tc qdisc show dev <wifi>`
   shows the original queue discipline and `sudo nft list tables` shows no HALO tables.

**If your laptop cannot route for the phone through the same Wi-Fi.** The hybrid campaign and the hold mode send the
phone's test traffic to the laptop itself, so no Android network change is needed. To route *all* the phone's
internet traffic through the laptop, give the phone a static IP in Android Wi-Fi settings with **Gateway = the
laptop's IP**, then on the laptop enable forwarding and NAT for that phone (`sysctl net.ipv4.ip_forward=1`,
`net.ipv4.conf.all.send_redirects=0`, and an nftables `masquerade` rule for the phone's source address out of the Wi-Fi
interface). Turn off ColorOS or MIUI "dual-channel" and "smart network switching" so traffic does not leave over
mobile data. Many laptop Wi-Fi drivers (for example Realtek `rtw89`) cannot run a hotspot while staying connected,
which is why this guide does not use one.

### Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `wlo1 lost association with the venue on channel …` right at the start | `HALO_VENUE_SSID` is empty or differs from the connected network. Set it exactly (quotes for spaces) in `.env` or the `sudo env` line. |
| `HALO_PHONE_USER is not set` | Set it in `.env` (Termux `whoami`). |
| Phone preflight fails over SSH | Start `sshd` in Termux, keep Termux open, and check `ssh -i ~/.ssh/halo_oppo -p 8022 …` works without a password. |
| `Permission denied` reading `hw/results/…` | The results are written by root: score or read them with `sudo`. |
| The dashboard asks for a token | It is open on another device (for example the phone). Automatic sign-in works only on the machine running HALO: open it there, or paste the token (`judge-demo-token` in Level 2, `sudo cat /run/halo-hold/token` in hold mode). |
| Laya option returns "Laya is not installed" | Install `client/requirements-laya-client.txt` on the machine running the API, or use the rule parser. |
| `hostapd: Could not set channel for kernel driver` | The Wi-Fi driver cannot run an access point and a client at once. Use the same-Wi-Fi method above. |
| A run was interrupted | Follow [hw/RECOVERY.md](hw/RECOVERY.md); `sudo hw/restore.sh hw/results/<id>/host` verifies against the original snapshot. |

### Latest real-phone results (2026-12-08, hybrid, self-reviewed)

- Dashboard end to end with the phone: Laya prompt → lease enforced in nftables (MAC and IP, matching timeout) →
  live countdown → automatic expiry removed it from API and kernel; custom timer, +5 min and Cancel verified in the kernel.
- Adaptation in hold mode (single run): 20 → 8 Mbit/s first cut 0.87 s, settled 2.08 s (target 2 s); 8 → 20 Mbit/s
  recovered to 90 % in 6.82 s (target 30 s).
- Controller fix C1 (`halo/estimator.py`, commit `313ffd4`): after a 20 → 5 Mbit/s drop, HALO download goodput rose
  from 2.62 to 4.12 Mbit/s and download p95 fell from 198 to 83 ms. The pre-registered target of 85 % link use after
  the drop (4.25 Mbit/s) was **not met** (82 %).

### Notes added on 2026-12-08

- **Link use right after a capacity drop is below target:** on the real-phone hybrid rig HALO used 82 % of the new
  capacity in the 10 s after a 20→5 Mbit/s drop (target 85 %), while keeping p95 delay at 83 ms instead of ~860 ms.
- The dashboard's **Ask in your own words** panel uses `POST /v1/intents/parse` (read-only; rule parser by default,
  Laya on request) and applies the confirmed proposal through the same safety-checked `/v1/intents` and
  `/v1/overrides` endpoints.
- Unit suite on a fresh clone on 2026-12-08 at `313ffd4`: 1078 passed, 1 skipped, 1 xfailed.

## Live gateway demo

`hw/gateway.py` runs HALO-Walk as the household gateway for a live demonstration. Every device that joins the
**HALO-Walk-WiFi** network reaches the real internet only through HALO: the laptop's Wi-Fi radio hosts the access point
(same-radio method of `hw/wifi_ap.py`), serves DHCP to any number of devices, translates addresses (IPv4) towards the
real ISP over the laptop's Wi-Fi uplink (`wlo1`), and shapes that traffic with the unchanged HALO engine (controller,
classifier, estimator, watchdog, CAKE on the access-point interface and on the uplink). There is no single-device guard.

**Honesty notes.**

- The **plan rate is a deliberate setting**. CAKE shapes the line to the rate you choose, so the case study's
  100 -> 20 Mbit/s drop can be shown on a faster real line. It does not measure the ISP and is not an emulated ISP fault.
- The real Wi-Fi uplink and radio are shared and vary; do not quote demo numbers as benchmark results.
- IPv4 only: the reviewed access-point, NAT and forwarding code has no IPv6 path.
- A rate or mode change restarts the active arm (the previous arm is removed and verified, then the new one is installed),
  so the dashboard reconnects for a few seconds. Leases and intents held in the marking table do not survive a restart.
- This needs root and the laptop's network. It was dry-run and unit-tested without privileges; the live behaviour has to be
  checked on the testbed (see "Verify the restore").

### 1. Start

Preview the exact command plan without changing anything:

```
/home/prashast-sidhant/halowalk/Codebase/.venv/bin/python -B -m hw.gateway --dry-run
```

Start the gateway (set `HALO_VENUE_SSID` as for the other Wi-Fi runs; optional `HALO_SITE_DIR`, `HALO_GATEWAY_RATE`
(default 100), `HALO_GATEWAY_MODE` (`halo` or `static`, default `halo`) and `HALO_GATEWAY_MAX_S` (default 14400)):

```
sudo env HALO_PYTHON=/home/prashast-sidhant/halowalk/Codebase/.venv/bin/python \
  /home/prashast-sidhant/halowalk/Codebase/.venv/bin/python -B -m hw.gateway
```

It prints `GATEWAY READY: http://<ap-address>:8080/ui/  wifi: HALO-Walk-WiFi  passphrase: <path>  token: <path>  admin: <path>`.
The Wi-Fi passphrase file is created fresh for each run (owner read only); the dashboard and admin tokens are separate
root-only files under `/run/halo-gateway`. Secrets are never printed. Every change is logged with a timestamp in
`hw/results/<timestamp>/gateway-changes.log`.

### 2. Join devices and open the dashboard

1. Read the passphrase (`802-11-wireless-security.psk:<passphrase>`) from the printed file and join the TV, phones and other
   devices to **HALO-Walk-WiFi**. Each gets an address from 10.43.0.10 - 10.43.0.50.
2. On the laptop open `http://10.43.0.1:8080/ui/` (signs in automatically on that machine). On another device, paste the
   token from `sudo cat /run/halo-gateway/token`.
3. Start a video call, a stream and a download on different devices.

### 3. Set the plan rate, then switch static / HALO

```
echo 100 | sudo tee /run/halo-gateway/rate     # integer Mbit/s, 1..1000: the shaped plan rate
echo 20  | sudo tee /run/halo-gateway/rate     # the 100 -> 20 Mbit/s drop of the case study
echo static | sudo tee /run/halo-gateway/mode  # static CAKE at the plan rate (baseline)
echo halo   | sudo tee /run/halo-gateway/mode  # adaptive HALO controller
```

Invalid values are rejected and logged; the previous setting stays. Compare the call and stream quality at 20 Mbit/s in
`static` and `halo` mode, with the same devices doing the same things.

### 4. Stop and verify the restore

```
sudo touch /run/halo-gateway/stop
```

Stop, `Ctrl-C`, `SIGTERM`, any error, loss of the venue uplink for more than 10 seconds, and `HALO_GATEWAY_MAX_S` all run
the same teardown: the engine, the access point, NAT and forwarding are removed and the host is compared with the
snapshot taken before start (nft ruleset, tc qdiscs, routes, sysctls, NetworkManager state). The process prints
`GATEWAY ... restored` on success and exits non-zero with `restore-failure.json` otherwise. Afterwards confirm:

```
ip -br link show halo_ap          # must not exist
sudo nft list tables              # no halo, halo_wifi_nat
tc qdisc show dev wlo1            # as before the run
ping -c 2 1.1.1.1                 # the laptop is online
```

Run the gateway inside `tmux` (or `screen`) so closing the terminal cannot interrupt it. If the terminal dies anyway,
the process still tears down and writes its console output to `console-fallback.log` in the results folder.

### 5. If the process was killed hard

The checkpoints of a run are, under `hw/results/<timestamp>/`: `host` (before the AP), `ap-host` (with the AP up) and
`arm-NNN-<mode>-<rate>mbit/host` (one per arm). `sudo hw/restore.sh hw/results/<timestamp>/host` only **compares** the
current host with the original snapshot and writes `after-*/restore.diff`; it removes nothing. See
[hw/RECOVERY.md](hw/RECOVERY.md) for the full procedure.

Plain fallbacks, in order:

1. If the process is still alive, `sudo touch /run/halo-gateway/stop` (or `SIGTERM` it) and let it clean up.
2. Otherwise remove the leftovers by hand after checking each exists and is yours:
   `sudo pkill -f 'hw.controller|halo.watchdog|halo.api'`, `sudo pkill hostapd; sudo pkill dnsmasq` (only the ones
   started by this run), `sudo nft delete table inet halo`, `sudo nft delete table inet halo_wifi_nat`,
   `sudo tc qdisc del dev wlo1 root` (the CAKE root; the kernel default returns), `sudo tc qdisc del dev halo_ap root`,
   `sudo iw dev halo_ap del`, and `sudo sysctl -w net.ipv4.ip_forward=<value in host/before>`.
3. If the host still differs from the snapshot (`restore.sh` diff), reboot, then reconnect Wi-Fi and compare again.
