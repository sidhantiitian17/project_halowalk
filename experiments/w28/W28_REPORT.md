# W28 final re-audit closeout

## Evaluator handoff

The [submission archive](../../docs/setup/REPLAY.md) is 126,080,368 bytes.
Its SHA-256 is `5df04f9d5c6260b40c1bf8cd9d36160cafca3f2f11178a1a98f3f3f2a625fd15`.
The [archive checksum](../../docs/evidence/ARCHIVE.sha256) and submission index (`SUBMISSION_INDEX.md`)
pin that file. The generator defaults to the stable submission basename and accepts a custom name
or revision label. The file is the evaluator attachment for the submission checkout.

The [default replay](../../docs/setup/REPLAY.md) verified the archive checksum and all member checksums.
The rebuild printed `EVIDENCE.md: OK` and `evidence.json: OK`. These two files are the scope of
byte-identical replay. The evidence and deck builders both ran. The deck outputs were byte-identical
to their checked-in versions.

All 14,064 payload files matched the manifest paths and sizes. A separate scan of the extracted
payload found zero public IPv4 or IPv6 literals and zero credential pattern matches. The
321 files under `hardware-w23/` include scorer inputs and address-redaction receipts for the
final W23 campaigns.

The extracted archive contains the trial metadata, measurements, path rules, counters, CAKE tin
deltas, hybrid capacity step receipts and host restore receipts for both final hardware campaigns.
The two public endpoints use documentation addresses, and MAC addresses and MAC-derived interface
names use consistent locally administered aliases. See the [hardware comparison command](../../docs/setup/REPLAY.md#rescore-the-final-hardware-campaigns)
for the exact normalization used to compare labels and original filesystem paths.

| W23 campaign | Verified trials | Scorer exit | Campaign evidence |
| --- | ---: | ---: | --- |
| Physical `20261206T081302.271358Z` | 9/9 | 0 | COMPLETE |
| Hybrid `20261206T082959.527331Z` | 9/9 | 1 | INCOMPLETE |

Both normalized reports matched the checked-in `W23_RESULTS.md` files in full, including all verdicts,
measurement rows and the physical USB total of **327,213,623 bytes**. The hybrid inner checkpoint
retains its module-unload failures and the outer restore receipt is clean.
[Physical report](../../docs/evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md) ·
[Hybrid report](../../docs/evidence/hardware/20261206T082959.527331Z/W23_RESULTS.md)

## Lease receipts and controller telemetry

The coverage scorer independently checks the configured timeout on the matching MAC and IP
elements and the observed first-empty poll. For a 16 s grant both active elements must show
a 15 s timeout. The poll must be after controller kill and at or before the published deadline.
Regressions cover an incorrect timeout in either snapshot, a missing element timeout and an
empty poll at 16.08 s.

| Guest receipts rescored | Pass | First-empty poll after harness grant |
| --- | ---: | --- |
| W17 S4 IPv4, r801–r806 | 6/6 | 15.014–15.063 s |
| W17 S4V6, r801–r806 | 6/6 | 15.020–15.069 s |
| final-w26 S4, r964–r965 | 2/2 | 15.035–15.054 s |

All 14 receipts meet the admission, configured timeout, kernel expiry and bulk-floor checks.
The controller's `start` event now records the effective Boolean values of
`HALO_HEUR_SIZE_ACTS` and `HALO_DEBUG_NO_CTPOLL`. The scored historical runs did not record
those values. [Architecture](../../docs/ARCHITECTURE_V2.md) · [Regression tests](../../tests_halo/test_w28_audit.py)

## Notices and verification

The [credential audit](../../docs/audits/CREDENTIAL_AUDIT.md) reports the rerun at base HEAD `d17b63f` with
the W28 worktree edits present. The patterns found zero candidates across 3,409 worktree files,
101 locally available commits and 2,462 distinct Git objects within the documented scope.
The third-party notices (`THIRD_PARTY_LICENSES.md`) describe the available
inventory and provenance. The archive excludes the legacy `classifier/training_data.csv` because
its per-capture provenance is undocumented.

The focused audit, coverage, evidence, deck and hardware test selection passed **157 tests**.
The requested full `python3 -m pytest tests_halo -q` run used the existing Codebase virtual
environment. The sandbox denied `SO_ATTACH_FILTER` and IPv4 datagram operations, and the run
timed out after a TestClient stall. W27 records the same blockers on its baseline.
A wider run excluding the stalled TestClient groups and known kernel-blocked tests reached its
summary with **525 passed, 16 skipped, 19 deselected and 1 xfailed**. Three further failures came
from denied IPv4 sockets in the override client and prober tests.
