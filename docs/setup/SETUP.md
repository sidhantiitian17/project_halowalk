# Set up HALO-Walk v2

Use a **disposable Linux VM or dedicated test machine with root access** for the rig and the demo. Never run them on a production host. The rig creates its own network namespaces and scopes its link, route, qdisc and nftables changes to them. The scenario harness also uses fixed runtime paths such as `/run/halo` and signals matching controller processes in S4 and S6. Give it exclusive use of the guest and run one rig or controller job at a time.

## Prerequisites

Use Ubuntu 24.04 with a 6.8-series kernel and its matching `linux-modules-extra` package. The locked evidence environment used the versions below. The stock Ubuntu installation commands use Python 3.12. To match the evidence interpreter, create the venv with Python 3.13.18 instead. [Recorded platform and versions](../../VERSIONS.lock)

| Component | Recorded version |
|---|---|
| Ubuntu | 24.04.5 LTS |
| Linux kernel | `6.8.0-149-generic`, Ubuntu image and extra modules `6.8.0-149.149` |
| QEMU | `8.2.2`, Ubuntu package build `1:8.2.2+ds-0ubuntu1.18` (historical evidence used TCG) |
| iproute2 / libbpf | `6.1.0` / `1.3.0` |
| nftables | `1.0.9` |
| iperf3 / cJSON | `3.16` / `1.7.15` |
| Python | `3.13.18` |

Install the test machine packages and load the required kernel features inside the guest. `conntrack` is the Ubuntu package name for the conntrack tools. `fping` is used by the upstream cake-autorate arm when available.

```bash
sudo apt-get update
sudo apt-get install -y "linux-modules-extra-$(uname -r)" \
  iproute2 nftables iperf3 conntrack iputils-ping fping ethtool curl \
  kmod procps util-linux build-essential python3.12 python3.12-venv

sudo modprobe -a sch_cake sch_htb sch_netem ifb act_ctinfo act_mirred \
  nf_tables nf_conntrack nf_conntrack_netlink nfnetlink_log veth bridge
```

`modprobe` should exit successfully. Check the running guest kernel and matching modules package if a module is missing. Use the following commands to record the installed versions.

```bash
uname -r
tc -V
nft --version
iperf3 --version
conntrack -V
```

## Build and run the unit tests

From the repository root as a regular user, create and use a venv. `httpx2` is an additional TestClient dependency for the pinned Starlette release and is outside the evidence lock.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-halo.txt httpx2
.venv/bin/python -m pip check
make
test -s halo/libhalo_sentinel.so
.venv/bin/python -m pytest tests_halo -q
```

The pinned packages are `xgboost==3.4.1`, `scikit-learn==1.9.1`, `numpy==2.5.3`, `scipy==1.18.1`, `matplotlib==3.11.2`, `fastapi==0.163.1`, `uvicorn==0.54.0`, `pydantic==2.13.5`, `starlette==1.7.0`, `pytest==9.1.1`, `hypothesis==6.170.15` and `pandas==3.0.5`. [Python requirements](../../requirements-halo.txt)

`pip check` should print `No broken requirements found.` The build produces `halo/libhalo_sentinel.so`. Pytest should exit zero with passing tests and any expected failures listed in its summary.

## Build the submission ZIP

From a clean checkout, run `scripts/make_submission_zip.sh`. It writes
`dist/halo-walk-submission-<shortrev>.zip` from the current commit and a
`.zip.sha256` checksum alongside it. The ZIP contains the committed source
under `halo-walk/`. Verify it from `dist/` with
`sha256sum -c halo-walk-submission-<shortrev>.zip.sha256`, replacing
`<shortrev>` with the revision in the filename. [Evidence archives and replay](REPLAY.md)

## Configuration

- For a manual controller launch in the gateway, pass `--plan-dl` and `--plan-ul` for the advertised link rates in Mbit/s, and `--safe-dl` and `--safe-ul` for the known safe fallback rates. The watchdog takes the same safe rates as its second and third arguments, after the heartbeat timeout in seconds. On the 20/4 Mbit/s rig, the scenario harness uses `--plan-dl 20 --plan-ul 4 --safe-dl 8 --safe-ul 1.6`. Use `--classifier heur` to select the heuristic and `--reflectors` to set the probe targets. The default reflectors are reachable in the rig. Demo runs use the scenario harness's rates and traffic profiles.
- The API reads `HALO_API_TOKEN` from the process environment. In the guest root shell, set a private token with `read -rsp 'API token: ' HALO_API_TOKEN`, press Enter, then `export HALO_API_TOKEN`. Keep real tokens out of the repository, command arguments and logs. For a manual API launch with the rig up, run `ip netns exec gw "$PWD/.venv/bin/python" -m halo.api`. Set `HALO_API_BIND` if the gateway LAN address differs from the rig default `10.0.0.1`.
- Read the dashboard at `http://10.0.0.1:8080/ui` from a browser inside the rig LAN namespace. Enter the API bearer token in the dashboard to load metrics and manage intents. Scripted scenario runs supply the harness's fictitious demo token `EXAMPLE-NOT-A-SECRET-0000`.

