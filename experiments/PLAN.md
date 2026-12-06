# Implementation campaign (user authority 2026-12-02: "full control … working software and reproducible evidence")

Objective: solve the official Case Study 3 PDF end to end with working software and reproducible experimental evidence.
Orchestrator: Claude. Workers: Codex gpt-6.2-sol (effort high), each in its own git worktree under ~/halowalk/work/,
writing only there. Every measurement runs in a disposable KVM guest via .orchestra/vmlab/vmlab.sh (no host network change).
Accepted code is merged into Codebase main locally (no push). Evidence: .orchestra/runs/vmlab/<id>/.

Known starting facts (KVM spike, N=3, exploratory): M12 CPU 0.30 % PASS; M4 T_adapt 2.5 s FAIL (target 2 s);
S1/S3 parity with static CAKE; S2 C3 84 ms vs static 1199 ms; S4 heuristic call failure (root cause unverified).

## Stages (risk first)
| # | Stage | Acceptance (unchanged targets) | Status |
|---|---|---|---|
| 0 | vmlab harness + smoke on main | unit suite runs in guest; S1/S2 run CLEAN | DONE (smoke2-main: 319 pass; S1 CLEAN) |
| 1 | M4 adaptation | T_adapt <= 2 s in every rep (N>=6, fresh seeds), recovery <= 30 s, M5 error <= target, M12 <= 2 %, S1 no regression | |
| 2 | S4 call protection (s4-flow-protection branch → finish) | S4 call p99/loss with heuristic meets M2-class limits; M7 holds | branch measured (s4cmp, N=3): p99 22-33 ms, 0 % loss vs main 506-520 ms, 3 % loss; merged into impl/integ 1dd89ee with W01 (379 unit pass); integration VM validation pending |
| 3 | Safe state (safe-state branch a5607da → verify/merge) | kill -9 → verified SAFE <= 3 s; restore <= 1 s; SAFE-01 subset | |
| 4 | Download path (IFB/ctinfo) + NAT + IPv6 parity | S1/S2/S7 over NAT and v6; no regression | |
| 5 | Baselines: static CAKE at plan (C1b), true-rate C1, cake-autorate (C2-upstream) | runnable arms in the same harness | |
| 6 | Confirmatory matrix, N>=12, held-out seeds/scenarios, exact stats (stats_core) | report with CIs, negative results kept | |
| 7 | Deliverables: dashboard, intent UI/API, setup guide, scripted demo, diagrams, limitations, licenses | demo runs twice clean in guest | |
| 8 | Presentation + final evidence brief | traceable to evidence | |

## Integration branch
`impl/integ` (worktree work/wt-integ): main + s4-flow-protection + impl/m4-adapt (1dd89ee). Next: safe-state a5607da, W02 rig.

## Status log
- 2026-12-02: W02 rig (NAT default, scoped teardown, xtraffic/jitter, modem sampler) committed 3d1d2a2, merged into impl/integ
  7cc2c5d (enforcer/run.py conflicts resolved by Claude; new W02 ordering test adapted to merged order, disclosed). Sandbox unit:
  385 pass, 2 xfail. Guest validation `integ-v1` queued (unit, NAT/routed kernel checks, scoped teardown, S1 C1/C3 x3, S4 x3,
  S2 x3, S2X x3, S3, S7 x2, S1x32, EST20/100, CPU x2).
- W03 baselines (C1L oracle-low static CAKE; C2U upstream cake-autorate v3.2.2 vendored, GPL-2.0) running in work/wt-base.
- VM queue: w01-cand (40 jobs), w01-base (12), safe-cand2 (a5607da, 7) running sequentially.
- W03 committed 4442b45 (impl/baselines = integ + C1L/C2U); guest check `w03-base` queued.
- W04 evaluation pipeline (score_packet with exact stats_core, matrix generator, confirm_v1 plan) running in work/wt-eval
  (branch impl/eval from impl/baselines); stats_core.py copied byte-identical from the reviewed reference.
- vmlab now serialises VMs with flock (/tmp/vmlab-2222.lock); harness bugs fixed: pgrep self-match deadlock, tar exclude order.
- safe-cand2 (a5607da guest): unit 347 pass; 6 runs CLEAN; S4/S2 equal to main (no regression; S4 fix not on that branch).
- W04 committed 7485ea6 (impl/eval); score_packet ran on real guest data in bwrap sandbox (S4 after-expiry median 619.9 ms
  matches score_call). Cosmetic: unrounded floats in report tables.
- W05 safe-state semantic merge into impl/safe (from impl/eval) running (Codex); conflicts api.py 3, controller.py 4, enforcer.py 2.
- W05: Codex hit its usage limit (resets ~08:28 IST 2026-12-02) after resolving the conflict markers; Claude finished: fixed the
  one failing S4 registry test (runtime 'enforcing' flag), reviewed the rendered gated table, committed impl/safe fe4fb98
  (sandbox 428 pass). Guest validation `safe-integ1` queued (S6 x3 for M11, S4, S1, S2, NAT check).
