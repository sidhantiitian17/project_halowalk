# W06 download adaptation

## Acceptance and held-out check

Each guest repetition must meet the frozen adaptation criterion. The download rate must stay within ±10% of 0.95 × the new capacity while the 1 s sliding call p95 one-way delay stays within 15 ms of the pre-load median, with both conditions sustained for 1 s. The interval must start within 2 s of the capacity step. Recovery must take at most 30 s, with at most 6 download rate changes per minute in the steady-state windows.

Use fresh S2 and S2X repetitions as the held-out check against the starting worktree. Validate capacity error, S1 and S4 call behavior, and controller CPU with the existing criteria. The offline tests exercise delayed queue observations after a deep cut and sender bursts at the upstream modem during reopening.

## Guest diagnosis

- **Reopening the downstream shaper refills the upstream FIFO.** In `integ-v1/S2/C3/r01`, the shaper fell from 47.5 to 3.571 Mbit/s at +0.333 s, reopened to 7.202 at +0.734 s and reached 9.260 at +1.036 s. The Video-to-Voice change occurred 1 ms before the final rate change. The call rebounded to 34–56 ms around +1.0–1.3 s. The modem's 1.5 MB FIFO sits before gateway CAKE, so packets already waiting at the modem experience the extra delay regardless of their gateway tin. Frozen scoring gives 2.4 s for this run and `safe-integ1/S2/C3/r01`.
- **An old delay signal admitted a cut-limited interval.** In `w01-cand2/S2X/C3/r23`, the estimate fell from 6.435 to 6.069 to 5.514 Mbit/s. The last update occurred at +0.832 s when the last reply still showed 17.99 ms and the delay quorum was still true. By +1.033 s, delivery had fallen to 2.506 Mbit/s. The 4.962 Mbit/s settle missed the 5.13–6.27 band until slow-up at +7.4 s.

## Changes

- During download episode confirmation, a capacity sample qualifies only with a delay quorum and a recent delayed reply, with allowance for how much queue could have drained since it arrived. During the cut, sampling also requires one extra delay threshold of headroom and delivery distinguishable from the applied shaper rate. A clean reply or cleared quorum closes the sampling window for the episode. The low percentile still discounts the high EWMA tail immediately after a capacity drop. The existing steady-state throughput update uses delivered throughput as a lower bound.
- After a severe download collapse, the controller reopens in four increments from the applied cut rate to the estimated settle point. Increments are at least 100 ms apart, with a nominal 300 ms from first to last. A fresh delayed reply pauses the ramp before a quorum can form. A renewed queue can trigger a drain cut. The rate shield still enforces the configured bounds, and the cut still uses the promoted-flow floor.
- The controller keeps the call in its drain tin through the ramp. After the final rate is applied, it waits at least one refractory interval before restoring Voice and checks both the delay quorum and the applied Voice budget. This also avoids changing tins on the same tick as the rate change.

## Alternatives considered

The read-only `m4sweep1` guest traces were scored per repetition with `analysis/analyze.py:s2_metrics`. All runs had zero steady-state rate changes per minute and recovery of at most 17.13 s. Every variant had a repetition over 2 s.

| Override | Reps | T_adapt (s), in rep order | Passes |
| --- | --- | --- | --- |
| Defaults | 101–103 | 2.4, 2.5, 2.3 | 0/3 |
| drain_factor=0.85 | 111–113 | 2.4, 1.9, 1.9 | 2/3 |
| min_drain=0.5 | 121–123 | 1.9, 2.4, 1.9 | 2/3 |
| deep_drain=0.5 | 131–133 | 2.4, 2.5, 2.4 | 0/3 |
| margin=0.85 | 141–143 | 2.3, 1.9, 2.4 | 1/3 |
| drain_factor=0.85,min_drain=0.5 | 151–153 | 2.4, 1.9, 1.9 | 2/3 |

Increasing the drain wait or changing the cut factor left the rebound risk. A smaller settle margin also narrows the allowance for capacity underestimation. Holding the tin across the reopen protects gateway scheduling, while pacing is needed to address sender bursts at the modem itself. A vote-only sampling filter would still admit the 5.514 Mbit/s interval in r23. Freezing the estimate at the first cut would keep inflated EWMA samples in cases where delivery takes several ticks to reflect the new capacity.

## Offline evidence

`test_m4_upstream.py` runs the controller rate loop with in-memory enforcement, a downstream shaper and an upstream FIFO. Sender feedback is delayed by 150 ms. A positive shaper change produces a 70 ms burst, proportional to the increment. The comparison used the same plant and tick phases (0, 40 and 80 ms) with the starting implementation at `781301d` and the candidate. The offline scorer uses the guest criterion's 100 ms grid and 1 s windows.

