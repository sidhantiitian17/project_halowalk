# G3: HALO's call protection over routed IPv6 (POST-HOC, 2026-12-07)

**Evidence class:** emulation (disposable KVM guest). **Requirement:** CS3-CN-03 "Support IPv4 and, where available, IPv6."
**Source:** [source_commit.txt](source_commit.txt). **Criterion** (fixed in advance, [plan](../../posthoc/GROUP1_PLAN.md)): median added
call p99 for C3 ≤ C1 + 5 ms and ≥ 10× lower than C0, all runs exit 0 with guest restore CLEAN.

S7 is the S1 workload (call during an 8-flow bulk download, 20/4 Mbit/s) with both call and bulk going to the IPv6
WAN host `fd00:9::2`. The metric is the frozen `analysis.analyze.call_metrics` added call p99, the same metric as
registered S1. Scorer: [`experiments/ipv6-s7/score.py`](../../../experiments/ipv6-s7/score.py).

| Arm | r1311 | r1312 | r1313 | Median added call p99 (ms) |
| --- | --- | --- | --- | --- |
| C0 (FIFO) | 599.49 | 599.53 | 599.53 | **599.53** |
| C1 (static CAKE) | 1.18 | 1.15 | 1.10 | **1.15** |
| C3 (HALO) | 1.10 | 1.16 | 1.06 | **1.10** |

**Result: PASS.** All 9 runs exit 0 with guest restore CLEAN ([runs.txt](runs.txt)). IPv6 path confirmed from the HALO flow
table ([flows.json](raw/S7/C3/r1313/flows.json)): the call `udp fd00::10 → fd00:9::2:3478` is classified `call`, and the
bulk flows go to `fd00:9::2:5201`. This matches the registered IPv4 S1 result (599.57 / 1.16 / 1.09 ms). N = 3 per arm.