- Codex unavailable until the reset: Claude continues orchestration and small fixes itself meanwhile.
- integ-v1 (impl/integ 7cc2c5d, KVM, guest unit 401 pass, 23/23 runs CLEAN). Frozen-analyzer verdicts: M3 PASS (1.69 ms;
  whole-call p99 ~200 ms is a 32-flow ONSET transient, also on W01 alone; main KVM comparison s1x32-main queued), M5 EST20 PASS
  (0.2 %), M6 PASS, M12 0.27 % (N=2), M4: S2X 100->20 PASS 3/3 (1.49-1.69 s) but S2 50->10 FAIL 3/3 (2.39 s). S4 fixed
  (p99 21-23 ms, 0 % loss). NAT: call conntrack carries non-BE mark in NAT and routed modes; scoped teardown OK.
- w01-cand2: S2 2/6 pass, S2X 100->20 3/3, 80->16 3/3, 30->6 0/3 (2.29, 2.29, 7.39 s).
- M4 root cause (integ-v1 S2 r01 timeline): drain 47.5->3.57 at 0.33 s, queue clear 0.8 s, reopen 7.2 at 0.73 s, settle 9.26 at
  1.04 s; call rebound 34-56 ms at 1.0-1.3 s (TCP burst refills the MODEM queue upstream of gw shaping) keeps the 1-s p95 high
  until ~2.4 s. Sweep m4sweep1 queued (HALO_EST_DL variants: drain_factor 0.85, min_drain 0.5, deep_drain 0.5, margin 0.85, combo).
- w03-base (impl/baselines 4442b45; KVM; guest unit 409 pass): C2U FAILED to start (vendored lib.sh not git-tracked: upstream
  .gitignore `[a-z][a-z][a-z].sh`) -> fixed d813330 (baselines) / 781301d (impl/safe); C2U cleanup check OK. All runs rc=1 from
  the W02 sampler bug (fixed c920d3d on impl/safe). S2 trade-off (emulation, N=3): C1L 7.2 Mbit/s bulk / 2.5 ms low-phase p99;
  C1 (plan) 32.3 Mbit/s / 1199 ms (N=1); C3 (integ-v1) 24.5-24.7 Mbit/s / 123-130 ms. C2U rerun needed.
- safe-integ1 (impl/safe c920d3d+, KVM): guest unit 451 pass; 8/8 runs rc=0 CLEAN (sampler fix confirmed); M11 PASS (watchdog
  SAFE 0.08 s after kill -9, rollback restore 0.0 s, detect 1.5 s), M7 PASS, S4 p99 22-23 ms 0 % loss, NAT check rc=0 both modes,
  M4 S2 1/2. => main fast-forwarded to impl/safe 781301d, tag v3-integ-1 (local; no push).
- w01-base2 vs w01-cand2 (paired harness): W01 improves T_adapt by ~0.1-0.4 s (100->20 0/3 -> 3/3 PASS; 80->16 1.79 -> 1.6-1.7 s;
  30->6 2.4-2.7 -> 2.29 s + one 7.39 s outlier). Outlier root cause B: capacity underestimate from arrival samples taken after the
  standing queue drained (c_est 6.43 -> 5.51; settle 4.96 below band). Root cause A: reopen rebound (TCP burst refills modem queue).
- W06 packet written (.orchestra/runs/impl/w06-m4/packet.md), worktree work/wt-m4b (impl/m4b from main); launch after the Codex reset.
- s1x32-main (actually tested new main 781301d, queued before the fast-forward): onset spike is NOT a HALO regression — static CAKE
  C1 201-207 ms whole-call p99 vs HALO C3 205-206 ms. Cause: 32 simultaneous TCP slow starts overfill the MODEM buffer upstream of
  gateway download shaping (inherent limit of ingress/downstream shaping). Registered M3 (steady window) PASS. -> limitations.md.
- m4sweep1 (main+hook, KVM, S2 50->10, N=3 per variant; T_adapt): default 2.40/2.50/2.30 (0/3); drain_factor=0.85 2.40/1.90/1.90
  (2/3); min_drain=0.5 1.90/2.40/1.90 (2/3); deep_drain=0.5 0/3; margin=0.85 1/3; combo 2/3. Bimodal 1.9 vs 2.4 s -> parameters
  shift but do not remove the reopen rebound; structural fix needed (W06).
- c2u-rerun (main 781301d): cake-autorate now runs (117 SHAPER changes) but its W03 config was unfair: floor 0.2 x plan = 10 Mbit/s =
  S2 post-step capacity -> S2 low-phase p99 1199 ms x3; ceiling = full plan -> S1 p50 25 / p99 82 ms. Fixed on impl/c2u-fair 957d724
  (ceiling 0.95 x plan as C1, floor ceiling/10), sandbox 435 pass; guest check c2u-fair1 queued. C1L confirmed: S2 low-phase p99
  2.5-2.7 ms. S4 does not support C2U by design (lease API).