| Capacity step (Mbit/s) | Starting T_adapt (s) | Candidate T_adapt (s) | Starting / candidate peak rebound (ms above baseline) |
| --- | --- | --- | --- |
| 30→6 | 1.9–2.0 | 1.9–2.0 | 18.3 / 11.7 |
| 50→10 | 2.3–2.4 | 1.8–1.9 | 21.4 / 12.6 |
| 65→13 | 2.3–2.4 | 1.8–1.9 | 29.7 / 12.1 |
| 80→16 | 2.3–2.4 | 1.8–1.9 | 29.7 / 12.1 |
| 100→20 | 2.3–2.4 | 1.8–1.9 | 29.7 / 12.1 |

The candidate passed 15/15 offline adaptation cases vs. 3/15 for the starting implementation. Candidate recovery took 3.18–17.00 s and the steady-state windows had zero rate changes. The model tests that the call stays in its drain tin across the ramp and that a delayed reply plus a missed control tick cannot compress the increment spacing. The r23 arrival replay finished at 5.462 Mbit/s on an estimate of 6.069 Mbit/s, compared with 4.963 on 5.514 for the starting implementation. The estimate error in the replay was 1.15% against 6 Mbit/s.

The fluid model represents one modem queue and uses a fixed feedback lag and burst envelope. TCP/CAKE dynamics, measured CPU, and S1/S4 performance on the candidate require the guest runs below. This controller change has not had independent review.

## Build and tests

`make` built the sentinel. The focused estimator, adaptation and upstream-queue suite passed all 73 tests.

The default Python lacked NumPy, Hypothesis and FastAPI. With the repository's dependency environment on `PATH`, `python3 -m pytest tests_halo -q` reached the socket-dependent tests. The sandbox returns `EPERM` on loopback socket creation and on writes to the Unix socketpair used by AnyIO. The full suite stalled at `test_ctl_fastpath.py::test_override_is_applied_before_the_registry_write_and_wakes_the_controller`. Running the remainder passed **383**, with **1 existing xfail** for the legacy TTL classifier and **86 deselected**:

| Test module | Blocked tests |
| --- | --- |
| test_collection.py | 3 loopback socket tests |
| test_ctl_fastpath.py | 2 FastAPI TestClient tests |
| test_m10_ovr_client.py | 3 local HTTP server tests |
| test_m4_api.py | 55 FastAPI TestClient cases |
| test_probe_gov.py | 1 wire-prober test |
| test_realtime_flow.py | 3 FastAPI TestClient tests |
| test_s4_findings.py | 6 FastAPI TestClient tests |
| test_s4_r5.py | 1 FastAPI TestClient test |
| test_sentinel.py | 12 tests using the UDP reflector fixture |

## Exact guest jobs

Use the same job list for the candidate and starting revision `781301d` in separate vmlab run directories, with default estimator settings. Include the new test module in the candidate snapshot before the unit job. The vmlab worktree packer copies files listed by `git ls-files`. These jobs are pending.

```text
unit
S2 C3 201
S2 C3 202
S2 C3 203
S2 C3 204
S2 C3 205
S2 C3 206
sh HALO_S2X_DOWN=100 HALO_S2X_LOW=20 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 201
sh HALO_S2X_DOWN=100 HALO_S2X_LOW=20 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 202
sh HALO_S2X_DOWN=100 HALO_S2X_LOW=20 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 203
sh HALO_S2X_DOWN=80 HALO_S2X_LOW=16 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 211
sh HALO_S2X_DOWN=80 HALO_S2X_LOW=16 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 212
sh HALO_S2X_DOWN=80 HALO_S2X_LOW=16 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 213
sh HALO_S2X_DOWN=30 HALO_S2X_LOW=6 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 221
sh HALO_S2X_DOWN=30 HALO_S2X_LOW=6 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 222
sh HALO_S2X_DOWN=30 HALO_S2X_LOW=6 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 223
S1 C3 201
S1 C3 202
S1 C3 203
S4 C3 201
S4 C3 202
EST20 C2 201
EST20 C2 202
EST20 C2 203
EST50 C2 201
EST50 C2 202
EST50 C2 203
CPU C1 201
CPU C3 201
CPU C4 201
CPU C1 202
CPU C3 202
CPU C4 202
CPU C1 203
CPU C3 203
CPU C4 203
analyze
```

Check completion and teardown for each repetition. Apply `.orchestra/vmlab/score_s2.py` to the fetched run directories to score each S2 and S2X repetition with the frozen S2 window. Require all 15 candidate repeats to meet M4 and report the paired adaptation deltas by profile. Check ±10% capacity error for EST20 and EST50, the existing S1 and S4 call and bulk metrics, and C3/C4 incremental CPU against C1 with a 2% one-core limit.
