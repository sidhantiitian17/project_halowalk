# W21 M4 adaptation at 30→6 and 50→10 Mbit/s

The candidate gives Video more opportunity to transmit during the first second of a severe download drain. Offline tests cover the mark transaction and rate-control regressions. The archived traces support this change for the initial 30→6 delay tail. They leave the later upstream bursts, including the recorded 50→10 miss, unresolved. M4 acceptance and independent review are pending.

## Change

When a severe download drain begins with measured promoted downlink load, the controller installs a one-second nftables map element in the same transaction that moves the call to Video. During that second, WAN-to-LAN TCP packets whose effective mark is Best Effort enter CAKE's Bulk tin. The rule applies to IPv4 and IPv6 after normal mark selection and conntrack mark handling. Upload traffic, UDP and higher-priority marks follow their normal path. The kernel expires the element, and the SAFE gate bypasses the rule even if the element is still live. CAKE keeps its aggregate rate, four tins and per-flow isolation. A failed map or flow-mark write takes the existing retry and SAFE path before the controller cuts the rate.

CAKE schedules the highest-priority eligible tin, or the earliest-scheduled backlogged tin when all are over threshold. Best Effort's 100% threshold usually keeps it eligible while the competing Video tin is over its 50% threshold. Bulk has a 6.25% threshold, so Video can borrow more when Bulk is over threshold and Video has packets to send. Bulk can use spare capacity and keeps flow isolation. The expected cost is temporarily lower TCP service and possible TCP reordering across tin transitions. The activation is logged as `drain_bulk` following nftables acknowledgement. [Linux CAKE dequeue logic](https://codebrowser.dev/linux/linux/net/sched/sch_cake.c.html#2048) · [tc-cake(8) tin thresholds](https://man7.org/linux/man-pages/man8/tc-cake.8.html#PRIORITY_QUEUE_PARAMETERS)

The archived 30→6 workload has one marked call and six Best Effort TCP streams. The snapshots show that Video held a queue even with only one marked call identified by the flow and tin summaries. Around the 3.53 Mbit/s cut the Video threshold was about 1.76 Mbit/s. Moving that traffic to Voice would reduce the threshold to about 0.88 Mbit/s against about 1.53 Mbit/s of sustained call load. The transient Bulk mapping addresses contention for service without changing the drain rate or raising the Voice floor.

## Archived traces and offline replay

| Source and step | Frozen historical result |
| --- | --- |
| W15 floor baseline, S2 50→10 | 6/6 at 1.7–1.9 s |
| W15 floor baseline, S2X 30→6 | 0/6 at 2.1–2.7 s |
| W15 floor baseline, S2X 50→10 | 5/6 at 1.8–2.4 s |
| W15 floor baseline, S2X 100→20 and 80→16 | 3/3 per step at 1.6–1.7 s |
| W15 tail control and diagnostics, S2X 30→6 | 0/3 per arm at 2.1–2.7 s |
| W19 native `4217aa9`, S2 50→10 | 3/3 at 1.80–1.90 s |

Historical outputs are under `.orchestra/runs/impl/w15-m4-floor/frozen_scores.txt`, `.orchestra/runs/impl/w15-m4-tail-diag/frozen_scores.txt`, and `.orchestra/runs/impl/w19-hwrun/native-4217aa9-frozen-s2.txt`.

**Queue service replay.** Used `lan_cake_tc.jsonl` in `w15-tail-diag/cb/results/raw/S2X/C3/r901–r903`. Per 20 ms sample pair, inferred incoming bytes as the increase in sent bytes plus the change in backlog plus the increase in drops times nominal packet size (1514 bytes for TCP, 1140 for the call). Issued approximately nominal-sized packets evenly across each interval with phase offsets of 0%, 50% and 90% of the inferred packet spacing. The model used the measured root rate, independent per-tin clocks, FIFO within each tin, and CAKE's eligible-tin selection. The candidate arm moved only new TCP arrivals for one second from the cut. The observed root rate and arrivals were identical in both arms.

| Rep | First modem zero (s) | Last observed bad call arrival in initial tail (s) | Remap model, last Video wait >15 ms through +1.4 s (s) | Remap model, TCP service in first second (kB) |
| --- | ---: | ---: | ---: | ---: |
| 901 | 0.803 | 1.105 | 0.827–0.828 | 297–300 |
| 902 | 0.819 | 1.128 | 0.851–0.853 | 292–295 |
| 903 | 0.839 | 1.141 | 0.873–0.877 | 282–285 |

The model with the original mapping still had Video waits above 15 ms through nearly +1.4 s in all three runs and served 304–309 kB of TCP in the one-second window. It overstates the measured tail. It retains reconstructed arrivals, omits CAKE's drop decisions and ignores TCP feedback, host fairness and individual packet timing. The result tests whether changing the tin can transfer enough service to clear the model queue while continuing to serve TCP.

