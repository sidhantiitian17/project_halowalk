I’ll review the delta against the seven findings and check whether the renewal batch is compatible with the stated nftables version.
**Resolved:** #1 within a single API process, #2, #4, and #6 for realtime detector state. The lock serializes lease mutations within the process. Renewal submits one atomic batch and returns 503 on failure before saving. Explicit overrides bypass the demotion clamp and clear the realtime detector’s accumulated state. The stated versions support `destroy element`. [nftables 1.0.9 manual](https://manpages.ubuntu.com/manpages/noble/man8/nftables.8.html) · [Linux 6.8 implementation](https://raw.githubusercontent.com/torvalds/linux/v6.8/net/netfilter/nf_tables_api.c)

**Partially resolved:**

- **#7:** Fast polling follows evidence already in progress. A stable promoted flow that starts degrading, or an older unpromoted flow that starts qualifying, still waits for a guard poll to register the first changed window.
- **#10:** The dump now exposes the detector’s reason after realtime demotion. The separate `demoted` Voice-to-tin-2 path still supplies no reason of its own.

**#9 is resolved, with a new ownership bug.** Renewal refreshes the address list and removes stale entries, but the nft sets are keyed by IP. If an old address has been reassigned and is now covered by another active lease, renewing the original lease deletes the other lease’s IP entry while its registry record remains active.