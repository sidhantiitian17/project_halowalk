# S4 fix: design and pre-registered evaluation, FROZEN 2026-11-29 before implementation

Requirements: CS3-CH-02.2 (intent), CN-10.4, EV-02, EV-03, EV-05. Basis: rev3 evidence (reports/s4_vm_rev3_20261128),
Codex review (reviews/s4_codex_architecture_2026-11-29.md). Emulation only.

## Selected design
1. **Lease, kernel path (immediate).** Remove non-UDP admission to Voice. Keep per-device UDP admission, but only
   for packets of connections whose conntrack average packet size is >= 60 B in BOTH directions and whose byte flow
   is two-way (`ct original avgpkt`, `ct reply avgpkt` >= threshold); threshold 100 B.
2. **Flow-level protection, lease independent (controller).** For UDP flows the port heuristic abstains on:
   behavioural rule over consecutive conntrack windows. Promote to Voice after 2 consecutive windows with
   >= 20 pps each direction, each direction 20 kbit/s - 4 Mbit/s, min/max byte ratio >= 0.15. Demote after 2
   consecutive windows above 4 Mbit/s in either direction, or 4 windows with a direction < 8 pps or ratio < 0.05.
   After demotion, 3 s cooldown and fresh entry evidence. Each window counted once. Existing 25 % Voice cap,
   30 s mark timeout and overrides unchanged; explicit overrides win. Confidence/reason exposed in /v1/flows.
3. **Renewal.** Same owner + same device re-POST renews (not counted against quotas) with one atomic
   destroy+add batch; another owner on a leased device is rejected.
4. **Defects fixed in passing:** expired override clears `ovr`; behaviour demotion is reversible and counts fresh
   samples only.
5. **AI arm (not default):** `--classifier hybrid` = port rules, then the existing ML model only for abstained UDP.

## Alternatives considered
| Alternative | Verdict and reason |
|---|---|
| Drop non-UDP admission only | Removes the start burst (E8) but not expiry (E8 after-start p99 544 ms). Partial. |
| Longer lease / renewal only | Hides expiry (E1, E10); the call is still unprotected afterwards. |
| Add UDP/443 to the port list | Overfits; would promote QUIC downloads and streaming. Rejected. |
| Small-packet (`meta length`) admission | Puts ACKs in Voice, splits one flow across tins. Rejected (Codex agrees). |
| Lease = controller-only flow admission (Codex 1c) | Cleanest, but call unprotected ~2 s while bulk starts (E13: severe loss unmarked). Kept the kernel UDP path, gated. |
| CAKE `flows`/other isolation change | Call (1.5 Mbit) exceeds per-flow share; also weakens host fairness. Rejected. |
| Always-on ML | CPU (M12 already failing); trained on synthetic data. Compared as hybrid arm instead. |
| RFC 9957 queue protection | Linux CAKE has no equivalent hook; its idea (eject by behaviour) is the demotion rule. |
Known misses accepted: camera-off call, one-way screen share. Known foolable: paced symmetric UDP (VPN mixed
tunnel, torrent); bounded by the Voice cap and rate envelope.

## Pre-registered evaluation (guest; baseline d62c403 vs rule vs hybrid; same seeds, N=6 each, paired)
Metric "bad" = call packet lost or one-way delay > 100 ms. Held-out shapes are not shown to implementers.
- AC1 S4 call + lease + same-device TCP bulk: median start_bad (first 2 s) <= 5.
- AC2 same runs: clean_after_start (loss < 1 %, p99 < 100 ms) >= 5/6, across lease expiry.
- AC3 no lease, bulk starts 5 s after the call: clean from call start + 3 s >= 5/6.
- AC4 held-out call shapes (audio-only; other rate/size/port, IPv6, other link rate): clean_after_start >= 5/6 each,
  and fewer bad packets than baseline (paired bootstrap 95 % CI excludes 0) where the baseline fails.
- AC5 greedy QUIC-like UDP download and upload on the leased device: Voice bytes of the greedy flow <= 300 kB per
  run and call clean_after_start >= 5/6.
- AC6 renewal: kernel expiry extended and renew admitted 6/6.
- AC7 fairness/throughput: other devices' bulk and TV goodput medians not more than 5 % below baseline.
- AC8 controller CPU median not more than 0.5 percentage points above baseline.
- AC9 regression: unit tests pass; S1, S2, S3, S6 re-run in the same guest, baseline vs candidate, no metric used
  by the team criteria turns from pass to fail.
- AI gate: hybrid is preferred only if it beats the rule (paired bootstrap CI excluding 0) on bad packets in at
  least one held-out shape with no other AC regressing. Otherwise the deterministic rule ships.
A failed criterion is reported as failed. Thresholds above are not re-tuned on held-out results.

## Amendment before implementation (same day)
- Renewal is explicit: `PUT /v1/intents/{lease_id}` {owner, ttl}; POST semantics and `shield_lease` are unchanged
  (existing tests encode them). A POST by another owner for an already-leased device is rejected by the API
  (kernel `add element` would not apply its ttl). AC6 reads: PUT admitted and kernel expiry extended, 6/6.
- Existing test `test_lease_boost_is_a_budget_not_a_blank_cheque` asserts the old udp+non-udp rule pairs. It is
  updated by the supervisor, not the worker, to assert: only udp rules, each metered and gated on two-way
  average packet size. The change is deliberate and stricter, not a weakening.
- Known limitation: a TCP-fallback call is no longer boosted by a lease; it needs a flow override.

## Evaluation package (frozen with this commit, before any candidate run)
Candidate commit `76b038a`. Scenarios H1-H7 in `guest.sh` (H1 = the S4 design scenario; H2-H6 held out from the
implementer; H7 renewal), reps 61-66, arms interleaved. `score.py` holds the metrics: both call directions; the
downlink send count is nominal (rate x duration). Greedy UDP emulates QUIC with 40-byte "ACK" payloads; real QUIC
ACK sizes vary. Background goodput from observation counters.
