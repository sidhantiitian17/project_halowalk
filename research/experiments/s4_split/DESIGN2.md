# S4 split, design v2 (consolidated; supersedes DESIGN.md). 2026-11-29. Second and final architecture review.
Base main 2ccd61c. Code ported from rejected candidate 0bd6ae6 (src_candidate/). Review 1 findings: 1-8.
Unchanged: all thresholds and acceptance of s4_fix and round3 designs; no H5/AC7 exception; G1-G4 held out.

## 1. Central nft contract (chain `halo_forward`, forward hook, priority mangle; CAKE tin = mark & 0x0f)
1 `meta mark set 0x2`            2 flow maps (both directions)
3 device maps, each guarded `meta mark != 0x203`
4 lease boost -> 0x4, guarded `meta mark != {0x3, 0x203, 0x202}`; UDP only; `ct original/reply avgpkt >= 100`;
  metered per address (budgets unchanged)
5 normalise `0x203 -> 0x3`, `0x202 -> 0x2`
6 NEW download hold: `oifname lan meta mark set meta mark map @dl_hold`
7 `ct mark set meta mark`        8 sample bit `0x100`
`map dl_hold { type mark : mark; }`: HOLD adds `0x4 : 0x3`; leaving destroys that element; SAFE flushes the map.
Marks: 0x203 = explicit call override held in Video by the cap; 0x202 = automatic flow demoted by the cap.
K1 device maps never overwrite 0x203; they may overwrite 0x202 (a device override outranks the cap).
K2 lease never overwrites 0x3, 0x203, 0x202.  K3 lease boosts only gated UDP.  K4 no packet leaves with bit 0x200.
K5 while `0x4 : 0x3` is present, no downlink packet leaves in Voice, whatever set it (flow map, device override,
lease, new flow). Uplink is untouched. (Closes finding 2 / R2.)

## 2. Download placement and directional caps (controller; policy.decide_tins)
The controller no longer rewrites flow marks for a drain. A flow's tin is its nominal tin (cap + uplink fit); the
dataplane applies the download downgrade. `/v1/flows` additionally reports `dl_hold`.
| State | dl_hold | DL budget (promoted load) | UL budget | restore of capped flows |
|---|---|---|---|---|
| NORMAL | absent | 25 % shaped DL | 50 % shaped UL | yes |
| TRANSIENT (estimator DRAIN) | present | not judged | 50 % | no |
| SETTLED (held, estimator not DRAIN) | present | 50 % shaped DL | 50 % | yes |
| SAFE (absorbing until restart) | flushed | - | - | - |
Transitions: every DL bloat cut (bloat_fast_down, drain_refine) first asserts the element (idempotent, also re-asserts
after an outside flush), then cuts the shaper. Assert fails -> rate unchanged, retry next tick; 3 failures -> SAFE.
Shaper update fails -> SAFE (finding 4). TRANSIENT <-> SETTLED follows the estimator. Leave to NORMAL when estimator
is not DRAIN and 0.25 x shaped DL >= 1.05 x promoted DL load, destroy succeeds (autorate off: at once).
Controller restart recreates the table (hold absent = state NORMAL). Controller crash without watchdog leaves the
hold in place: conservative (download Voice -> Video only).
Cap: two independent timers per flow (finding 6): over_ul_since, over_dl_since. A judged direction over budget for
3 s continuous demotes; within budget or not judged resets that timer. Order: explicit first, then oldest. Load counted
includes the flow itself; restore only if it fits both judged budgets. Automatic -> BE (0x202); explicit -> Video
(0x203), never BE. Unknown shaped rate -> that direction not judged. Uplink Voice/Video fit 0.85/0.65 unchanged and
now also runs during a hold. voice_floor, promotion rules, 3 s grace unchanged.
Limits recorded: the 50 % budget bounds promoted load only; other Video traffic shares that tin and CAKE's threshold
lowers priority rather than capping (finding 7).
BEHAVIOUR CHANGE to verify (S2): during a download drain, upload now stays Voice/Video by uplink fit (main moved it
to Video). The download drain does not cut the uplink shaper.

