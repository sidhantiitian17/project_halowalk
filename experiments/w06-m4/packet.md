# Worker W06 — M4 adaptation, second pass with guest evidence (HALO-Walk, Case Study 3). You are a Codex implementation worker.

Workspace: current directory = git worktree on branch `impl/m4b` (from main v3-integ-1). Write ONLY here; leave edits uncommitted.

## Criterion (unchanged; `analysis/analyze.py` is frozen, do not edit)
T_adapt = time from the downstream step until BOTH r_dl within ±10 % of 0.95·C_new AND the 1-s sliding call p95 one-way delay
≤ pre-load median + 15 ms, sustained 1 s. Target ≤ 2 s in EVERY rep; recovery ≤ 30 s; ≤ 6 dl rate changes/min steady state.

## Guest evidence (KVM, emulation; raw runs under ~/halowalk/.orchestra/runs/vmlab/<run>/cb/results/raw/<S>/C3/rNN with
`meta.json` (events rate_down/rate_up), `ctl/events.jsonl` (kind=rate: old,new,why,c_est,ach), `ctl/telemetry.csv`, `call.csv`)
- Current main: 100→20 and 80→16 PASS (1.5–1.9 s); 50→10 mostly FAIL at 2.39 s; 30→6 FAIL 2.29 s and one 7.39 s.
- Root cause A (integ-v1 S2 r01, safe-integ1 S2 r01): cut 47.5→3.57 at 0.33 s, queue clear ~0.8 s, `drain_reopen` 7.2 at 0.73 s,
  `settle_at_margin` 9.26 at 1.04 s; the CALL REBOUNDS to 34–56 ms at 1.0–1.3 s because download shaping sits at the gateway
  DOWNSTREAM of the modem bottleneck: when the shaper reopens, TCP senders with large cwnd briefly overfill the MODEM's 1.5 MB
  bfifo. The 1-s p95 window stays high until ~2.4 s.
- Root cause B (w01-cand2 S2X r23, 30→6): c_est fell 6.43 → 6.07 → 5.51 during the drain because arrival samples taken AFTER the
  standing queue had drained reflect our own deep-cut shaper rate (ach 2.5), not capacity; settle = 0.9·5.51 = 4.96 < band
  [5.13, 6.27]; the band was only reached by slow_up at 7.4 s.
- A parameter sweep (HALO_EST_DL overrides: drain_factor 0.85, min_drain 0.5, deep_drain 0.5, margin 0.85, combo) is running in
  the guest now; results will be under ~/halowalk/.orchestra/runs/vmlab/m4sweep1/ if present when you start (rep numbers 101–163
  in blocks of 10 per variant, in the order listed in ~/halowalk/.orchestra/runs/impl/jobs/m4_sweep.jobs). Use them if present.

## Do
1. Fix B at its root: accept arrival samples as capacity evidence ONLY while a standing queue is evidenced (delay vote above
   threshold, or shaper rate above arrival with queue) — never from intervals where our own shaper limits delivery.
2. Fix A: a reopen that does not refill the upstream modem queue — e.g. reopen gradually (ramp in small steps over ~0.3–0.5 s)
   straight to the settle point instead of the 0.70 intermediate + jump, keep the call in its protected tin across the reopen
   (avoid the video_to_voice flip coinciding with the rate jump), and/or pace the ramp by the delay signal. Choose with evidence.
3. Keep: M5 estimator accuracy, no false down-steps (tests in tests_halo/test_m3_estimator.py, test_m4_adaptation.py), S1/S4
   behaviour, CPU, stability. Extend linksim tests (tests_halo/linksim.py) with a model of an UPSTREAM queue refilled by a sender
   burst on reopen, and the low-rate drain underestimate; prove both fixes there.
4. `python3 -m pytest tests_halo -q` (report which tests your sandbox cannot run). Write `W06_REPORT.md`: diagnosis, change,
   alternatives rejected, offline numbers, and the exact guest jobs (S2 x6, S2X 100/80/30 x3 each, S1 x3, S4 x2, EST20/50, CPU).

## Hard rules
No sudo/ip/tc/nft/netns. Do not edit analyze.py, stats_core.py, existing tests (add new ones) or historical results.
No scenario-name branching in halo/.
