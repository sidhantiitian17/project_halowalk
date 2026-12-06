# 30→6 queue diagnostic results

Both arms ran `8bc8afb` with matching seeds 901221, 902221 and 903221. All six jobs reported `run_rc=0 guest_restore=CLEAN` and matching host before/after snapshots. The [frozen scorer output](frozen_scores.txt) is preserved. Both arms scored 0/3 on adaptation, all recoveries were under 30 s, and all scored zero steady-state rate changes per minute.

## Matched call timing

Times are seconds from the completed capacity step. Initial excursion means above-baseline-plus-15-ms arrivals grouped until the first gap greater than 100 ms.

| Rep | First cut, control → diagnostic | Initial last bad arrival, control → diagnostic | Frozen adaptation, control → diagnostic | Rate-up recovery, control → diagnostic |
| --- | ---: | ---: | ---: | ---: |
| 901 | 0.387 → 0.400 | 1.103 → 1.105 | 2.7 → 2.1 | 15.56 → 2.21 |
| 902 | 0.360 → 0.440 | 1.059 → 1.128 | 2.1 → 2.1 | 15.56 → 2.24 |
| 903 | 0.449 → 0.438 | 1.159 → 1.141 | 2.2 → 2.2 | 15.55 → 3.24 |

In an in-memory sensitivity check, substituting baseline OWD for only later above-threshold clusters before +3 s gave 2.1, 2.1 and 2.2 s in each arm with the historical scorer. The control r901 difference came from a later excursion with 30 above-threshold arrivals at +1.528–1.695 s. Removing that excursion leaves the initial tail above the frozen gate. Whole-interval receiver bulk goodput averaged 3.282–3.328 Mbit/s across the control low phases and 3.282–3.283 Mbit/s across diagnostic low phases.

## Queue attribution

The first cut moved one flow from Voice to Video and set the LAN rate to about 3.53 Mbit/s. There was no return to Voice in the initial-tail window. Video backlog was zero in the sampled interval before the cut and accrued during the drain. Voice backlog sampled zero after the cut. Values below are paired reads, with each command's own start and end timestamps. The Video range is over all LAN samples between the first sampled modem zero and the last bad arrival.

| Diagnostic rep | First modem zero | Last bad send / arrival | Video backlog during this tail | First Video zero after modem zero | Bad sends after first modem zero |
| --- | ---: | ---: | ---: | ---: | ---: |
| 901 | 0.803 | 1.080 / 1.105 | 7,168–26,778 B | 1.165 | 43 |
| 902 | 0.819 | 1.099 / 1.128 | 3,291–27,112 B | 1.180 | 43 |
| 903 | 0.839 | 1.112 / 1.141 | 6,682–27,042 B | 1.182 | 42 |

Each run had 16 consecutive zero modem samples from first sampled zero through the initial last bad arrival, while Video stayed backlogged throughout. Video transmitted 47–51 packets between its first and last sample in that interval. Best Effort also stayed backlogged, with much higher peak-delay estimates (271–294 ms in this interval), while Video's average-delay estimates spanned about 5–22 ms. The Video queue is the strongest observed contributor after the initial modem drain. In r902 and r903, later modem bursts reappeared after the initial tail, with sampled peaks of 5,643 B and 10,912 B in the following 250 ms. Those are distinct from the post-drain initial tail.

CAKE statistics describe an aggregate tin and its estimator, so they cannot assign delay to a particular call packet or establish that changing tin service would clear the frozen window. The modem snapshots also leave gaps in which short bursts could occur. The data establish that the original modem FIFO backlog cannot explain the bad packets sent after drain. They do not rule out a shared contribution from inter-sample modem bursts or other path delay.

## Instrumentation and decision

All 175 LAN CAKE samples per run in the −0.5 to +3 s window were valid. Median cadence was 20.0 ms. The maximum LAN gap was 21.3 ms, maximum LAN read duration 6.1 ms, maximum modem-to-LAN read-start skew 3.6 ms, and maximum modem gap 20.2 ms. Sampler plus child-command CPU occupied 34.17%, 27.45% and 34.10% of one guest core. The commands and cadence differ from control, so these are gross sampler costs. Three pairs cannot isolate instrumentation from run variation, and the recovery shift is material even though the initial-tail frozen result matched in every pair. This panel does not measure controller CPU.

No controller correction is warranted from this panel alone. Increasing rate before reliable evidence of upstream clearance, or altering the mark barrier or tin allocation, could trade the initial tail for upstream refill or harm competing flows. The queue evidence narrows the next question to call-packet sojourn and service in LAN CAKE during the drain-to-reopen transition. Any claim that a service change safely clears the tail would need packet-correlated evidence or controlled replay covering refill and fairness. The controller, frozen scorer and acceptance gates were left unchanged.
