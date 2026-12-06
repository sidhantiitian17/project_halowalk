# W15 — eliminate the post-reopen latency rebound (M4) — HALO-Walk, Case Study 3. Codex implementation worker.
Workspace: current dir = worktree on branch `impl/m4c` (from v3-final 6dc98f2). Write only here; leave edits uncommitted (Claude commits).
Target (unchanged, frozen in analysis/analyze.py — do not edit): T_adapt ≤ 2 s in EVERY rep at 50→10 and 30→6 (S2, S2X), keep
100→20 / 80→16 passing, recovery ≤ 30 s, ≤ 6 dl changes/min, controller CPU ≤ 2 %, S1/S4/S6/S7 unchanged, no false down-steps.
Measured (instrumented guest run, ~/halowalk/.orchestra/runs/vmlab/m4diag1/cb/results/raw, analysis/m4_decompose.py in
worktree ~/halowalk/work/wt-m4diag; summary ~/halowalk/.orchestra/runs/impl/w11-m4diag/m4diag1_profiles.csv): detection 0.29–0.34 s,
decision ≤ 0.10 s, enforcement ~1 ms, peak modem queue 123–253 KB, physical bound 0.41–0.50 s, T_adapt 2.4 s (50→10) / 2.3 s (30→6),
remainder dominated by a renewed CALL-DELAY EXCURSION AFTER THE SHAPER REOPENS (starts ≈1.32 s at 50→10, ≈1.49 s at 30→6). Earlier
attempts: W01 (kept) and W06 (4-step ramp, rejected: no gain). One 100→20 rep in m4diag1 took 7.1 s — investigate it (raw run dir
S2X/C3/r51x; find which) and fix if it is a controller defect.
Do: use the per-run timelines (ctl/events.jsonl, ctl/telemetry.csv, call.csv, modem_tc.jsonl with REAL queue occupancy now) to find
exactly what refills the queue at reopen (gateway CAKE backlog release vs TCP cwnd burst vs video→voice tin move vs settle level),
then implement the SIMPLEST change that removes the rebound (e.g. reopen only after the modem queue proxy has stayed clear, hold the
settle point below 0.9·c_est until delay is clean for a short window, or pace the final step by measured delivery). Prove offline with
the existing linksim/upstream-FIFO tests (tests_halo/test_m4_upstream.py etc.) AND list exact guest jobs: S2 C3 ×6, S2X 30→6/50→10
(via HALO_S2X_DOWN/LOW env, see scenarios/run.py) ×6 each, 100→20/80→16 ×3, S1/S4/S6 ×2, CPU C3 ×3, reps 701+.
Tests: `python3 -m pytest tests_halo -q` (report what your sandbox cannot run). Write W15_REPORT.md (root cause with numbers,
change, why simplest, guest jobs). No sudo/ip/tc/nft/netns. Do not edit analyze.py, stats_core.py, existing tests.
