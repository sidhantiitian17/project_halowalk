# W27 — remaining final-audit fixes + evidence rebuild (HALO-Walk). Codex worker, sandboxed. Leave edits uncommitted.
Workspace ~/halowalk/work/wt-w22 (impl/w22-wifi at 2827efd). Audit: ~/halowalk/.orchestra/runs/impl/audit-final/AUDIT_FINAL.md.
DONE already (do not redo): MAJOR 1-2 (W26 code + scorer), MAJOR 4 (M4 cohort labels), MAJOR 6 (legacy docs marked historical).
Zero fabrication; cite raw paths; keep evidence-class labels; do not edit analysis/analyze.py, analysis/stats_core.py, pre-existing tests.
1. MAJOR 3 replay: create a script `scripts/make_evidence_archive.sh` that builds `dist/halo-evidence-<rev>.tar.zst` (or .tar.gz if zstd
   absent) containing exactly the raw inputs build_evidence.py needs (raw VM exports for every run ID cited by the matrix/evidence, the
   preregistration inputs, requirements registry + registration log, docs/evidence/hardware), excluding secrets (.env, ssh keys, auth
   files, Wi-Fi passphrase files under .orchestra/runs/hw/wifi-passphrase-*) and phone/public-IP trace files (usb-public-*.txt,
   venue-public-*.txt), plus `SHA256SUMS` and a `MANIFEST.json` (path, size, sha256, evidence class). Write docs/REPLAY.md with the exact
   commands: extract -> run analysis/build_evidence.py against the archive -> compare digests with docs/evidence/DIGESTS.sha256 (generate
   it for the checked-in EVIDENCE.md/evidence.json produced by your rebuild). Do NOT run the archive build if it would exceed 2 GB; report
   the estimated size instead. Fix the CH-03 missing `W17_REPORT.md` citation (replace with an existing source or mark it missing
   explicitly in the rendered matrix, never filter it silently).
2. MAJOR 5: scope the starvation-prevention claim to admitted leases (CAKE host isolation + metered UDP leases + bulk floor in S4);
   state that authenticated device overrides have no TTL ceiling/quota and keep CN-04/EV-03 broader starvation PARTIAL in matrix + docs.
3. Minors: lease margin is nominal (granted_at sampled after acknowledgement; distinguish pre-W24 live receipts e.g. final-w22 S4 r941
   15 s interval from the W24 contract); disclose HALO_HEUR_SIZE_ACTS and HALO_DEBUG_NO_CTPOLL as diagnostic switches not set in scored
   runs (verify from run meta/env where recorded, else say "not recorded"); date historical README "Known gaps" claims (CPU target, NAT);
   current packet-observation wording instead of "96-byte capture"; link hardware failure/restoration notes (USB aborts, regdom "98"
   deviation, rtw89 STA+AP infeasibility) from docs/evidence/hardware/README.md using ~/halowalk/.orchestra/runs/impl/PLAN.md 12-06 entries.
4. Add W26 results (verifier contract change, user-approved; final-w26: S6 3/3 rollback detect 1.525-1.527 s SAFE 0.048-0.054 s, unit
   667 passed, S2 follow-up 2/3 -> 5/6 total, S4/S1) from ~/halowalk/.orchestra/runs/impl/final_w26_scores.txt and
   ~/halowalk/.orchestra/runs/vmlab/final-w26/ to evidence/README/LIMITATIONS; then rebuild evidence + deck (analysis/build_evidence.py,
   analysis/build_deck.py). Run `python3 -m pytest tests_halo -q`. Write W27_REPORT.md (every number + source).
