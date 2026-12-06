# Codex gpt-6.2-sol, ephemeral read-only, static design review of experiments/s4_split/DESIGN.md. No execution. VERDICT reject.
1. **Critical · [SAFE, L1, X5](../experiments/s4_split/DESIGN.md)**  
   **Sequence.** A lease POST passes reconciliation, the watchdog flushes the sets, and the POST installs a grant after the flush. An override write or a stale controller commit can similarly repopulate a map. The watchdog has already returned, so enforcement persists in SAFE. Flushing maps also leaves existing Halo conntrack marks behind.  
   **Change.** Make SAFE a watchdog-owned, kernel-enforced write fence. Atomically enter a new generation, disable marking and lease enforcement, and flush the maps and sets. Clear Halo-owned conntrack mark bits and verify cleanup. Fence every writer, including rollback, against that generation. Reopen writes only after restart initialization succeeds.

2. **High · [P1, P2, P6, K1, K2, L6, X1–X2 · R1/R2](../experiments/s4_split/DESIGN.md)**  
   **Sequence.** During HOLD, a device override writes Voice. The next controller wake protects known flows with `0x203`, but a new or untracked flow still gets Voice from the device map. A lease can also promote eligible default-marked traffic to Voice during HOLD. Canonicalizing a request does nothing for an existing noncanonical row, and K1 still permits a device map to overwrite `0x202` while the controller is using stale override state.  
   **Change.** Make HOLD and override precedence part of the synchronous dataplane decision for every packet. Commit override changes and placement against one shared generation, and canonicalize legacy keys on read or migration. Preserve explicit provenance through lease evaluation so Bulk and Best Effort overrides also survive. A controller wake can refresh policy state, but it cannot enforce the HOLD boundary.

3. **High · [L1–L3 · R5/R6](../experiments/s4_split/DESIGN.md)**  
   **Sequence.** Renewal commits in nftables, the registry write fails or the API dies, and the old row still appears active because its MAC survived. The kernel can now enforce a different address set or deadline. If undo and revoke both fail, `rollback_failed` reports an error while the new grant remains. A relative timeout of `int(ttl) - 1` can also overrun the accepted deadline if insertion is delayed by more than its margin.  
   **Change.** Give each grant a recoverable identity covering its generation, addresses, and deadline. Reconcile the full applied grant and retain transaction state across crashes. Derive kernel timeouts from a fixed deadline with a bounded commit window, including on restore. Verify revocation after failed undo and use the independent SAFE path if enforcement cannot be verified.

4. **High · [Placement transitions and acceptance](../experiments/s4_split/DESIGN.md)**  
   **Sequence.** The controller commits HOLD marks, then a shaper update fails or partially applies. The design has no transition for recovering the verified mark/rate pair. In the opposite direction, the estimator leaves DRAIN and placement uses a rate that has yet to pass read-back, restoring Voice against the still-low actual rate. Three retries and a relative-to-baseline acceptance check can both pass without establishing the 2 s bound.  
   **Change.** Specify a pending transition with a last verified mark/rate pair, bounded operations and retries, read-back before publishing the new rate, and verified rollback or SAFE on failure. Keep HOLD through any pending cut or refinement and use the verified rate for exit. Apply the same protocol when disabling autorate. Measure the absolute 2 s adaptation deadline separately from the existing 3 s cap grace.

5. **High · [L4–L5 · R4](../experiments/s4_split/DESIGN.md)**  
   **Sequence.** Two owners have legacy rows under one MAC. One row expires or its owner deletes it. Retaining `intent_mac` preserves the device-wide uplink grant, while the remaining downlink addresses may have different lifetimes. A single MAC element cannot encode two independent owners and deadlines. Even same-owner union is ambiguous if an expired row is filtered out before collecting the addresses to remove.  
   **Change.** Normalize same-owner duplicates into one grant with one verified deadline across the MAC and address elements. Revoke a mixed-owner grant as a unit and require fresh admission under the ownership rules. Compute cleanup from the previously enforced address set, including addresses absent from the active registry view.

