# W19 — EXECUTE the native hardware campaign (HALO-Walk, Case Study 3). Codex worker with host access.
You run on the user's bare-metal Ubuntu laptop with passwordless sudo (temporary; expires 01:52 IST). The user explicitly authorised
controlled, REVERSIBLE native networking configuration and testing, and requires the original network configuration to be restored.
Working directory: git worktree ~/halowalk/work/wt-hw (branch impl/hw = v3-final + W18 hardware tooling under hw/, analysis/score_hw.py,
configurable HALO_LAN/HALO_WAN). Read hw/ scripts and W18's report (~/halowalk/.orchestra/runs/impl/w18-hw/W18_REPORT.md) first.

## HARD SAFETY RULES (any violation = stop and restore)
- Never format/partition disks, touch Windows partitions, change sudoers, users, SSH config, firewall policy beyond the HALO test
  tables, NetworkManager connection profiles, Wi-Fi/hotspot settings, or the home router. Never reboot.
- Never read, print or copy ~/.ssh private keys; use only: ssh -i REDACTED_SSH_PATH -p 8022 -o BatchMode=yes REDACTED_EMAIL
- Only add: HALO's `inet halo` nft table and test tables, CAKE/HTB/netem qdiscs on wlo1/eno1/test veths, ifb devices, test netns,
  test veths, sysctls needed (record and restore originals). Everything must be removed by the restore step.
- Reference baseline (taken by the orchestrator, read-only): ~/halowalk/.orchestra/runs/hw/baseline-20261202T102325Z/ (tc.txt, nft.txt,
  sysctl.txt, netns.txt, links.txt, nm_active.txt, routes.txt). After EVERY stage run hw/restore.sh and also compare against this
  baseline (tc on eno1/wlo1, full nft ruleset, sysctls, netns list, link list, NM active connections). Do not start the next stage
  until the state matches; if it does not, fix and re-verify; if you cannot, run restore, stop, and report.
- Internet traffic in the physical stage: polite and bounded (≤ 200 MB per arm per direction, a few minutes total).

## Run in order (fix script bugs in the worktree as needed; keep each fix minimal; record every attempt, failures included)
0. Preflight: phone ssh, iperf3 3.22.1 on phone, wlo1 AP active (HALO-Walk-Test), eno1 up, sudo -n works, baseline snapshot.
1. NATIVE EMULATION: existing namespace rig on the host kernel (hw/native_rig.sh): at least S1 {C0,C1,C3}, S2 {C1,C3}, S4 C3, S6 C3,
   S7 C3, CPU {C1,C3}, ×3 reps each (more if time). Label class "native-emulation (host kernel, namespaces)".
2. HYBRID: physical phone over real Wi-Fi + real gateway enforcement on wlo1 + emulated WAN netns (hw/hybrid.sh): arms off (original
   qdisc), static CAKE, HALO C3; call-like UDP latency probe from phone + concurrent phone download (and upload); a capacity-step case;
   ≥ 3 reps per arm. PROVE enforcement: tc -s on wlo1 CAKE tin counters and nft `inet halo` counters increase during HALO arms.
   Label "hybrid (physical client, emulated WAN)".
3. PHYSICAL: phone → wlo1 → eno1 → router → Internet (hw/physical.sh): latency to router 192.168.1.1 and 1.1.1.1 under a bounded download
   and upload, arms off/static/HALO, ≥ 3 reps. Prove enforcement as above. Label "physical (real Wi-Fi, real gateway, real ISP)".
4. Score with analysis/score_hw.py; write hw/results/<timestamp>/ (raw + summary) and `HW_RUN_REPORT.md` in the worktree root:
   per class and arm: latency under load p50/p95/p99, loss, throughput, enforcement proof, restore-diff result per stage, every failure
   and fix. Never relabel emulation as physical. No acceptance-criteria changes; report negative results as they are.
5. Final: run restore, print a final diff against the baseline, and leave the host exactly as the baseline (except files under ~/halowalk).