## Verify the rig and run S1

Run the remaining commands from the repository root in a **root shell inside the disposable guest**. First verify the 20 Mbit/s down, 4 Mbit/s up link with 10 ms of propagation delay in each direction.

```bash
rig/rig_up.sh 20 4 10
ip netns exec modem tc qdisc show dev m-gw
ip netns exec isp tc qdisc show dev i-modem
rig/rig_down.sh
```

Expect `rig up: down=20mbit up=4mbit delay=10ms/dir …`, a root `htb` qdisc and child `bfifo` on the modem, and a root `netem` qdisc with `delay 10ms` on the ISP interface. CAKE is installed in `gw` when a CAKE arm starts.

Next run one S1 heuristic arm with a 60-second timeout, including startup and evidence collection. S1 itself uses a 30-second call and adds the TCP download after six seconds.

```bash
scripts/demo.sh --stages S1:C3
```

While S1 runs, use a second guest root shell to check the gateway qdisc and the dashboard. Expect root `cake` on `lan0`, HTTP 200 for `/ui`, and a JSON document with `controller_heartbeat_age_s` for `/v1/health`. The namespace and API disappear when the stage ends.

```bash
ip netns exec gw tc -s qdisc show dev lan0
ip netns exec laptop curl -fsS -o /dev/null -w '%{http_code}\n' http://10.0.0.1:8080/ui
ip netns exec laptop curl -fsS http://10.0.0.1:8080/v1/health
```

Open the printed `summary.md`. The S1/C3 row should show `Completed`, added p99 call delay in milliseconds, and bulk goodput in Mbit/s. Inspect `results/raw/S1/C3/r01/meta.json` within the run directory for the seed and `start`, `load_on` and `end` timestamps. `call.csv`, `bulk.json` and the controller logs hold the raw observations. The registered M2 comparison stays pending with a single arm and repetition.

## Run the full demonstration

```bash
scripts/demo.sh --dry-run
scripts/demo.sh
```

The live run takes about 7–10 minutes on a typical KVM guest, with a 15-minute budget. It runs S1 (FIFO, static CAKE and HALO), S2 (static CAKE, upstream cake-autorate and HALO across the capacity drop), S4 (lease abuse and expiry), S6 (rollback and controller kill followed by SAFE), and S7 (IPv6 call and bulk). Use `--stages S4,S6,S7` for a subset or name an arm with `--stages S2:C2U`. Use `PYTHON=/absolute/path/to/venv/bin/python` to select a different interpreter. A dedicated bare-metal test machine requires explicit acknowledgment with `--i-know`. Root is required in all live runs.

Every invocation creates a fresh `demo/runs/<UTC-timestamp>-<suffix>/`. The script prints `summary.md` and `report/report.md` when done. `report/per_run.csv` holds the run metrics, `report/report.json` holds the exact scorer output and M1–M12 decisions, and `report/report_digest.txt` identifies the evaluated packet. `results/raw/` and `logs/` hold the original stage data and console output. The demo exits nonzero if a stage command fails, a reset fails, scoring fails or a stage lacks its required observations. Measured M-criterion verdicts are reported in the summary. Single-repetition comparisons are descriptive.

## Hardware tests without Ethernet

Run from the checkout root on the dedicated test gateway. Use the checkout owner's logged-in
NetworkManager desktop session and a local console, since the USB test temporarily disconnects venue Wi-Fi.
Build HALO first and have NetworkManager, `iw`, the kernel traffic-control tools, OpenSSH, and `iperf3`
available. The wrappers use the recorded bench configuration. Check the venue addresses, radio, hotspot
profile and phone SSH account against [the harness](../../hw/run_w23.py) and [its SSH launcher](../../hw/run.py)
before adapting the bench to a different network or phone.

