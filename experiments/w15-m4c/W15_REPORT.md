# W15 download adaptation

## Acceptance

Use the frozen scorer in `analysis/analyze.py`. Every fresh 50→10 and 30→6 Mbit/s repetition must start a passing 1 s adaptation window within 2 s of the capacity step. The download rate must be within ±10% of 0.95 × the new capacity and sliding 1 s call p95 OWD must remain within 15 ms of the pre-load median. Require the same limit at 100→20 and 80→16, ≤30 s recovery, ≤6 download rate changes per minute in the scored steady-state windows, ≤2% controller CPU, preserved S1/S4/S6/S7 behavior and no false down-steps. Use fresh reps 701+ against the starting revision `6dc98f2` with matching seeds and compare paired measurements with confidence intervals.

## What refills the queue

Times below are seconds after `meta.json`'s `rate_down`. The inputs are the `m4diag1` raw runs under `~/halowalk/.orchestra/runs/vmlab/m4diag1/cb/results/raw`. Rate and tin changes come from `ctl/events.jsonl`, WAN delivery and probe delay from `ctl/telemetry.csv`, and call OWD from `call.csv`. FIFO measurements use `modem_tc.jsonl`'s `qdisc.m-gw` backlog and byte counters. The profile median detection times were 0.29–0.34 s. The initial cut followed detection by about 0–100 ms and took about 1 ms to apply. The diagnostic model's physical bound was 0.41–0.50 s at 30→6 and 50→10.

| Run | Download rate changes in Mbit/s | Download FIFO after the initial drain | Call arrivals |
| --- | --- | --- | --- |
| `S2/C3/r503`, 50→10 | 3.527 at +0.439, 7.082 at +0.842, 9.106 at +1.144 | 155,490 B at +0.399, zero from +0.699 through +1.199, then 62,410 B at +1.299 and 36,494 B at +1.399 | First excursion ended at +0.900. The rebound ran from +1.282 to +1.476 and peaked at 65.9 ms OWD against a 10.06 ms baseline. |
| `S2X/C3/r532`, 30→6 | 3.526 at +0.361, 4.256 at +0.964, 5.472 at +1.265 | 122,962 B at +0.306, zero from +0.806 through +1.306, then 8,366 B at +1.406 | First excursion ended at +1.172. The rebound ran from +1.393 to +1.419 and peaked at 29.3 ms against a 10.07 ms baseline. The call stayed in Video throughout. |
| `S2X/C3/r531`, 30→6 | 3.525 at +0.438, 4.174 at +1.042, 5.366 at +1.343 | 122,857 B at +0.396, zero from +0.896 through +1.396, then 6,831 B at +1.496 and 7,228 B at +1.696 | The first excursion persisted to +1.283. A packet sent at +1.175 arrived at +1.232 with 56.8 ms OWD. The latest WAN probe delta was about 0.1 ms by +1.243. |

The immediate cause of the refill is a burst entering the **download** modem FIFO. For r503 the change in transmitted bytes plus change in backlog over +1.199 to +1.299 implies about 15.4 Mbit/s offered to the 10 Mbit/s modem. The 62,410 B sample represents about 50 ms of serialization. For r532 the corresponding offered rate was about 7.6 Mbit/s over +1.306 to +1.406. The FIFO drop counters and the upload FIFO backlog stayed at zero in these intervals. The rate settled below capacity and the FIFO emptied again.

The call generator sends at a fixed rate and the six bulk TCP downloads supply variable load. The new backlog sits upstream of LAN CAKE. LAN dequeue can stimulate the senders through returning ACKs, but those dequeued packets continue toward the clients. The r532 rebound also occurs with zero Video-to-Voice moves during reopening. These observations support a TCP sender burst around the reopen and rule out a direct LAN dequeue, the tin move as a necessary cause, and sustained overshaping in these runs. The available files have end-of-run CAKE counters and one-second receiver-side iperf intervals. They leave the relative contributions of LAN backlog release via ACKs, sender window growth and retransmission timing unresolved.

The 30→6 traces also contain a longer **initial** call-delay tail after the WAN probe delay clears. In r531, packets sent while the sampled modem was empty still saw excess OWD, consistent with residual downstream queueing under the deep shaper rate. To separate the impact on the score, I ran the frozen scorer with an in-memory replacement of above-threshold call OWD for packets sent from the first settle to +3 s. The cutoff selected 37 packets in r503 and 2–4 in each 30→6 rep. This changed r503 from 2.5 s to 1.9 s and all six 50→10 r501–r506 to 1.9 s. The 30→6 scores stayed at 2.2–2.3 s. Earlier service to the downstream queue matters at 30→6 even if the later modem spikes disappear.

### The 100→20 outlier

