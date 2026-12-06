# W18b — make the hardware campaign crash-safe (HALO-Walk). Codex worker, sandboxed (no root; orchestrator runs root stages).
Workspace: worktree ~/halowalk/work/wt-hw (branch impl/hw; your W18 tooling + orchestrator fixes in hw/state.py: stateless nft
compare, diag-module allowlist, DAD normalisation, tc JSON fallback — keep them). Leave edits uncommitted.
Live evidence (read-only): ~/halowalk/.orchestra/runs/hw/run_all_smoke{1..5}.log and results under hw/results/2026120*.
DEFECT: in run 4 the hybrid STATIC arm crashed (tc -j class JSON error, now handled) and its CAKE root on wlo1 was LEFT INSTALLED:
the run's final restore only verified per-stage snapshots ("restored and verified against .../hybrid/off/host/before"), never
removing what the crashed arm added; run 5 then refused to start ("wlo1 must have a plain noqueue root"). The orchestrator removed it.
FIX (simple, robust): (1) every arm/stage installs a trap that removes exactly what it added (qdiscs on wlo1/eno1/veth, ifb, nft halo
tables, netns, veth, sysctls) even on exception/signal; (2) run_all ALWAYS ends (trap EXIT) with a restore + verification against the
FIRST pre-campaign snapshot (results/<ts>/host/before), regardless of stage outcome, and prints CLEAN/DIFF; (3) preflight: if wlo1/eno1
carry a HALO-owned qdisc (cake/htb/netem installed by these scripts — identify by the scripts' own marker file or handle), remove it and
re-verify before starting, otherwise refuse; (4) any stage failure is recorded (failed experiment preserved) and the campaign continues
with the next stage after restore (do not abort the whole campaign). Unit tests with fake runners for: crash mid-arm → cleanup runs;
final restore uses the first snapshot. `python3 -m pytest tests_halo -q -k hw` + bash -n. Write W18b_REPORT.md. No root, no network changes.
