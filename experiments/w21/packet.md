# W21 — M4 at 50→10 and 30→6 (HALO-Walk). Codex worker (sandboxed). Workspace: worktree impl/w21-m4 (from 6c947ea). Leave edits uncommitted.
Frozen criterion in analysis/analyze.py (do not edit): T_adapt ≤ 2 s every rep; keep 100→20/80→16 passing, recovery ≤ 30 s, ≤ 6 changes/min,
controller CPU ≤ 2 %, S1/S4/S6/S7 unchanged. Status: current estimator (57cc3d3, in this branch) scored 17/24 M4 passes in KVM
(~/halowalk/.orchestra/runs/vmlab/w15-floor-base); native host-kernel 50→10 passed 3/3 at 1.80–1.90 s
(~/halowalk/.orchestra/runs/impl/w19-hwrun/native-4217aa9-frozen-s2.txt). 30→6 localization (opt-in tin diagnostics, runs
~/halowalk/.orchestra/runs/vmlab/w15-tail-control and w15-tail-diag; memory log 2026-12-04) shows the VIDEO tin on LAN CAKE stays backlogged
after the modem FIFO empties: the call (moved to the drain/Video tin during the drain) waits behind other Video traffic. Rejected so far:
W06 4-step ramp, w15-floor-cand 32d4488 (13/24 and 6 unit failures), throughput f8cf1aa (latency guard).
Find the simplest change that removes the residual call delay at 30→6 and the 50→10 misses (e.g. keep the call in Voice during the drain
with a bounded Voice share, or give the drain tin a priority/bandwidth fix in the CAKE diffserv4 mapping), prove offline with existing
linksim/upstream tests and the real traces, and list guest jobs (S2 C3 ×6, S2X 30→6 and 50→10 ×6 each, 100→20/80→16 ×3, S1/S4/S6/S7 ×2,
CPU ×3, reps 901+). `python3 -m pytest tests_halo -q`. Write W21_REPORT.md. Do not edit analyze.py/stats_core.py/existing tests.
