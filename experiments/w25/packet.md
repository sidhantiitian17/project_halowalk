# W25 — final submission package update (HALO-Walk, Tata Elxsi Case Study 3). Codex worker, sandboxed. Leave edits uncommitted.
Workspace ~/halowalk/work/wt-w22 (branch impl/w22-wifi at 7836872 = integrated candidate). Zero fabrication: every number must come from
a file listed below (cite the path); label every result class exactly: "emulation (disposable KVM guest)", "native (host kernel netns)",
"hybrid (physical phone over venue Wi-Fi, emulated WAN)", "physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether)".
Do not edit analysis/analyze.py, analysis/stats_core.py or pre-existing tests; do not change acceptance criteria.
NEW EVIDENCE (read; copy compact summaries + the two W23_RESULTS.md into docs/evidence/hardware/ with provenance):
- Physical: ~/halowalk/.orchestra/runs/hw/evidence/20261206T081302.271358Z (W23_RESULTS.md 9/9, COMPLETE; 327 MB USB),
  summary ~/halowalk/.orchestra/runs/hw/w23_physical_summary.txt. Claim ONLY: traversal + enforcement proven on a physical path;
  no QoS-benefit claim (upload shaped ~2.4 Mbit/s vs off 33-64; n=3; cellular variance).
- Hybrid: ~/halowalk/.orchestra/runs/hw/evidence/20261206T082959.527331Z (9/9 trials verified; stage verdict INCOMPLETE from a harness
  nesting defect: inner checkpoint unloads nft_nat/nft_ct still used by the outer guard; host verified vs outer snapshot), summary
  ~/halowalk/.orchestra/runs/hw/w23_hybrid_summary.txt (download p95 halo 81.2 vs static 840.2 vs off 862.4 ms, goodput 8.96/9.48/10.39).
  Earlier attempts (keep, as failed experiments): results dirs 20261206T072741.794899Z, 073540.170688Z, 082128.686073Z.
- Native (earlier, 30/30): work/wt-w19-completeness/hw/results/20261204T060509.398466Z/HW_RUN_REPORT.md (if readable) and
  ~/halowalk/.orchestra/runs/impl/w19-hwrun/native-4217aa9-frozen-s2.txt.
- VM confirmatory on the candidate: ~/halowalk/.orchestra/runs/impl/final_w22_scores.txt + score summary in
  ~/halowalk/.orchestra/runs/impl/PLAN.md (S2 M4 3/3 T_adapt 1.7-1.8 s; S1; S4/S4V6; S4N control; CPU 0.35-0.40% of a core);
  guest unit on 7836872: ~/halowalk/.orchestra/runs/vmlab/final-w24u/out/unit.log (649 passed, 2 xfailed).
- Rejected: W21 drain-tin call placement (VM M4 5/24 vs 17/24 baseline): ~/halowalk/.orchestra/runs/impl/w21_score_s2.txt.
- Hardware limitation: rtw89/RTL8852AE STA+AP concurrency infeasible on Linux without driver change (EBUSY on 2nd AP vif; same-channel
  P2P-GO dropped by the driver; single-channel combination only) — see PLAN.md 12-06 entries.
- Lease contract: API expires_at = granted_at + ttl; kernel element timeout max(1, ttl-1) s (ends up to 1 s early, never late).
TASKS: (1) README.md current-results section + docs/LIMITATIONS.md (+ known_limitations.md consistency), docs/SETUP.md / setup_guide.md
hardware-test section (exact commands hw/run_venue_hybrid.sh, hw/run_usb_physical.sh, the one-time phone steps, data budget, restore),
docs/architecture.md test-topology section (no-Ethernet physical topology diagram in text/mermaid); (2) requirement matrix: update the
hardware/physical-validation rows with class-labelled evidence; (3) rebuild evidence + deck with analysis/build_evidence.py and
analysis/build_deck.py (read their usage; add a hardware section/slide if they have none — data only from the files above);
(4) a single SUBMISSION_INDEX.md at repo root listing every deliverable (software, dashboard, demo, evidence report, setup guide,
architecture diagrams, presentation, requirement matrix, limitations) with paths. Run `python3 -m pytest tests_halo -q -k "evidence or
deck or doc"` if such tests exist. Write W25_REPORT.md listing every number you placed and its source file.
