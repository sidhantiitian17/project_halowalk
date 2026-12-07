# S8 sudden-call: POST-HOC scorer output (emulation, not pre-registered)

Runs scored: 24. Per-arm medians over reps; added p99 = p99 minus the run's own minimum call delay (no unloaded window exists in S8).

| Arm | n | first-30 s added p99 ms | first-30 s p99 ms | first-30 s jitter ms | whole-call p99 ms | bulk goodput Mbit/s | min 1-s bulk share | wrongful auto-leases | unprotected runs | time to protection s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S8N | 6 | 1.16 | 11.19 | 0.34 | 11.19 | 16.44 | 0.707 | 0 | 6 | n/a |
| S8A | 6 | 1.10 | 11.13 | 0.33 | 11.14 | 16.44 | 0.681 | 0 | 0 | 5.03 |
| S8U | 6 | 1.09 | 11.12 | 0.33 | 11.12 | 16.42 | 0.682 | 0 | 0 | 14.98 |
| S8L | 6 | 1.14 | 11.17 | 0.34 | 11.17 | 16.41 | 0.629 | 0 | 0 | 14.98 |

## Paired comparisons vs S8N (seed-paired by rep, exact Wilcoxon signed-rank)

d = arm - S8N. p(lower) is the one-sided exact p for arm < S8N; p(higher) for arm > S8N. Smallest attainable one-sided p is 1/2^N. Exploratory, no multiplicity correction.

| Arm | metric | N | median d | HL shift | p(lower) | p(higher) | p(two-sided) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| S8A | first30_added_p99_ms | 6 | -0.068 | -0.056 | 0.0781 | 0.9531 | 0.1562 |
| S8A | first30_p99_ms | 6 | -0.068 | -0.065 | 0.0156 | 1.0000 | 0.0312 |
| S8A | first30_jitter_ms | 6 | -0.006 | -0.006 | 0.1250 | 0.9062 | 0.2500 |
| S8A | whole_added_p99_ms | 6 | -0.079 | -0.061 | 0.0781 | 0.9531 | 0.1562 |
| S8A | whole_p99_ms | 6 | -0.080 | -0.068 | 0.0312 | 1.0000 | 0.0625 |
| S8A | whole_jitter_ms | 6 | -0.005 | -0.005 | 0.1719 | 0.8594 | 0.3438 |
| S8A | post_p99_ms | 6 | -0.103 | -0.090 | 0.0469 | 0.9688 | 0.0938 |
| S8A | bulk_goodput_mbps | 6 | 0.026 | 0.026 | 0.8750 | 0.1875 | 0.3750 |
| S8A | min_bulk_share | 6 | -0.026 | -0.026 | 0.3594 | 0.6719 | 0.7188 |
| S8U | first30_added_p99_ms | 6 | -0.053 | -0.053 | 0.0156 | 1.0000 | 0.0312 |
| S8U | first30_p99_ms | 6 | -0.061 | -0.061 | 0.0156 | 1.0000 | 0.0312 |
| S8U | first30_jitter_ms | 6 | -0.004 | -0.004 | 0.0625 | 0.9688 | 0.1250 |
| S8U | whole_added_p99_ms | 6 | -0.061 | -0.061 | 0.0156 | 1.0000 | 0.0312 |
| S8U | whole_p99_ms | 6 | -0.063 | -0.066 | 0.0156 | 1.0000 | 0.0312 |
| S8U | whole_jitter_ms | 6 | -0.004 | -0.004 | 0.0781 | 0.9531 | 0.1562 |
| S8U | post_p99_ms | 6 | -0.086 | -0.086 | 0.0156 | 1.0000 | 0.0312 |
| S8U | bulk_goodput_mbps | 6 | 0.000 | 0.000 | 0.7500 | 0.7500 | 1.0000 |
| S8U | min_bulk_share | 6 | -0.001 | 0.000 | 0.6250 | 0.4375 | 0.8750 |
| S8L | first30_added_p99_ms | 6 | -0.002 | -0.002 | 0.5000 | 0.5781 | 1.0000 |
| S8L | first30_p99_ms | 6 | -0.007 | -0.007 | 0.2188 | 0.8438 | 0.4375 |
| S8L | first30_jitter_ms | 6 | 0.002 | 0.002 | 0.7812 | 0.2812 | 0.5625 |
| S8L | whole_added_p99_ms | 6 | -0.010 | -0.010 | 0.2188 | 0.8438 | 0.4375 |
| S8L | whole_p99_ms | 6 | -0.011 | -0.013 | 0.0781 | 0.9531 | 0.1562 |
| S8L | whole_jitter_ms | 6 | 0.002 | 0.002 | 0.7969 | 0.2344 | 0.4688 |
| S8L | post_p99_ms | 6 | -0.053 | -0.053 | 0.0312 | 0.9844 | 0.0625 |
| S8L | bulk_goodput_mbps | 6 | -0.026 | -0.013 | 0.4375 | 0.6719 | 0.8750 |
| S8L | min_bulk_share | 6 | -0.026 | -0.026 | 0.2656 | 0.7812 | 0.5312 |

## Provenance and reading (POST-HOC)

- Command: `python3 -m analysis.s8_posthoc <s8-raw-dir> --out experiments/s8-posthoc/results.json --md experiments/s8-posthoc/RESULTS.md   (<s8-raw-dir> = the campaign's cb/results/raw, 24 run dirs S8{N,A,U,L}/C3/r1201-r1206)`
- Scorer revision (branch posthoc/s8-nl, HEAD when run): `fb45305372e4b8943733339c751c215446c59591`. The KVM campaign ran source commit `c7761b56d1de0663ab1fc2aa84c9b0888f56ddad`.
- Campaign: 24 of 24 jobs completed (run_rc=0, guest restore CLEAN), reps 1201-1206, config C3, emulation in a KVM guest. Nothing missing, nothing filled in.
- Time to protection = first admitted lease on the call device minus call start (API-logged `granted_at`; no kernel set dump exists in S8 runs). S8N has no lease (6 of 6 unprotected). S8U/S8L are 15 s by construction (the request is posted at +15 s); S8A is the auto-detector.
- Wrongful auto-leases: 0 in every arm.
- Reading: call p99 is about 11 ms in all four arms and the arm differences are about 0.01 to 0.1 ms. With N = 6 the exact test reaches p = 0.0156 for some contrasts, but these shifts are far below anything a user could notice; in this emulation the C3 controller protects the call even without intent, so intent adds no measurable call benefit (and no measured harm to bulk). This is exploratory (N = 6, no multiplicity correction) and says nothing about a link or load where C3 alone does not protect the call.
