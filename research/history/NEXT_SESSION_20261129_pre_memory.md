# Handoff (written 2026-11-29)

## State
- `Codebase/`: local Git, no remote, clean at `d62c403` (baseline `2cfe99b`). README describes v2.
- Round 1 evidence (emulation): 11 PASS / 1 FAIL (M12).
- V2 orchestration: parked, unpromoted. Do not resume or execute it
  (`.orchestra/runs/eb4ad4ac4b50448fad8f39cb5d5953b2/PARKED.md`; old handoff beside it as
  `NEXT_SESSION_history_20261128.md`, not needed for this task).

## Constraints
- Rules: `CLAUDE.md`. Commands: `.orchestra/plans/lightweight_workflow.md`.
- Zero external AI calls authorized. No installs, no new frameworks.

## Evidence
- Last check: build ok, 319 passed, 1 xfailed (`.orchestra/logs/check-20261128T184248Z.log`).
- `analysis/analyze.py` reproduced `summary.json` and `tables.md` exactly (2026-11-28, scratch copy).
- Usage: `.orchestra/usage.csv`.

## Next task: S4 investigation (read-only; no code, scenario or criterion changes)
Observation (`results/tables.md`, S4): C3 call p99 absolute one-way delay 1066.7 ms, loss 12.22 %;
C4 22.9 ms, 0 %; N=3. M7 does not judge call quality.

From the code, not yet analysed: the S4 block of `scenarios/run.py` runs with `watchdog=False`, sends
the call to port 443, has the same device run 8 bulk flows, and kills the controller about 7 s into
the 20 s call. The heuristic's port rules do not match UDP 443.

Answer from `results/raw/S4/{C3,C4}/r0{1,2,3}/` (`meta.json`, `call.csv`, `ctl/`, `nft_*.txt`):
1. When do delay and loss occur: before or after the controller is killed, and in all three reps?
2. Which tin and mark does the call get in C3 and in C4, and what shaper rate is in force?
3. Is it the policy, the lease budget, the controller kill, or the harness? State what the data
   cannot decide.
Acceptance: each answer cites a file and number; hypotheses are labelled; any proposed fix has its
criteria and held-out check written before work starts. Metric code: `analysis/analyze.py`.

## Later
Legacy v1 archive (`tests_halo/test_m2_classifier.py` references `classifier/xgb_model.pkl`;
`scenarios/batch.sh` has a hard-coded path). Override bypasses lease limits (`halo/api.py`,
untested; safety-relevant, needs review).
