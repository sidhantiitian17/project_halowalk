# HALO-Walk — Final Research Report and Conclusion

**Tata Elxsi Case Study 3: Adaptive QoS Engine for Mixed Home Broadband Traffic**
Submission revision: tag `v4-submission` (frozen implementation `f0749ea`), repository `sidhantiitian17/project_halowalk`.
Every number below comes from files in this repository or its Release archive; each section links the source.
Evidence classes are kept separate throughout: **emulation** (disposable KVM guest), **native** (host-kernel namespaces),
**hybrid** (real phone over real Wi-Fi, emulated WAN) and **physical** (real phone Wi-Fi, real gateway, real cellular ISP).

---

## 1. The crux in one paragraph

A home broadband link is shared by calls, gaming, video, downloads, updates and backups, and its usable capacity changes
over time. When a bulk transfer fills the access queue, every packet waits behind it, so calls and games suffer from
**bufferbloat**, even though the link is "fast". HALO-Walk solves this at the home gateway with one idea: **own the queue**.
It shapes traffic slightly below the link's *currently estimated* capacity so the queue forms inside the gateway, where Linux
**CAKE** can schedule it fairly by class and by host. Then it keeps that shaper rate correct as capacity changes, and protects
interactive traffic using broad, privacy-preserving classification and short user-requested **intents** (leases). Every policy
change is **verified then committed**, with automatic rollback and a watchdog **SAFE state**. It uses no payload decryption:
only headers, sizes, timing and kernel counters.

**Why not static priority rules?** A fixed port, DSCP or device priority cannot know which activity matters
now: one laptop runs a work call and a game, calls fall back to TCP/443, and a plan rate can be wrong. HALO
combines confident-or-abstain classification, short user intents and corrections, and a capacity-following shaper.

