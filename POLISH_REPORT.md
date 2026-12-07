# Final polish report (branch `polish/final`, base `340bf57`, 2026-12-07)

Not merged to `main`, not pushed. `v4-submission` is unchanged. Frozen evidence, registered results,
`analysis/analyze.py` and pre-registered thresholds are untouched. Every commit passed the three checks
(pytest, requirement mapping, link check), except `f9e6d5f`, which went in with 1 failing test. The next commit,
`91703f8`, fixed it.

Final checks on the branch head:
`.venv/bin/python -m pytest tests_halo -q` → **885 passed, 1 skipped, 1 xfailed** (baseline 880 passed, 1 skipped, 1 xfailed);
`python3 scripts/make_requirement_mapping.py --check` → exit 0; `python3 scripts/check_links.py` → **3183 links, 0 broken**.

## T1: fix contradictions between documents. DONE (`bc9e534`)
- Corrected the §9 override bullet against `halo/api.py` and `halo/policy.py`. With named principals, only admins can
  change policy, overrides need a lease for non-admins and are owner-checked, and override TTL is 1–7200 s, capped at
  the lease's deadline. With the shared bearer token, the holder keeps operator access, and the frozen `v4-submission`
  lacked these checks.
- Replaced the "Laya not run / S8 dry-run only" text (FINAL_REPORT §9, README, INTENT_LAYER) with the post-hoc S8
  results (N = 6 per arm) and the 227-utterance benchmark results.
- **"677 passed" had no source file.** A host re-run at `v4-submission` gave 661 passed, 17 skipped, 1 xfailed
  ([log](docs/evidence/polish/v4-unit-host.txt)).
- Full list of changes: [docs/CONSISTENCY_CHECK.md](docs/CONSISTENCY_CHECK.md). Dated historical reports and audits were not edited.

## T2: lead with the result that shows HALO's value. DONE (`7e46618`)
The README top, FINAL_REPORT §1 and §10 now open with capacity changes. Hybrid download p95 was 840 ms with static
CAKE at the 20 Mbit/s plan rate and 81 ms with HALO. Static CAKE fails because the real path carried about 10 Mbit/s
(unshaped 9.77–10.49), so the queue formed upstream. In S2X, low-phase call p99 was 101.31 ms with HALO, 599.46 ms
with static CAKE and 132.53 ms with cake-autorate ([S2X](docs/evidence/EVIDENCE.md#s2x)). S1 comes second
(1.09 vs 1.16 vs 599.57 ms). Laya is not in any headline.

## T3: make the hybrid campaign COMPLETE. DONE (`388fcec`, `f9e6d5f`, `91703f8`, `6bcca70`)
- **Defect:** `hw/state.py` `restore(active=True)` rolled back every active checkpoint sharing the parent folder, so
  leaving `hybrid/network-host` also undid the enclosing `hybrid/host` checkpoint's ownership. That included unloading
  `nft_nat`/`nft_ct` while the guard table still held them. **Fix:** roll back only the restoring checkpoint and those
  opened after it. Regression test `test_hw_inner_sibling_checkpoint_does_not_roll_back_outer_ownership`, which fails
  before the fix.
- **No fixed IPs:** the phone address comes from `HALO_PHONE_IP` and the gateway address from the live `wlo1`. The
  launcher loads an untracked `.env` (git-ignored), and variables already set in the environment win. The scorer
  anchors trial identity to the stage's own `phone-return-route.json`. The archived campaign `20261206T082959.527331Z`
  rescores **byte-identically** (still 9/9, INCOMPLETE).
- **New post-hoc campaign `20261207T112945.008092Z`** (hybrid: physical phone over venue Wi-Fi, emulated WAN; same
  settings): **9/9 trials verified, stage verified, campaign COMPLETE.** Medians: download p95 **70.88 ms HALO**,
  842.67 static, 847.38 off (goodput 9.34 / 9.87 / 10.68 Mbit/s); upload p95 30.87 / 32.19 / 810.80 ms.
  [Report](docs/evidence/hardware/20261207T112945.008092Z/W23_RESULTS.md)
- Two attempts aborted in preflight (a USB tether held the route; wrong SSID in `.env`). Both restored and verified,
  and both are recorded in [FAILURE_RESTORATION.md](docs/evidence/hardware/FAILURE_RESTORATION.md).
- Host restored after every trial, as reported by the harness. An independent check afterwards found the default via
  `wlo1`, no netns, no nft tables, no test modules, and the original qdisc.
- Open: the run-time harness scorer still prints placeholder-identity mismatches (kept as
  `W23_RESULTS_harness_scorer.md`); the rescored file is authoritative. The `score_hw.py` change is analysis code and
  has **not had independent review** (self-review only).

## T4: total CPU, not only the controller. DONE (`0b442a4`, `d3a393b`)
KVM guest (4 vCPU), S1 and S9, C1 vs C3, 3 reps each, all 12 jobs exit 0, no host diff. Sampler:
`experiments/cpu-total/sample.py`, which wraps the unchanged scenario runner.

| Scenario | Total busy C1 → C3 (% core) | Increment | HALO processes | Softirq increment | Increment per Mbit/s |
| --- | --- | --- | --- | --- | --- |
| S1 (15.9 Mbit/s) | 16.63 → 17.66 | +1.03 | 0.77 | +1.26 | +0.065 |
| S9 (≈ 41.5 Mbit/s) | 27.74 → 31.69 | +3.95 | 0.78 | +3.11 | +0.094 |

Registered M12 (0.3748 %) is unchanged; it measures a narrower scope. [Evidence](docs/evidence/cpu-total/README.md)

## T5: simple README for judges. DONE (`26462e5`)
The first screen goes: problem (3 lines) → "own the queue" → 3 headline results + hybrid chart → exact demo commands →
plain limitations → links. It contains no W-numbers, run IDs or hashes. The technical detail and the requirement
table are below it, unchanged.

## T6: M4 at 50→10 Mbit/s. SKIPPED
An ingress/IFB download path would be a new controller feature, and the brief says "no new features". A
consequential controller change would also need independent review. The registered verdict stays FAIL.

## Still open
- Independent review of the `hw/state.py` and `analysis/score_hw.py` changes.
- Project memory (`.orchestra/memory`) has not been updated for these results.
- The temporary sudoers rule `/etc/sudoers.d/zz-halo-temp` self-removes 2 h after creation; check that it is gone.
