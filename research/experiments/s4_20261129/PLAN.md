# S4 controlled experiments: pre-registration (2026-11-29, before any run)

Requirement CS3-CH-02.2 (also BG-04.1, UC-01.2, EV-02). Code under test: `Codebase` commit `d62c403`
(application code identical at `2ccd61c`). Platform: **emulation** (network namespaces) on a native kernel,
7.0.0-44, Ryzen 5 5600H. Not hardware, Wi-Fi or broadband evidence. Historical runs: kernel 6.8, QEMU TCG,
Python 3.13; here Python 3.12.3. Self-written, not independently reviewed.

## Configurations (one variable changed against E0)
| ID | Config | Change | N |
|---|---|---|---|
| E0 | C3 | none (original S4: TTL 16, controller killed, 8 abuse flows, UDP/443, 20 s call) | 6 |
| E1 | C3 | lease TTL 60 (outlives the call); post-expiry wait capped so the run ends at 34 s as in E0 | 6 |
| E2 | C3 | controller not killed (watchdog stays off as in E0) | 6 |
| E3 | C3 | no same-host abuse flows (pc bulk and TVs unchanged) | 6 |
| E4 | C3 | call on UDP/3478 (recognised by the heuristic) | 6 |
| E5a | C4 | long run, controller kept: call 60 s, abuse 56 s, pc bulk 68 s, TV 80 s, end 74 s | 3 |
| E5k | C4 | same long run, controller killed at the usual point | 3 |

The report of 2026-11-29 listed variants A-D: A=E1, B=E2, C=E3, D=E4. Repetitions 41-46 (seeds 1000*rep+sum("S4"),
identical across configurations). E0 first; E1-E4 then interleaved in a fixed shuffled order; E5 last.

## Definitions (implemented in `analyze.py`)
- Bad packet: lost, or one-way delay > 100 ms. Onset: first bad packet followed by 20 more within 0.5 s.
- `t_grant`: `lease_granted` event. Exposed window: [t_grant+15, t_grant+20] by send time, for every E0-E4 run
  (matched window even where no expiry occurs).
- `degraded`: in the exposed window, loss >= 5 % or p99 OWD >= 200 ms.
- `clean`: over the whole call, loss < 1 % and p99 OWD < 100 ms.
- `protected_pre`: from call start+1 s to t_grant+14, loss < 1 % and p99 OWD < 100 ms.
- Expiry observed: first sample (0.25 s sampler) where the lease set is empty after being populated.
- Strict secondary measure (reported, M2-style): whole-call p99 OWD minus median OWD of the last 3 s, <= 15 ms.

## Predictions
- **P0 (gate, E0):** protected_pre, degraded, and onset within ±1.0 s of observed expiry, in >= 5/6.
  If P0 fails, stop: investigate the environment difference before interpreting any variant.
- **P1 (E1):** clean in >= 5/6.
- **P2 (E2):** degraded with onset within ±1.0 s of expiry in >= 5/6.
- **P3 (E3):** clean in >= 5/6.
- **P4 (E4):** clean in >= 5/6 and the call flow carries mark 0x4 in the sampled `flow4` map.
- **P5a (E5a):** clean in 3/3. **P5k (E5k):** no bad packet until the call's `flow4` mark disappears, then onset
  within ±1.5 s of it, in 3/3.

## Interpretation, fixed in advance
- "Experimentally verified cause, for this scenario and platform" requires P0-P4 all to hold: lease expiry is the
  trigger (P1, P2), same-host bulk and a missing classification mark are each necessary (P3, P4).
- Any failed prediction rejects that part of the hypothesis; report it as falsified and do not re-tune thresholds.
- A run that errors, or lacks `end` event or sampler data, is invalid: listed, kept, and repeated with the same
  rep number plus 10. No run is dropped for its result.

## Measurements recorded
Call p50/p95/p99 OWD, loss, RFC 3550 jitter, delivered Mbit/s; bulk and abuse throughput; CAKE per-tin packets,
drops, backlog, delay (gw lan0/wan0) and modem queue; nftables sets, meters and flow maps (marks are fwmarks;
the system does not rewrite DSCP); lease and kill timeline; controller and host CPU; classifier decisions.
The 0.25 s sampler adds load identically to every run; CPU figures here are not M12 measurements.
