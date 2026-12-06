# W17 — close the PARTIAL mandatory requirements with implementation + runnable evidence — HALO-Walk, Case Study 3. Codex worker.
Workspace: current dir = worktree `impl/cov` (from v3-final). Write only here; leave edits uncommitted. Source of truth: the official
PDF records in ~/halowalk/analysis/requirements.json. Current statuses + one-line gaps: ~/halowalk/.orchestra/runs/impl/w17-cov/
partial_and_documented.txt (25 PARTIAL, 37 DOCUMENTED mandatory). Evidence builder: analysis/build_evidence.py + analysis/evidence_trace.py.
Do NOT touch halo/estimator.py or the rate logic in halo/controller.py (another worker owns them). Keep everything simple.
1. CN-10.2: emit an automatic-rollback event (detected, rolled back, restored, verified SAFE/previous state, timings) into the event log
   the dashboard/`/v1/metrics` exposes, and make S6 capture `/v1/metrics` events during the run; evidence rule checks it.
2. Gaps that need NEW RUNS rather than code — add scenarios/variants + scoring + evidence rules (no threshold tuning after data):
   CH-02.2 lease vs no-lease control (S4 variant without lease, paired); CN-03.2 IPv6 lease + override (S4/S5 over IPv6);
   CN-05/05.2 S5 override latency in the current code; CH-01.4 full M5 panel EST10/20/50/100; CH-05/05.1/05.2 M9 live AI gate C4 vs C3
   on its three registered scenarios (read analyze.py M9); CH-01/CH-01.7 per-application improvement check of routine adaptation
   (define from existing per-class metrics vs C1 in S9/S1/S3, pre-declared in a plans JSON); CN-04/04.2, CN-10/10.1 extra injected
   failure cases if cheap (e.g. tc failure, nft failure → SAFE, already in tests? reuse).
3. Gaps needing AUDITS (scripts + generated docs): CN-09/09.1 repository + full git-history credential scan (stdlib regex scanner,
   documented patterns, report in docs/); CH-01.3 confirm header-only capture (NFLOG snaplen / sentinel copy length) and document;
   CN-07 one-command reproduction script that rebuilds the evidence from raw runs and compares digests.
4. Audit the 37 DOCUMENTED records: for each, decide whether the PDF requires implementation/evidence (then add it or mark the gap
   explicitly) or documentation is the correct form; record the decision per record in analysis/plans/documented_audit.json and
   make evidence_trace.py use it. No status inflation.
5. Output `scenarios/cov_guest.jobs` (all new guest runs, reps 801+, with C1/C3 controls where comparisons are claimed).
Tests: `python3 -m pytest tests_halo -q`. Write W17_REPORT.md mapping each record → change → evidence/job. No sudo/ip/tc/nft/netns.
Do not edit analyze.py, stats_core.py, existing tests.
