# W28 — close the re-audit's open items (HALO-Walk). Codex worker, sandboxed. Leave edits uncommitted. Final repair round.
Workspace ~/halowalk/work/wt-w22 (impl/w22-wifi at d17b63f). Re-audit: ~/halowalk/.orchestra/runs/impl/audit-final2/AUDIT_FINAL2.md
(read "Major findings" 1 and "Minor findings" 1-3). Rules: zero fabrication; no edits to analysis/analyze.py, analysis/stats_core.py,
pre-existing tests; never weaken assertions; no scenario-name branching in halo/.
1. Evaluator handoff (MAJOR): make the archive name independent of the submitting HEAD: build `dist/halo-evidence-submission.tar.zst`
   (keep the generator able to take an explicit name/rev), record its exact SHA-256 + size in docs/REPLAY.md, SUBMISSION_INDEX.md and a
   new `dist/README.md`-free pointer: `docs/evidence/ARCHIVE.sha256`. Make the default replay command in docs/REPLAY.md select THAT file
   and print OK for both outputs. State precisely that the byte-identical replay covers EVIDENCE.md + evidence.json. Add sanitized
   hardware scorer inputs for the two final campaigns (physical 20261206T081302.271358Z, hybrid 20261206T082959.527331Z, read from
   ~/halowalk/.orchestra/runs/hw/evidence/) so analysis.score_hw --w23 can rescore them from the archive: include per-trial run.json,
   download/upload JSON, counter/tc deltas, path.nft, host restore receipts; EXCLUDE usb-public-*.txt, venue-public-*.txt, any file with
   public IPs, MAC addresses of the phone if present (redact consistently, documenting the redaction), ssh material, passphrases. Verify
   by rescoring from the extracted archive in a temp dir and comparing with the committed W23_RESULTS.md (identical verdict lines and
   numbers); document the command. Build the archive (it was 126 MB; stay < 2 GB).
2. Lease scorer (NEW minor): in analysis/coverage_evidence.py also validate the configured kernel timeout recorded in both active-set
   snapshots (`timeout 15s` for a 16 s lease, i.e. max(1, ttl-1)) and score observed poll timing separately; add a regression test for a
   wrong installed timeout and for first-empty at 16.08 s after a 16 s grant (must fail). Re-check the 12 W17 + 2 final-w26 S4 receipts
   (all should still pass) and report.
3. Diagnostic switches: record effective HALO_HEUR_SIZE_ACTS and HALO_DEBUG_NO_CTPOLL values in the controller start event/telemetry
   (no behaviour change) + unit test; docs say scored historical runs did not record them (do not claim values).
4. Notices: narrow THIRD_PARTY_LICENSES.md / CREDENTIAL_AUDIT.md wording to what the scans establish; rerun the repository's credential
   pattern scan at the current revision and publish the scoped result (counts + scanner limits); for the legacy training CSV either
   complete a provenance manifest from repo history or exclude it from the distributed archive and say so.
Run `python3 -m pytest tests_halo -q`. Rebuild evidence + deck if any rendered content changes. Write W28_REPORT.md.