## 3. Lease ownership (api.py; one lock; grant keyed by device MAC)
- Kernel decides enforcement. A registry row is active only if unexpired and its MAC is in `intent_mac`; listing
  failure -> 503, nothing changed. So SAFE flush and restart revoke honestly (R6); no re-install.
- Create/renew/repost: one atomic batch, destroy+add for MAC and every address, so orphans cannot keep an old timeout.
  Timeout = int(ttl) - 1; granted_at taken after confirmation; restore never extends.
- Cleanup set on replace/delete = all rows' addresses for that MAC (expired included) plus the MAC's current neighbour
  addresses, minus addresses another MAC's active rows hold (finding 3).
- Same-owner duplicate rows (R4): one grant, union of addresses, earliest deadline.
- Mixed-owner rows on one MAC (legacy only, <= 7200 s): POST/PUT 409. Principal DELETE removes own rows, then one batch
  rewrites the kernel from the remaining rows: each element's timeout = latest remaining deadline of the rows holding
  it (MAC: latest of all remaining), other addresses destroyed (finding 5). Single-token DELETE removes all.
- Request either leaves kernel and registry as before with an error, or applies fully. Previous grant not restorable
  (undo error, < 1 s left, too slow) -> revoke, respond `rollback_failed` (R5). Revocation itself fails -> 503
  `revocation_unverified`; the kernel timeout is the bound. No crash journal.
- Override addresses stored canonical, unparsable -> 422 (R1).
- Ownership and overlap rules of round3/DESIGN2 unchanged.

## 4. Branches
`s4-foundation` (from main; Codex): marks constants, chain lines 3 (guard), 4 (guards on main's existing lease
rules), 5, 6, the `dl_hold` map, `Enforcer.dl_hold(on)`, SAFE flush of dl_hold. Its one effect without the branches:
a lease no longer boosts a Video-marked flow.
`s4-h6-policy` (from foundation): classifier.py, controller.py, policy.py. No enforcer.py edits except `nft_batch`
raising on a failed flow replacement.
`s4-lease` (from foundation): api.py, enforcer.py lease rules (K3) and lease helpers.
Overlap is only enforcer.py, in different functions. Foundation alone keeps main's lease TCP boost; neither branch is
merged to main alone.
Existing tests that change (supervisor edits, disclosed to reviewers): (a) test_m6 FLUSH_MAPS gains `dl_hold`
(stricter); (b) test_ctl_fastpath::test_drain_moves_the_call_to_video_and_back asserts per-flow rewrites: becomes
"hold element asserted/destroyed, nominal tin stays 4, no demotion during the drain"; the kernel check carries the
tin behaviour; (c) the earlier approved test_m6 lease test change (lease branch).

## 5. Acceptance (additive)
Kernel proof first (poc.sh, guest): K1-K5 by CAKE per-tin counters, IPv4 and IPv6, atomic add/destroy/flush.
Per branch: repro tests fail before fix; one Codex implementation + at most one correction; unit suite 0 failures;
fresh review; guest kernel check; paired vs d62c403, N=6: policy H2 clean >= 5/6 and S2 (t_adapt not worse beyond base
range, recovery <= 30 s, changes_per_min <= 6, low-phase p99 not worse); lease H1 start_bad median <= 5, H7 6/6,
S1 S3 S6 no pass->fail. H6 and H1 clean are judged on the combined tree only.
Combined: unit; fresh review; kernel; H1-H7, S1 S2 S3 S6: AC1-AC4, AC6, AC8, AC9, B1, B4, B5; AC5, AC7 reported.

## 6. Tracked, not in these branches, MUST be resolved before final system acceptance
SAFE-RACE (finding 1, on main): watchdog flush and API/controller writes are not fenced; a write after the flush
survives in SAFE. dl_hold adds one writer; a post-flush assert can only lower download Voice to Video.
Also open: lease budget is per address; device-override vs flow-override precedence differs between kernel and
controller; a lease can boost an explicit BE/Bulk override; overrides.json persists across SAFE.
