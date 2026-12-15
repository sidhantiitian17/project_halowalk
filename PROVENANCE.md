# Submission provenance

The implementation comes from the annotated Codebase tag `v4-submission`, which resolves to commit `f0749ea06d567d5335a787ddba547a3f2d8155bc`. The export used `git archive` and selected tracked paths. The export copied the six frozen directories byte for byte; later changes are listed under [Deviations](#deviations-from-v4-submission-f0749ea). Three upstream cake-autorate illustrations were added from the separate local upstream clone at `495038fd673a2146be08c2c4b76f77125c3c274b` to restore the vendored README’s image links. [File manifest](provenance/manifest.json)

The manifest identifies each shipped file by its repository-relative path, source path, source commit when applicable, and SHA-256. The workspace-relative prefix `halowalk/` locates campaign, memory and visualizer sources. `W29 consolidation` identifies original consolidation files. Retained reports and docs can differ from their source bytes because of redaction, citation relocation and historical labeling. The manifest hashes the packaged bytes. Its self-entry hashes the canonical JSON with that entry’s `sha256` field omitted, as described in the entry.

## Inclusion and exclusions

| Source | Decision |
| --- | --- |
| Codebase `api/`, `classifier/`, `dashboard/`, `enforcement/`, `estimator/`, `network/`, `policy_engine/`, `systemd/`, `testbed/`, `tests/`, `smoke/` | Excluded v1 runtime, deployment, fixtures and visual interface. The v2 dashboard is served directly by the HALO API. The legacy classifier model is omitted, so the frozen comparison test with an absent-model skip skips. The legacy CSV has no per-capture provenance. |
| Codebase `controller_daemon.py`, `demo_all.sh`, `reset_env.sh`, `start_all.sh`, `stop_all.sh`, `requirements.txt` and legacy `scripts/` | Excluded superseded launchers and dependencies. Retained the current demo, evidence and audit entry points and the legacy `scripts/run_full_demo.py` at the path read by a frozen source-inspection test. That legacy runner’s v1 dependencies are omitted. |
| Codebase `artifacts/`, `data/`, `lists/`, `logs/`, v1 `experiments/`, most `results/` and most v1 evidence docs | Excluded older packet captures, databases, run outputs, raw logs, figures, screenshots, duplicate artifacts and v1 experiment code. The marked historical requirement matrix is retained. Three fidelity JSONs and the synthetic classifier evaluation JSON and training summary remain for frozen analysis. Exact evidence replay reads earlier raw runs via the original tag. |
| Codebase `SUBMISSION_INDEX.md`, old `README.md`, `ps3.md` and superseded setup/demo/deployment guides | Replaced with the standalone index and setup, or represented by the historical docs and official source citation. Selected historical analysis, references and freeze checksum list remain. The older freeze list applies to its original revision. This manifest verifies the submitted bytes. |
| Visualizer build output, `node_modules`, cache directories and unreferenced audit screenshots | Excluded generated and scratch data. Kept source, assets, configs, HTML, README and package manifests. |
| Original workspace `work/`, root `analysis/`, orchestration scripts/config/instructions, tool caches and raw logs | Excluded worktree copies, scratch runs, vmlab runtime, usage logs and orchestration mechanics. Selected reports preserve campaign decisions, plus the three pinpointed upstream README illustrations. |
| Memory full source text, raw reports, snapshot blobs, environment dumps, dashboard, tool and log | Excluded duplicate evidence and raw runner records. Retained registry, research notes, meaningful designs and reviews, derived scores and the single pre-memory handoff. The evidence index maps historical record IDs to the source registry. |
| Workspace archives, editor installer, historical PPTX, duplicate feedback JSON and research prompt | Excluded historical binary bundles, installer, redundant transcript form and orchestration prompt. The presentation is the tagged offline HTML and its notes. |
| Official Case Study 3 PDF and full extraction | Omitted. No express restriction appeared in the extracted text. Redistribution permission for the full brief and media was unestablished. [Title and SHA-256](research/sources/README.md) |
| Credential files and scratch staging | Excluded. Secrets, `.orchestra/staging/` and G1–G4 were outside review scope. Runtime environment examples are fictitious. |
| `dist/` Release archive, raw KVM and raw hardware trials | External Release artifact. The W28 file and member checksums are pinned. Any archived run unavailable in the Release asset remains an original-workspace reference. [Archive checksum](docs/evidence/ARCHIVE.sha256) · [Replay inputs](docs/setup/REPLAY.md) |

## Deviations from `v4-submission` (`f0749ea`)

The frozen analysis (`analysis/analyze.py`, `analysis/stats_core.py`) is byte-identical to the tag.

The HALO product code (`halo/`) was refined after the registered runs. `halo/api.py`, `classifier.py`, `controller.py`,
`csrc/sentinel.c`, `dashboard_metrics.py`, `enforcer.py`, `estimator.py`, `gen.py`, `owner.py` and `policy.py` differ from
the tag, and `halo/dashboard.html` was replaced by the `ui/` build served from `halo/ui_dist/`. The registered results
come from the tagged code; results on the current code are reported separately in
[FINAL_REPORT §6A](FINAL_REPORT.md#6a-results-on-the-final-code-post-registration). The manifest marks these files
`modified_after_export`.

These files also differ, each change approved by the project owner on 2026-12-06 to remove personal details:

| File | Change | Reason |
| --- | --- | --- |
| `hw/wifi_ap.py` | `VENUE` read from `HALO_VENUE_SSID` (empty when unset; the uplink probe then fails closed) instead of a hard-coded SSID | remove a personal network detail |
| `hw/run.py` | Termux SSH user read from `HALO_PHONE_USER` (dry runs print `<HALO_PHONE_USER>`; real runs raise if unset) instead of a hard-coded account | remove a personal account name |
| `tests_halo/test_hw.py` | the W22 dry-run test passes fictitious `HALO_PHONE_USER`/`HALO_VENUE_SSID` and asserts the placeholder user | follows the two changes above |
| `tests_halo/test_repo_hygiene.py` | exempts only structurally valid npm SRI digests (`"integrity": "sha256/384/512-<exact-length base64>"`) inside `package-lock.json`; adds regression tests that a secret elsewhere in a lockfile, a wrong-length disguised digest, and the same digest outside a lockfile are still reported | the visualizer lockfile (never in the scanned tag) produced 384 false positives; credential detection is otherwise unchanged |
| `.env.example` | adds fictitious `HALO_VENUE_SSID=Example-Venue-5G`, `HALO_PHONE_USER=u0_a000` | documents the new variables |
| `docs/setup/SETUP.md` | hardware commands pass the two variables | documents the new variables |
| `tests_halo/test_hw_w23.py` | the tether-churn fixture's real carrier IPv6 prefix replaced by the documentation prefix `2001:db8:2441:3234::/64`; an autouse fixture supplies a fictitious venue SSID | remove public network addresses; the test logic is prefix-independent |
| `analysis/evidence_trace.py`, `analysis/plans/documented_audit.json` | the license-audit path is `docs/audits/LICENSE_AUDIT.md` (the root stub was removed) | the replay uses the frozen-inputs copy, so the evidence digests are unchanged |
| `research/design.md`, `research/requirements/requirements.json` | the earlier deck's file name (`.pptx`, not shipped) is written as plain text | the file name tripped the entropy scanner; requirement wording and IDs are unchanged |

Measured results in the evidence were produced by the tagged harness; the changes above do not alter harness behaviour once the
variables are set to the values used on the bench.

## Release assets

| Asset | Content | Checksum |
| --- | --- | --- |
| `halo-evidence-submission.tar.zst` | W28 evidence archive (raw VM exports, registration inputs, requirement registry, sanitized hardware inputs), unchanged | [ARCHIVE.sha256](docs/evidence/ARCHIVE.sha256) |
| `halo-frozen-inputs-f0749ea.tar.zst` | deterministic `git archive` of the `v4-submission` paths the report replay reads, with these redacted files overlaid: `hw/run.py`, `hw/wifi_ap.py`, `tests_halo/test_hw.py`, `tests_halo/test_hw_w23.py`, `tests_halo/test_repo_hygiene.py`, `.env.example` (as above) and `docs/SETUP.md` (Termux account name replaced by `$HALO_PHONE_USER`). Rebuilding the evidence from it reproduces `EVIDENCE.md` and `evidence.json` byte for byte. | [FROZEN_INPUTS.sha256](docs/evidence/FROZEN_INPUTS.sha256) |

## Redactions

Counts are substitutions in copied text, before citation relocation. The manifest records substitutions by file.

| Class | Substitutions |
| --- | ---: |
| Email addresses | 2 |
| Home paths | 107 |
| Local username / personal workspace handle | 2 |
| MAC addresses / literal MAC examples | 14 |
| MAC-derived interface names | 1 |
| Phone model identifying a person | 0 |
| Private venue/device addresses | 15 |
| Public subscriber IP addresses | 0 |
| SSH file references | 6 |
| Termux user | 6 |
| Venue SSID | 4 |

Private rig addresses and generic hardware descriptions remain where needed to interpret test topology. The reports retain common infrastructure probe addresses, such as the resolver used in hardware measurements. The requested public subscriber ranges had zero matches in the selected text.

The frozen files still contain a venue SSID in `hw/wifi_ap.py:31` and the Termux account identifier in `hw/run.py:70` and `tests_halo/test_hw.py:1187`. The SSID is in the frozen Wi-Fi guard, and the account name appears in historical hardware usage text and the matching test. These were recorded separately from substitutions to preserve the required frozen bytes. The retained MAC fixtures and upstream author credits also remain byte-identical. The frozen files contain alternate local home path examples in `analysis/analyze.py` and `scenarios/batch.sh`.

## Test-suite history

The README and FINAL_REPORT give only the current unit-suite result. Earlier recorded runs, oldest first:

| Run | Revision | Result |
| --- | --- | --- |
| W24 integrated KVM guest | `7836872` | 649 passed, 2 xfailed ([log](docs/evidence/hardware/final-w24u-unit.txt)) |
| `v4-submission` host re-run (2026-12-07) | `f0749ea` | 661 passed, 17 skipped, 1 xfailed ([log](docs/evidence/polish/v4-unit-host.txt)) |
| W26 KVM guest | `a124901` | 667 passed, 2 xfailed ([W27](experiments/w27/W27_REPORT.md)) |
| fix-w34 KVM guest | `adaa3f1` | 740 passed ([post-hoc runs](experiments/vm-post-hoc/README.md)) |
| Host run, intent-layer work | — | 875 passed, 1 skipped, 1 xfailed |
| Host run at the post-hoc merge (2026-12-07) | `340bf57` | 880 passed, 1 skipped, 1 xfailed |
| Coverage run | — | 1028 passed, 1 skipped, 1 xfailed ([coverage](docs/evidence/coverage/README.md)) |
| Fresh clone (2026-12-08) | `313ffd4` | 1078 passed, 1 skipped, 1 xfailed |
| Host run (2026-12-15) | `9116684` | 1176 passed, 1 skipped, 1 xfailed |
| Host run after removing the legacy-model test and fixing the F5 rollback report (2026-12-15) | working tree | 1177 passed |
| Host run after removing the v1 demo-runner hygiene test (2026-12-15) | working tree | 1176 passed |

The suite grew as features and regression tests were added; no earlier run is a measurement of the current tree.

## Path redaction (2026-12-15)

`docs/evidence/{g4-correction,g5-starvation,g6-stability}/score.json` and `docs/evidence/live-gateway-20261212/gateway.log`
had the local home directory replaced by `$HOME/` in recorded run paths. Values and results are unchanged; none of these
files is covered by `docs/evidence/DIGESTS.sha256`.