- c2u-fair1 (KVM N=3): C2U S2 low-phase call p99 170-175 ms, bulk 29.1-29.7 Mbit/s; S1 p99 12.0-12.1 ms; cleanup OK; rc=0 all.
  S2 frontier (emulation): C1L 7.2 Mbit/s / 2.5 ms; C3 HALO 24.6 / 123-130 ms; C2U 29.5 / 170-175 ms; C1 32.3 / 1199 ms.
  HALO is NOT dominant over cake-autorate: ~45 ms lower low-phase delay for ~5 Mbit/s less bulk. main fast-forwarded to 957d724.
- Finding: dashboard/ is the LEGACY v1 app (controller_daemon/policy_engine), not wired to halo/ v2 -> CS3-DL-03 not met by v2.
  W07 (v2 dashboard /ui + /v1/metrics + intent UI on halo/api.py) scheduled 08:35 IST in work/wt-ui (impl/ui from main 957d724).
- W06 (M4 structural) scheduled 08:32 IST in work/wt-m4b (from 781301d; merge onto 957d724 later).
- W06 committed + rebased: impl/m4b be01627 on main 957d724 (capacity samples need delay quorum + recent delayed reply; 4-step
  delay-gated reopen; call kept in drain tin through the ramp). Offline 15/15 profiles <= 2 s (start 3/15). Sandbox 452 pass.
  Guest: w06-cand (37 jobs: unit, S2 x6, S2X 100/80/30 x3, S1 x3, S4 x2, EST, CPU C1/C3/C4 x3) + w06-base (main, S2/S2X 15) queued.
- W07 dashboard committed 38c6adf (impl/ui): /ui + /v1/metrics (bearer, cached), tins/queue/fairness/intents/events; latency, jitter,
  loss and per-device bytes were n/a (controller does not export them). impl/integ2 cd0057d = m4b + ui. Guest check dash1 queued.
- W08 (export probe latency/jitter/loss + device bytes; decisions unchanged) and W09 (docs/SETUP.md + scripts/demo.sh with reset,
  condition, evidence, report) launched in parallel from integ2.
- W08 committed 91e4fad (probe latency/jitter/loss export; decisions identical with/without; synthetic CPU 0.12 % core).
  W09 committed ed4a3b6 (docs/SETUP.md, scripts/demo.sh + demo_report.py, README how-to-run). impl/integ3 08db628 =
  integ2 + metrics + demo; sandbox 480 pass. Guest integ3-v1 queued: unit, demo.sh twice (repeatability), dashboard live check.
- dash1 (integ2, guest): /ui 200 (15.9 KB, 0 external URLs), /v1/metrics 401 unauth / 200 auth x2, live link/tins/fairness/intents;
  latency/jitter/loss null on integ2 (W08 export only in integ3). guest unit 479 pass.
- w06-cand (guest, 35/35 rc=0, unit 468): S2 50->10 0/6 (2.39-2.49 s), S2X 100->20 3/3 (1.59-1.69), 80->16 3/3 (1.69), 30->6 0/3
  (2.29-2.79). S1, S4 fine. Offline 15/15 did NOT transfer: rebound now 39 ms at 1.2-1.4 s after the 4-step ramp (0.1 s apart).
  Official CS3-UC-02 (illustrative) is 100->20 Mbps "recalculates shaping rather than continuing to build a large queue":
  unscaled 100->20 passes the team M4 (<= 2 s) in 9/9 recent guest runs. Team M4 still FAILS at scaled 50->10 and 30->6.
  Decision on keeping W06 pending w06-base (paired).
- integ3-v1 (guest, unit 496 pass, all jobs rc=0): scripts/demo.sh ran end-to-end TWICE (9 stages each, reports generated,
  consistent numbers): S1 added call p99 C0 600 ms / C1 1.1-1.2 / C3 1.06-1.08; S2 C1 1199 ms never adapts, C2U 169 ms adapt
  5.1-5.4 s recovery 7-8 s bulk 29.1-29.6, C3 123-127 ms adapt 2.4 s recovery 15 s bulk 24.6; S4 C3 p99 19-22 ms (M7 PASS);
  S6 kill->verified SAFE 0.06-0.09 s (M11 PASS); S7 IPv6 1.06-1.08 ms. Dashboard: latency/jitter/loss now live (RTT p50 20.2 ms,
  jitter 0.44 ms, loss 0 %); fairness/devices EMPTY (active_hosts 0) -> dashboard_check extended with timed samples + flows.json.
- w06-base vs w06-cand (paired, guest): no measurable M4 difference (100->20 1.69 vs 1.59-1.69; 80->16 1.69 both; 50->10 base
  1.89-2.49 vs cand 2.39-2.49; 30->6 2.19-2.79 vs 2.29-2.79). Decision: W06 NOT merged (complexity without measured gain).
