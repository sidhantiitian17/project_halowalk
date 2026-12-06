# S4 split: invariants, state transitions, resolutions. Written 2026-11-29 BEFORE implementation.
Base: main 2ccd61c (code d62c403). Source of ported code: rejected candidate 0bd6ae6. Requirement CS3-CH-02.2.
User-approved: independent branches `s4-lease`, `s4-h6-policy`, including F4 (drain latch) and F5 (rollback report);
per branch one implementation + at most one correction; repro before fix; fresh review; kernel and VM checks.
Thresholds of s4_fix/DESIGN.md and s4_round3/DESIGN.md are unchanged. AC5-H5, AC7, S2 T_adapt unresolved. G1-G4 unused.
Status: PROPOSED until the architecture review is answered.

## Kernel mark contract (both branches touch it)
CAKE reads `mark & 0x0f`. 0x1 Bulk, 0x2 Best Effort, 0x3 Video, 0x4 Voice. 0x203 = explicit override held in Video,
0x202 = automatic flow demoted by the cap; both are internal and normalised to 0x3 / 0x2 before `ct mark`.
Order in `halo_forward`: default 0x2 -> flow maps -> device maps -> lease boost -> normalise -> ct mark -> sample bit.
- K1 A device map never overwrites 0x203. It MAY overwrite 0x202 (a device override outranks the cap).
- K2 A lease boost never overwrites 0x3, 0x203 or 0x202.
- K3 A lease boost applies only to UDP with `ct original avgpkt >= 100` and `ct reply avgpkt >= 100`, within the
  per-device budget. Non-UDP is never boosted.
- K4 No packet leaves the chain with `mark & 0x200` set.
Branch ownership: `s4-lease` = K3. `s4-h6-policy` = K1, K2, K4 on main's lease rules. Combined = all four (the textual
merge conflict on the lease rules is expected and is resolved to this contract, then re-checked in the guest).

## Branch s4-h6-policy
### Download placement states (controller)
| State | Meaning | DL cap on promoted load | UL cap | Tin of promoted flows |
|---|---|---|---|---|
| NORMAL | `vid_on` false | 25 % of shaped DL (Voice share) | 50 % of shaped UL | Voice, or Video by uplink fit |
| HOLD_TRANSIENT | `vid_on`, DL estimator in DRAIN | not judged for new demotion | 50 % | Video |
| HOLD_SETTLED | `vid_on`, DL estimator left DRAIN, load does not fit Voice | 50 % of shaped DL (Video share) | 50 % | Video |
| SAFE | absorbing until restart | none | none | no marks written |
Transitions: NORMAL -> HOLD_TRANSIENT on every DL bloat cut (bloat_fast_down, drain_refine), flows or none, and only
after the mark commit succeeds; the shaper is cut after it. Commit fails -> rate unchanged, retry; 3 failures -> SAFE.
HOLD_TRANSIENT <-> HOLD_SETTLED follows the estimator state. HOLD_* -> NORMAL when the estimator is out of DRAIN and
0.25 x shaped DL >= 1.05 x promoted DL load (commit succeeds); with autorate off, at once.
Resolution of F4/R3: the drain is a download event, so it suspends only the download judgement, and only while the rate
is transient. A latched hold is judged against the tin the flows are actually in. Clearing the flag instead stays
rejected (puts the call back into a Voice share that cannot hold it, S2).
### Invariants
- P1 One function (`policy.decide_tins`) chooses every promoted flow's tin; mark writes happen under one lock.
- P2 While `vid_on`, the controller writes no Voice mark.
- P3 Cap: a flow demoted after 3 s continuous overshoot in a judged direction. Automatic -> Best Effort; explicit
  override -> never below Video. Restored only when it fits both directions under the current state's budgets.
- P4 UL overshoot is judged in NORMAL and both HOLD states.
- P5 A flow no longer in the flow table is never written or counted by a placement change.
- P6 Explicit overrides win over classification and uplink fit; they do not exempt a call from HOLD Video placement.
- P7 Automatic Voice vs Video by uplink fit 0.85 / 0.65 (unchanged).
- P8 No per-scenario branching; header, size, timing evidence only.

## Branch s4-lease
### Lease states, keyed by device MAC
ABSENT -> ACTIVE by POST. ACTIVE -> ACTIVE by PUT (same owner) or same-owner POST. ACTIVE -> ABSENT by DELETE, kernel
expiry, SAFE flush, or controller restart (`install` recreates the table). All requests serialise on one lock.
### Invariants
- L1 The kernel decides what is enforced. A registry row is "active" only if unexpired AND its MAC is in `intent_mac`.
  GET, POST, PUT, DELETE all use that reconciled view; rows not in the kernel are dropped at the next registry write.
  Listing failure -> 503, nothing changed. (Resolves R6: SAFE still flushes everything; no automatic re-install.)
- L2 No kernel grant outlives the TTL accepted for it (kernel timeout = int(ttl) - 1; restore never extends).
- L3 A request either leaves kernel and registry as before and reports an error, or applies fully. If the previous grant
  cannot be restored (undo error, < 1 s left, or too slow), the grant is revoked and the response says
  `rollback_failed`. (Resolves R5; L1 keeps the unwritable registry from reporting it as active.)
