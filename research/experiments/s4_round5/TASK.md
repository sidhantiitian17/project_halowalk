# S4 repair round 5 (final bounded round, user-approved 2026-11-29). FROZEN before repro tests
Base: branch s4-flow-protection @ 3dbb6af. Findings: memory/reviews/s4_r4_codex_fresh2_2026-11-29.md.
Numbering used with the user: F1 drain flag, F2 lease re-boost, F3 aged-out flows (fix if reproduced);
F4 drain latch (assess against S2 adaptation/recovery), F5 rollback report (assess against reliability).

## Acceptance (additive; DESIGN.md B1-B5, AC1-AC9 unchanged; AC5-H5 and AC7 stay unresolved, no exceptions)
- A1 (F1): every download drain cut (bloat_fast_down/drain_refine) sets the drain flag even with no flow to move;
  a call promoted during that drain gets Video, not Voice. Failed mark writes still hold the cut (unchanged).
  Source: round3/DESIGN2.md point 4. The candidate test test_review_drain_entry_requires_overloaded_downlink_share
  contradicts it; supervisor (not worker) corrects that test, disclosed to the reviewer.
- A2 (F2): a cap-demoted automatic UDP flow on a leased device reaches CAKE as Best Effort (0x2), IPv4 and IPv6,
  both directions; uncapped flows on that device are still boosted; explicit Video unchanged. Needs a guest KERNEL
  check, a rule-text test is not enough.
- A3 (F3): a flow no longer in the flow table is never (re)written to the kernel by a drain transition and does not
  count toward promoted load or the cap.
- Unit suite: 0 failures in the sandbox (known sentinel /sys artifact: guest result is authoritative).
- Held-out for this round: fresh Codex review; guest kernel check; targeted S2 paired base d62c403 vs candidate
  (t_adapt not worse beyond base range, recovery <= 30 s, changes_per_min <= 6, low-phase p99 not worse).
  S2 T_adapt <= 2 s already fails on base and stays an open M4 item. G1-G4 not used.
- Order: repro -> one Codex implementation (+ at most one correction) -> sandbox tests -> fresh review ->
  targeted guest (kernel check, S2) -> full matrix only if all pass.
- If review rejects: split H6 policy (decide_tins, voice split, drain) from lease management (api.py, lease nft
  rules) into separate branches, validate each independently.

## Outcome (2026-11-29)
Candidate 0bd6ae6: 373 pass, 2 strict xfail, 1 known sentinel sandbox artifact. Fresh review: REJECT
(memory/reviews/s4_r5_codex_fresh_2026-11-29.md). Not run: guest kernel check (A2), sentinel in guest, targeted S2,
full matrix, G1-G4. A1 and A3 unit-verified only; A2 NOT verified.

## Split plan (next session, user-directed). Two branches from main, each validated alone, then combined.
- s4-lease: halo/api.py; enforcer.py lease rules and lease helpers (udp-only metered, avgpkt gate, lease_timeout,
  renew_lease, del_lease fallback); test_m6_enforcer change; lease tests of test_s4_findings (overlap, principal,
  registry rollback, slow install, repost); renewal. Open: R1 (canonical override address), R2, R4, R5/F5, R6.
- s4-h6-policy: classifier.py; controller.py (flow protection, tin decision, drain, aged-out, 0x202/0x203);
  policy.py; test_realtime_flow, test_tin_split, drain/cap tests. Open: R3/F4.
- Interface (both touch enforcer.NFT_TABLE): lease boost rules must not override 0x3, 0x203, 0x202; 0x202/0x203
  are normalised to 0x2/0x3 before ct mark. The policy branch carries those exclusions on main's lease rules.
- test_s4_r5.py splits too: f1-f4 policy, f5 lease.
- Validate each: unit -> fresh review -> guest kernel mark check -> targeted paired vs d62c403 (policy: S2, H1, H6;
  lease: S6, H7, S1, S3). Full matrix only after both pass and are combined. AC5-H5, AC7 stay unresolved; G1-G4 unused.
