# Bound extra drain service with an offline replay

The simplest next experiment keeps the existing mark decision and class floors and varies only the available aggregate shaper service, using the first sampled modem zero as an offline oracle. The oracle is for bounding potential benefit. It cannot serve as a production trigger.

As a first screen on diagnostic reps 901–903, compare the observed 3.53 Mbit/s drain to a temporary cap of `0.70 × c_est`, using the estimate logged at reopen and the existing voice-floor maximum fraction. Start at first sampled modem zero and end at the existing first reopen, a 100–124 ms window. Keep the observed later action times. This is an illustrative cap for replay, with no change to enforcement or acceptance.

| Rep | Video backlog at last LAN sample before reopen | Residual at that sample with half the extra service | Residual if Video receives all extra service |
| --- | ---: | ---: | ---: |
| 901 | 26,054 B | 22,354 B | 18,654 B |
| 902 | 23,849 B | 18,604 B | 13,359 B |
| 903 | 24,990 B | 21,449 B | 17,907 B |

The calculation subtracts incremental bits per second times elapsed time from sampled backlog, holding arrivals and existing departures fixed. It assumes each extra service byte removes a queued Video byte. Half the increment is a sensitivity case inspired by the configured Video threshold, which is not a guaranteed CAKE service share. The all-Video column is an optimistic bound on extra offered service under fixed arrivals. No new priority allocation is implied. The traces show 1–3 Video drops in the interval, so the calculation does not predict packet sojourn, loss, TCP feedback or the frozen score.

A packet-level replay is the next experiment only if it can close those gaps. Use call packet timestamps at LAN CAKE enqueue and dequeue and separately timestamp modem egress. Compare unchanged service with the bounded pulse. Hold existing per-class floors and lower-tin scheduling fixed, and check competing-flow service explicitly. Perturb the oracle within the queue-read brackets and test an upstream refill during the pulse. Reconstruct call arrival times and use the frozen scorer only when the replay accounts for individual call sequence numbers and losses. A priority-change replay is unnecessary until this simpler service hypothesis is tested.

The production blocker is observability. The controller has directional delay votes and delivery EWMA, but cannot establish contemporaneous upstream clearance and live LAN call-tin backlog. A clean delayed reply can describe an earlier queue state. The guest's sampled modem FIFO is an unavailable signal in deployment. The aggregate replay also cannot establish whether the affected call packets are early enough in the Video backlog to benefit from the limited extra service. Leave the product unchanged.