**Headline results.**
1. **When capacity is not what the plan says, HALO keeps calls usable and static CAKE does not.**
   - *Hybrid, real phone on real Wi-Fi:* median download UDP-echo RTT p95 was **840 ms with static CAKE at the plan rate
     and 81 ms with HALO** (862 ms unshaped; 3 reps per arm). Static CAKE was set at the 20 Mbit/s plan rate, but the
     real path delivered only about 10 Mbit/s (unshaped goodput 9.77–10.49 Mbit/s). CAKE was therefore never the
     bottleneck, and the queue built up upstream, outside its control. HALO estimates the real capacity and shapes just
     below it. ([campaign](docs/evidence/hardware/20261206T082959.527331Z/W23_RESULTS.md))
   - *Emulation, S2X capacity drop 100→20 Mbit/s:* low-phase added call p99 was **599.46 ms** with static CAKE,
     **132.53 ms** with cake-autorate and **101.31 ms** with HALO (N = 12, registered). This cost bulk goodput: 51.6
     vs 66.2 (static) and 60.5 (cake-autorate) Mbit/s. ([S2X](docs/evidence/EVIDENCE.md#s2x))
2. **On a stable link, HALO equals static CAKE and is 550× better than FIFO:** S1 added call p99 was **1.09 ms**
   (HALO), 1.16 ms (static CAKE) and **599.57 ms** (FIFO). ([S1](docs/evidence/EVIDENCE.md#s1))
3. **Safe and cheap:** rollback was detected in about 1.5 s, SAFE was reached in 0.04–0.05 s, and the registered
   controller CPU was 0.3748 % of one core.

---

## 2. Problem statement (what had to be solved)

| Need from the brief | What it means technically |
| --- | --- |
| Protect delay-sensitive traffic (calls, gaming, voice) | Keep queueing delay and jitter low under competing load |
| Keep adaptive video smooth, let bulk progress | Fair sharing; no starvation of transfers |
| Link capacity varies | Continuous capacity estimation and fast re-shaping (M4: adapt ≤ 2 s, recover ≤ 30 s) |
| Understand traffic without breaking privacy | Classify from headers, sizes, timing and counters only, with no payload decryption |
| Let users express intent | Temporary, bounded priority requests through an API |
| Safe automation | Bounded, observable, reversible; rollback; known safe state |
| Open, deployable enforcement | Linux `tc` CAKE and `nftables`, IPv4 and IPv6; controller CPU ≤ 2 % of a core |
| Deliverables | Working software, dashboard, demo, evidence, setup guide, architecture, presentation, requirement matrix, limitations |

The official PDF defines 134 requirement IDs: 99 mandatory, 17 evaluation, 9 illustrative, 7 descriptive, 1 context and 1 optional.
They are kept verbatim in [`research/requirements/requirements.json`](research/requirements/requirements.json).

---

## 3. The best solution we built and tested: HALO (configuration **C3**)

Among all evaluated configurations, the best validated solution is **C3 — HALO with the heuristic classifier**:
**CAKE diffserv4 shaping + a directional delay-based capacity estimator + conservative broad classification +
metered temporary leases + verify-then-commit transactions + watchdog SAFE state.**

Why C3 and not the alternatives (compared on the same pre-registered matrix):

| Config | What it is | Outcome |
| --- | --- | --- |
| C0 | FIFO, no QoS | Baseline: added call p99 **599.57 ms** under bulk download |
| C1 | Static CAKE at the advertised plan rate | Large gain, but it can't follow capacity drops |
| C1L | Static CAKE at the true minimum rate | No modem queue, but wastes bulk throughput permanently |
| C2U | Upstream cake-autorate v3.2.2 (vendored) | Strong open baseline; HALO had lower low-phase call p99 in S2X |
| **C3** | **HALO, heuristic classifier** | **Best validated: call p99 1.09 ms; adapts; rollback and SAFE verified; CPU 0.37 %** |
| C4 | HALO with a two-stage XGBoost classifier | Better offline (macro-F1 **0.9333** vs **0.4798**), but the live gate showed no gain, so it stays optional |

---

## 4. Final architecture

![Architecture](docs/architecture/architecture.png)

**Data plane (kernel):** two CAKE `diffserv4` shapers. WAN egress shapes upload; LAN egress shapes download after packets
cross the access link. An `nftables` table `inet halo` marks packets through a **gated** `chain marks`: priority marking turns
on only after read-back verification. Per-flow maps, device entries and **metered lease sets with kernel timeouts** select
marks. Conntrack carries marks to reply traffic. CAKE maps marks to tins Bulk / Best Effort / Video / Voice and isolates hosts.

**Control plane (user space, `halo/`):**

| Module | Role |
| --- | --- |
| `capture.py`, `nflog.py` | Observer: bounded header prefixes only (24/28/64-byte IPv4 copies, 58-byte IPv6), plus conntrack counters |
| `classifier.py` | Broad classes with confidence and abstention; uncertain traffic goes to Best Effort |
| `estimator.py`, `probe_gov.py` | Per-direction capacity estimation from one-way delay probes; adaptive probe cadence |
| `controller.py` | Control loop: rate steps, drain and reopen on capacity collapse, transactions, rollback, events |
| `policy.py` | Shield: rate clamps, slew limits, admission budgets, lease TTL and concurrency checks |
| `enforcer.py` | Atomic `nft`/`tc` batches, read-back, last-known-good checkpoint |
| `verifier.py` | Bootstrapped before/after health comparison (p95 delay, loss, throughput) |
| `watchdog.py`, `owner.py` | Heartbeat watchdog, ownership epoch fencing, SAFE fallback |
| `api.py`, `ui/` | Token-authenticated REST API (`/v1/intents`, `/v1/overrides`, `/v1/policy`, `/v1/metrics`) and the dashboard at `/ui` (built from `ui/`; the same code builds the explainer site) |

Detailed sequence diagrams: [`docs/ARCHITECTURE_V2.md`](docs/ARCHITECTURE_V2.md).

---

## 5. How it works end to end (algorithms and maths)

1. **Observe.** Rates come from conntrack counter deltas, `rate = 8·Δbytes / Δt`. Directional one-way delay probes to
   reflectors give per-direction delay. Only header prefixes are copied, so no payload is ever decrypted or inspected
   ([capture audit](docs/audits/CAPTURE_AUDIT.md)).
2. **Classify.** Packet sizes, inter-arrival timing and counter behaviour give a class, a confidence and an abstain flag.
   Low confidence falls back to Best Effort, so a mistake costs at most priority, never service.
3. **Estimate capacity.** For each direction: excess delay = observed one-way delay − baseline. Rising excess delay at a
   given achieved rate means a queue is forming, so capacity is lower. On a suspected collapse the controller **drains**
   below the estimate, measures delivery while queued, **reopens** at a fraction of the new estimate and probes upward after
   a hold. Estimator accuracy on fixed-rate emulated links: median error **0.43 % / 0.17 % / 0.062 % / 0.038 %** at
   10 / 20 / 50 / 100 Mbit/s.
4. **Decide.** The policy shield clamps rates to configured ranges, limits slew (≤ 6 changes per minute), admits priority
   only within directional budgets, and bounds leases by TTL and concurrency.
5. **Enforce.** Changes are applied as atomic batches and read back. A lease's API deadline is `granted_at + TTL`, and its
   kernel timeout is `max(1, TTL − 1)` s, so a lease can end up to 1 s early but never late.
6. **Verify.** Explicit policy changes run a bounded scratch-namespace shadow check, are applied tentatively, and are
   compared before and after (bootstrapped p95 delay change, loss growth, throughput collapse). **Only a measured NEUTRAL or
   IMPROVED result is committed as last-known-good.** Insufficient evidence, or a timeout, keeps the previous checkpoint.
7. **Roll back and watch.** A regression triggers rollback with read-back. A failed restore, or a stale controller heartbeat,
   makes the watchdog fence the controller, close the marking gate and restore fallback shapers. This is the **SAFE** state.

**Fairness metric used:** Jain's index `J = (Σxᵢ)² / (n·Σxᵢ²)` over observed per-device rates.

---

## 6. Results (by evidence class)

### 6.1 Pre-registered KVM emulation: the main, statistically governed matrix
Paired seed blocks and exact signed-rank tests, with Walsh bounds and Bonferroni thresholds, frozen before running.

| Scenario | Result |
| --- | --- |
| **S1: call during bulk download** | Added call p99: FIFO **599.57 ms** → static CAKE **1.16 ms** → HALO **1.09 ms**; jitter 0.7434 → 0.3294 ms; load loss 0.594 % → **0 %** |
| **S2X: capacity drop** | Lower low-phase call p99 than static CAKE and cake-autorate, at a bulk-goodput cost |
| **S3: game and TV** | Game latency equivalent to static CAKE; TV fairness inconclusive |
| **M4: adaptation ≤ 2 s** | **100→20 Mbit/s: PASS (median 1.6 s)**; **50→10 Mbit/s: FAIL (median 2.4 s)**; recovery ≤ 30 s met (≈ 15 s) |
| **M12: controller CPU ≤ 2 %** | **0.3748 %** of one core (median) |
| **S9: household day-in-the-life** | 6 trials met all 7 household activity thresholds concurrently |

![KVM registered](docs/images/kvm-registered.png)

### 6.2 Follow-ups on the final code (emulation and native)
- M4 at 50→10 Mbit/s: **5/6** repetitions met the 2 s limit (adapted in 1.7–1.9 s; one run at 2.40 s).
- Rollback and SAFE (S6): **3/3**, with regression detected in **1.52 s**, restore 0 s and SAFE in **0.04–0.05 s**.
- Lease timing contract: **14/14** archived receipts pass.
- Native host-kernel namespaces: 30/30 gate checks; M4 50→10 met in **3/3** runs (1.80–1.90 s).
- Unit suite at `v4-submission` (host re-run 2026-12-07): **661 passed**, 17 skipped, 1 expected failure ([log](docs/evidence/polish/v4-unit-host.txt)). The W26 KVM guest recorded 667 passed, 2 xfailed ([W27](experiments/w27/W27_REPORT.md#final-w26-guest-follow-up)).

![KVM follow-ups](docs/images/kvm-follow-ups.png)

### 6.3 Hybrid: a real phone on real Wi-Fi through the HALO gateway, with an emulated WAN bottleneck
**9/9 trials verified.** Under download load, median UDP-echo RTT p95 was **81 ms with HALO vs 840 ms with static CAKE vs
862 ms unshaped**, about a 10× reduction, for about 14 % less goodput than unshaped (8.96 vs 10.39 Mbit/s). Upload p95 was
39.6 / 47.8 / 792.8 ms. (The stage verdict is INCOMPLETE because of a test-harness cleanup ordering defect; the host was
verified clean.)

**Post-hoc re-run (2026-12-07, after the harness fix, campaign `20261207T112945.008092Z`): 9/9 trials verified, stage verified, campaign COMPLETE.** Median download p95 was **70.88 ms HALO**, 842.67 static and 847.38 off (goodput 9.34 / 9.87 / 10.68 Mbit/s); upload p95 was 30.87 / 32.19 / 810.80 ms. [Re-run report](docs/evidence/hardware/20261207T112945.008092Z/W23_RESULTS.md) · [fix and aborted attempts](docs/evidence/hardware/FAILURE_RESTORATION.md)

![Hybrid](docs/images/w23-hybrid.png)

### 6.4 Physical: real phone Wi-Fi → laptop gateway (HALO) → USB tether → real cellular ISP
**9/9 trials verified, campaign COMPLETE.** Path counters and CAKE tin counters prove that real traffic **traversed and
was enforced by** HALO on physical hardware. **No QoS-benefit claim is made:** with 3 runs per setting on a fluctuating
cellular link, the shaped upload rate was set far below the link's capacity.

### 6.5 Dashboard (live telemetry, archived from the final guest run)
![Dashboard](docs/images/dashboard-guest-s6.png)

---

## 6A. Post-hoc additions after submission (2026-12-07)

These results came after the `v4-submission` tag. They are **post-hoc** and are not part of the pre-registered matrix.
Every result is emulation in a disposable KVM guest unless stated otherwise.

**Regression on the hardened code** ([experiments/vm-post-hoc](experiments/vm-post-hoc/README.md)). The override and policy
safety work, the classifier rule and the review repairs did not degrade the guarantees.
- At revision `adaa3f1`, M4 50→10 passed 5/6 (median 1.80 s), S1 call p99 was 12.2 ms and S6 rolled back correctly
  (detected in 1.52 s).
- Controller CPU was 0.45 % of one core.
- The guest unit suite passed 740 tests.

**Classifier (deterministic, no ML).** We replayed the full C3 runtime path, including `realtime_step()`, over 628 flows with
session-grouped folds.
- Macro-F1 improved from **0.4855 to 0.5701**.
- There were 0 wrongful Voice promotions in 436 non-interactive flows.
- `AUTO_BULK_TIN` stays `False`. The historical baseline reproduces at 0.4798.
- Details: [experiments/w32/RESULTS.md](experiments/w32/RESULTS.md).

**S3B household contention demo** (n = 2 per arm, ~60 s common overlap):

| Arm | Game p95 (ms) | Video stalls | Bulk starvation |
| --- | --- | --- | --- |
| FIFO | ≈ 600 | 0 | none |
| Static CAKE | 12–17 | 0 | none |
| HALO | 12–17 | 0 | none |

HALO and static CAKE cannot be told apart at n = 2. The registered S3 result (M6 passed) is unchanged.

**S8 "sudden call" with the intent layer** (N = 6 per arm, seed-paired exact signed-rank tests;
[experiments/s8-posthoc/RESULTS.md](experiments/s8-posthoc/RESULTS.md)).

| Arm | First-30 s call p99 (ms) | Whole-call p99 (ms) | Bulk goodput (Mbit/s) | Wrongful auto-leases | Time to protection |
| --- | --- | --- | --- | --- | --- |
| no intent | 11.19 | 11.19 | 16.44 | 0 | unprotected |
| auto-detect | 11.13 | 11.14 | 16.44 | 0 | 5.0 s |
| UI timer | 11.12 | 11.12 | 16.42 | 0 | 15.0 s |
| Laya (simulated) | 11.17 | 11.17 | 16.41 | 0 | 15.0 s |

The C3 controller already protects the call without any intent, so the intent layer adds **no practically meaningful latency
benefit** here (differences ≤ 0.1 ms). Its value is user control and explainability; its cost is none.
- Bulk throughput was unchanged (all p > 0.26). There were no wrongful auto-leases.
- Time to protection is the API-logged grant time. S8 records no kernel-level effect time.

**Natural-language intent front end, evaluated against a rule parser.** The set has 227 labelled utterances in English, Hindi,
Hinglish, misspellings, ambiguous, adversarial and non-request cases. It was written by the implementer, so it is not independent.

| Metric | Rules (deterministic) | Laya 0.5.12 (on-device, CPU) |
| --- | --- | --- |
| Action accuracy | **0.749** | 0.405 |
| Exact-intent accuracy | **0.714** | 0.304 |
| Wrong device (of acted-on) | **1/119** | 39/122 |
| Correct abstain on non-requests | **0.674** | 0.442 |
| Latency median / p95 | 0.06 / 0.07 ms | 212 / 235 ms |

- The rule parser is better on every measure except misspellings, where Laya scores 8/22 against 5/22.
- Laya is therefore kept as an optional multilingual front end, not as an AI that improves QoS. It runs on the user's device,
  and no gateway process is added.
- The rule parser still applies 8 of the 86 non-request utterances with high confidence. The benchmark test pins that number
  so it cannot grow silently; the original 39 sentences still require zero.
- Results: [client/laya_intent/data](client/laya_intent/data).

**Total gateway CPU, HALO vs static CAKE** (KVM, 3 reps per arm; [docs/evidence/cpu-total](docs/evidence/cpu-total/README.md)).
The measurement counts the HALO processes (controller, watchdog and API) plus kernel system and softirq time, with
throughput delivered at the same level in both arms.

| Scenario | Total busy, static CAKE → HALO (% of one core) | Increment | HALO processes | Increment per Mbit/s |
| --- | --- | --- | --- | --- |
| S1 (15.9 Mbit/s) | 16.63 → 17.66 | **+1.0** | 0.77 | +0.065 |
| S9 (≈ 41.5 Mbit/s) | 27.74 → 31.69 | **+3.9** | 0.78 | +0.094 |

Most of the increment is kernel softirq time (nftables marking and conntrack). The registered M12 value
(0.3748 %, controller process only) is unchanged; this table measures a wider scope.

## 7. Requirement coverage (reconciled against the final code and two independent audits)

| Category | VERIFIED | PARTIAL | DOCUMENTED |
| --- | --- | --- | --- |
| Mandatory (99) | 42 | 23 | 34 |
| Evaluation (17) | 6 | 10 | 1 |
| Illustrative (9) | 7 | 2 | 0 |

The line-by-line mapping (requirement → how HALO solves it → tests → runs → status) is in
[`docs/REQUIREMENTS_MAPPING.md`](docs/REQUIREMENTS_MAPPING.md). No status exceeds what the final re-audit supports.

---

## 8. Validation and assurance process
- **Pre-registration:** questions, metrics, thresholds and the frozen scorer (`analysis/analyze.py`) were fixed before the confirmatory matrix ran.
- **Isolation:** every scenario ran in a disposable KVM guest with a host-state diff check; every hardware stage snapshotted and restored the host.
- **Independent audits:** a final audit found 6 major issues (no critical). All were fixed: lease scorer, verifier promotion rule, replay archive, cohort labels, starvation scope, legacy documents. A re-audit confirmed them resolved, and the last open items were closed and verified.
- **Reproducibility:** the Release archive and frozen inputs rebuild `EVIDENCE.md` and `evidence.json` **byte for byte**, and both hardware campaigns rescore with no diff ([REPLAY](docs/setup/REPLAY.md)).
- **Failed experiments are preserved:** W06, the W15 floor candidate, W21 (M4 5/24 vs 17/24, rejected) and throughput candidate `f8cf1aa` (exceeded the +5 ms latency guard), plus the hardware aborts ([experiments](experiments/README.md)).

---

## 9. Honest limitations
- **M4 at 50→10 Mbit/s fails the pre-registered test** (median 2.4 s). Later follow-ups passed 5/6. The cause: the gateway shapes downloads after the access queue, so TCP bursts refill it on reopen.
- The ML classifier is better offline but showed **no live gain**, so the heuristic ships.
- **Overrides and `/v1/policy` (post-submission W31 code):** with named principals (`HALO_API_TOKENS`), only admins may change policy, a non-admin needs an active lease on the target device to override it, foreign overrides on the same device are rejected, and override TTL is bounded to 1–7200 s and capped at the authorizing lease's deadline. With only the shared `HALO_API_TOKEN` the bearer keeps operator access and owner names are labels. The frozen `v4-submission` prototype lacked these checks. Broader starvation prevention stays PARTIAL ([authorization](docs/ARCHITECTURE_V2.md#override-and-policy-authorization), [limitations](docs/limitations/LIMITATIONS.md#starvation-and-device-overrides)).
- **Hardware:** this laptop's Realtek RTL8852AE (rtw89) cannot run Wi-Fi client and hotspot at once on Linux, which is why the USB-tether topology was used. There is no Ethernet or ISP-router test, and embedded CPE CPU and production qualification remain open.
- The physical run proves enforcement, not QoS benefit. The submitted hybrid stage verdict is INCOMPLETE because of a harness defect; after the fix, a post-hoc hybrid re-run (2026-12-07) is COMPLETE with 9/9 trials and reproduced the benefit (download p95 70.88 ms HALO vs 842.67 ms static).

- **Intent layer (post-hoc):** S8 sudden call ran in KVM, N = 6 per arm: the intent layer gave no practically meaningful latency benefit over C3 alone (≤ 0.1 ms) and no throughput cost ([S8 results](experiments/s8-posthoc/RESULTS.md)). On 227 labelled utterances (not independent) the rule parser beat Laya 0.5.12 on action accuracy (0.749 vs 0.405) ([benchmark data](client/laya_intent/data)). Laya is an optional multilingual front end, not a QoS improvement. See [`docs/INTENT_LAYER.md`](docs/INTENT_LAYER.md).

Full list: [`docs/limitations/LIMITATIONS.md`](docs/limitations/LIMITATIONS.md).

---

## 10. Conclusion

**HALO-Walk (C3) is the best solution we tested for Case Study 3.** Its value shows when real capacity differs from the
plan rate. With a real phone on real Wi-Fi, static CAKE at the plan rate left download echo p95 at **840 ms**, and
HALO brought it to **81 ms**. In the registered 100→20 Mbit/s drop, low-phase call p99 was **101 ms**, against 599 ms for
static CAKE and 133 ms for cake-autorate. On a stable link it matches static CAKE (**1.09 vs 1.16 ms**) and is about
550× better than FIFO (599.57 ms). It does this with **no payload inspection**, at **0.3748 % of a core** for the
controller (registered; 0.45 % post-hoc on the hardened code), with user intents that expire in the kernel, and with every
policy change verified, reversible and backed by a watchdog SAFE state (rollback detected in about 1.5 s; SAFE reached in
about 0.05 s). It was proven to enforce on real physical hardware and checked by two independent audits.
Its main open gap is sub-2 s adaptation on deep capacity drops at low rates (50→10 Mbit/s).

**Product next steps:** principal-scoped overrides and policy; an ingress (IFB) download path to remove the reopen rebound;
validation on real CPE hardware and ISP links; and broader classifier training data.

---

## 11. Slide outline (for the presentation)
1. Title: HALO-Walk, intent-aware adaptive QoS
2. Problem: bufferbloat in a mixed household (§1–2)
3. Key idea: own the queue (§1)
4. Final architecture diagram (§4)
5. Control loop: observe → classify → estimate → decide → enforce → verify → rollback (§5)
6. Alternatives compared; why C3 (§3)
7. Result: S1 call delay 600 ms → 1 ms (figure, §6.1)
8. Result: capacity adaptation, M4 pass and fail with honest framing (§6.1–6.2)
9. Real-world: hybrid 840 → 81 ms; physical enforcement proof (§6.3–6.4)
10. Safety: verify-then-commit, rollback 1.5 s, SAFE 0.05 s, privacy (§5–6)
11. Dashboard and explainer site (§6.5)
12. Requirement coverage and validation rigour (§7–8)
13. Limitations and next steps (§9–10)
14. Conclusion (§10)
15. the full repository map is in [`INDEX.md`](INDEX.md).
