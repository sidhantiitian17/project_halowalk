# S4 round 4 (user-approved repair): one tin decision + lease consistency. FROZEN 2026-11-29 before repro tests

Acceptance for the VM matrix is unchanged (DESIGN.md B1-B5, AC1-AC9, AC5/AC7 reported, no exceptions approved).

## One decision function (halo/policy.py, pure over the flow dicts) - the only place a promoted flow's tin is chosen
Inputs: classifier/override tin, explicit flag, behaviour demotion, uplink/downlink rate, promotion time, shaped uplink
and downlink rates, drain flag, now. State kept per flow: capdem, over_since, rt_video. Precedence:
1. Non-interactive result (tin != 4): unchanged.
2. Promoted-load cap, per direction, counting every promoted flow in Voice OR Video: downlink <= 25 % of shaped dl
   (unchanged), uplink <= 50 % of shaped ul (new; = Video tin share). 25 % is not usable on uplink: the confirmed H6 call
   (1.04) exceeds 25 % of 3.8 (0.95) and would be demoted. Order: explicit overrides first, then oldest promotion.
   Sustained overshoot for VOICE_CAP_GRACE_S demotes; fits again -> restored; no demotion while draining. Unknown shaped
   rate -> that direction is not judged.
3. Cap result: automatic flow -> Best Effort (unchanged). Explicit Voice override -> never Best Effort, at worst Video.
4. Drain: every still-promoted flow -> Video. Drain is a controller flag set/cleared by the rate loop whether or not any
   flow moved at that instant.
5. Otherwise uplink fit (split_voice, 0.85/0.65): automatic flows -> Voice or Video. Explicit overrides stay Voice and
   their uplink counts first. Fit state persists across drain.
The drain start/end functions and classify() all obtain tins from this function; mark writes and the drain transition
must not interleave (one lock), so a stale Voice mark cannot be written after a drain has started.

## Leases (halo/api.py, halo/enforcer.py)
- Create and renew are refused (409, kernel untouched) if a resolved address is held by another active lease. Delete and
  renew never remove an address another active lease holds.
- Kernel and registry agree after every request: if the registry write fails, the kernel change is undone (create: remove;
  renew: previous addresses with the remaining TTL) and the request fails; if undo also fails the error says so.
- Ownership: optional HALO_API_TOKENS="name:token,..." binds each token to a principal; then create/renew/delete require
  owner == principal (403). Single HALO_API_TOKEN keeps today's behaviour: owner is a label, not an identity.
  That limit is documented, not claimed as fixed.

## Pre-existing behaviour on base d62c403 (recorded, not caused by this candidate)
Downlink-only cap (finding 1), cap/drain applied to overrides (finding 3).
## Out of scope here, tracked separately
Sentinel probe-up test failure; H5 controller oscillation; AC7.
