# W20 — hybrid HALO arm fix + two MAJOR review findings (HALO-Walk). Codex worker (sandboxed; no root; orchestrator runs hardware).
Workspace: current dir = worktree branch impl/w20-hwfix (from 6c947ea = impl/w19-completeness). Write only here; leave edits uncommitted.
1. Hardware hybrid HALO arm failed (log ~/halowalk/.orchestra/runs/impl/w19-hwrun/all-live-6c947ea.Vi1DkhWR, report
   ~/halowalk/work/wt-w19-completeness/hw/results/20261204T060509.398466Z/HW_RUN_REPORT.md and hybrid/failure.json):
   `insert rule inet halo marks ... counter name w19_upload` → "No such file or directory" because the path-evidence counters are inserted
   into HALO's own (gated) chain before it exists. Simplest fix: put path evidence in its OWN test table (e.g. `inet halo_w19_path`, forward
   hook, priority just after HALO's mangle chain, counters only, never verdicts that change HALO), created/removed with the existing
   ownership/restore logic; keep the proof requirement (counters must increase during the HALO arm, plus CAKE tin counters on wlo1).
   Make the same change for the physical stage. Add a fake-runner test reproducing the original failure order.
2. MAJOR (independent review, analysis/submission-w17-v1/README.md line ~34): lease timing contract disagrees across kernel (TTL-1 s),
   API (grant + full TTL) and scorer. Make ONE documented contract consistent in source, API and scorer without weakening the M7 criterion
   (read analyze.py M7; do not edit analyze.py); tests.
3. MAJOR (same README ~35): CH-01.3 privacy trace text describes the superseded capture. Update the trace generator text to the current
   header-only capture (24/28/64-byte IPv4 NFLOG and 58-byte IPv6 AF_PACKET canary results in the KVM and native receipts) with sources.
`python3 -m pytest tests_halo -q` (report sandbox limits). Write W20_REPORT.md with the exact root command for the orchestrator's staged
hardware rerun. No acceptance-criteria changes; do not edit analyze.py/stats_core.py/existing tests.
