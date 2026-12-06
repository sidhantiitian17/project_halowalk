## 1. Recommended design, ranked

1. **Use flow-level admission with a deterministic classifier and an independent Voice budget.** Combine 1(c), 2(a), 2(e) and 3. Make a device lease temporary evidence for selecting an interactive flow, and remove the blanket UDP and non-UDP Voice rewrites. Apply the same budget to port hits, classifier hits and user overrides. Keep uncertain traffic in Best Effort. This removes the measured TCP startup burst, lets a qualified call retain its mark through lease expiry, and keeps classification local to headers and counters. It still leaves a startup interval before a new opaque flow qualifies. A narrowly scoped user-selected flow can get immediate admission within budget.
2. **Use 1(a) as the immediate mitigation.** Removing non-UDP admission directly addresses finding A and is the smallest deployable change. It leaves UDP contention inside the lease, TCP fallback without automatic protection, and the port-based expiry failure unless independent flow classification is also enabled.
3. **Evaluate 2(c) in shadow mode before enabling it.** Run ML only on uncertain, port-abstained UDP flows, with the same admission and demotion rules as the deterministic candidate. Start at calibrated `p ≥ 0.90` for the predicted interactive class. Promote it to production only if it improves held-out call or congestion outcomes within the CPU budget. The 4 s and 6 s models can affect later decisions. They cannot satisfy a 2 s initial adaptation target.

I would defer 1(b), 1(d), and always-on ML. Small-packet admission still lets bulk ACKs and deliberately small packets consume Voice airtime. Pre-draining would address one bucket’s startup credit while leaving the steady-state misclassification intact. The limiter shown has no initial-credit setting.

For fairness and throughput, enforce **per-device and aggregate admission in both shaped directions** where a shaper exists. Count every source of effective Voice traffic, including overrides. Reserve headroom for bursts and accounting overhead. At 4 Mbit/s, a 25% upstream budget is 1 Mbit/s, essentially the offered call rate before headroom. The supplied LAN egress qdisc establishes downstream enforcement only. Verify the WAN egress path before claiming upstream protection. Use estimated demand to admit flows and an independent sustained-overload guard to revoke promotions. If using packet policing as a backstop, test the jitter caused by spilling packets across tins. Make demotion and readmission reversible, with hysteresis and fair access for waiting devices.

Renew by authenticated owner and canonical device identity. Under a shared lock, check for a renewal before applying creation quotas, reject a different owner, and atomically destroy and add the current MAC and IP elements while removing stale addresses. Verify userspace support and missing-element behavior on the deployed stack. nft atomicity covers the kernel batch. Persist lease metadata only after success and reconcile the two stores after a crash. Derive the owner from authentication, since the excerpt passes an owner supplied in the request.

## 2. Behavioural rule and failure cases

These are starting thresholds for **video-like bidirectional UDP**, to be frozen before held-out testing. Use fresh 500 ms counter deltas for a bounded set of active candidates. Test from first packet to effective mark, including discovery, the initial counter baseline and nft commit.

| State | Transition |
|---|---|
| Candidate | Start in Best Effort. Require two consecutive valid windows with at least 20 pps in each direction, mean packet size 160–1,350 B in each direction, `min(up, down) / max(up, down) ≥ 0.15`, and 40 kbit/s–3 Mbit/s in each direction. Promote only if the device and link budgets admit it. |
| Promoted | Retain while fresh samples support the decision. Demote after two consecutive windows with either direction above 4 Mbit/s or a sustained Voice-budget breach. Demote after four windows with one direction below 8 pps or byte ratio below 0.05. Allow short pauses. Stop refreshing the mark on stale telemetry and actively clear it when the control path is healthy. |
| Cooldown | Stay in Best Effort for 3 s after behavioural demotion, then require fresh entry evidence. Budget-only demotion can recover once capacity has stayed available for two windows. |

Use monotonic timestamps, discard invalid deltas, and advance hysteresis only on new samples. Publish evidence, confidence or abstention, effective tin, and the admission or demotion reason. A deterministic evidence score is distinct from a calibrated probability. Lease expiry should trigger reevaluation only for flows whose admission depended on the lease. Keep the 30 s kernel timeout as the controller-death fallback.

The rule is cheap to evaluate. **Collecting the counters is the CPU and latency risk.** The current 1 s polling can take nearly 3 s to produce two full deltas when discovery misses a poll and the first read only establishes a baseline. Full-table walks at 500 ms are a poor fit given the reported forwarding impact. Bound candidate discovery and sampling, reuse existing telemetry, and benchmark targeted counter reads under churn. Until that path meets the budget, the proposed promotion timing and ≤2% CPU remain unverified.

