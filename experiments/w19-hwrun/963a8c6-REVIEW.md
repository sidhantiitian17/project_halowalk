# Independent W19 review of 963a8c6

Reviewed commit `963a8c6924f17ef0075af8615566c9f56fa37706`, parent `5a731faf26b77a585005b562eb5d09d94710c878`, in `work/wt-w19-completeness`. The checkout matched the commit and had no reported changes. Scope was the three prior findings, the original baseline, and the bounded workload. No live tests or privileged commands ran.

## Findings

- **[BLOCKER] Phase gating still omits evidence validation.** `hw/run.py:503–519` stops after a stage exception, after rollback and pinned checks. This fixes exception-driven continuation, and the fake-runner regression confirms it. A normal stage return still advances immediately. Required evidence and S4/S6 outcome checks run in `w19_report` only in the finalizer after the whole campaign, at `hw/run.py:577–588`. For example, S6 can return after taking its post-kill snapshot without producing `watchdog_trip.json`. At that point a clean host baseline allows hybrid and physical workloads to start, and the report diagnoses the missing SAFE evidence only after they have run. Add a per-phase gate or a staged entry point. Exercise a normally returning native phase with missing or failed required safety evidence and a normally returning hybrid phase with incomplete measurement evidence. Verify that neither case starts the next phase, and that failed or incomplete evidence and restoration checks remain recorded.
- **Hybrid step evidence finding closed in code.** `hw/path_evidence.py:142` requires exact HTB rate and ceil readbacks of 20 and 5 Mbit/s, ordered monotonic timestamps within the SSH workload window, and increments in scoped download counters before and after the change. The runner verifies this before advancing to the upload workload. The regression rejects an unchanged rate, out-of-window readback, and lack of downstream counter progress. Real guest/host step execution remains unmeasured.
- **Missing versus measured safety evidence finding closed in the report.** `analysis/score_hw.py:168` reports expiry, bulk floor, rollback, and SAFE outcomes, excludes trials with missing safety evidence from the verified count, and separately counts trials with measured failures. A complete report may contain measured failures. Treat report completeness as an evidence status. The phase-gating blocker above concerns when the runner acts on this evidence.

## Baseline and bounds

The original W19 manifest SHA-256 is `02fd7688b58d71e1d8e3a734aca71c302814ec384974ae28b77ff91c175d2075`. All ten listed artifacts passed strict checksum verification. The runner compares to the first campaign snapshot and checks the pinned qdisc, nftables, namespaces, links, active NetworkManager connections, routes and selected sysctls before and after each phase and at final exit. Live host parity is unverified. The pinned comparisons normalize nft counters and route expiry countdowns.

The registered schedule remains 30 native-emulation trials, nine hybrid trials and nine physical trials. Physical HTTPS application payloads are bounded at 180 MB download and 36 MB upload per arm across three repetitions. These are payload limits. Current sudo access is unavailable. No expanded W19 live phase is approved on this commit.

## Verification

The isolated unprivileged run of `tests_halo/test_hw.py`, `tests_halo/test_m6_enforcer.py`, and `tests_halo/test_rig_nat.py` passed all 87 cases. Shell syntax and `git diff --check 5a731fa 963a8c6` passed. I wrote only this review receipt.

VERDICT: CHANGES_REQUESTED