`S2X/C3/r511` cut to 7.144 Mbit/s at +0.333 with `c_est` 23.814 Mbit/s. At +0.434 the controller saw 21.500 Mbit/s EWMA delivery and 102.73 ms excess delay. At +0.534 the last probe had only 15.18 ms excess and the FIFO was at the tail of its drain. The estimator still accepted that sample as standing-queue capacity, reducing `c_est` to 18.269. The FIFO sampler measured 59,622 B at +0.475 and zero at +0.575. The call was already below 25.1 ms by +0.523 and had no rebound before the first slow-up. The +1.037 settle was 16.442 Mbit/s, below the 17.1 Mbit/s lower bound. The first slow-up at +7.062 reached 17.100 and the frozen scorer returned 7.1 s. This is an estimator defect. The other two 100→20 runs scored 1.6–1.7 s and all three 80→16 runs scored 1.6–1.8 s.

## Change

- A severe download drain can start its partial reopen once two recent clean probes follow the last action, even if older delayed probes still make up a quorum. This starts restoring downstream service while leaving estimated modem headroom for TCP feedback.
- The first and later increases use at most half the estimated spare rate, discounted by the existing reference margin. Intermediate adjustments also pass through the existing shield step limit. Subsequent increases need a new clean probe and at least 200 ms since the previous action. Below 75% of the applied rate, they wait up to the existing 300 ms refractory interval for the delivery response. A returning delay quorum resumes draining. The increases use the extra headroom while the shaper approaches its usual 90% settle point. In the longer-lag model, holding at an experimental 87.5% settle for the whole ceiling hold let a small underestimate delay two 50→10 cases past 7 s.
- When clean delivery already exceeds the estimate by the existing 15% ramp tolerance, the original two-step reopen is sufficient. The timing replay exercises this case with 32 Mbit/s of clean delivery and a 12 Mbit/s estimate.
- Severe-drain capacity updates require a recent actual delayed reply with enough excess to cover its age plus two delay thresholds. A clean reply closes the sample window. The r511 regression retains the prior 21.500 Mbit/s sample and settles at 19.35 Mbit/s in the replay, inside the frozen band.

This reuses the existing estimator state, probes, delivered-rate EWMA, rate shield and tin policy. It adds a guarded settle to the existing drain episode and uses the observed response before releasing more headroom. A longer fixed drain wait would prolong the 30→6 call tail. W06's four equal 100 ms steps did not improve the paired guest scores. The new pace depends on the applied rate and delivery, and can start sooner when the delayed votes have aged behind clean replies.

## Offline verification

`test_m3_estimator.py`, `test_m4_adaptation.py`, `test_m4_diagnostics.py` and the two new regressions in `test_m4_reopen.py` passed (71 tests). These cover the original linksim steps, sender lag, recovery, rate stability and false-down noise cases, plus the r511 sample and pace/fallback behavior.

The controller rate loop was also compared with `6dc98f2` using the existing `simulate_step` and `UpstreamBurstLink` in `~/halowalk/work/wt-m4b/tests_halo/test_m4_upstream.py`. This reuses the W06 plant, including its 150 ms sender feedback lag and 70 ms positive-step burst, at tick phases 0, 40 and 80 ms. Values are ranges over those three phases.

| Step (Mbit/s) | Baseline T_adapt (s) | Candidate T_adapt (s) | Baseline post-clear peak added OWD (ms) | Candidate post-clear peak added OWD (ms) |
| --- | ---: | ---: | ---: | ---: |
| 30→6 | 1.9–2.0 | 1.9–2.0 | 18.3 | 11.7 |
| 50→10 | 2.3–2.4 | 1.8–1.9 | 21.1–21.4 | 14.8–15.0 |
| 65→13 | 2.3–2.4 | 1.8–1.9 | 27.4–29.7 | 16.1–16.4 |
| 80→16 | 2.3–2.4 | 1.8–1.9 | 27.4–29.7 | 16.1–16.4 |
| 100→20 | 2.3–2.4 | 1.8–1.9 | 27.4–29.7 | 16.1–16.4 |

The candidate met the model's adaptation, recovery and stability limits in 15/15 cases versus 3/15 at baseline. Recovery was 3.18–3.24 s and the scored steady-state windows had zero changes in all candidate runs. I also ran the same cases with 200, 250 and 300 ms sender feedback lag. All met the adaptation limit at 200 ms. Five 30→6 cases at 250–300 ms scored 2.1 s while their post-clear peak stayed at 11.7 ms. The initial tail remains a risk at 30→6. The FIFO model uses in-memory enforcement and abstracts the guest's downstream CAKE and TCP internals. Guest measurements and independent review remain pending.

Reproduce the paired model run from the worktree with the repository's Python dependency environment active.

