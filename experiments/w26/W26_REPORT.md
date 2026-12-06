# W26 audit corrections

## Lease evidence

The coverage scorer checks the published API deadline `granted_at + ttl` and the kernel timeout `max(1, ttl - 1)` independently. It reconstructs the first empty poll from the harness grant mark and `after_grant_s`. That poll must occur at or after the kernel timeout minus 100 ms and at or before the API deadline plus 100 ms. The tolerance covers one 100 ms polling interval and the small offset between the grant timestamps. The scorer also requires post-kill empty-set snapshots and the existing bulk floor over the requested TTL window.

Replayed `coverage_evidence.score()` on the archived W17 raw receipts under `$HOME/halowalk/.orchestra/runs/vmlab/w17-cov/cb/results/raw` with the checked-in coverage plan and archived job return codes. The guest source was `a8cb1529a6f0bc83f0a01624297173ab1c2b332c`. All rows are C3 with a 16 s API lease, a 15 s kernel timeout and a 0.950 Mbit/s bulk floor. All completed with return code zero. Times below use the harness's recorded interval.

| Scenario | Trial | First empty poll after grant (s) | Minimum 1 s bulk goodput (Mbit/s) | Verdict |
| --- | --- | ---: | ---: | --- |
| S4 | r801 | 15.015 | 2.098 | PASS |
| S4 | r802 | 15.063 | 3.148 | PASS |
| S4 | r803 | 15.041 | 3.145 | PASS |
| S4 | r804 | 15.034 | 1.049 | PASS |
| S4 | r805 | 15.037 | 3.143 | PASS |
| S4 | r806 | 15.014 | 4.194 | PASS |
| S4V6 | r801 | 15.054 | 2.098 | PASS |
| S4V6 | r802 | 15.020 | 2.097 | PASS |
| S4V6 | r803 | 15.050 | 3.143 | PASS |
| S4V6 | r804 | 15.042 | 3.144 | PASS |
| S4V6 | r805 | 15.032 | 2.097 | PASS |
| S4V6 | r806 | 15.069 | 3.146 | PASS |

The original scorer at `7f52f19` reproduced 0/6 passes in each address family on the same archive. The reversed deadline comparison rejected empty sets seen before the last 100 ms of the API lease. The corrected scorer passes 6/6 in each family. The paired S4 versus S4N p99 and loss results reproduced identically under both scorers. The historical evidence remains available for comparison with this replay.

## Explicit policy transactions

- The scratch CAKE check runs asynchronously with a monotonic deadline. `--shadow-timeout-s` accepts a finite positive value and defaults to 2.0 s to allow scheduling headroom for one local qdisc write and read-back. Timeout sends `SIGKILL` to the scratch process group.
- Timeout or a shadow error discards the candidate before live apply. The rollback event records `INSUFFICIENT_EVIDENCE`, the reason, the retained checkpoint hash and `rolled_back=false`.
- After live apply, too few samples or a verifier error also produces `INSUFFICIENT_EVIDENCE` and runs the existing checkpoint restore and kernel read-back. The restored controller settings and rates come from the existing rollback path, which enters SAFE on restore failure. The reason and recovery outcome are visible in the event log and dashboard stream.
- Measured `NEUTRAL` and `IMPROVED` commit. `REGRESSED`, including a probe blackout recognized by the verifier or a kernel read-back mismatch, rolls back. Routine autorate still uses its shielded direct-apply path through `Ctl._rate_step()`.

## VM reruns for the orchestrator

| Scenario | Runs | What to verify |
| --- | --- | --- |
| S6 | C3 r801–r806 using the registered coverage profile | The injected bad policy gets a measured regression, verified previous-checkpoint rollback with matching dashboard telemetry, and verified watchdog SAFE after kill. |
| S4 | C3 r801–r806, paired S4N controls, and S4V6 C3 r801–r806 using the registered coverage profile | API deadline, post-kill kernel expiry in both address families, registered bulk floor and the paired call comparison. |
| S2 | C3 r947–r949 at 50→10 Mbit/s using the follow-up profile | Frozen M4 adaptation, recovery and stability on the shielded direct-apply path. |

These VM runs and independent review are pending.
