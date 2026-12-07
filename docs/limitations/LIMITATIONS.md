# HALO-Walk v2 known limitations

## Measurement environment

- **emulation (disposable KVM guest)**. The preregistered rig models a modem bottleneck and ISP delay with Linux queues and netem. Guest CPU describes that platform. The later `c661358` follow-up measured 0.35–0.40% of a core. [Scenario scores](../evidence/hardware/final_w22_scores.txt)
- **native (host kernel netns)**. The earlier campaign verified 30/30 trials on the host kernel with namespace endpoints. [Campaign provenance](../evidence/hardware/README.md)
- **hybrid (physical phone over venue Wi-Fi, emulated WAN)**. The final run verified 9/9 trials. The inner checkpoint attempted to unload `nft_nat` and `nft_ct` while the outer guard still used them, leaving the stage INCOMPLETE. The host was verified against the outer snapshot. A post-hoc re-run after the harness fix (2026-12-07) verified 9/9 trials and the stage, campaign COMPLETE. [Re-run report](../evidence/hardware/20261207T112945.008092Z/W23_RESULTS.md) · [Trial report](../evidence/hardware/20261206T082959.527331Z/W23_RESULTS.md) · [Restoration and failed-attempt provenance](../evidence/hardware/README.md)
- **physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether)**. The complete run establishes traversal and enforcement. Shaped upload goodput was about 2.4 Mbit/s, compared with about 33–64 Mbit/s unshaped. With three repetitions per arm, variable cellular capacity and shaped rates well below observed uplink capacity, the supported physical claim is limited to traversal and enforcement. [Trial report](../evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md) · [Summary](../evidence/hardware/w23_physical_summary.txt)