### Phone setup and venue Wi-Fi

- On the Android handset, install Termux with Python, OpenSSH, `curl` and `iperf3` (`pkg install python openssh curl iperf3`). Run `sshd` in Termux and keep the session available. Authorize the checkout owner's public key in Termux and enroll the phone's verified SSH host key for both bench addresses. The checked-in launcher uses private-key path `REDACTED_SSH_PATH`, port `8022` and Termux account `REDACTED_TERMUX_USER`. Keep key material outside the checkout. [SSH launcher](../../hw/run.py)
- For **hybrid (physical phone over venue Wi-Fi, emulated WAN)**, join the phone and gateway to the venue Wi-Fi with client-to-client traffic enabled. The recorded bench used `REDACTED_LAB_IP` for the phone and `192.168.1.115` for the gateway. Keep tethering off throughout the run. [Venue preflight](../../hw/run_w23.py)

Set the two personal network details through the environment (fictitious examples in `.env.example`): `HALO_VENUE_SSID` is the venue Wi-Fi the gateway stays associated with, and `HALO_PHONE_USER` is the Termux account (`whoami` in Termux). Dry runs print placeholders when they are unset; real runs fail closed without them.

Preview the command without privileges, then run the campaign from the desktop user's terminal.

```bash
hw/run_venue_hybrid.sh --dry-run
sudo env HALO_PYTHON="$PWD/.venv/bin/python" HALO_VENUE_SSID="<venue SSID>" HALO_PHONE_USER="<Termux user>" hw/run_venue_hybrid.sh
```

### USB tether and gateway hotspot

- Prepare the saved NetworkManager connection `HALO-Walk-AP` for the gateway's Wi-Fi radio in AP mode. It must advertise `HALO-Walk-Test`, use shared IPv4 at `10.42.0.1/24`, and leave IPv6 sharing disabled. Save the credentials in the desktop account and provision the phone to auto-join the SSID when it appears. During that initial setup, use Android's Wi-Fi network details to find the handset's hotspot-side address for SSH host-key enrollment. Return the gateway to venue Wi-Fi before starting the campaign. The checked-in harness pins the radio to the recorded India regulatory domain during this stage. [Hotspot preflight and restoration](../../hw/run_w23.py)
- Start with the gateway connected to venue Wi-Fi. On the phone, disconnect from venue Wi-Fi, enable mobile data, connect the USB cable and enable USB tethering. Leave Termux SSH running. Join `HALO-Walk-Test` when it appears and accept Android's prompt to stay connected if it reports limited Internet access. Keep tethering enabled until the gateway's venue connection and restore check have completed. [USB preflight and phone path checks](../../hw/run_w23.py)

```bash
hw/run_usb_physical.sh --dry-run
sudo env HALO_PYTHON="$PWD/.venv/bin/python" HALO_VENUE_SSID="<venue SSID>" HALO_PHONE_USER="<Termux user>" hw/run_usb_physical.sh
```

For **physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether)**, reserve up to
the recorded campaign allowance of 1 GB of mobile data. The matrix schedules 30 MB of application data
per arm and direction. The completed run used about 327 MB of USB traffic through restoration,
including overhead and probes. The USB harness tracks link counters and stops opening new load when
the remaining allowance is insufficient. [Budget and run provenance](../../experiments/w25/W25_REPORT.md) · [Physical trial report](../evidence/hardware/20261206T081302.271358Z/W23_RESULTS.md)

### Restore and verify

The scripts write `hw/results/<run-id>/W23_RESULTS.md` and take a host snapshot for the selected mode.
Let the script finish cleanup on exit or interruption. For USB, verify that the hotspot is down and
the gateway has rejoined venue Wi-Fi before disabling phone tethering and rejoining the venue on the
handset. If the run reports a restore mismatch, inspect the recorded `restore.diff`. After the harness
has exited, verify against the outer checkpoint using the actual result directory and mode.

```bash
sudo .venv/bin/python -m hw.state restore "hw/results/${run_id}/${mode}/host"
```

Set `run_id` to the generated directory name and `mode` to `hybrid` or `physical`. The current hybrid
harness can report an inner checkpoint mismatch while the outer checkpoint verifies the host. Keep
the original stage verdict and record the outer verification alongside it.
[Known restore limitation](../limitations/LIMITATIONS.md#measurement-environment) · [Restore command](../../hw/state.py)
