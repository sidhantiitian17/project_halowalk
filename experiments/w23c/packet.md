# W23c — make the phone's test traffic use the HALO hotspot (HALO-Walk). Codex worker, sandboxed; orchestrator runs root. Leave edits uncommitted.
Workspace ~/halowalk/work/wt-w22 (branch impl/w22-wifi at 7e2041f). Evidence: hw/results/20261206T075811.239017Z/physical/ (abort.json,
failure.json, phone-path-probe/{download.json,download-delta.json,product-path.nft,path.nft}, host/after-00/restore.diff).
Finding (orchestrator, verified): the phone (Android 15, kernel 6.6) joined HALO-Walk-Test as REDACTED_LAB_IP, but its probe curl (source
REDACTED_LAB_IP, HTTP 200, 32 KB) left via cellular: product path counters (no mark condition) and HALO flows were 0. Android routes per
network (fwmark), not by source address; the hotspot is not the phone's default network ("no internet"). On the phone, unprivileged
SO_BINDTODEVICE to "wlan0" WORKS (python setsockopt(SOL_SOCKET,25,b"wlan0") ok) and Termux iperf3 has --bind-dev.
1. All phone-side traffic generators/probes in the USB physical stage (curl downloads/uploads, iperf3, UDP/latency probes, ping if used)
   must bind to the phone's Wi-Fi DEVICE (detect the interface holding the 10.42.0.x lease, normally wlan0): curl --interface <dev>,
   iperf3 --bind-dev <dev>, python probes via SO_BINDTODEVICE; ping -I <dev>. Keep the source-address check too. The pre-load path proof
   stays as strict as now (both product counters and HALO marks must advance); never relax it.
2. Restore comparison churn caused by the USB tether itself (DHCP/RA renewals on the tether interface: IPv6 address lifetimes/deprecated
   flag, RA-learned prefix routes on the tether, and NetworkManager's +20000 connectivity metric penalty on the wlo1 default route right
   after reconnect) must not fail the restore; normalise ONLY those fields for the tether interface / that penalty, keep every other
   comparison exact. Add tests with these exact diff shapes (from restore.diff above).
Tests: python3 -m pytest tests_halo -q -k hw; dry run hw/run_usb_physical.sh. Write W23c_REPORT.md.
