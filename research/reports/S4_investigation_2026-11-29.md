# S4 call degradation: read-only investigation (2026-11-29, code `d62c403`)

Data: `Codebase/results/raw/S4/{C3,C4}/r01-r03` (emulation). Script `s4_check.py`, output
`s4_check_output.txt`. Times are seconds from the harness `start` event. No code, scenario or criterion changed.
Not independently reviewed. No controlled re-run was made.

## Finding
In C3 the call is protected while the lease lasts and degrades only after the kernel lease expires, during the
time the same laptop's 8 bulk flows are still running. This is a **supported explanation from recorded data,
not a root cause verified by experiment**.

## Observations
| | C3 r01 | C3 r02 | C3 r03 |
|---|---|---|---|
| controller killed | 17.02 | 17.55 | 17.28 |
| lease element gone no later than (grant + 15 s) | 23.92 | 24.12 | 24.14 |
| onset of delay/loss | 23.81 | 24.04 | 23.69 |
| last bad packet (send time) | 27.37 | 27.49 | 27.56 |
| call p99 OWD up to 1 s before expiry (ms) | 23.1 | 32.1 | 21.8 |

- No bad packet (>100 ms or lost) before the controller kill, nor in the 6.4-6.8 s after it.
- C4 has no bad packet in any rep.
- The C3 call flow is `other`, p=0.5, abstain, Best Effort (`flows.json`). `heuristic()` has no rule for UDP/443
  (`halo/classifier.py` CALL_PORTS).
- The C4 call flow is `call`, p 0.98-0.998, Voice, with its own `flow4` element mark 0x4 (`nft_end.txt`, r01).
- Lease: kernel timeout is TTL-1 = 15 s (`enforcer.lease_timeout`); it boosts the leased device's UDP to Voice
  up to 500 kB/s down (`NFT_TABLE`).
- Voice-tin download packets, C4 minus C3: 1264 / 1286 / 1364. Call packets sent after expiry: 1231 / 1300 / 1275.
  This fits the C3 call leaving the Voice tin at expiry.
- Harness: `ttl = 16`, call lasts 20 s and starts about 2 s after the grant, so the call outlives its lease by design.
  8 abuse flows run on the same device, port 5202, for 16 s.
- Delivered call packets by arrival second fall to 0-61 per second (nominal 170) during the bad window and
  return to normal after a catch-up second. pc bulk and TVs are still running at recovery.

## Explanation (supported, not experimentally verified)
After expiry the unclassified call sits in Best Effort next to 8 bulk flows of the same host. CAKE shares by host
and then by flow, so the call gets far less than its 1.5 Mbit/s and its queue grows until the bulk flows end.
A rough share is 16.8 / 4 hosts / 9 flows = 0.47 Mbit/s; observed delivery was lower, so the arithmetic is
indicative only. Where the queue sat was not measured (no backlog time series).

## Candidate causes
| Candidate | Assessment |
|---|---|
| H1 heuristic leaves UDP/443 unmarked | necessary here (supported); not sufficient: harmless while the lease lasts |
| H2 lease budget exceeded | not supported: call about 187 kB/s vs 500; p99 22-32 ms under the lease |
| H3 controller kill / watchdog off | not the trigger: 6.4-6.8 s clean after the kill. Whether a live controller would have helped later is undecided |
| H4 lease expiry | trigger (timing and Voice-count match, 3/3) |
| H5 shaper above capacity | not supported: last rate 14.8-16.9 Mbit/s vs 20 true; frozen after the kill |
| H6 harness/measurement artefact | no measurement fault found; the scenario's short TTL creates the exposed phase |

## What this changes
- The headline "p99 1066.7 ms" is accurate but comes from the phase after the lease ended. It is not evidence
  that an active lease fails to protect a call.
- M7 correctly judges expiry and the bulk floor; it was never a call-quality test.
- C4 is not immune: its flow mark has a 30 s timeout and needs the controller to refresh it. The call here ended
  within that window (source reading plus `nft_end.txt`; longer outage not tested).
- The user-visible risk is real: a QUIC/443 call with a same-host download is unprotected without a lease.

## Cannot be decided from these runs
- Whether the same degradation occurs with the controller alive.
- Behaviour with a lease longer than the call (the pre-expiry phase is only about 13 s).
- Behaviour without the same-host bulk flows.

## Proposed controlled check (needs user approval; root rig; not run)
Acceptance fixed before running, C3, N>=6 each, new repetition numbers, harness variants outside `halo/`:
- A lease TTL longer than the call: predict call p99 added within the S1 limit (15 ms) for the whole call.
- B no controller kill, TTL 16: predict degradation still starts at expiry.
- C no abuse flows, TTL 16: predict no degradation after expiry.
- D call on UDP/3478, TTL 16: predict no degradation.
A failed prediction rejects the explanation. These are diagnostics, not a fix.

## Not proposed yet
No fix. Possible directions (QUIC/443 recognition, lease-expiry warning or renewal, flow-mark lifetime) are
consequential and need their own criteria, a held-out check and independent review.
