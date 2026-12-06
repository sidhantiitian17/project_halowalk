# W22 Wi-Fi-only testbed

Keep the laptop connected to the venue network `REDACTED_VENUE_SSID` on `wlo1`. The orchestrator runs this command from a local terminal on the testbed.

```sh
cd $HOME/halowalk/work/wt-w22
sudo env HW_PYTHON=$HOME/halowalk/Codebase/.venv/bin/python3 ./hw/run_wifi.sh
```

When the runner prints the passphrase, join **HALO-Walk-WiFi** once on the OPPO and keep Termux's SSH server running on port 8022. The runner waits up to 10 minutes, checks the associated phone's DHCP lease, and uses the existing Termux SSH identity. The freshly generated passphrase is also available in the printed 0600 file under `~/halowalk/.orchestra/runs/hw/`, after the `802-11-wireless-security.psk:` prefix.

SSH uses the worktree owner's existing host-key trust settings. If the OPPO receives a new address and SSH cannot verify its key, see `phone-preflight.json.stderr` in the result directory.

## Results

- The hybrid stage runs three repetitions of off, static, and HALO through the emulated WAN namespace. The HALO trials require bidirectional forwarding counters and advancing CAKE tin counters on `halo_ap` and the veth.
- The **physical (Wi-Fi uplink, real gateway, real ISP)** stage runs the same three arms with three repetitions. It measures the plan rates once before physical trials, uses `halo_ap` for download shaping and `wlo1` for upload shaping, and probes the venue gateway and `1.1.1.1` under each transfer. The HTTPS payload caps are 180 MB down and 36 MB up per arm. Calibration is separate and uses up to 60 MB down and 12 MB up.
- Read `hw/results/<timestamp>/HW_WIFI_REPORT.md` for trial scores, failures, and restore receipts. The last `host/after-*/restore.diff` compares the final host with the fresh snapshot captured before AP creation. An empty file records a clean comparison.
- The guard checks venue association and gateway reachability every two seconds. Sustained loss triggers shutdown and rollback. If the launcher is killed with SIGKILL, use the interrupted-process recovery guidance in [hw/RECOVERY.md](../../hw/RECOVERY.md).

## Worker verification

`hw/run_wifi.sh --dry-run` passed. The project virtual environment ran `python3 -m pytest tests_halo -q -k hw` with 89 passing tests and 538 deselected. Fake-runner coverage includes campaign ordering, continuation after a restored stage failure, and removal of both CAKE roots and the temporary AP after a simulated uplink loss.

The privileged campaign and live phone association require the orchestrator on the testbed. Independent review and live validation are pending.
