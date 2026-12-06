# W15 floor-only trial and rebound correction

The floor-only candidate `32d4488` is rejected and retained on `impl/m4c`. The matched baseline was `57cc3d3`. The archived guest job lists, source revisions, job status, unit logs, and raw traces are under `.orchestra/runs/vmlab/w15-floor-{base,cand}`. All 35 matching jobs per panel had the same scenario, configuration, repetition and recorded seed. Both panels show 35 scenario runs with `run_rc=0 guest_restore=CLEAN` and matching before/after host snapshots. The candidate unit job returned 1.

## Frozen results

The per-repetition output is in [frozen_scores.txt](frozen_scores.txt), generated with `.orchestra/vmlab/score_s2.py` and the unchanged historical `Codebase/analysis/analyze.py`.

| Capacity step and jobs | Baseline passes | Floor-only passes | Baseline adaptation range (s) | Floor-only adaptation range (s) |
| --- | ---: | ---: | ---: | ---: |
| S2 50→10, 801–806 | 6/6 | 3/6 | 1.7–1.9 | 1.8–2.5 |
| S2X 30→6, 807–812 | 0/6 | 0/6 | 2.1–2.7 | 2.2–2.5 |
| S2X 50→10, 813–818 | 5/6 | 4/6 | 1.8–2.4 | 1.8–2.5 |
| S2X 100→20, 819–821 | 3/3 | 3/3 | 1.6–1.7 | 1.6 |
| S2X 80→16, 822–824 | 3/3 | 3/3 | 1.6–1.7 | 1.7–1.8 |

The paired mean adaptation difference was +0.117 s (floor-only minus baseline, exploratory 95% percentile bootstrap interval 0.000–0.229 s, 10,000 draws stratified by job group, RNG seed 0). Maximum rate-up recovery was 16.74 s on baseline and 16.12 s on floor-only. All runs had zero changes per minute in the scored steady-state windows. No initial download fast-down occurred before the imposed capacity step or during the fixed-capacity jobs.

Guest unit results were 506 passed and 2 xfailed on baseline and 501 passed, 2 xfailed and 6 failed on floor-only. All six failures came from reading `t_last_action` unconditionally on controller test doubles. The regressions cover mark-before-cut retries, safe state around enforcement failures and drain entry with and without traffic.

## Other paired measurements

Values are baseline → floor-only. Goodput is receiver bulk goodput from iperf. Low-phase values are means over whole intervals within the capacity step, summarized by the median across reps. Fairness is per-interval Jain across parallel bulk streams, summarized by the median within runs and then across reps. The panel has no S3 TV fairness workload.

| Jobs | Median full-run bulk (Mbit/s) | Median low-phase bulk (Mbit/s) | Bulk Jain | Median call p99 OWD (ms) |
| --- | ---: | ---: | ---: | ---: |
| S2 50→10 | 27.63 → 27.74 | 6.770 → 6.747 | 1.000 → 1.000 | 78.42 → 77.40 |
| S2X 30→6 | 13.88 → 18.01 | 3.282 → 3.282 | 0.996 → 0.998 | 132.32 → 136.07 |
| S2X 50→10 | 27.79 → 24.43 | 6.770 → 6.747 | 1.000 → 1.000 | 77.05 → 77.51 |
| S2X 100→20 | 51.23 → 51.79 | 15.592 → 16.094 | 0.993 → 0.998 | 52.30 → 50.26 |
| S2X 80→16 | 40.70 → 40.39 | 12.218 → 12.127 | 0.999 → 0.998 | 59.25 → 59.81 |
| S1 | 16.00 → 16.05 | | 1.000 → 1.000 | 11.17 → 11.18 |
| S4 | 7.40 → 7.45 | | 0.956 → 0.969 | 15.32 → 16.13 |
| S6 | 12.14 → 12.18 | | 1.000 → 0.985 | unavailable |
| S7 | 15.71 → 15.71 | | 1.000 → 1.000 | 11.15 → 11.14 |

S4 met both frozen kernel expiry and bulk minimum checks in both reps on each revision. S6 recorded rollback in all four runs (reported restore time rounded to 0.0 s) and SAFE in 68–81 ms after kill. CPU reps 833–835 were 0.3997–0.3998% → 0.3498% of one core, with median CPU-job bulk goodput 43.620 → 43.619 Mbit/s. These are guest observations on the archived pair.

## Timing evidence and candidate scope

All times are relative to the capacity step. In floor-only 30→6, the first empty modem FIFO sample fell at +0.88–0.89 s and the initial call excursion continued to +1.15–1.16 s. Reopen started at +0.94–0.95 s and the shaper reached the frozen band before +1.8 s. The no-op cut removal left reopen timing effectively unchanged in most matched runs. In an in-memory sensitivity check, grouping above-threshold arrivals by gaps greater than 100 ms and resetting only the later groups before +3 s to baseline OWD left every 30→6 rep above 2 s in both panels. In the floor-only panel all six became 2.2 s. This isolates the initial call-delay tail as a remaining blocker. The sampled upstream FIFO cannot locate that tail precisely inside the remaining path.

In the five floor-only 50→10 failures, above-threshold call arrivals returned at +1.24–1.36 s after the initial excursion. The sampled peak download modem refill was 16,968–31,816 B. The same sensitivity check moved four to 1.7–1.9 s. In `r805`, even removing the later call excursion left 2.2 s because the shaper had dropped below band. The +1.44 s decision lowered 7.319 to 3.526 Mbit/s while observed delivery was 8.29 Mbit/s and the probe delta was 15.10 ms. It then restarted from 6.654 Mbit/s at +1.54 s and settled at +2.34 s. That decision is a separate, observable source of delay.

The distinct experimental change starts from `57cc3d3` in `work/wt-m4c` on `impl/m4-rebound`. When delay returns during paced reopening but remains below the existing deep-delay threshold and delivery still reaches the current rate, it can undo the preceding increase through the existing shield. A continuing delayed quorum at the next eligible decision takes the original deep-drain path. A deep delay or falling delivery takes the original path immediately. No scenario, scoring, threshold or existing test was changed.

## Offline review and trial gate

- Forced native rebuild succeeded. Offline regression subset had 321 passes and one existing xfail. All six previously failing S4/controller stub cases passed when selected individually. The socket-dependent modules are pending a full isolated guest run. The historical floor-only test stays with its rejected branch.
- The new synthetic regression replays the `r805` rate and delivery condition and checks rollback to 6.654 Mbit/s. It also checks deep handling for persistent, severe, and delivery-limited congestion.
- The existing W06 upstream FIFO model gave identical baseline and rebound-candidate results over five rate profiles and three tick phases each. Adaptation was 1.8–2.0 s, recovery 3.18–3.24 s, and steady-state changes were zero. That model establishes regression coverage for these cases. It showed no adaptation improvement from the new branch.
- The replacement targets the second deep cut. The traces do not establish that it reduces the 30→6 initial tail or prevents the 50→10 refills themselves. Keep the floor-only rejection. Review the replacement and gather evidence for the initial tail before authorizing another VM trial. A future paired validation needs fresh seeds, the full guest unit suite and the original frozen acceptance checks. No new VM, networking or rig run was started.