The tested RTL8852AE with the Linux `rtw89` driver could not sustain concurrent STA and AP operation. A
second AP interface failed with `EBUSY`, the driver dropped a same-channel P2P group owner, and the advertised
interface combination permits a single channel. This card and driver require driver changes for the
attempted concurrent configuration. The physical run used a Wi-Fi AP for the LAN and USB tether for the WAN.
[Radio investigation provenance](../evidence/hardware/README.md) · [Test topology](../architecture/architecture.md#test-topologies)

Production CPE, embedded CPU and memory overhead, Wi-Fi offload behavior and DOCSIS, GPON and DSL access
scheduling remain open. The exploratory observations below precede the later candidate follow-up.

## Lease timing

W24 restored `expires_at = granted_at + ttl` on creation and renewal, with kernel timeout
`max(1, ttl - 1)` seconds. The kernel timer starts at installation and the API samples `granted_at`
after acknowledgment. For TTL above one second the margin is nominally one second, plus the
acknowledgment delay. The dashboard shows kernel-backed enforcement status. The pre-W24
`final-w22/cb/results/raw/S4/C3/r941/meta.json` receipt reports a 15 s API interval for a 16 s request.
W24 has guest unit evidence, and the later W26 S4 receipts use the full 16 s API interval.
[Lease sequence](../ARCHITECTURE_V2.md#intent-request-lease-and-kernel-expiry) · [Raw receipt provenance](../../experiments/w27/W27_REPORT.md#lease-timing-and-diagnostic-switches)

## Starvation and device overrides

CAKE host isolation, metered UDP leases and the S4 bulk floor support the starvation-prevention
claim for admitted leases in the tested workloads.
Post-hoc G5 (2026-12-07) closes the override and saturation case in emulation: with the whole priority budget held by two
saturating devices, a Bulk victim never fell below 3.14 Mbit/s, 6/6 runs over IPv4 and IPv6 at 40/20 Mbit/s
([G5 evidence](../evidence/g5-starvation/README.md)); CS3-CN-04 and CS3-EV-03 are now VERIFIED in that scope. At 20/4 Mbit/s
the priority budget admits no named priority grant at all, so the test could not be run at that rate.

The frozen prototype (`v4-submission`) allowed a bearer to bypass lease ownership and admission with
an override and allowed any named principal to submit global policy. W31 adds owner checks, bounded
TTL and renewal rate, shared priority quotas, and an admin role for policy changes in named multi-principal
mode. [Current API authorization](../ARCHITECTURE_V2.md#override-and-policy-authorization)

## W26 policy verification and guest follow-up

The user approved the W26 explicit-policy contract on December 6, 2026. A bounded shadow check
precedes apply. Measured neutral or improved health may promote last-known-good. A regression
or insufficient evidence after apply triggers restoration. Routine autorate uses shielded direct apply.
In **emulation (disposable KVM guest)** on `a124901`, S6 verified rollback in 3/3 trials, detected
regression in 1.525–1.527 s and reached SAFE in 0.048–0.054 s from kill. The unit run reported
667 passed and 2 xfailed. S4 whole-call p99 one-way delay was 39.6/41.5 ms (22.5/18.4 ms after expiry),
and both trials met the measured lease bulk floor. S1 whole-call p99 was 16.7 ms. The S2 follow-up is
listed below with the frozen decision criteria. [W26 raw sources and per-run scores](../../experiments/w27/W27_REPORT.md#final-w26-guest-follow-up)

The runtime diagnostic switches `HALO_HEUR_SIZE_ACTS` and `HALO_DEBUG_NO_CTPOLL` default off.
Their settings are **not recorded** in the scored VM run metadata or saved launch records reviewed.
[Controller](../../halo/controller.py) · [Evidence check scope](../../experiments/w27/W27_REPORT.md#lease-timing-and-diagnostic-switches)

## Capacity-drop adaptation

The follow-up **emulation (disposable KVM guest)** run on `c661358` met M4 in 3/3 repetitions
at 50→10 Mbit/s with T_adapt 1.7–1.8 s. The frozen campaign retains its original verdicts.
The W21 drain-tin call placement was rejected after meeting M4 in 5/24 repetitions versus 17/24 for
its VM baseline. [Follow-up and rejected experiment provenance](../evidence/hardware/README.md)

The team's M4 target is at most 2 s in each repetition. The metric uses both the download shaper's rate
band and sustained call delay, so reaching the new shaper rate alone leaves the latency condition open.
The Case Study's illustrative use case CS3-UC-02 uses a 100→20 Mbit/s drop. [Case study](../../research/sources/README.md) · [M4 metric](../../analysis/analyze.py)

| Download step | Earlier M4 result in emulation (disposable KVM guest) | Run IDs |
| --- | --- | --- |
| 100→20 Mbit/s | Met in 9/9 recent runs, including 1.49–1.69 s in `integ-v1`. | `w01-cand2`, `integ-v1`, `w06-cand` |
| 80→16 Mbit/s | Met in the tested runs. The paired W06 comparison measured 1.69 s on both builds. | `w01-cand2`, `w06-base`, `w06-cand` |
| 50→10 Mbit/s | Target unmet across repetitions. `integ-v1` missed all three at about 2.4 s. `w06-cand` missed all six at 2.39–2.49 s. | `integ-v1`, `w06-cand` |
| 30→6 Mbit/s | Target unmet. `w06-cand` missed all three at about 2.3–2.8 s. The paired baseline was 2.19–2.79 s. | `w06-base`, `w06-cand` |

The gateway shapes downloads downstream of the modem. Cutting the gateway rate lets TCP feedback slow
senders and the modem queue drain. Reopening releases a TCP burst that can refill the modem buffer before
the gateway can shape those packets. In `integ-v1` (S2 C3 `r01`), the shaper settled at about 1.04 s, but a
34–56 ms call-delay rebound around 1.0–1.3 s kept the trailing call-delay p95 elevated until about 2.4 s.

Three attempts tested how to reduce that delay:

1. **W01, collapse detection and staged reopen.** The retained change uses delivery and delay evidence
   for a deeper drain and intermediate reopen. In the paired `w01-base2`/`w01-cand2` runs, 100→20 improved
   from 0/3 to 3/3 meeting M4. The 30→6 candidate missed the target in every run. In one 7.39 s outlier,
   samples taken after the standing queue drained underestimated capacity and the settled rate fell below
   the required band.
2. **`m4sweep1`, drain parameter sweep.** The best factor and hold variants met the target in 2/3 S2
   repetitions. The sweep changed how often the rebound delayed adaptation, and the misses persisted.
3. **W06, stricter sampling and delay-gated reopen.** The candidate required stronger delay evidence for
   capacity samples and used a four-step reopen. All 15 offline profiles met the timing target, while the
   guest still saw a 39 ms rebound at 1.2–1.4 s. The paired `w06-base`/`w06-cand` comparison showed no
   measurable gain, and the campaign left W06 out of `impl/integ4`.

## Long-run policy stability (post-hoc G6, 2026-12-07): documented limitation

Over 1200 s of household load with ten capacity steps (50→20→35→10→50→30→15→50→25→50 Mbit/s), HALO never entered SAFE and
the median shaper rate in every phase stayed within 1 % of 0.9 × capacity. It **failed** the stability bound fixed before the
run: 19–24 download-rate changes per minute whenever capacity is below the plan rate (limit 12), with a few bursts of three
reversals within 10 s. The cause is the estimator's probe cycle (`halo/estimator.py`): after a 6–12 s hold it probes upward
every 0.5 s until queueing appears, cuts, and settles — roughly every 14 s. The hold is capped so that a capacity increase is
found within the 30 s M4 recovery limit, so fewer adjustments trade directly against recovery speed. The estimator was not
retuned; CS3-EV-04.2 stays **PARTIAL**. [G6 evidence](../evidence/g6-stability/README.md)

## Traffic onset and baseline trade-offs

- **32 bulk flows starting together.** Whole-call p99 was about 200 ms with both plan-rate static CAKE
  (C1, 201–207 ms) and HALO (C3, 205–206 ms) in `s1x32-main`. Simultaneous TCP slow starts fill the modem
  buffer upstream of both gateway shapers. This is an inherent limit of downstream shaping. The registered
  M3 steady-window measurement passed and covers a different part of the call.
- **Upstream cake-autorate in S2.** The `C2U` arm runs the upstream project on the same gateway with the
  C1 plan-based ceiling and a floor below the low-phase capacity (`c2u-fair1`). In `integ3-v1`, HALO
  adapted in about 2.4 s versus 5.1–5.4 s and had lower low-phase added call p99 (123–127 ms versus
  169 ms). HALO traded those gains for about 5 Mbit/s less bulk goodput (24.6 versus 29.1–29.6 Mbit/s)
  and slower recovery after the upward step (15 s versus 7–8 s). Neither arm dominated this comparison.
  [Baseline configuration](../../scenarios/baselines.py)

## Work required for a product

| Area | Work required |
| --- | --- |
| Hardware and packaging | Package HALO and its kernel dependencies for specific OpenWrt gateway targets. Validate sustained forwarding and shaping on physical CPE, including the interaction with offload, Wi-Fi and real access-link scheduling. |
| Certification | Safety, EMC and applicable regulatory certification apply to the finished gateway device. The prototype provides software and no device certification evidence. |
| Scale | Measure latency, throughput, fairness, memory and CPU on hardware with more than six active household devices and at 1 Gbit/s. Include sustained mixed traffic and flow churn. |
| Proprietary integration | Integrating with an ISP's CPE management stack would require testing with its TR-069/USP provisioning and operational systems. HALO deliberately uses header and flow metadata and omits DPI. |
| Operations | Not tested in the prototype. A product needs signed, staged updates of the controller and classifier bundle, with rollback; fleet monitoring from `/v1/health` and the Prometheus `/metrics` endpoint feeding ISP alerting; a plan for failure of the gateway itself (the watchdog SAFE state is the only fallback, with no on-device redundancy); a privilege split, because the daemon currently needs root / `CAP_NET_ADMIN`; and a support process with retention and privacy rules for `events.jsonl` and logged device identifiers. |
| API security | Harden the environment-configured bearer-token model for product deployment. Add authenticated transport, a credential rotation and revocation lifecycle, and per-role authorization for metrics and privileged operations. The shared-token configuration treats lease owner names as client-supplied labels. [API implementation](../../halo/api.py) |
| ML classifier | Classifier accuracy and calibration are validated offline on synthetic DATAGEN flows. The bundle can run in the gateway, and real household classification and robustness still require validation. [Offline training and evaluation](../../analysis/train_classifier.py) |

## Evidence locations

The **Status log** in `~/halowalk/.orchestra/runs/impl/PLAN.md` summarizes the campaign results. Each run
ID above is a directory under `~/halowalk/.orchestra/runs/vmlab/`. The path `integ-v1/cb/results/raw/S2/C3/r01/` contains the
capacity-step trace, and `integ-v1/cb/results/raw/CPU/C3/r01/procstat_end.txt` records the guest's four
CPU counters. `integ3-v1/out/` contains the demo outputs used for the C2U comparison.

## M4 decomposition with measured queue occupancy (`m4diag1`, instrumented, N = 3–6 per profile)

**emulation (disposable KVM guest)**

Measured per profile (medians): detection 0.29–0.34 s after the step; controller decision ≤ 0.10 s after detection;
enforcement (tc call) ≈ 1 ms; peak modem queue 123–253 KB (well below the 1.5 MB modem buffer); modem queue recovery
0.58 s (100→20), 0.65 s (80→16), 1.40 s (50→10), 0.90 s (30→6); frozen-criterion T_adapt 1.7, 1.7, 2.4 and 2.3 s.

- **Physical limitation (reported separately):** a model lower bound of detection + backlog-at-detection / C_new gives
  0.41–0.50 s for every profile. Draining the inherited queue does **not** explain the failures; the earlier
  "full-buffer drain" hypothesis was tested against measured queue occupancy and refuted.
- **Controller shortcoming (reported separately):** the remainder (T_adapt − bound) is 1.26–1.94 s, dominated by a renewed
  call-delay excursion after the shaper reopens (starting ≈ 1.32 s at 50→10, ≈ 1.49 s at 30→6). Further controller
  optimisation is plausible; two attempts (W01 kept, W06 rejected after paired guest runs) did not close it.
- Verdicts by cohort (do not mix them): the registered 228-run confirmatory matrix contains S2 at 50→10 and S2X at 100→20
  only — M4 FAILS at 50→10 (median adaptation 2.40 s, N = 12) and PASSES at 100→20 (median 1.60 s, N = 12). The 30→6 misses
  come from diagnostic and candidate runs (`w06-base`, `w06-cand`, `w21-cand`), scored with the same frozen metric but not part
  of the registered matrix. Post-registration follow-ups at 50→10 met the frozen criteria in 5/6 runs: `final-w22` on
  `c661358` (S2 r947–r949: adaptation 1.70/1.80/1.80 s, recovery 15.51/3.24/15.51 s) and `final-w26` on the W26 revision
  (S2 r966–r968: 1.90/1.70/2.40 s, recovery 2.25/15.31/1.74 s; r968 FAILS at 2.40 s); 0 rate changes per minute in all six.
  They are reported as follow-ups and do not replace the registered verdict. One diagnostic
  100→20 repetition took 7.1 s and is reported as observed.
- Control: static CAKE at the true minimum (C1L) never built a modem queue (peak 1.5 KB), at the cost of bulk throughput.

## Post-hoc intent layer and NL benchmark (2026-12-07)

- S8 (KVM emulation, N = 6 per arm) found no practically meaningful call-latency benefit from intents, because C3 already
  protects the call (≤ 0.1 ms differences). Time to protection is the API grant time, not a kernel-observed effect time.
- The 227-utterance NL set was written by the implementer and is not independent. Laya 0.5.12 underperformed the rule parser
  (exact 0.304 vs 0.714) and adds ~212 ms per utterance on the user's device. The rule parser confidently applies 8 of the 86
  non-request utterances, so the confirm and undo safeguards matter.
- S3B is a 2-repetition exploratory demo; it cannot separate HALO from static CAKE.
- Any authenticated principal may cancel an auto-sourced lease (user action beats automation); the auto service holds one lease at
  a time (`leases_per_owner = 1`).
