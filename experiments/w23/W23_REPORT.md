# W23 phone hardware campaigns

**Status.** The runners, forwarding guard, scorer, and fake-runner tests are implemented. Both dry runs completed in the worker sandbox. The sandbox denied netlink and NetworkManager access, so the root-side runs, kernel rule validation, phone path proofs, and restore receipts are pending. There are no W23 hardware measurements yet. Independent review is pending. Changes are uncommitted.

## Root-side execution

Run these commands in the worktree from a local session. Both scripts use the checkout owner's existing Termux SSH identity with normal host-key verification. They write their receipts and scores under `hw/results/<timestamp>/`.

```bash
cd $HOME/halowalk/work/wt-w22
sudo env HALO_PYTHON=$HOME/halowalk/Codebase/.venv/bin/python3 ./hw/run_venue_hybrid.sh
```

**Hybrid user step.** Keep the OPPO at `REDACTED_LAB_IP` on the venue Wi-Fi with Termux sshd running. The laptop stays associated at `192.168.1.115`. No USB or hotspot change is needed.

The hybrid stage takes a fresh host snapshot, adds `hwwan` and its veth, and runs the iperf3 and UDP echo servers there. A single nftables transaction installs the forward filter and source-restricted DNAT for TCP 5201 and UDP 27015. The runner then enables IPv4 forwarding on the two test interfaces. It records the return route through `wlo1` and runs three repeats of off, static CAKE, and HALO. Each repeat has a 20-to-5 Mbit/s download bottleneck step. The shared shaping plan is 20 Mbit/s down and 4 Mbit/s up. CAKE isolates destination hosts on `wlo1`, and a venue gateway probe triggers rollback after sustained reachability loss. The scorer requires per-arm restoration, scoped nft counter increments, and CAKE tin increments for the shaped arms. HALO additionally requires its separate path table and open marking gate.

Read the latest hybrid `host/after-*/restore.diff` before preparing the USB stage. A failed workload with a clean diff can be followed by the next stage.

**USB user step.** Connect the OPPO by USB, enable USB tethering and mobile data, and leave Termux sshd running. Let the phone join the saved `HALO-Walk-Test` hotspot when it appears. Keep tethering enabled until the runner has verified the venue connection again.

```bash
cd $HOME/halowalk/work/wt-w22
sudo env HALO_PYTHON=$HOME/halowalk/Codebase/.venv/bin/python3 ./hw/run_usb_physical.sh
```

The USB snapshot includes the tether interface and venue association. The runner verifies a DHCP default route on the tether and makes a small HTTPS request bound to it before switching Wi-Fi profiles. It installs an independent filter before bringing up the existing NetworkManager shared hotspot. Phone forwarding stays blocked while the OPPO joins and the host checks the USB upstream. The USB public address must match its pre-switch value and differ from the venue public address. Two TTL-limited probes must show the tether gateway and a distinct next hop. Scoped `wlo1` counters must stay flat during these USB-bound probes. A 32 KiB HTTPS download bound to the phone's hotspot address then has to show HALO CAKE and path counter increments plus translated USB bytes. Failure of either path proof aborts the stage. A successful probe permits three repetitions of each arm, with HTTPS load and ICMP samples to `1.1.1.1` and the hotspot gateway. The runner re-blocks phone forwarding, brings down the hotspot, reconnects the venue profile by its existing name, checks association and venue-bound internet, and diffs the final host state against the snapshot.

Each USB load is capped at 12 MB of application payload, for 36 MB per arm per direction and 216 MB across the matrix. The runner counts USB RX and TX bytes, starting with the interface's existing counters so repeated work on the same tether link can only reduce the budget. It checks counters while a transfer runs, reserves 50 MB before starting a transfer, and stops at 800 MB. A shared nftables quota also drops USB ingress and egress above the remaining allowance while the guard is active. This accounting covers the host tether link, including probes and protocol overhead. Phone traffic that uses cellular directly is outside host USB accounting. The tether guard aborts if a bypass or loop is detected.

## Verification commands

```bash
cd $HOME/halowalk/work/wt-w22
./hw/run_venue_hybrid.sh --dry-run
./hw/run_usb_physical.sh --dry-run
$HOME/halowalk/Codebase/.venv/bin/python3 -B -m pytest -q tests_halo -k hw
```

The hardware selection passed 93 tests. Repository-wide collection with `-k hw` stopped on missing `laya` and `httpx` dependencies in two unrelated test files. With those files excluded, the hardware selection passed.

Each real invocation prints its result directory. To rescore it or take a fresh comparison after recovery, set `W23_RUN` to that printed directory and `W23_STAGE` to `hybrid` or `physical`.

```bash
sudo $HOME/halowalk/Codebase/.venv/bin/python3 -B -m analysis.score_hw --w23 "$W23_RUN"
sudo $HOME/halowalk/Codebase/.venv/bin/python3 -B -m hw.state restore "$W23_RUN/$W23_STAGE/host"
```

The second command records a comparison against the existing baseline. Automatic cleanup runs before this comparison in each campaign. If cleanup fails, inspect the stage's `failure.json`, latest `restore.diff`, and `guard.json` before manipulating any network state. The guard stays in place if its teardown cannot verify restoration. Keep the USB cable and tether active until the venue check and USB snapshot comparison are complete.