| Traffic | Expected failure |
|---|---|
| QUIC download or upload/backup | Usually rejected for asymmetry or small ACKs. Shaped or multiplexed transfers can pass, especially with simultaneous traffic in both directions. |
| VPN | A mixed tunnel can pass and promote all traffic in its outer flow. Headers cannot reliably isolate the call inside it. |
| Cloud gaming | Can deserve priority and still fail the size or symmetry gates because input traffic is small. |
| Camera-off call | Audio can fail the size or rate floor. A separate audio profile widens overlap with gaming and paced background traffic. |
| Screen share | A mostly one-way share can fail symmetry or exceed the rate ceiling. |
| DNS bursts | Ordinary bursts should fail duration or rate gates. Sustained bidirectional traffic can imitate the profile. |
| Torrent/uTP | Paced bidirectional peers can pass. Many qualifying peers can exhaust admission unless budgets aggregate by device. |
| Video upload or live streaming | Usually fails symmetry. A paced interactive-looking stream or multiplexed connection can pass. |

## 3. TCP fallback and greedy devices

- **1(a)** removes lease-based TCP promotion. TCP fallback needs a separate flow override or classifier path. Blanket UDP admission still lets greedy UDP compete with the call.
- **1(b)** is weak for both purposes. It may promote just ACKs or control packets while leaving TCP media in Best Effort. Small packets and address rotation can consume or multiply the allowance. Per-packet classification can also put one flow into separate queues.
- **1(c)** is the best foundation. Encrypted TCP and multiplexed connections can look like bulk or carry bulk alongside a call. Start with a temporary flow override for TCP fallback, subject to the same device and aggregate budgets. A greedy device can imitate the classifier, so fairness must hold even when classification is wrong.

CAKE flow and host isolation plus AQM is the simple kernel baseline. It already helps competing devices. Protecting one laptop flow from eight sibling flows can require a distinct mark. If a managed endpoint can identify the socket, narrowly scoped endpoint marking with router-side validation and budgeting is simpler than inferring the application. Apply this only where the endpoint signal can be trusted.

## 4. Pre-registered falsification tests

- **Hold out traffic sources and conditions.** Split by app or generator, device and session, including unseen versions and traffic mixes. Vary RTT, bottleneck rates, uplink asymmetry, same-device bulk, concurrent calls, TCP fallback, IPv4/IPv6, and address churn. Randomize bulk start relative to the call and lease. Include the lookalikes above and a device that opens many qualifying flows or rotates IPv6 addresses.
- **Measure application outcomes and disqualifiers.** Report first-second loss or lateness separately from steady-state p99 delay and jitter. Measure time to effective mark, Voice bytes from noninteractive traffic, per-device goodput and starvation intervals, CPU under flow churn, and forwarding latency from polling. Freeze minimum gains and maximum regressions before testing. Missed 2 s adaptation for eligible flows or CPU above 2% under the agreed accounting method falsifies deployment readiness.
- **Compare deterministic versus AI fairly.** Replay matched conditions with the port heuristic, the tuned behavioural rule, and that same rule plus the uncertainty-only ML cascade. Give all arms the same bandwidth controller, lease policy and Voice budget. Fit thresholds and calibration on development data only. Charge ML for packet capture, feature collection and inference. Pre-register a minimum reduction in late/lost call packets, with limits on false Voice admission and fairness regressions. Analyze paired results by session, with uncertainty intervals. A classification accuracy gain alone is insufficient.
- **Exercise the state transitions.** Race renewals against expiry and a competing owner, inject batch failures, restart the API, and kill the controller with active marks. Change a device’s IPv6 addresses mid-lease. Check effective marks and counters along with API responses.

## 5. Causal and implementation caveats

- **A supports the admission path more strongly than the exact token accounting.** With the stated initial credit of `rate + burst`, the bucket can admit initial credit **plus refill** during the first second. At 125 KiB/s and 25 KiB burst, the ideal one-second ceiling is about 275 KiB before packet granularity. The 241 kB observation is compatible with that mechanism. Verify counter units, window alignment and effective tin. The meter’s 120 s lifetime also means lease creation or renewal need not create a fresh bucket.
- **B establishes the value of a separate tin in this traffic mix.** The override and device-placement controls support the causal explanation. Direct per-flow marks and per-tin counters around expiry would pin down the transition. Three successful ML runs on the supplied traffic show that the classifier can handle this call. They do not establish generalization or an advantage over the proposed behavioural rule.
- **The final packet mark can differ from the controller’s reported mark.** Device-map hits follow flow-map hits, and the intent rules run after both. Over-limit packets retain the preceding mark, which could already be Voice. The shown admission function counts controller-selected downstream flows, leaving later nft rewrites and upstream traffic outside its accounting. Validate the effective mark at each qdisc.
- **The shown demotion guard can count the same rate sample twice and latch permanently.** It checks downstream only and bypasses behavioural checks for explicit overrides. Also, the shown override branch does not clear `ovr` when the override expires, and the ML exception handler only logs. Reset expired override state and make model failure resolve to an explicit safe decision. Record mark refresh success after the nft batch commits so a failed write can be retried promptly.