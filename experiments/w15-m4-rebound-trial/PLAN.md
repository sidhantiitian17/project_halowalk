# Isolated 50→10 second-cut trial

Use the same three S2/C3 jobs on `57cc3d3` and `31f77db`. Repetition 805 reuses the known trigger seed 805133 from the rejected floor-only arm. The archived trigger involved a cut from 7.319 to 3.526 Mbit/s at +1.44 s, with 8.29 Mbit/s delivery and 15.10 ms probe excess. Its previous applied rate was 6.654 Mbit/s. The fresh reps 911 and 912 use seeds 911133 and 912133. All three seeds match between trial arms. The prior trigger was observed on `32d4488`, so matching its seed does not guarantee reproducing it on either revision.

```bash
jobs=.orchestra/runs/impl/w15-m4-rebound-trial/jobs.txt
bash .orchestra/vmlab/vmlab.sh w15-rebound-base 57cc3d3 "$jobs"
bash .orchestra/vmlab/vmlab.sh w15-rebound-cand 31f77db "$jobs"
Codebase/.venv/bin/python -B .orchestra/vmlab/score_s2.py \
  .orchestra/runs/vmlab/{w15-rebound-base,w15-rebound-cand}
```

Verify job status, source revision, metadata seeds, and clean guest restore. Use `ctl/events.jsonl` and `ctl/telemetry.csv` to find renewed delay during paced reopening. A comparable trigger has a delayed quorum, current excess above the normal delay threshold and below the deep-delay threshold, delivery at or above the applied rate, and a prior reopen rate eligible for rollback. Read the previous applied rate from the immediately preceding upward rate event. Tick telemetry is approximate evidence of internal trigger state. Compare the actual next rate, time back in the frozen rate band, call excursion, and modem refill. A continuing delayed quorum should still take the deep-drain path at the next eligible decision.

Report trigger coverage before interpreting paired differences. If the baseline does not reproduce a comparable second cut, or candidate and baseline do not see comparable conditions, the pair is inconclusive about the defect. Record any unexpected pre-step cuts and compare paired low-phase receiver bulk goodput and, when available, per-interval Jain fairness. Keep the frozen 2 s adaptation, 30 s recovery, and stability checks. This three-pair trial is a mechanism check. Full acceptance and generalization remain separate.
