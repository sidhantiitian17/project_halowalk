# W18 bare-metal testbed

Run from the W18 worktree using the project Python environment on the laptop.

```bash
cd $HOME/halowalk/work/wt-hw
sudo env HW_PYTHON=$HOME/halowalk/Codebase/.venv/bin/python3 bash hw/run_all.sh
```

Allow about **5–8 minutes** under normal testbed conditions. The three native S1 arms run for 30 seconds each. The hybrid arms run two 22-second iperf3 transfers each. The physical arms are byte-bounded and curl has a 60-second deadline per transfer. The physical phase can take several additional minutes on a slow link.

`bash hw/run_all.sh --dry-run` prints the sequence without requiring root, using SSH, invoking network commands, or creating results. `hw/native_rig.sh`, `hw/hybrid.sh`, and `hw/physical.sh` can run as standalone root entry points with the same preflight and cleanup. The OPPO needs Termux `python3`, iperf3 3.22.1 and IPv4 ping with source binding. The physical phase also needs curl 8.4 or newer. SSH uses the checkout owner's provisioned identity and host-key configuration. The laptop must already have the stated addresses and the active `HALO-Walk-AP` NetworkManager shared connection with IPv4 forwarding.

## Runs and evidence

- **Native emulation** runs existing S1 with C0, C1 and C3 directly on the host kernel. The rig gets private mount and PID namespaces, isolated `/run` and `/tmp`, and gateway-local networking. The host checkpoint verifies that host interfaces, addresses, routes, rules and queues match after teardown. S1 contributes loaded call one-way delay and loaded download goodput.
- **Hybrid (physical client)** uses the OPPO over `wlo1` and the routed `hwwan` namespace behind `veth-host`. The default bottleneck is 20/4 Mbit/s with 10 ms netem in each direction. Both bottleneck queues, including the upload IFB, live inside `hwwan`. Add `--step` for a 20→5 Mbit/s download step timed 10 seconds after the download SSH command starts, or `--no-bottleneck` to omit HTB and netem. The phone runs reverse and forward TCP iperf3 and sends concurrent UDP echo probes. C3 uses four timestamp reflector addresses in `hwwan`.
- **Physical** uses the OPPO, `wlo1`, `eno1`, the router and Cloudflare's published HTTPS speed-test endpoints. The phone pings `192.168.1.1` and `1.1.1.1` during each transfer. Each arm requests 60 MB down and posts 12 MB up, for 216 MB total application payload over all three arms, plus protocol overhead and probes. The physical shaping plan is 100/100 Mbit/s, derived from the Ethernet link rate. C3 runs the heuristic classifier, shapers and watchdog with active timestamp probing disabled because this path has no provisioned HALO reflectors. Treat it as evidence for physical enforcement and classification with the estimator's reflector-loss hold behavior. [Cloudflare speed-test API](https://github.com/cloudflare/speedtest/blob/main/README.md)

The hardware scripts set `HALO_LAN=wlo1`, `HALO_WAN=veth-host` or `eno1`, and `HALO_LAN_CIDRS=10.42.0.0/24`. The default product interface names are `lan0` and `wan0`. `HALO_LAN_CIDRS` accepts space-separated IPv4 and IPv6 prefixes when a deployment uses different LAN addresses. An intent API launched on this hotspot uses `HALO_API_BIND=10.42.0.1`.

Results go to `hw/results/<UTC timestamp>/`. The off arms use the original queues and require bidirectional nft load-counter growth. The CAKE arms also require tin packets and bytes to increase on LAN and WAN. The C3 counters count packets after HALO's marking hook and verification requires the HALO gate to be open. `score.md` reports p50, p95, p99, loss, sample counts and goodput per arm and class. It distinguishes S1 call one-way delay, hybrid UDP round-trip time, and physical ICMP round-trip time. The existing Case Study 3 acceptance criteria apply as before.

## Restoration

Each hardware test installs signal handlers and runs rollback and read-back on exit. It journals owned changes and verifies them against the original host checkpoint. The checkpoint saves detailed IPv4/IPv6 address, route and rule dumps, tc configuration for every host interface including existing IFBs, the complete nft ruleset, relevant sysctls, active NM profiles, namespace identities and loaded module names. The comparison uses network configuration for IP and tc, excluding advancing address/route countdowns, tc reference counts and fq_codel's runtime flow buckets. The underlying IP and tc dumps are preserved. The complete nft text is checked verbatim. Any configuration diff or cleanup error stops the run and is written to `host/after-*/restore.diff`.

Rollback removes owned tables, the W18 monitor and hybrid namespace, and W18 shapers and filters. It restores conntrack accounting and the recorded original queue configurations, then attempts ordinary unloads of newly loaded test modules. NM profiles, the existing NAT ruleset and the router are read-only dependencies.

`hw/snapshot.sh CHECKPOINT` and `hw/restore.sh CHECKPOINT` operate as root on a checkpoint directory inside the worktree. An interrupted stage or arm retains its checkpoint and ownership journal. After a forced process kill, stop any surviving test controller/watchdog before invoking `hw/restore.sh` on the innermost affected checkpoint, then restore its enclosing checkpoint.

## Validation

`make`, `bash -n` on every W18 shell entry point, `git diff --check`, and all dry-run entry points passed. The focused pytest run passed 206 tests, including the 11 W18 tests. The scorer produced all three sections from existing S1 records and synthetic phone fixtures.

The full `python3 -m pytest tests_halo -q` run encountered three socket-permission failures and timed out in an API TestClient test. The same failures and stall reproduced on the unchanged branch baseline. Live kernel shaping, phone traffic and host restore read-back require the orchestrator run above. Live results and independent review are pending.
