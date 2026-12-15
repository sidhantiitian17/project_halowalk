# Group 1: close PARTIAL / DOCUMENTED requirements with new evidence (POST-HOC, started 2026-12-07)

Branch `posthoc/group1`. Acceptance criteria were written **before** the work. All of them are Team-defined internal criteria; the brief specifies no thresholds. A status moves to VERIFIED only when
the criterion is met by a recorded, reproducible result; otherwise it stays as it is and the result is reported.
Registered results, `analysis/analyze.py` and the pre-registered thresholds are untouched.

| # | Requirement(s) | Acceptance criterion (fixed in advance) | Evidence class |
| --- | --- | --- | --- |
| G1 | CN-09.1 | Two independent scanners over the full published history report 0 unexplained candidates; triage is scripted and reproducible. | source inspection |
| G2 | CH-03 | Team-defined internal criterion: every product module in `halo/` (excluding the test traffic generator `gen.py`) reaches ≥ 85 % line coverage from unit tests, and each module's dedicated test file passes when run on its own. No product code changes are made to reach this. | unit (host) |
| G3 | CN-03 | *(revised before running: S4V6/S5V6 already have N = 6 KVM evidence and CN-03.1/.2 are VERIFIED; the parent's gap is that the core QoS benefit was never shown on IPv6.)* S7 (S1 workload over routed IPv6) for C0, C1, C3, N = 3 each, all runs exit 0 with guest restore CLEAN. Pass if, using the frozen `analysis.analyze.call_metrics` added-call-p99, the C3 median is ≤ the C1 median + 5 ms and at least 10× lower than the C0 median. | emulation |
| G4 | CN-05.2 | *(design fixed before running)* KVM, C3: a real-time stream over **TCP/443** at 2.5 Mbit/s (a call using TCP fallback). Pass requires, in each of N = 3 runs: (a) *(revised before running: the shipped controller ignores the > 8 MB size verdict on non-bulk ports — `controller.py`, `HEUR_SIZE_ACTS` off by default — so the flow is not labelled `bulk`; the diagnostic switch is **not** used)* once the stream has carried > 8 MB, the live controller's record in `/run/halo/flows.json` does **not** identify it as a call (`cls != call`, tin not Voice); (b) `POST /v1/overrides` on that flow with `cls=call` is followed within 2 s by kernel read-back of the flow in the Voice tin (controller flow record `tin=Voice`, `override=call`, and Voice-tin packet counter increasing); (c) after the override TTL the flow returns to its classifier decision. | emulation |
| G5 | CN-04.2, EV-03.2, CH-02.3, BG-04, CN-10.1 | *(numbers fixed before running)* KVM, C3, *(revised before running: at 20/4 Mbit/s the shared priority budget — `policy.priority_budget`, each grant reserves 4/2 Mbit/s within the 25 % Voice share — rejects even the first named grant, which is itself evidence of boundedness; the test therefore runs at 40/20 Mbit/s and the floor is rescaled by the same rule)* 40/20 Mbit/s link. *(corrected before implementation: leases and priority overrides share one budget of `max_leases = 2` in `halo/api.py`, so "2 overrides and 2 leases" cannot be admitted)* The full shared priority budget is taken by two "abusing" devices holding `cls=call` device overrides (TTL 60 s), each running 8 saturating TCP downloads; a separate victim device runs 8 Bulk-tin downloads. Pass requires, in each of N = 6 runs: (a) victim goodput ≥ **2.0 Mbit/s** (80 % of CAKE's 1/16 Bulk share at 40 Mbit/s) in every 1 s interval after a 5 s warm-up, except at most 2 consecutive seconds; (b) a third priority grant (a call lease or a third call override) is rejected with 409, and an override with TTL > 7200 s is rejected with 422; (c) every override and lease is absent from the kernel maps within 2 s after its TTL. Runs 1–3 IPv4, 4–6 IPv6. | emulation |
| G6 | EV-04.2 | *(profile and metrics fixed before implementation)* New scenario `G6L`, config C3: the S9 household mix (voice, call, game, 2 TV, update bursts, backup, download) for 1200 s while the emulated access capacity follows a fixed step profile, changing every 120 s: 50 → 20 → 35 → 10 → 50 → 30 → 15 → 50 → 25 → 50 Mbit/s down (upload = 0.2 × down). Metrics come from the controller's own `events.jsonl` (`kind=rate`). Pass requires, in each of N = 3 runs: (a) no SAFE/watchdog entry; (b) no oscillation, defined as ≥ 3 direction reversals of the download shaper rate within any 10 s window **outside** the first 10 s after a capacity step; (c) in the steady part of each phase (from 30 s after the step to the next step) the median download shaper rate lies within ±25 % of 0.9 × the phase capacity, and changes per minute ≤ 12. | emulation |
| G7 | 42 DOCUMENTED items | Each official sentence is matched to a specific section of a delivered document that satisfies every clause, recorded in a line-by-line checklist with links; any gap is fixed or left DOCUMENTED. | document review |

Status changes are recorded in `research/requirements/REQUIREMENT_STATUS.md` with the date, the criterion and the evidence link.
Controller or enforcement changes (if any) require independent review before acceptance.

## Outcome (2026-12-07)

| # | Result | Evidence |
| --- | --- | --- |
| G1 | PASS | [secret scan](../audits/SECRET_SCAN_POSTHOC.md) |
| G2 | PASS | [coverage](../evidence/coverage/README.md) |
| G3 | PASS 9/9 | [IPv6 S7](../evidence/ipv6-s7/README.md) |
| G4 | PASS 3/3 | [correction](../evidence/g4-correction/README.md) |
| G5 | PASS 6/6 (repair attempt 1; first attempt failed on a harness bug, kept) | [starvation](../evidence/g5-starvation/README.md) |
| G6 | **Not met 0/3** (team-defined bound) — recorded as a documented limitation; EV-04.2 is MEASURED | [stability](../evidence/g6-stability/README.md), [limitation](../limitations/LIMITATIONS.md#long-run-policy-stability-post-hoc-g6-2026-12-07-documented-limitation) |
| G7 | 42 reviewed, 7 gaps fixed; statuses stay DOCUMENTED | [review](G7_DOCUMENTED_REVIEW.md) |

Ledger: 14 IDs moved PARTIAL → VERIFIED (9 directly, 5 parents whose children are all VERIFIED). Totals 69 VERIFIED, 22 PARTIAL,
42 DOCUMENTED, 1 N/A ([ledger](../../research/requirements/REQUIREMENT_STATUS.md#post-hoc-group-1-status-changes-2026-12-07)).