- impl/integ4 00a68bf = main 957d724 + W07 UI + W08 metrics (cherry-pick) + W09 setup/demo (cherry-pick), no W06; sandbox 463 pass.
  Guest integ4-v1 queued (unit, dashboard timed check, demo, S2 x3, CPU x3). W10 docs (ARCHITECTURE.md, LIMITATIONS.md) running.
- Next after integ4 passes: fast-forward main, then the confirmatory matrix (N=12) on final code.
- integ4-v1 (guest): 9/9 jobs rc=0; unit 479 pass; demo 9/9 stages Completed; dashboard 200/401/200x4, 0 external URLs;
  fairness populates once flows have rate (t+10 s: 1 host; t+15/20 s: 2 hosts, Jain 0.59 = raw throughput call vs bulk;
  not demand-aware — label it). S2 T_adapt 2.39-2.59 (M4 50->10 still FAIL). main fast-forwarded to bd2ac8d, tag v3-integ-2.
- DEFECT found: rig/sample_modem.py still records ONLY error rows ("JSONDecodeError") in every guest run (851/851 rows) —
  `tc -j` output is non-empty but not JSON, so the empty-output fallback never fired. No modem queue ground truth exists in any run,
  including the running confirmatory matrix (registered metrics do not depend on it; matrix left untouched per user instruction).
- User instruction (2026-12-02): delegate to Codex: validate the buffer-drain hypothesis with actual queue occupancy; separately
  measure detection / decision / enforcement latency and queue recovery; physical limits vs controller shortcomings; no M4
  redefinition, no PASS by theory; preserve the matrix. -> W11 (work/wt-m4diag, impl/m4diag from main) running: sampler fix,
  non-behavioural timing instrumentation, analysis/m4_decompose.py, guest diagnostic job list (to run AFTER the matrix).
- W11 committed f6abcbd (impl/m4diag): sampler fix (any parse failure -> text), non-behavioural enforcement timing, analysis/
  m4_decompose.py; sandbox 476 pass. Archive replay (127 bundles): detection 0.28-0.34 s, vote->cut 0.10 s; 50->10 shows a
  renewed call-delay excursion at 1.28-1.34 s (+34-52 ms) after reopen and high run-to-run variance (7/15 pass across sweep
  variants) -> controller optimisation plausible at 50->10; 30->6 consistent with a physical drain limit but queue occupancy
  still UNMEASURED. Instrumented campaign m4diag1 (21 jobs, reps 501-533, C3 + C1L/C2U controls) queued AFTER the matrix.
- 2026-12-02 12:30 IST, user's LAST prompt: "how much more time … run in parallel … delegate to codex". Estimate: matrix ~2.7 h left
  (56 s/job, 168 jobs), then m4diag1 ~25 min, then final scoring/report/merge ~45 min => ~3.5-4 h. VM work stays serial (a second
  guest would perturb the pre-registered latency measurements). Parallel Codex now: W12 evidence generator + traceability of all
  134 official records + dashboard fairness label; W13 presentation deck generated from evidence JSON.
- AUTONOMOUS FINISH PLAN (no more user input): on matrix done -> diag runs automatically; on W12/W13 done -> commit, sandbox
  test, merge into impl/final (main + W11 + W12 + W13); after diag -> build_evidence + build_deck over all runs; guest smoke of
  impl/final (unit + demo); fast-forward main + tag v3-final; update memory records/handoff; final report to user.
- W12 b47be6d (build_evidence + traceability + fairness label) and W13 97c2555 (build_deck) committed; impl/final 074e670 =
  main + W11 + W12 + W13; sandbox 482 pass. Provisional traceability (pre-matrix): mandatory 99 = 17 VERIFIED / 42 PARTIAL /
  5 NOT MET / 35 DOCUMENTED. VM chain: confirm2-c1..c4 -> m4diag1 -> final-smoke (unit + demo + dashboard) all queued.
- CONFIRMATORY MATRIX v2 DONE: 228/228 runs rc=0 CLEAN (confirm2-c1..c4, main bd2ac8d / v3-integ-2). build_evidence (sandboxed):
  Q1 S1 C3 vs C0 call p99 SUPERIOR (C0 599.6 ms vs C1 1.16 / C3 ~1.1 ms). Q2 S2X 100->20: C3 SUPERIOR on low-phase call p99 vs
  C1 and vs C2U; HARM DEMONSTRATED on bulk goodput vs C1 and vs C2U (trade-off). Q3 S3 game p99 EQUIVALENT to C1; TV Jain
  INCONCLUSIVE. Q4: M4 S2 C3 FAIL (median 2.4 s [2.3, 2.4], N=12), M4 S2X C3 PASS (1.6 s [1.5, 1.7]); C2U M4 FAIL (5.2 / 4.85 s);
  M7, M11, M12 PASS. Traceability (134 official): mandatory 33 VERIFIED / 26 PARTIAL / 5 NOT MET / 35 DOCUMENTED; evaluation
  5/11/0/1; illustrative 5/4. NOT MET: BG-01.3/.6/.7 (voice, software update, cloud backup workloads), CN-06.2 (licence audit),
  CN-10.2 (evidence mapping). -> W14 launched (S9 household mix, licence audit, honest mapping).
