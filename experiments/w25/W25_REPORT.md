# W25 submission update and source ledger

The submission uses integrated head `7836872` as its software base. The scenario follow-up used
`c661358`, the guest unit follow-up used `7836872`, and the earlier native S2 check used `4217aa9`.
The commit and run associations are recorded in `.orchestra/runs/impl/PLAN.md` and
`.orchestra/runs/impl/w19-hwrun/native-4217aa9-frozen-s2.txt`. Paths beginning with `.orchestra/` or
`work/` below are relative to the original `~/halowalk` workspace.

## Numbers introduced in the submission

| Result class | Values published | Source |
| --- | --- | --- |
| physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether) | 9/9 verified, campaign COMPLETE. 327,213,623 USB bytes through restoration, rounded to about 327 MB. The matrix schedules 30 MB of application data per arm and direction. | `.orchestra/runs/hw/evidence/20261206T081302.271358Z/W23_RESULTS.md` |
| physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether) | Three repetitions per arm. Median shaped upload goodput 2.35 Mbit/s (HALO) and 2.37 Mbit/s (static CAKE), described as about 2.4 Mbit/s. Individual off-arm upload goodput 32.99–64.25 Mbit/s, described as about 33–64 Mbit/s. The claimed outcome is traversal and enforcement. | `.orchestra/runs/hw/w23_physical_summary.txt` for medians and repetitions. `.orchestra/runs/hw/evidence/20261206T081302.271358Z/W23_RESULTS.md` for off-arm trial range. |
| physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether) | 1 GB mobile-data allowance for the recorded campaign. | `.orchestra/runs/impl/PLAN.md`, December 6 W23 entries. |
| hybrid (physical phone over venue Wi-Fi, emulated WAN) | 9/9 verified, stage INCOMPLETE. Outer host snapshot verified. Three repetitions per arm. Download medians in HALO/static CAKE/off order were UDP echo p95 RTT 81.2/840.2/862.4 ms and goodput 8.96/9.48/10.39 Mbit/s. | `.orchestra/runs/hw/evidence/20261206T082959.527331Z/W23_RESULTS.md`, `.orchestra/runs/hw/w23_hybrid_summary.txt`, and the December 6 final hybrid entry in `.orchestra/runs/impl/PLAN.md` for the outer restore and nesting defect. |
| hybrid (physical phone over venue Wi-Fi, emulated WAN) | Failed attempts `20261206T072741.794899Z`, `20261206T073540.170688Z` and `20261206T082128.686073Z` verified 0/9, 4/9 and 9/9 trials respectively. Each stage was INCOMPLETE. | Each `work/wt-w22/hw/results/<run-id>/W23_RESULTS.md`, with causes in `.orchestra/runs/impl/PLAN.md`. The last attempt is also archived at `.orchestra/runs/hw/evidence/20261206T082128.686073Z/W23_RESULTS.md`. |
| native (host kernel netns) | Earlier campaign verified 30/30 trials. The separate S2 50→10 Mbit/s check met M4 in 3/3 repetitions, with median T_adapt 1.80 s and maximum 1.90 s. | `work/wt-w19-completeness/hw/results/20261204T060509.398466Z/HW_RUN_REPORT.md` for the trial count. `.orchestra/runs/impl/w19-hwrun/native-4217aa9-frozen-s2.txt` for the separate S2 score. |
| emulation (disposable KVM guest) | Candidate S2 50→10 Mbit/s M4 met in 3/3, T_adapt 1.7–1.8 s. S1 call p99 11.9 and 14.5 ms. S4 p99 44.5 and 40.9 ms, with 21.9 and 19.9 ms after expiry. S4V6 p99 41.1 ms, with 20.7 ms after expiry. S4N p99 341.9 ms and 7.9% loss. Controller CPU 0.35–0.40% of a core, rounded from 0.34981792687767266–0.3998082698931543%. | `.orchestra/runs/impl/final_w22_scores.txt` and the December 6 final-w22 summary in `.orchestra/runs/impl/PLAN.md` for S2. |
| emulation (disposable KVM guest) | Guest unit result 649 passed, 2 xfailed. | `.orchestra/runs/vmlab/final-w24u/out/unit.log`. |
| emulation (disposable KVM guest) | W21 drain-tin call placement rejected. M4 met in 5/24 versus 17/24 for the earlier baseline. | `.orchestra/runs/impl/w21_score_s2.txt` for the candidate, and `.orchestra/runs/impl/PLAN.md` for its baseline. |
| Radio and lease contract | RTL8852AE with `rtw89` failed to bring up the second AP vif with EBUSY, dropped the same-channel P2P group owner, and advertises a single-channel STA/AP combination. The API lease expires at `granted_at + ttl`, with a kernel timeout of `max(1, ttl - 1)` seconds and up to one second of early expiry. | `.orchestra/runs/impl/PLAN.md`, December 6 radio investigation and W24 contract entries. |
| Bench configuration literals | Venue phone `REDACTED_LAB_IP`, gateway `192.168.1.115`, hotspot LAN `10.42.0.1/24`, SSH port `8022` and account `REDACTED_TERMUX_USER`. | [Harness preflight](../../hw/run_w23.py), [bench constants](../../hw/common.py), [SSH launcher](../../hw/run.py). These identify the test configuration. |

The [archive provenance table](../../docs/evidence/hardware/README.md) maps the copied reports and extracts
to their originals. The original paths apply to every numeric cell in the copied trial tables,
including transfer sizes, RTT sample counts, loss, goodput and USB usage.

## Generated evidence and deck

The builders use the existing registered inputs in `.orchestra/runs/impl/confirm/`, the existing
requirement registry `~/halowalk/analysis/requirements.json`, the registration record
`.orchestra/memory/log.jsonl`, and exports in `.orchestra/runs/vmlab/`. The regenerated
[evidence JSON](../../docs/evidence/evidence.json) records source paths for its run, diagnostic and coverage
data. Requirement status counts come from the generated records. The mandatory breakdown of 40
verified in emulation, 23 partial, and 36 documented also appears in the December 6 status entry in
`.orchestra/runs/impl/PLAN.md`.

The frozen matrix and primary-question sections match the previous JSON, including the original
50→10 and 30→6 Mbit/s M4 misses. Diagnostic inventory and coverage reflect the available archive.
The deck now reads the rebuilt packet's endpoint, diagnostic and requirement fields. Its
preregistered medians come from `confirmatory.scenarios`, its queue diagnostics from the
`m4diag1` entries in `m4_diagnostics.profiles`, and its new hardware slide from the copied
W23 reports and summaries listed above.

## Verification

- Rebuilt `EVIDENCE.md`, `evidence.json`, `index.html` and `slides.md` with their repository builders using the project virtual environment.
- Both hardware wrappers passed their unprivileged `--dry-run` paths. Live hardware outcomes are from the archived campaign.
- The requested `python3 -m pytest tests_halo -q -k "evidence or deck or doc"` run passed with 30 passed and 621 deselected.
- Matplotlib created an automatic temporary cache under `/tmp` on the first build with the project interpreter and removed it on exit. The final rebuild and test run used temporary and Matplotlib cache directories under the worktree.
