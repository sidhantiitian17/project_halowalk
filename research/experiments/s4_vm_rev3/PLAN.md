# S4 revision 3, FROZEN 2026-11-29 before any revision 3 run (user approved)

Requirement CS3-CH-02.2. Application code `d62c403`. Emulation: network namespaces in a KVM guest (Ubuntu 24.04,
6.8 kernel, 4 vCPU), Ryzen 5 5600H on mains. Not hardware, Wi-Fi or broadband evidence. Self-written; not
independently reviewed before the run.

**Status of revision 2:** P0 FALSIFIED 0/6 (reps 41-46). It stays so. Revision 3 was written after seeing those
data and is judged **only** on new reps. Revision 2 files and evidence are unchanged. Thresholds shared with
revision 2 are unchanged. The scorer and harness in this directory are the frozen logic.

## Scoring changes
- Start of call = [call start, +2 s]: `start_bad` (lost or OWD > 100 ms), reported always.
- `expiry_onset`, `clean_after_start` (loss < 1 %, p99 < 100 ms): only packets sent >= call start + 2 s.
- New observation-only nft counters (separate table `halo_obs`, 0.1 s): Voice-marked TCP/UDP bytes to the
  laptop, all TCP, call bytes. Applied to every configuration.

## Configurations (controller heur unless stated; C3 run with 8 same-device TCP bulk flows, UDP/443 call, lease TTL 16, controller killed)
| ID | One change against E0 | N |
|---|---|---|
| E0 | none (reps 51-56; drift 57, 58) | 6+2 |
| E1 | lease TTL 60 | 6 |
| E2 | controller not killed | 6 |
| E3 | no same-device bulk | 6 |
| E4 / E4m | call port 3478 / call flow marked Voice by override (lease kept) | 6 / 6 |
| E5a / E5k | ml classifier, long run, controller kept / killed | 3 / 3 |
| E7 | bulk starts 5 s after the call | 6 |
| E8 | no non-UDP lease admission rules (payload copy of enforcer.py) | 6 |
| E10 | at grant+10: same-owner re-POST, then DELETE and POST (renewal) | 6 |
| E13 | no lease at all | 6 |
| E14 | no device lease; call flow override only | 6 |
| E15 | bulk flows from another device (gamer), lease unchanged | 6 |

## Predictions (need >= 5/6 valid runs; E5: 3/3)
- **P0' gate (E0):** protected_pre, degraded, |expiry_onset - expiry| <= 1.0 s. Fail: stop.
- P1 E1, P3 E3: clean_after_start. P2 E2: degraded and expiry_onset within 1.0 s of expiry.
- P4 E4, P4m E4m: clean_after_start and flow mark Voice. P5a: clean_after_start. P5k: no bad packet (after the
  start window) earlier than 0.5 s before the mark disappears and |expiry_onset - mark gone| <= 1.5 s.
- P6a E0 start_bad >= 20. P6b E3 start_bad < 20.
- P7 E7: start_bad < 20 and >= 20 bad packets within 2 s of bulk start.
- P8 E8: start_bad < 20.
- P9 E0: Voice-marked TCP bytes in the first 1 s of such traffic 200-300 kB, and 115-140 kB/s in seconds 3-8.
  Basis (read before the run): Linux v6.8 `nft_limit.c`: byte bucket = rate + burst (125+25 kB = 153.6 kB),
  full at element creation, then 125 kB/s.
- P10 E13: after the start window, loss >= 5 % or p99 >= 200 ms.
- P11 E14: clean_after_start and flow mark Voice.
- P12 E10: same-owner re-POST rejected (owner_quota) and clean_after_start after DELETE+POST.
- P15 E15: start_bad < 20 and clean_after_start.
- Preflight probe, recorded: re-adding a lease element does not extend its kernel timeout (predicted).

## What results may support
- A (start): "non-UDP lease admission lets a burst of the device's TCP into Voice" needs P6a, P6b, P7, P8, P9.
- B (expiry): "unmarked call shares its device's best-effort share with that device's bulk" needs P0', P1, P2,
  P3, P4m, P15.
- P11, P4m, P10, P15: device-level versus flow-level protection, with and without a lease.
- KVM effects are only observed (steal, sampler gaps, comparison with the historical TCG runs), not isolated.
- A failed prediction is reported as falsified; thresholds are not re-tuned.

## Validity
Harness exit 0, `end` event, >= 80 % samples, no gap > 1.5 s, counters present, lease seen (E13/E14: never seen),
and manipulation checks (E8 no Voice TCP; E3/E15 no laptop bulk; E10 renewal admitted). Invalid runs are kept and
repeated once as rep+10.

## Addendum 1, 2026-11-29, written after the main run, before any E7b run
Main run result: P7 NOT_SCORED (3 valid, need 6). Cause: design flaw in E7. Bulk ran past the end of the call, so
the server's end-of-call `sent_down` report was often lost (7 of 10 attempts). The 3 valid E7 runs and the 7
invalid ones are kept; P7 stays NOT_SCORED. E7b: bulk starts 5 s after the call and ends at the same time as E0
(duration 11 s); reps 71-76; same criteria as P7 (reported as P7b). For cause A, P7b may stand in for P7.
Rows of other predictions in an E7b-only score are NOT_SCORED and carry no information.