- W14 committed (impl/s9 e6a5a6d) + integration fixes e094841 on impl/final: S9 household concurrency scenario (voice, video
  conference, gaming, 2 TVs, software update, cloud backup upload, download), thresholds pre-declared (s9_thresholds.json sha256
  33fa1067a6934bae logged in memory BEFORE any S9 run), docs/LICENSE_AUDIT.md (CN-06.2 DOCUMENTED), CN-10.2 stays PARTIAL
  (S6 runs show rollback + verified SAFE but no captured dashboard/API event). Sandbox 488 pass. final-smoke (unit, demo,
  dashboard, S9 C1/C3 x6) queued after m4diag1 (stale duplicate waiter killed).
- m4diag1 (instrumented, 21/21 rc=0, sampler now valid 851/851 rows): per profile median (N=3-6, emulation) detect 0.29-0.34 s,
  decision 0-0.10 s, enforcement ~0.001 s, peak MODEM queue 123-253 KB (NOT the 1.5 MB buffer), queue recovery 0.58 (100->20),
  0.65 (80->16), 1.40 (50->10), 0.90 s (30->6); physical drain bound 0.41-0.50 s; T_adapt 1.7/1.7/2.4/2.3 s; residual
  (T_adapt - bound) 1.26-1.94 s; call rebound after reopen at 1.32 s (50->10), 1.49 s (30->6). VERDICT: buffer-drain hypothesis
  REFUTED; M4 failures are a CONTROLLER shortfall (reopen rebound), further optimisation possible; physical bound ~0.5 s.
  C1L control: peak queue 1.5 KB. New outlier: 100->20 rep with T_adapt 7.1 s (matrix 12/12 PASS). No verdict changed.
- FINAL (2026-12-02): final-smoke on impl/final e094841: 15/15 jobs rc=0, guest unit 504 pass, demo 9/9 stages, dashboard
  200/401/200x5, S9 12/12 runs CLEAN; S9: all 7 household activities met pre-declared thresholds in 6/6 C3 runs. Evidence +
  deck built from all guest runs (sandboxed). Traceability (134 official): mandatory 37 VERIFIED (emulation) / 25 PARTIAL /
  0 NOT MET / 37 DOCUMENTED; evaluation 5/11/0/1 DOCUMENTED; illustrative 7/2. CN-10.2 PARTIAL (dashboard rollback event not
  captured). Codebase main = 6dc98f2, tag v3-final (local; no push).

## PHASE 2 (user's final instruction, 2026-12-02 15:xx IST): native hardware + M4 fix + perf + full PS coverage + final audit
- Testbed: laptop bare-metal kernel 7.0.0-44, WAN eno1 (100 Mbit/s, REDACTED_LAB_IP), LAN wlo1 hotspot HALO-Walk-Test (5 GHz ch 44,
  20 MHz, 10.42.0.1/24, NM shared). Phone OPPO REDACTED_LAB_IP via ssh -i REDACTED_SSH_PATH -p 8022 (verified: iperf3 3.22.1, Python
  3.14, ping gw 0 % loss). Original qdiscs: wlo1 noqueue, eno1 fq_codel.
- Root: sudo needs a password. User chose "Temporary 10 h sudo" (sudoers drop-in with systemd-run auto-removal) — NOT yet installed
  at last check; hardware phase starts when `sudo -n true` succeeds. Claude removes the drop-in when done.
- Workers launched from v3-final: W15 (M4 rebound fix, impl/m4c), W17 (partial-requirement coverage + rollback event + audits,
  impl/cov), W18 (hardware tooling: configurable ifaces, snapshot/restore, native rig, hybrid, physical, score_hw; impl/hw).
- 2026-12-02 15:53 IST: user installed temporary NOPASSWD sudo (expires via halowalk-sudo-expire.timer at 01:52 IST 12-03).
  Independent read-only host baseline captured: .orchestra/runs/hw/baseline-20261202T102325Z (SHA256SUMS): eno1 fq_codel, wlo1
  noqueue, ip_forward=1, ipv6 forwarding=0, nf_conntrack_acct=0, default_qdisc fq_codel. Every hardware run must restore to it.
- Delegating root execution to Codex (`codex exec -s danger-full-access` with sudo) was DENIED by the Claude Code permission
  classifier (oversight). Adopted model: Codex builds/fixes hw tooling in its sandbox (no root); Claude runs each root stage
  (native -> hybrid -> physical) under direct monitoring with restore + diff vs baseline after every stage; failures go back to
  Codex for sandboxed fixes. Auto-chain (.orchestra/runs/impl/w19-hwrun/chain.sh): wait W18 -> commit -> bash -n -> dry-run ->
  restore check -> READY. Note: a probe `codex-companion task --help` accidentally ran a short read-only Codex task (no changes).

