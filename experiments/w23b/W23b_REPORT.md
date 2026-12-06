# W23b hybrid repair

## Findings and changes

- The HALO trial restore diff shows handle 9 for an empty `table inet halo {}`. The existing marker was a named counter. The `create table` block committed the table without its contents because nftables expands nested table contents for `CMD_ADD` only. The HALO batch now uses standalone `create table` and `add counter` commands followed by the regular table block. The commands run in one transaction. [nftables table-expansion patch](https://lkml.iu.edu/2309.1/03644.html)
- The runner journals the handle from `nft -e -a` before checking `nft -j -a list table inet halo`. The JSON lists the table and its named counter as separate entries in `nftables`. Successful setup and normal rollback require the named counter and the matching table handle. If verification fails during setup, rollback can delete the table by the echoed handle after confirming that the current table has that exact handle. A fake runner covers the empty-table JSON, the named-counter JSON, and refusal to delete a replacement table. [nftables table event formatter](https://sources.debian.org/src/nftables/1.1.3-1/src/monitor.c/)
- The stage restore diff records `nf_nat` held by `nft_nat`, which was missing from the test-module allowlist. Restoration now includes `nft_nat` and orders removals using the holder field in `/proc/modules`. It removes only allowlisted modules absent from the checkpoint baseline. A regression test puts `nf_nat` first in the input and checks that its holders leave first.
- The W23 scorer evaluates trial artifacts even when stage checks fail. On the captured run, OFF r01 and STATIC r01 each show their upload and download measurements with `stage unverified`. HALO r01 remains incomplete because its step evidence is missing. The stage and campaign remain **INCOMPLETE**, and the recorded trial labels are preserved.

## Verification

- `python3 -m pytest tests_halo -q -k hw` passed with 99 tests and 538 deselected using the existing `Codebase/.venv` on `PATH`. The system Python could not collect the suite because it lacks project dependencies.
- `bash hw/run_venue_hybrid.sh --dry-run` exited 0 and emitted the new echo command for all three HALO repetitions.
- `python3 -m analysis.score_hw --w23 hw/results/20261206T072741.794899Z` produced four measured rows across 2 of 9 trials and exited 1 for the incomplete campaign.

The installed package is nftables 1.0.9 and the host kernel is 7.0.0-44-generic. The sandbox denies netlink access. Live nftables creation and deletion, module unload, and the phone round trip require orchestrator verification. This implementation has had no independent review. The edits are uncommitted.
