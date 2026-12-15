# G6 long-run stability (post-hoc, internal bound ≤ 12/min not met)

Post-hoc run on 2026-12-07. All bounds below are Team-defined; the brief specifies no stability threshold.

**Evidence class:** emulation (disposable KVM guest). **Requirement:** CS3-EV-04.2. Criterion fixed before implementation
([plan](../../posthoc/GROUP1_PLAN.md), row G6); it has not been changed after the result. Source: [source_commit.txt](source_commit.txt);
all three jobs exit 0 ([jobs_rc.txt](jobs_rc.txt)). Scorer: [`experiments/g6-stability/score.py`](../../../experiments/g6-stability/score.py);
output [score.txt](score.txt), [score.json](score.json). Controller events for every run are in `raw/G6L/C3/r*/ctl/events.jsonl`.

| Sub-criterion | Result (all 3 runs) |
| --- | --- |
| (a) no SAFE / watchdog entry over 1200 s | **PASS** — 0 `safe_state` events, no watchdog trip |
| (c1) steady-phase median download rate within ±25 % of 0.9 × capacity | **PASS** in every phase; e.g. 10 Mbit/s phase: 8.91–8.97 vs target 9.0; 50 Mbit/s phases sit at the plan cap 47.5 vs 45.0 |
| (c2) ≤ 12 download-rate changes per minute in steady phases | **Not met** in every phase where capacity is below the plan rate: 18.7–24.0 changes/min |
| (b) no ≥ 3 direction reversals in a 10 s window outside the 10 s after a step | **Not met** — a few such windows per run |

**Why.** The estimator deliberately probes: in a constrained phase it raises the rate in small steps (`slow_up`), detects queue
growth and cuts (`bloat_fast_down`), then settles just below capacity (`settle_at_margin`) — a cycle about every 14 s
(r1501: 229 `slow_up`, 52 `bloat_fast_down`, 52 `settle_at_margin` of 342 download changes). The centre of the cycle tracks
capacity closely, but the number of adjustments exceeds the stability bound fixed for this test. When capacity is at or above
the plan rate the rate is flat (0 changes/min). Nothing was retuned; changing the estimator is a consequential controller change
that would need independent review.
