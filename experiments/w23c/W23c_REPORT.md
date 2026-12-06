# W23c implementation report

The recorded USB physical run received HTTP 200 and downloaded 32,768 bytes with source address `REDACTED_LAB_IP`. Both directions of the product and HALO-marked counters recorded zero packets. The orchestrator confirmed that Android sent the download over cellular because source-address binding alone did not select the hotspot network. The evidence is in the probe receipt (`hw/results/20261206T075811.239017Z/physical/phone-path-probe/download.json`) and the counter deltas (`hw/results/20261206T075811.239017Z/physical/phone-path-probe/download-delta.json`).

The USB preflight, path probe, and measured transfers now look up the phone interface holding the SSH-selected DHCP lease. The phone uses the Linux IPv4 interface ioctl to perform the lookup and checks that it can bind to the device before generating traffic. Curl and ping use the discovered interface, and successful curl transfers must report the lease address as their local IP. The shared workload also supports device binding for iperf3 and Python UDP probes, which continue to bind the source address. The pre-load proof still requires traffic in both directions through the product and HALO-marked paths before measured trials can start.

USB checkpoints record the detected tether device for live and manual restore checks. The comparison accepts deprecation and finite-lifetime transitions for existing dynamic IPv6 addresses on that tether, as well as the appearance or expiry of its IPv6 RA on-link prefix and default routes. It accepts an increase of exactly 20,000 on the otherwise identical `wlo1` main IPv4 DHCP default route. Raw snapshots remain available for inspection. Regression cases reproduce the recorded restore diff (`hw/results/20261206T075811.239017Z/physical/host/after-00/restore.diff`) and check that other changes still fail restore.

## Verification

- `python3 -m pytest tests_halo -q -k hw` with the existing `Codebase/.venv` on `PATH` passed with 113 tests and 538 deselected. The default interpreter lacked NumPy, Hypothesis, and FastAPI.
- `hw/run_usb_physical.sh --dry-run` completed. It showed device binding for the readiness probe, 19 phone curl invocations, and 38 latency pings. The dry run uses `wlan0` as its example interface name.
- Replaying the recorded before and after state snapshots through the USB comparison produced an exact match after normalization. `git diff --check` passed.

The Android ioctl lookup and end-to-end phone traffic still require a live physical run. The sandbox denied IPv4 socket creation, so the lookup was exercised with a mocked ioctl response. The implementation is uncommitted.