```sh
PYTHONPATH="$PWD:$HOME/halowalk/work/wt-m4b/tests_halo" python3 -B - <<'PY'
import subprocess
import sys
from types import ModuleType
from halo.estimator import DirEstimator, EstParams
from test_m4_upstream import download_controller, simulate_step, UpstreamBurstLink

baseline = ModuleType("baseline")
sys.modules[baseline.__name__] = baseline
exec(subprocess.check_output(["git", "show", "6dc98f2:halo/estimator.py"]), baseline.__dict__)
for high, low in [(30, 6), (50, 10), (65, 13), (80, 16), (100, 20)]:
    for cls in (baseline.DirEstimator, DirEstimator):
        for phase in (0, 4, 8):
            plan = 0.95 * high
            ctl = download_controller(cls(EstParams(r_max=plan), plan), voice_mbps=1.6)
            link = UpstreamBurstLink(high, qmax_ms=120.0)
            adapt, recovery, changes, _, _, peak = simulate_step(ctl, link, low, phase)
            print(high, low, cls.__module__, phase, adapt, recovery, changes, peak)
PY
```

### Build and suite

`make` built the sentinel. I ran `python3 -m pytest tests_halo -q` with the repository's dependency environment on PATH. The sandbox returned `EPERM` on loopback socket creation and on writes to the Unix socketpair used by AnyIO. Three tests in `test_collection.py` failed with socket creation errors. The suite stalled at `test_ctl_fastpath.py::test_override_is_applied_before_the_registry_write_and_wakes_the_controller` and reached the timeout. With the socket-dependent cases deselected, the suite finished with **417 passed, 1 existing xfail, 90 deselected**.

| Sandbox-blocked tests | Count |
| --- | ---: |
| `test_collection.py` loopback tests | 3 |
| `test_ctl_fastpath.py` TestClient tests | 2 |
| `test_dashboard.py` TestClient tests | 3 |
| `test_m10_ovr_client.py` local HTTP tests | 3 |
| `test_m4_api.py` TestClient tests | 56 |
| `test_probe_gov.py` wire-prober test | 1 |
| `test_realtime_flow.py` TestClient tests | 3 |
| `test_s4_findings.py` TestClient tests | 6 |
| `test_s4_r5.py` TestClient case | 1 |
| `test_sentinel.py` UDP reflector tests | 12 |

## Guest jobs

Run these jobs with default estimator settings in the KVM guest against both revisions in separate vmlab runs. Include `tests_halo/test_m4_reopen.py` when staging the candidate. The extra S7 pair covers the IPv6 regression guard in the packet.

```text
unit
S2 C3 701
S2 C3 702
S2 C3 703
S2 C3 704
S2 C3 705
S2 C3 706
sh HALO_S2X_DOWN=30 HALO_S2X_LOW=6 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 707
sh HALO_S2X_DOWN=30 HALO_S2X_LOW=6 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 708
sh HALO_S2X_DOWN=30 HALO_S2X_LOW=6 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 709
sh HALO_S2X_DOWN=30 HALO_S2X_LOW=6 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 710
sh HALO_S2X_DOWN=30 HALO_S2X_LOW=6 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 711
sh HALO_S2X_DOWN=30 HALO_S2X_LOW=6 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 712
sh HALO_S2X_DOWN=50 HALO_S2X_LOW=10 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 713
sh HALO_S2X_DOWN=50 HALO_S2X_LOW=10 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 714
sh HALO_S2X_DOWN=50 HALO_S2X_LOW=10 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 715
sh HALO_S2X_DOWN=50 HALO_S2X_LOW=10 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 716
sh HALO_S2X_DOWN=50 HALO_S2X_LOW=10 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 717
sh HALO_S2X_DOWN=50 HALO_S2X_LOW=10 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 718
sh HALO_S2X_DOWN=100 HALO_S2X_LOW=20 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 719
sh HALO_S2X_DOWN=100 HALO_S2X_LOW=20 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 720
sh HALO_S2X_DOWN=100 HALO_S2X_LOW=20 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 721
sh HALO_S2X_DOWN=80 HALO_S2X_LOW=16 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 722
sh HALO_S2X_DOWN=80 HALO_S2X_LOW=16 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 723
sh HALO_S2X_DOWN=80 HALO_S2X_LOW=16 HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 724
S1 C3 725
S1 C3 726
S4 C3 727
S4 C3 728
S6 C3 729
S6 C3 730
S7 C3 731
S7 C3 732
CPU C3 733
CPU C3 734
CPU C3 735
```

Require `run_rc=0`, clean guest teardown and valid modem timelines. Score the 24 capacity-step runs with `.orchestra/vmlab/score_s2.py` against the fetched run roots. The matrix analyzer's default discovery excludes reps above 30. Use the frozen per-run metrics on the requested reps directly. Compare initial call tail and post-reopen FIFO occupancy as well as T_adapt and recovery. Check for unprovoked cuts before the imposed step and in the fixed-capacity regression jobs. Compare the existing call and goodput metrics, S4 lease expiry and S6 rollback and SAFE behavior against the paired runs. For the CPU jobs read `meta.json`'s `cpu.ctl_pct_of_core` and require ≤2 per repetition.
