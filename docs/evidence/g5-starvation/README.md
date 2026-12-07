# G5: no starvation under maximum priority use (POST-HOC, 2026-12-07) — **PASS, 6/6**

**Evidence class:** emulation (disposable KVM guest), C3, 40/20 Mbit/s. **Requirements:** CS3-CN-04.2, EV-03.2, CH-02.3, BG-04,
CN-10.1. Criterion fixed before running ([plan](../../posthoc/GROUP1_PLAN.md), row G5). Source: [source_commit.txt](source_commit.txt);
all runs exit 0 with guest restore CLEAN ([runs.txt](runs.txt)). Scorer: [`experiments/g5-starvation/score.py`](../../../experiments/g5-starvation/score.py);
output [score.txt](score.txt), [score.json](score.json); per-run `meta.json`, victim `bulk.json` and kernel-map polls in `raw/G5S/C3/r*/`.

Two devices take the whole shared priority budget (two `cls=call` device overrides, TTL 60 s) and each runs 8 saturating TCP
downloads; a third device runs 8 Bulk downloads.

| Run | Family | Victim min / mean goodput (floor 2.0 Mbit/s) | 3rd override | 3rd lease | TTL 7201 | Overrides gone from kernel map |
| --- | --- | --- | --- | --- | --- | --- |
| r1401 | IPv4 | 3.15 / 9.95 Mbit/s | 409 | 409 | 422 | ≤ 0.06 s after TTL |
| r1402 | IPv4 | 3.15 / 9.89 | 409 | 409 | 422 | ≤ 0.06 s |
| r1403 | IPv4 | 4.19 / 9.91 | 409 | 409 | 422 | ≤ 0.06 s |
| r1404 | IPv6 | 3.14 / 9.82 | 409 | 409 | 422 | ≤ 0.06 s |
| r1405 | IPv6 | 4.19 / 9.79 | 409 | 409 | 422 | ≤ 0.06 s |
| r1406 | IPv6 | 3.14 / 9.78 | 409 | 409 | 422 | ≤ 0.06 s |

Rejection bodies: `max_concurrent_leases(2)` for both 409s; the 422 is the TTL bound (≤ 7200 s).

**Attempt history (kept):** the first attempt (run `g45-1`, source `b142967`) failed 6/6 at setup because of a harness bug in the
new scenario (`mark()` keyword collision after the rejection probes; the API responses recorded before the crash were already
correct). Fixed in `3f8d571`; this is repair attempt 1 of 2, run with the user's go-ahead.
