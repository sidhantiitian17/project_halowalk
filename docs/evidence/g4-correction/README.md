# G4: correcting a live misclassification (POST-HOC, 2026-12-07)

**Evidence class:** emulation (disposable KVM guest). **Requirement:** CS3-CN-05.2 "allow correction of misclassification".
**Criterion** (fixed before running, [plan](../../posthoc/GROUP1_PLAN.md)). **Source:** [source_commit.txt](source_commit.txt). Shipped
controller defaults (`HALO_HEUR_SIZE_ACTS` unset: `heur_size_acts = "default"` in every run's meta).

A call-like 2.5 Mbit/s stream over **TCP/443** (a call using TCP fallback) runs from `laptop` to the WAN host. Once it has
carried more than 8 MB the live controller labels it **`bulk`** (the size rule's verdict is reported; the shipped config keeps
the flow in Best Effort rather than the Bulk tin). The scenario then posts a flow override `cls=call, ttl=20` and watches the
controller's flow table and the CAKE Voice-tin counter.

| Run | Before override (cls / tin) | After override | Correction latency (response → Voice observed) | Voice pkts added | After TTL |
| --- | --- | --- | --- | --- | --- |
| r1401 | bulk / Best Effort | call / **Voice** / override=call | 1.005 s | +713 | bulk / Best Effort, override cleared |
| r1402 | bulk / Best Effort | call / **Voice** / override=call | 1.006 s | +716 | bulk / Best Effort, override cleared |
| r1403 | bulk / Best Effort | call / **Voice** / override=call | 1.006 s | +704 | bulk / Best Effort, override cleared |

**Result: PASS, 3/3** ([score.txt](score.txt), [score.json](score.json)); all runs exit 0 with guest restore CLEAN ([runs.txt](runs.txt)).
The latency is measured to when the change is visible in the controller's published flow table; the API reported
`apply_latency_s` of 0.001–0.002 s for the kernel write itself (cause of the ~1 s gap not investigated). Flow snapshots for every stage are in `raw/G4C/C3/r*/`.
Scorer: [`experiments/g4-correction/score.py`](../../../experiments/g4-correction/score.py).
