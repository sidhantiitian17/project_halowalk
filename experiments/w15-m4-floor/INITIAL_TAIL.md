# 30→6 initial call-delay tail

Reviewed matched reps 807–812 in the archived `w15-floor-base` and `w15-floor-cand` panels. All times are relative to the harness's completed `rate_down` event. The harness change itself took 11.7–17.5 ms before that clock. The frozen scorer and acceptance window are unchanged.

| Observed milestone | Earlier baseline cuts (811–812) | Other baseline cuts (807–810) | Floor-only panel (807–812) |
| --- | ---: | ---: | ---: |
| First telemetry download delay above 15 ms | 46–52 ms | 243–249 ms | 237–244 ms |
| First logged download quorum with observed delivery below half the pre-cut shaper rate | 247–253 ms | 343–349 ms | 338–344 ms |
| First download cut decision | 347–354 ms | 444–450 ms | 438–445 ms |
| Decision to published mark success | 0.60–0.82 ms | 0.62–0.72 ms | 0.56–0.77 ms |
| Decision to CAKE apply start, including marking and bookkeeping | 0.65–0.89 ms | 0.66–0.75 ms | 0.63–0.83 ms |
| CAKE apply start to end | 0.21–0.25 ms | 0.19–0.26 ms | 0.18–0.31 ms |
| Last nonzero modem FIFO sample in first drain | 675–678 ms | 758–795 ms | 779–795 ms |
| First zero modem FIFO sample after first drain | 775–778 ms | 858–895 ms | 879–895 ms |
| Last above-threshold arrival in initial excursion | 1,064 ms | 1,150–1,194 ms | 1,150–1,164 ms |
| First frozen-grid latency check passing after omitting later excursions | 2.1 s | 2.2 s | 2.2 s |
| First frozen-grid shaper check passing | 1.2 s | 1.3 s | 1.3 s |

The first logged quorum preceded every decision by about 100–101 ms. The telemetry is one snapshot per control tick, so it bounds observed detection at tick resolution. Its delay field combines cached reply deltas and late-probe votes. The archives contain neither the individual probe observations and their ages nor the estimator confirmation start. The first threshold crossing is therefore distinct from the first usable quorum and cannot establish when a valid earlier cut was possible.

In all 12 traces, the delivery EWMA dropped below half the configured download rate near +0.14–0.15 s. Ten traces still showed a download delay delta below the threshold on that tick. The other two showed a repeated above-threshold value from the preceding tick and reached quorum and cut one tick earlier. Those two cases recovered the initial arrival tail 86–130 ms sooner than the four later baseline cases, while their first frozen latency check still passed at 2.1 s. The current estimator requires recent directional delay evidence, sustained delivery collapse after load, and a quorum. The archived EWMA alone cannot distinguish a capacity change from sender backoff, or prove that late evidence can be assigned to download earlier.

Marking already completes before the rate write. The `voice_to_video` timestamp follows successful nftables batch completion and publication under the tin lock. It is a controller event, with no independent per-packet timestamp for when the new mark reached CAKE. Even eliminating the entire measured decision-to-apply interval would save at most about 1.1 ms. Reusing an older acknowledgement or changing the order buys very little in this panel and would weaken the association between the current live flow set and the cut.

The last pre-cut FIFO samples held 112–129 kB, equivalent to 150–172 ms of service at 6 Mbit/s if arrivals stopped. The observed interval from cut completion to the first zero FIFO sample was about 0.41–0.45 s, including 100 ms sampling granularity and continued ingress. After the first sampled zero, 34–46 above-threshold packets in the initial call excursion had sender timestamps later than that zero. The final such packet was emitted 229–296 ms after the first zero and arrived 255–323 ms after it. Those packets could not have been serialized from the original measured modem backlog. Nominal serialization of a 1,100 B call datagram at 3.53 Mbit/s is about 2.5 ms; the path could still accumulate queueing across packets or see short modem refills between samples. The archives lack time-aligned LAN CAKE tin backlog and per-hop call timestamps. They bound the original FIFO contribution and leave the remaining delay unattributed between downstream queueing, smaller unsampled modem bursts, and other path delay.

For an offline sensitivity check, later above-threshold arrival clusters were reset to baseline OWD in memory, using a gap greater than 100 ms to separate clusters. With the initial cluster intact, all runs still scored 2.1–2.2 s. Resetting the latest initial-cluster arrivals as well required about 12–154 ms of tail truncation on baseline and 102–128 ms on floor-only to reach 2 s. A 150 ms truncation reached 2 s in 11 of 12 traces after omitting the later excursions. This measures how much of the observed tail must clear from the fixed one-second sliding p95 window. It does not predict an equal response to advancing the cut, and the later excursions are a separate requirement.

**Trial gate.** The evidence rules out mark acknowledgement and CAKE command latency as material sources of the 0.15 s opportunity. It supports investigating earlier trustworthy download evidence and measuring post-FIFO queueing, with no demonstrated safe behavioral change for the full 30→6 panel. Before changing confirmation timing or drain service, capture probe identity, send/receive timestamps and delayed-vote attribution alongside delivery samples, plus time-aligned modem FIFO and LAN CAKE tin occupancy or kernel-level packet timestamps in a guest. Replay the proposed trigger against the existing sender-pause, cross-traffic and one-reflector guards and verify that mark publication still precedes the cut. No initial-tail candidate was checkpointed, no fresh trial jobs were created, and no live run was launched.