## RESUMED 2026-12-06 11:44 IST (after a 3-day gap; another session ran a corrective campaign 12-03..12-04)
- Verified on disk: latest integrated head 6c947ea (impl/w19-completeness ⊃ impl/final2 3ac238b: W15 57cc3d3, W17 coverage, header-only
  capture, hw tooling). Staged hardware run 6c947ea (results work/wt-w19-completeness/hw/results/20261204T060509.398466Z): native 30/30
  verified (S1 call p99 ~11 ms HALO/static vs ~610 ms off; S4 PASS; S6 rollback 0 s, SAFE 0.09-0.10 s; CPU 0.70 %), hybrid 2/9 (off+static
  r01 only; HALO arm failed: path-counter nft insert into HALO's not-yet-created marks chain), physical NOT RUN. Pinned baseline final CLEAN.
  Native 4217aa9: 50->10 M4 3/3 at 1.80-1.90 s. KVM W15: 17/24 M4. Coverage (submission-w17-v1): mandatory 40 VERIFIED / 23 PARTIAL /
  36 DOCUMENTED; two MAJOR review findings open (lease timing contract; stale privacy trace text).
- Host now: eno1 NO-CARRIER (unplugged), wlo1 = Wi-Fi client of "REDACTED_VENUE_SSID" (hotspot down) -> physical testbed disconnected.
  Sudoers drop-in 99-halowalk-temp still present WITHOUT expiry timer -> remove when hardware work ends.
- Launched W20 (hybrid fix: own path-counter table; lease contract; privacy trace) and W21 (M4 30->6 Video-tin backlog, 50->10) from
  6c947ea, gpt-6.2-sol medium.
- User (12-06): no LAN/Ethernet access; offers the phone; asks for physical testing over Wi-Fi. Chip RTL8852AE supports 1 managed + 1 AP
  on one channel -> W22: virtual AP halo_ap on the STA channel (161) via a NEW temporary NM profile, LAN=halo_ap, WAN=wlo1 (venue Wi-Fi ->
  real ISP); uplink-loss guard; fresh pinned baseline; user joins the phone once. W20 committed 6177f9f, W21 39d7664 (guest w21-cand 36 jobs running).
- 12-06 12:35 IST: user: phone now on the venue Wi-Fi at REDACTED_LAB_IP (ssh verified: iperf3 3.22.1). Wi-Fi run1 failed on freq
  regex (fixed b5c245f); run2 failed: NM cannot activate an AP on the externally created vif (halo_ap 'unavailable'), cleanup clean,
  uplink intact. W22b (hostapd + dnsmasq + own NAT table) running. W21 VM w21-cand 12/36 at 07:05 UTC, progressing ~1 job/min.
- W21 (39d7664, drain-tin call placement) REJECTED: VM w21-cand M4 5/24 (vs 57cc3d3 17/24); T_adapt median 2.70 max 2.90;
  30->6 0/6, 50->10 1/12, 100->20 3/3, 80->16 1/3. Unit 615 passed/2 xfailed. Runs 901-912 finished before the hybrid stage
  started, so the regression is not contamination. Vmlab stopped after S7 r932 on HOST DIFF (concurrent W23 hybrid changed host
  networking); CPU reps 933-935 not run. Score: .orchestra/runs/impl/w21_score_s2.txt. Branch impl/w21-m4 kept as a failed experiment.
- W22/W22b/AP fixes: rtw89 refuses the AP vif while the STA is associated (6 attempts, logs .orchestra/runs/hw/wifi_ap_test*.log) ->
  W23 (e0b3253): venue-Wi-Fi hybrid + USB-tethered physical; user authorised <= 1 GB mobile data; forward filter required before NAT.
- 12-06 07:27Z W23 hybrid run (hw/results/20261206T072741.794899Z): off/static r01 collected data; HALO r01 failed in harness
  create_marking_table (ownership marker of `inet halo` unverified) leaving an empty table; stage restore also failed (rmmod order
  nf_nat before nft_nat). Verified trials 0/9. Orchestrator removed the empty table + modules; `hw.state restore` verified the host
  against hybrid/host/before; wlo1 associated, gateway reachable. W23b (Codex) fixing both + scorer cascade.
- 07:35Z hybrid rerun (results/20261206T073540.170688Z): 4/9 trials verified (off/static/halo r01, off r02); static r02 onward
  failed restore because the user's USB tether (REDACTED_MAC_IFACE, REDACTED_LAB_IP) appeared mid-run (external change, not a defect).
- 07:42Z USB physical (results/20261206T074250.650954Z): ABORTED by the loop check "USB public IPv4 matches the venue before hotspot
  activation" (phone tethers via venue Wi-Fi, not cellular); host restored + verified. Needs phone Wi-Fi off from venue.
- 13:20-13:27 IST rtw89 concurrency investigation (user request): hostapd -dd on a 2nd vif (unique MAC, ch161 20 MHz) -> "Could not set
  interface halo_ap flags (UP): Device or resource busy"; NM hotspot on vif stays unavailable; same-channel P2P-GO via NM's
  wpa_supplicant (-i wlo1 p2p_group_add freq=5805) -> AP-ENABLED then driver DISABLED within 1 s (also with NM unmanaged drop-in,
  removed afterwards); iw list has only the single-channel combo (no own-channel P2P-GO). Sources: twinfi wifi-direct doc,
  keanehatescoding/wifi-hotspot (RTL8852BE works), Fedora thread. Conclusion: STA+AP infeasible on this 8852A/rtw89 without driver
  change (not approved). Physical path = USB tether WAN + HALO-Walk-AP hotspot activated as desktop user (7e2041f). Host clean.
- 07:58Z USB physical (results/20261206T075811.239017Z): hotspot via desktop user worked, phone joined REDACTED_LAB_IP, upstream check passed
  (USB public IP 157.49.x != venue 103.253.x). Pre-load path proof ABORTED correctly: phone probe left via cellular (product counters 0,
  HALO flows 0). Host functionally clean (venue back; restore diff only tether DHCP/RA churn + NM metric penalty). Phone supports
  unprivileged SO_BINDTODEVICE + iperf3 --bind-dev -> W23c (Codex) binds phone tools to wlan0 + tether-churn normalisation.
- 08:07Z USB physical run 5 (results/20261206T080749.841164Z): regdom pin made the hotspot start; phone joined; PRE-LOAD PATH PROOF
  PASSED (phone traffic traversed HALO via Wi-Fi-bound tools); all 9 trials failed in the load step: speed.cloudflare.com __down 403 for
  12 MB (verified from host: <=10 MB 200, 12 MB 403; __up 10 MB 200). Every trial restore + stage restore verified; 15.7 MB USB data.
  Regdom now reads "country 98" (was beacon-derived "BR"); iw reg set 00 + reassociation did not bring BR back; resets at reboot,
  station unaffected (recorded deviation). Fix 10 MB per transfer (commit next).
- 08:13Z USB PHYSICAL COMPLETE (results/20261206T081302.271358Z, copied to .orchestra/runs/hw/evidence/): 9/9 verified, campaign
  COMPLETE, rc=0, every trial + stage restore verified; USB data 327 MB (all attempts ~0.37 GB <= 1 GB authorised). Class "physical
  (real phone Wi-Fi, real gateway, real cellular ISP via USB tether)". Medians (n=3, no CI): download p95 to gw off 62.0 / static 148.0 /
  halo 68.2 ms; to 1.1.1.1 137.8/158.2/119.3 ms; goodput 77.0/14.8/16.2 Mbit/s. Upload shaped ~2.4 vs off 33-64 Mbit/s (rate far below
  cellular capacity; HALO ~= static). Claim: enforcement + traversal proven on a physical path; NO QoS-benefit claim. Summary
  .orchestra/runs/hw/w23_physical_summary.txt. Fixes en route: 7e2041f (hotspot as desktop user), 3784576 W23c (wlan0-bound tools),
  57790ae (regdom IN pin), 0c88ed4 (10 MB Cloudflare cap), 3a0c13f (regdom restore 00 + probe retry). Run 6 left guard table +
  nft_ct/nft_quota after regdom restore error (orchestrator cleaned, verified). Regdom reads "98" (cosmetic, resets at reboot).
- 08:21Z hybrid (results/20261206T082128.686073Z, copied to evidence/): 9/9 trials verified; stage INCOMPLETE because final module
  unload raced (nft_nat/nft_ct "in use"); 5 s later modprobe -r succeeded and `hw.state restore hybrid/host` verified the host.
  Fix c661358 (unload retry 10x0.5 s); hybrid rerun started for a clean stage verdict (record above kept as-is).
- 08:29Z hybrid rerun (results/20261206T082959.527331Z, copied to evidence/): 9/9 trials verified; host verified vs outer hybrid/host
  snapshot; stage verdict INCOMPLETE (inner network-host checkpoint tries to unload nft_nat/nft_ct still used by the outer guard table:
  harness nesting defect, NOT a residue - modules gone after stage). Repair budget for this issue exhausted (2 attempts) -> documented.
  Medians n=3 (class "hybrid (physical phone over venue Wi-Fi, emulated WAN)"): download UDP-echo p95 off 862.4 / static 840.2 / halo
  81.2 ms, goodput 10.39/9.48/8.96 Mbit/s; upload p95 792.8/47.8/39.6 ms. Summary .orchestra/runs/hw/w23_hybrid_summary.txt.
- final-w22 VM confirmatory on impl/w22-wifi c661358 (vmlab final-w22, 12/12 scenario jobs rc=0 + guest restore CLEAN):
  S2 50->10 M4 3/3 (T_adapt 1.7-1.8 s); S1 p99 11.9/14.5 ms; S4 p99 44.5/40.9 (after-expiry 21.9/19.9); S4V6 41.1 (20.7);
  S4N (no-lease control) p99 341.9 loss 7.9%; CPU ctl_pct_of_core 0.40/0.35/0.35 (<=2%). Scores .orchestra/runs/impl/final_w22_scores.txt.
  Guest unit: 6 failed / 643 passed / 2 xfailed -> W24 (Codex): restore accepted lease-expiry API contract (test_dashboard, pre-existing,
  not edited), W20 test vs W23b nft ordering, wifi_ap sysfs hermeticity, W23 abort tests guest-hermetic.
- W24 7836872 (lease contract restored to accepted API: expires_at = granted_at + ttl, kernel max(1, ttl-1); test fixes): guest unit
  final-w24u 649 passed, 2 xfailed. W25 (Codex) updating README/LIMITATIONS/SETUP/architecture/matrix/evidence/deck + SUBMISSION_INDEX.
- FINAL AUDIT (Codex gpt-6.2-sol high, read-only, fresh session) on 7f52f19: no CRITICAL; 6 MAJOR; verdict "hold the current package".
  Saved .orchestra/runs/impl/audit-final/AUDIT_FINAL.md (+ raw). Independently reproduced hybrid/physical/M4/CPU/S1 numbers.
  MAJOR: (1) coverage_evidence lease scorer wrong contract -> 12 W17 false fails; (2) verifier commits LKG on NEUTRAL/too_few_samples,
  shadow has no deadline; (3) evidence not replayable from checkout (needs raw archive + digest manifest); (4) M4 30->6 cohort mislabel;
  (5) overrides outside lease admission -> scope starvation claim; (6) legacy all-pass checklist presented as current. W26 (Codex high)
  fixing 1-2 (code + tests); docs/packaging fixes 3-6 + minors next (W27).
- W26 committed (audit MAJOR 1-2). Codex hit usage limit (resets ~16:45 IST); orchestrator finished: old pre-existing test
  test_ctl_txn_commit_when_healthy updated to the stricter contract (USER-APPROVED via AskUserQuestion 2026-12-06), W20 test aligned to
  accepted lease contract. Host suite 651 passed/16 skipped/2 xfailed. VM final-w26 (unit, S6x3, S4x2, S2x3, S1) running.
  Watch: frozen analyzer S6 takes the first rollback after bad_policy - a new INSUFFICIENT_EVIDENCE rollback event could shadow it.
- final-w26 VM on W26 (10/10 jobs rc=0, 9 guest restores CLEAN): unit 667 passed/2 xfailed; S6 3/3 rollback_ok (detect 1.525-1.527 s,
  restore 0.0, SAFE 0.048-0.054 s); S4 p99 39.6/41.5 (after-expiry 22.5/18.4); S1 p99 16.7; S2 50->10 2/3 (1.90, 1.70, 2.40 FAIL).
  Follow-up M4 at 50->10 now 5/6. Scores .orchestra/runs/impl/final_w26_scores.txt. Docs MAJOR 4/6 fixed by orchestrator.
- W27 d17b63f: replay archive dist/halo-evidence-2827efd.tar.zst (125,723,791 B, sha256 491e7a09..., git-ignored; replay byte-identical
  per W27; orchestrator scanned names + contents: no secrets/public IPs), REPLAY.md, DIGESTS, starvation scope, minors, W26 results,
  rebuilt evidence/deck. Host suite 651 passed/16 skipped/2 xfailed. Re-audit (Codex high, read-only) running: audit-final2.
- RE-AUDIT (audit-final2, Codex high read-only) on d17b63f: MAJOR 1,2,4,5,6 RESOLVED; MAJOR 3 OPEN (archive handoff: default name,
  git-ignored, hardware raw inputs); NEW minor: lease scorer lacks installed-timeout check; OPEN minors: diagnostic switch values,
  credential/redistribution wording + legacy CSV provenance. Saved audit-final2/AUDIT_FINAL2.md. W28 = final repair round (protocol
  limit: 2 review rounds) -> afterwards deterministic verification only, no third audit.
- W28 f0749ea (final repair round): archive dist/halo-evidence-submission.tar.zst 126,080,368 B sha256 5df04f9d...fd15 (pinned in
  docs/evidence/ARCHIVE.sha256); orchestrator ran documented replay verbatim -> OK (archive, EVIDENCE.md, evidence.json); hardware
  rescore from archive diff-clean (both campaigns); archive scan clean; host suite 659 passed/16 skipped/2 xfailed; guest final-w28:
  unit 675 passed/2 xfailed, S6 rollback_ok detect 1.524 s SAFE 0.044 s, S1 p99 11.8 ms, start telemetry diagnostics both false.
- RELEASE: main fast-forwarded 6dc98f2 -> f0749ea; local annotated tag v4-submission (no remote/push). Archive copied to
  Codebase/dist/ (git-ignored, checksum OK). /etc/sudoers.d/99-halowalk-temp REMOVED (sudo -n now requires a password).
  Not re-audited a third time (protocol: max 2 review rounds); W28 fixes verified deterministically by the orchestrator.
