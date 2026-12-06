# W18 — native hardware testbed (bare-metal laptop) — HALO-Walk, Case Study 3. Codex worker.
Workspace: current dir = worktree `impl/hw` (from v3-final). Write only here; leave edits uncommitted. You must NOT run anything as root
or change this machine's network; you write scripts that the orchestrator runs as root later. Never read or copy ~/.ssh private keys.
Physical testbed (user): Ubuntu laptop (kernel 7.0, bare metal), WAN = Ethernet `eno1` (100 Mbit/s to the home router,
REDACTED_LAB_IP/24), LAN = Wi-Fi `wlo1` running NetworkManager hotspot "HALO-Walk-Test"/con "HALO-Walk-AP" (10.42.0.1/24, NM shared/NAT).
Client: OPPO Android phone REDACTED_LAB_IP, Termux, iperf3 3.22.1, reachable with
`ssh -i REDACTED_SSH_PATH -p 8022 -o BatchMode=yes REDACTED_EMAIL` (use exactly this; key path only, never its contents).
Current qdiscs: wlo1 noqueue, eno1 fq_codel.
Build (simple, reversible, root scripts under hw/):
1. Product: make LAN/WAN interface names configurable (env HALO_LAN/HALO_WAN, default lan0/wan0) across halo/ (enforcer, controller,
   sentinel/NFLOG, watchdog, api) without behaviour change; tests.
2. `hw/snapshot.sh` + `hw/restore.sh`: record and restore EXACTLY the host network state (ip addr/route/rule -4/-6, tc qdisc/class/filter
   for eno1/wlo1/ifb*, full `nft list ruleset`, relevant sysctls, nmcli active connections, loaded modules list); restore removes only
   what HALO/tests added (inet halo table, ifb, qdiscs → original kinds, netns created by tests), never touches NM connections or the
   router, then diffs against the snapshot and exits non-zero on any difference. Trap-based: every test script calls restore on exit.
3. `hw/native_rig.sh`: the existing namespace rig (rig/rig_up.sh, scenarios/run.py) on the HOST kernel — prefixes/teardown already scoped;
   verify no host interface is touched. Class = "native emulation".
4. `hw/hybrid.sh`: physical Wi-Fi client + real gateway enforcement + emulated WAN: create netns `hwwan` (veth to host, routed,
   no NAT change to NM), iperf3/UDP-echo servers inside it, optional HTB+netem bottleneck there (e.g. 20/4 Mbit/s and a 20→5 step);
   HALO runs on the host with HALO_LAN=wlo1, HALO_WAN=veth-host; the phone runs iperf3 download/upload + a UDP latency probe
   (write a tiny stdlib Python probe pushed to the phone via ssh, or use ping) against hwwan servers. Arms: off (original qdisc),
   static CAKE, HALO C3. Class = "hybrid (physical client)".
5. `hw/physical.sh`: fully physical path phone → wlo1 → eno1 → router → Internet: phone pings the router 192.168.1.1 and 1.1.1.1 while a
   bounded download (≤ 200 MB per arm, e.g. a public speed-test file) and an upload run; arms off/static/HALO; measure latency under load.
   Class = "physical". Keep total Internet transfer small and polite.
6. Every script: preflight (ssh reachability, iperf3 version, interface up, NM hotspot active), verify traffic traverses enforcement
   (tc -s on wlo1 CAKE tins and nft counters before/after must increase; fail otherwise), results to hw/results/<ts>/ with a class
   label, and restore+diff at the end. A top-level `hw/run_all.sh [--dry-run]` runs preflight → native → hybrid → physical → restore.
7. Scoring: `analysis/score_hw.py` (latency under load p50/p95/p99, loss, throughput, per arm, per class) → markdown.
Tests: dry-run mode prints all commands; shellcheck-style `bash -n`; unit tests for config + parsers. `python3 -m pytest tests_halo -q`.
Write W18_REPORT.md with the exact root command the orchestrator runs and expected duration. No acceptance-criteria changes.