- L4 Several rows for one MAC (written by main): same owner = one grant, address set = union, deadline = earliest, and
  every replacement or delete passes the union to the kernel. Different owners on one MAC: POST/PUT refused (409);
  DELETE by a principal removes only its rows and only addresses no other row holds, keeping `intent_mac`; DELETE with
  the single shared token removes all. Bounded by the 7200 s maximum TTL. (R4)
- L5 Owner and address-overlap rules of s4_round3/DESIGN2 are unchanged.
- L6 Override addresses (device and both flow addresses) are parsed and stored in canonical form; unparsable -> 422.
  (R1: the controller then recognises the override that nftables matches.)

## Contradictions resolved here
- X1 "Override is applied synchronously" vs P2: an API override may write Voice during a hold. The synchronous write
  stays; the controller, woken by SIGUSR1, re-marks a known flow in its next classification pass (device override:
  flow mark 0x203, protected by K1). P2 binds the controller only. Bound = one controller wake. (R2)
- X2 "Cap-demoted automatic flow reaches CAKE as Best Effort" vs "a device override beats the cap": no conflict once
  the controller sees the override (L6). A flow under an override is not automatic.
- X3 "No demotion while draining" (s4_round3/DESIGN2 point 2) vs a download-only drain: replaced by P3/P4 and the
  state table.
- X4 s4_round5/TASK.md assigns H1 and H6 to single branches, but neither is attributable to one: H1 needs K3 (TCP not
  boosted) and flow protection (after lease expiry); H6 needs rate-Video (policy) and K3 (greedy not boosted).
  Both are judged on the combined tree. Per-branch criteria below.
- X5 SAFE "flush every lease" vs "registry and kernel agree": L1.

## Known limits, not changed (recorded, not claimed fixed)
- Kernel gives a device override precedence over a per-flow override; the controller gives the flow override
  precedence (main behaviour, except 0x203 under K1).
- A lease can boost a UDP flow whose explicit override is Best Effort or Bulk (main behaviour; marks 0x2/0x1).
- A POST that races a watchdog SAFE flush (another process) can leave a lease in the SAFE ruleset.
- overrides.json persists across SAFE and restart. TCP-fallback calls get no lease boost.

## Acceptance per branch (additive; nothing re-tuned)
Order: port candidate code -> repro tests fail on the ported tree -> Codex implementation (+<=1 correction) -> unit
suite 0 failures (sentinel judged in guest) -> fresh Codex review -> guest kernel check -> paired guest vs d62c403, N=6.
- s4-h6-policy: repro F4/R3. Kernel: K1, K2, K4 (IPv4 and IPv6, both directions). Paired: H2 clean_after_start >= 5/6
  (AC3); S2 t_adapt not worse beyond base range, recovery <= 30 s, changes_per_min <= 6, low-phase p99 not worse.
  H6 reported only (X4).
- s4-lease: repro R1, R4, R5, R6. Kernel: K3, atomic renewal extends expiry, delete fallback. Paired: H1 start_bad
  median <= 5 (AC1); H7 renewal 6/6 (AC6); S1, S3, S6 no team-criterion pass -> fail.
- Combined (only if both pass): unit; fresh review of the merge resolution; kernel K1-K4; H1-H7, S1, S2, S3, S6 with
  AC1-AC4, AC6, AC8, AC9, B1, B4, B5; AC5 and AC7 reported as measured. G1-G4 stay unused unless the user releases them.
Merge to main only if all pass or the user approves a recorded exception (none approved).

## Review 1 (memory/reviews/s4_split_codex_arch_2026-11-29.md): REJECT. Amendments PROPOSED, NOT REVIEWED, NOT APPROVED
- A1 HOLD in the dataplane, download only: `map dl_hold { type mark : mark; }`, rule after normalisation and before
  `ct mark`: `oifname lan meta mark set meta mark map @dl_hold`; entering HOLD adds `0x4 : 0x3`, leaving deletes it,
  SAFE flushes it. One atomic element covers flow marks, device overrides, leases and new flows. Replaces the per-flow
  drain rewrite (P2, P5, F1 flag, X1 and most of R2). Upload stays Voice by uplink fit during a download drain: a
  behaviour change to verify in S2. nft syntax and map-miss behaviour NOT yet verified in a kernel.
- A2 Shared prerequisite commit before branching: the mark contract (K1, K2, K4 lines), so neither branch is broken alone.
- A3 Overshoot timers per direction; DL timer reset while DL is not judged.
- A4 The settled 50 % cap bounds promoted load only; aggregate Video (e.g. streaming) is a known limit.
- A5 Mixed-owner rows: after a delete, rewrite the kernel from the remaining rows (their addresses, latest deadline).
- A6 Reconcile MAC and addresses; clean up addresses of expired rows too; failed revocation reported as unverified.
- A7 Shaper update failure during a placement change -> SAFE.
- Not in this task, open: SAFE write fence against concurrent writers (finding 1); lease budget is per address.
