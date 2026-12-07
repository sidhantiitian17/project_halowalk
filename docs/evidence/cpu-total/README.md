# Total gateway CPU: HALO (C3) vs static CAKE (C1), POST-HOC

**Evidence class:** emulation (disposable KVM guest, 4 vCPU). **Status:** post-hoc, run 2026-12-07, not pre-registered.
**Source revision:** see [source_commit.txt](source_commit.txt) (branch `polish/final`). **Runner:** vmlab run `cpu-total-1`,
reps 1301–1303, all 12 jobs exit 0 with no host diff ([jobs_rc.txt](jobs_rc.txt)).

**Method.** [`experiments/cpu-total/sample.py`](../../../experiments/cpu-total/sample.py) wraps the unchanged
`scenarios/run.py SC CF REP`. Every second it reads guest-wide `/proc/stat`, the CPU of HALO gateway processes
(`halo.controller`, `halo.watchdog`, `halo.api`; traffic generators are excluded) and the bytes sent on every interface in
the gateway namespace (forwarded traffic). The window covers the seconds in which the gateway forwarded more than 1 Mbit/s.
"% core" means percent of one vCPU. Total busy is user + system + irq + softirq + steal. The sampler's own
`ip netns exec` every second adds the same load to both arms. Summary produced by
`python3 experiments/cpu-total/summarize.py docs/evidence/cpu-total/raw`.

| Scenario | Arm | N | HALO processes (% core) | System (% core) | Softirq (% core) | Total busy (% core) | Forwarded Mbit/s | Total % core per Mbit/s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | C1 | 3 | 0 | 8.152 | 3.579 | 16.63 | 15.88 | 1.048 |
| S1 | C3 | 3 | 0.7695 | 8.272 | 4.838 | 17.66 | 15.88 | 1.112 |
| S9 | C1 | 3 | 0 | 10.33 | 11.19 | 27.74 | 41.33 | 0.67 |
| S9 | C3 | 3 | 0.7806 | 10.47 | 14.29 | 31.69 | 41.81 | 0.7569 |

| Scenario | Incremental total busy, C3 − C1 (% core, medians) | Incremental HALO processes | Incremental softirq | Incremental % core per Mbit/s |
| --- | --- | --- | --- | --- |
| S1 | +1.025 | +0.769 | +1.259 | +0.0646 |
| S9 | +3.947 | +0.781 | +3.107 | +0.0944 |

**Reading.**
- On top of static CAKE, HALO costs **+1.0 % of a core in S1** and **+3.9 % in S9**, at the same delivered throughput.
- That comes from about 0.78 % for HALO's three processes, plus extra kernel softirq time (+1.3 / +3.1 %) from
  nftables marking, conntrack and per-flow classification. Per delivered Mbit/s the increment is 0.065–0.094 % of a core.
- The registered M12 figure (**0.3748 %**, controller process only, frozen CPU scenario) is unchanged. It measures a
  different scope: one process, while this table counts the controller, watchdog and API plus kernel time.
- This is a KVM guest, not embedded CPE hardware.
