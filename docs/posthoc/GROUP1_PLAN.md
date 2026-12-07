# Group 1: close PARTIAL / DOCUMENTED requirements with new evidence (POST-HOC, started 2026-12-07)

Branch `posthoc/group1`. Acceptance criteria were written **before** the work. A status moves to VERIFIED only when
the criterion is met by a recorded, reproducible result; otherwise it stays as it is and the result is reported.
Registered results, `analysis/analyze.py` and the pre-registered thresholds are untouched.

| # | Requirement(s) | Acceptance criterion (fixed in advance) | Evidence class |
| --- | --- | --- | --- |
| G1 | CN-09.1 | Two independent scanners over the full published history report 0 unexplained candidates; triage is scripted and reproducible. | source inspection |
| G2 | CH-03 | Every product module in `halo/` (excluding the test traffic generator `gen.py`) reaches ≥ 85 % line coverage from unit tests, and each module's dedicated test file passes when run on its own. No product code changes are made to reach this. | unit (host) |
| G3 | CN-03 | *(revised before running: S4V6/S5V6 already have N = 6 KVM evidence and CN-03.1/.2 are VERIFIED; the parent's gap is that the core QoS benefit was never shown on IPv6.)* S7 (S1 workload over routed IPv6) for C0, C1, C3, N = 3 each, all runs exit 0 with guest restore CLEAN. Pass if, using the frozen `analysis.analyze.call_metrics` added-call-p99, the C3 median is ≤ the C1 median + 5 ms and at least 10× lower than the C0 median. | emulation |
| G4 | CN-05.2 | KVM: a flow that the live classifier places in the wrong tin is corrected through `POST /v1/overrides`. Kernel read-back shows the corrected mark/tin within 2 s, and the correction expires at its TTL. N = 3, all pass. | emulation |
| G5 | CN-04.2, EV-03.2, CH-02.3, BG-04, CN-10.1 | KVM saturation with the maximum admissible overrides **and** leases active: bulk goodput never falls below the configured floor for longer than 2 s, every override is removed by its TTL, and the starvation guard holds. N = 6 (3 IPv4-heavy, 3 mixed), all pass. | emulation |
| G6 | EV-04.2 | A ≥ 20-min KVM run with capacity steps and a household mix: shaper changes per minute ≤ the policy slew bound, no oscillation (no ≥ 3 reversals within 10 s), and no SAFE entry. N = 3. | emulation |
| G7 | 42 DOCUMENTED items | Each official sentence is matched to a specific section of a delivered document that satisfies every clause, recorded in a line-by-line checklist with links; any gap is fixed or left DOCUMENTED. | document review |

Status changes are recorded in `research/requirements/REQUIREMENT_STATUS.md` with the date, the criterion and the evidence link.
Controller or enforcement changes (if any) require independent review before acceptance.
