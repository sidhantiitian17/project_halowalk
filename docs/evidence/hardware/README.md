# Validation archive and provenance

The paths below are relative to the original `~/halowalk` workspace. The checked-in reports and
score extracts preserve the observed values. Local paths and identifiers may be redacted. Coordinates for raw outputs use the original campaign layout.
The evaluator archive includes sanitized copies and the scorer inputs for the two final W23
campaigns. [Hardware rescoring instructions](../../setup/REPLAY.md#rescore-the-final-hardware-campaigns)

| Result class | Local artifact | Original path |
| --- | --- | --- |
| physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether) | [Physical trial report](20261206T081302.271358Z/W23_RESULTS.md), [summary](w23_physical_summary.txt) | `.orchestra/runs/hw/evidence/20261206T081302.271358Z/W23_RESULTS.md`, `.orchestra/runs/hw/w23_physical_summary.txt` |
| hybrid (physical phone over venue Wi-Fi, emulated WAN) | [Hybrid trial report](20261206T082959.527331Z/W23_RESULTS.md), [summary](w23_hybrid_summary.txt) | `.orchestra/runs/hw/evidence/20261206T082959.527331Z/W23_RESULTS.md`, `.orchestra/runs/hw/w23_hybrid_summary.txt` |
| native (host kernel netns) | [Frozen S2 score](native-4217aa9-frozen-s2.txt) | `.orchestra/runs/impl/w19-hwrun/native-4217aa9-frozen-s2.txt`; the earlier campaign count is in `work/wt-w19-completeness/hw/results/20261204T060509.398466Z/HW_RUN_REPORT.md` |
| emulation (disposable KVM guest) | [Scenario scores](final_w22_scores.txt), [unit log](final-w24u-unit.txt), [rejected W21 score](w21_score_s2.txt) | `.orchestra/runs/impl/final_w22_scores.txt`, `.orchestra/runs/vmlab/final-w24u/out/unit.log`, `.orchestra/runs/impl/w21_score_s2.txt` |

The December 6 entries in `.orchestra/runs/impl/PLAN.md` record the final hybrid outer-snapshot verification and nested checkpoint defect, the final-w22 S2 result and scenario revision, the integrated-head unit revision, the W21 baseline, and the radio concurrency investigation. [Claim-by-claim source ledger](../../../experiments/w25/W25_REPORT.md)

## Failed experiments

All attempts below are **hybrid (physical phone over venue Wi-Fi, emulated WAN)** with stage verdict INCOMPLETE. Their original run directories are under `work/wt-w22/hw/results/`. The run ending in `082128.686073Z` was also archived under `.orchestra/runs/hw/evidence/`. The explanations are recorded in `.orchestra/runs/impl/PLAN.md`.

| Attempt | Verified | Recorded failure |
| --- | --- | --- |
| [20261206T072741.794899Z](20261206T072741.794899Z/W23_RESULTS.md) | 0/9 | HALO mark-table ownership check failed, and module unload order prevented stage restore verification. |
| [20261206T073540.170688Z](20261206T073540.170688Z/W23_RESULTS.md) | 4/9 | USB tether was enabled mid-run, changing the host snapshot. |
| [20261206T082128.686073Z](20261206T082128.686073Z/W23_RESULTS.md) | 9/9 | Final module unload reported modules in use. A later restore verified the outer host snapshot. |

## USB aborts, radio deviation and restoration

See the [December 6 failure and restoration notes](FAILURE_RESTORATION.md) for the USB path-check
aborts, the regulatory-domain `98` deviation, and concurrent STA/AP failures on RTL8852AE with `rtw89`.

## W26 guest follow-up

**emulation (disposable KVM guest)** on `a124901`. The [original score extract](final_w26_scores.txt)
preserves an intermediate S6 scorer invocation error followed by the corrected S6 scores. The raw
run paths, per-repetition results, guest unit count and verifier approval provenance are in the
[W27 source ledger](../../../experiments/w27/W27_REPORT.md#final-w26-guest-follow-up).