**Frozen-score sensitivity.** Using the unchanged `s2_metrics` on the archived call and rate traces, identified groups of call arrivals above baseline plus 15 ms separated by more than 100 ms in the first three seconds. In memory, reduced OWD to that threshold for packets in the initial group whose reconstructed send times followed the first zero modem read's end. Kept the arrival timestamps, packet count and rate series fixed. Replacing only those initial-tail delays yielded 1.90, 2.00 and 2.20 s for diagnostic reps 901–903, and passed three of six W15 floor baseline 30→6 reps. Replacing those delays and later groups in the same three-second window yielded 1.90, 1.90 and 2.00 s for the diagnostics and passed all six W15 floor baseline 30→6 reps.

For W15 floor baseline 50→10 r817, the first excursion ended at +0.817 s, the later group spanned +1.327–1.389 s, and the shaper entered the band at +1.650 s. Initial-tail replacement left the result at 2.40 s. Replacing the later group's delays yielded 1.80 s. The remap spans the early reopen and changes TCP service over that interval. Whether it suppresses the later delay under live TCP feedback requires measurement. The trace edits are sensitivity checks and the archived measurements stand.

## Verification

- `make` built the sentinel. The focused suite covering the new drain override, M3 and M4 fluid tests, tin split, enforcer and watchdog passed 109 tests. Six additional S4 drain-transition, retry, SAFE and concurrency checks passed.
- The existing W06 upstream sender-burst plant in `work/wt-m4b/tests_halo/test_m4_upstream.py` drove both the starting and candidate controller rate loops, with in-memory enforcement. All 15 profile and tick-phase pairs produced identical rates, retag timing and adaptation. Adaptation was 1.9–2.0 s at 30→6 and 1.8–1.9 s at 50→10, 65→13, 80→16 and 100→20. Recovery was 3.18–3.24 s and all steady-state change counts were zero. The plant covers upstream rate control with a mocked mark commit.
- The requested full suite initially stopped at collection under the default Python, which lacks dependencies. With the project virtual environment, the sandbox rejected socket and packet-filter operations with `EPERM`, and the run stalled in the first FastAPI TestClient case. The socket-independent subset completed with 322 passed and one existing xfail. The full suite and live nftables behavior still require the guest.
- The frozen `analysis/analyze.py` and `analysis/stats_core.py` match the main checkout byte for byte. Existing tests are untouched. The project memory check reported stale entries for older revisions. This report uses the archived runs identified above and leaves the shared memory files untouched under the worktree write restriction.

## Guest jobs

Use the existing disposable KVM runner on the reviewed candidate and a matched `6c947ea` control with the same job list. The new 30→6 reps use seeds distinct from the diagnostic and floor panels. The list has 35 scenarios plus the full unit suite.

| Scenario | Config | Download step | Reps |
| --- | --- | --- | --- |
| S2 | C3 | 50→10 | 901–906 |
| S2X | C3 | 30→6 | 907–912 |
| S2X | C3 | 50→10 | 913–918 |
| S2X | C3 | 100→20 | 919–921 |
| S2X | C3 | 80→16 | 922–924 |
| S1, S4, S6, S7 | C3 | scenario defaults | 925–926, 927–928, 929–930, 931–932 |
| CPU | C3 | scenario defaults | 933–935 |

This Bash snippet prints the runner job file.

```bash
printf 'unit\n'
for rep in {901..906}; do printf 'S2 C3 %s\n' "$rep"; done
for group in '30 6 907 912' '50 10 913 918' '100 20 919 921' '80 16 922 924'; do
    read -r high low first last <<< "$group"
    for ((rep=first; rep<=last; rep++)); do
        printf 'sh HALO_S2X_DOWN=%s HALO_S2X_LOW=%s HALO_S2X_UPRATIO=0.2 bash ../vmlab_guest.sh one S2X C3 %s\n' "$high" "$low" "$rep"
    done
done
printf '%s\n' 'S1 C3 925' 'S1 C3 926' 'S4 C3 927' 'S4 C3 928' \
    'S6 C3 929' 'S6 C3 930' 'S7 C3 931' 'S7 C3 932' \
    'CPU C3 933' 'CPU C3 934' 'CPU C3 935'
```

Score each complete repetition with the frozen analyzer. Require adaptation ≤2 s, recovery ≤30 s and ≤6 rate changes/min on all step reps, CPU ≤2%, and preserved S1/S4/S6/S7 results and clean guest restoration. Compare paired call loss, TCP low-phase goodput and fairness against control. Verify the one-second remap in IPv4 and IPv6 and check that the SAFE gate blocks it. Keep queue diagnostics off for acceptance runs. The reviewed guest run was outside this packet's requested offline execution.
