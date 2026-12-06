# W26 — fix audit MAJOR findings 1 and 2 (HALO-Walk). Codex worker, sandboxed. Leave edits uncommitted.
Workspace ~/halowalk/work/wt-w22 (impl/w22-wifi at 7f52f19). Audit: ~/halowalk/.orchestra/runs/impl/audit-final/AUDIT_FINAL.md (read
"Major findings" 1 and 2). Rules: do not edit analysis/analyze.py, analysis/stats_core.py, or tests that existed before 2026-12-04; never
weaken assertions; no scenario-name branching in halo/; keep the accepted lease contract (API expires_at = granted_at + ttl, kernel
timeout max(1, ttl-1)).
1. analysis/coverage_evidence.py lease check (~line 77) assumes the API deadline tracks kernel expiry (`expires_at <= observed + 0.1`).
   Correct it to the published contract: PASS iff the kernel element is gone no later than the API deadline (observed_empty <=
   expires_at + small tolerance for sampling, document the tolerance) AND not earlier than the kernel timeout minus sampling tolerance,
   plus the existing bulk-floor condition. Recompute on the archived raw W17 receipts
   ~/halowalk/.orchestra/runs/vmlab/w17-cov/cb/results/raw/{S4,S4V6}/C3/r801..r806 and report the per-trial verdicts in W26_REPORT.md
   (audit expects 12/12 pass). Add a unit test with those exact numbers (16 s request, empty at 15.014-15.069 s).
2. Verifier / transaction (halo/ controller or txn module: find finish_txn, the shadow subprocess, the NEUTRAL/too_few_samples verdict):
   (a) give the shadow check a bounded deadline (configurable, default justified in code comment); on timeout kill it and treat as
   "insufficient evidence"; (b) distinguish insufficient evidence (too_few_samples, timeout, error) from a measured NEUTRAL; (c) on
   insufficient evidence do NOT promote the candidate to last-known-good: roll back to / retain the previous checkpoint and record the
   reason in the event log/dashboard event stream; measured NEUTRAL and IMPROVED may commit as before; REGRESSED rolls back as before.
   (d) the routine autorate path keeps its shielded direct-apply behaviour — state this in code comments and docs/ARCHITECTURE_V2.md.
   Update the regression test that currently expects commit on too_few_samples ONLY if it was added on/after 2026-12-04; if it is an
   older test, report the conflict instead of editing it. Add new tests: timeout -> no LKG promotion + rollback event; too_few_samples ->
   no promotion; measured neutral -> commit.
Verify: full `python3 -m pytest tests_halo -q` in the project venv (report any sandbox-only failures precisely). Write W26_REPORT.md with
the exact behaviour change and which scenario runs (S6, S4, S2) the orchestrator must re-run in the VM.