6. **High · [P3–P5, HOLD transitions · R3](../experiments/s4_split/DESIGN.md)**  
   **Sequence.** DL exceeds its budget for 2.9 s, goes unjudged during DRAIN, and comes back over budget while UL has only just crossed its limit. A shared or retained timer can demote immediately without 3 s of continuous judged overshoot in either direction. Conversely, measuring only currently promoted load lets demotion create its own apparent room for restoration. A flow can also expire or be replaced between snapshot and commit.  
   **Change.** Track continuous overshoot separately per direction. Reset DL evidence when DL becomes unjudged and keep UL judgment running. Test restoration against projected load after admission, including for HOLD exit. Revalidate flow identity and liveness at commit, and remove stale kernel entries when flows leave the table.

7. **High · [HOLD_SETTLED and P3](../experiments/s4_split/DESIGN.md)**  
   **Sequence.** At a verified 10 Mbit/s shaped DL rate, 4.8 Mbit/s of controller-promoted Video passes the cap. Another 1 Mbit/s already mapped to Video takes the tin above its 5 Mbit/s threshold. CAKE changes scheduling priority at that threshold, and the tin can still use spare capacity. An explicit flow already at Video also has no further demotion available under P3.  
   **Change.** Keep 50% as the Video priority threshold and use it as an admission budget for **aggregate** Video demand, on CAKE’s byte-accounting basis and with the existing headroom. Charge fixed occupants first and demote automatic traffic when the remaining budget is exhausted. Report overload if fixed occupants alone exceed the budget. Apply the same accounting to the Voice return check. [Linux CAKE implementation](https://linux.googlesource.com/linux/kernel/git/torvalds/linux/%2B/6ec91df8aff77e2e8fe3179c1f3fc15b43a40ba3/net/sched/sch_cake.c)

8. **High · [Branch ownership and standalone acceptance](../experiments/s4_split/DESIGN.md)**  
   **Sequence.** On `s4-lease`, canonicalization can make the controller recognize an override, but the branch lacks K1/K2 and an eligible lease can still overwrite Video. Its downlink meters are keyed by address, so a device with multiple addresses can consume multiple budgets despite K3. On `s4-h6-policy`, main’s lease rules can still grant Voice to non-UDP or otherwise ineligible traffic with an unprotected mark, bypassing HOLD placement and cap accounting. The proposed acceptance gates allow both branch-local failures.  
   **Change.** Put the shared marking, lease eligibility, per-device metering, override, and SAFE contract on a common prerequisite, or carry the needed portions in both branches. Gate each branch on its effective packet behavior with the other feature unchanged.

VERDICT: reject

## Supervisor triage (by reading source; nothing reproduced by test)
| # | Finding | Triage |
|---|---|---|
| 1 | SAFE flush races other writers | Race real, pre-existing on main, outside R1-R6. Stale ct mark part not applicable: forward chain recomputes marks per packet; no ct mark consumer in halo/ (IFB mode not implemented). Separate task. |
| 2 | HOLD not enforced for overrides, leases, new flows | Accept. Fix in dataplane (amendment A1). |
| 3 | mac-only reconciliation, undo+revoke failure, deadline | Partly accept (A6). Crash journal rejected: kernel timeouts bound the state. |
| 4 | placement/rate failure transitions | Candidate already enters SAFE on set_rate failure; add to table (A7). Rate read-back per cut is out of scope. |
| 5 | mixed-owner rows on one MAC | Accept (A5). Revoking the whole mac would let one principal revoke another. |
| 6 | shared overshoot timer across directions | Accept (A3). Restore is already tested with the flow's own load included. |
| 7 | 50 % settled cap ignores unpromoted Video | Partly (A4): record as limit; CAKE threshold lowers priority, not a hard limit. Demoting calls for TV load rejected. |
| 8 | branches broken standalone | Accept (A2). Per-address lease meters: pre-existing, recorded. |
