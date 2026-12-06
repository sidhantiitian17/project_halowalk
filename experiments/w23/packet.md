# W23 — feasible bare-metal phone tests without Ethernet (HALO-Walk). Codex worker, sandboxed (orchestrator runs root steps).
Workspace: worktree ~/halowalk/work/wt-w22 (branch impl/w22-wifi: W19/W20/W22/W22b hw tooling; AP-concurrency attempts proved the rtw89
driver refuses an AP vif while the STA is associated — keep that code but it is not used). Leave edits uncommitted. Never read/copy SSH keys
or stored Wi-Fi secrets. Phone: OPPO, Termux, ssh -i REDACTED_SSH_PATH -p 8022 -o BatchMode=yes REDACTED_TERMUX_USER@<ip> (iperf3 3.22.1, python3).
User authorisation: hybrid + USB-tethered physical testing, ≤ 1 GB mobile data TOTAL (budget it: track bytes, stop before 900 MB), restore
everything. User requirement: FIX THE MISSING FORWARD FILTERING before enabling any AP/NAT (security review of hw/wifi_ap.py: our NAT tables
must come with a forward filter that only allows the test paths: LAN→WAN for the test subnet, established/related back, drop the rest that
touches the test interfaces; never broaden forwarding beyond the baseline).
A) HYBRID over the venue Wi-Fi (no user action): phone at REDACTED_LAB_IP on venue Wi-Fi "REDACTED_VENUE_SSID"; laptop wlo1 (STA,
192.168.1.115) stays the uplink. Create netns hwwan (veth) with iperf3/UDP-echo servers and an HTB/netem emulated WAN bottleneck; DNAT a few
fixed ports on the laptop's wlo1 address to the hwwan servers (restricted to source REDACTED_LAB_IP) + matching forward filter. HALO with
HALO_LAN=wlo1 (download egress toward the phone), HALO_WAN=veth-host (upload egress). Arms off/static/HALO, ≥3 reps, capacity-step case;
prove enforcement (CAKE tin counters on wlo1 and path counters in their own table increase in HALO arms) and that responses go to the phone
via wlo1. CAKE on wlo1 must never be left installed; rate it so the laptop's own uplink is not starved. Class: "hybrid (physical phone over
venue Wi-Fi, emulated WAN)".
B) USB-TETHERED PHYSICAL: user connects the OPPO by USB with USB tethering on → host interface (detect: usb0/enx*, rndis_host/cdc_ncm),
DHCP from the phone; FIRST verify host internet works via that interface (default route there, curl a small URL), THEN switch wlo1 from the
venue STA to the existing NM hotspot profile "HALO-Walk-AP" (SSID HALO-Walk-Test, NM shared mode = its own forward filter; do NOT modify the
profile); the phone joins HALO-Walk-Test (saved). HALO_LAN=wlo1, HALO_WAN=<usb iface>. LOOP/BYPASS CHECKS before any load: (1) the phone's
tether upstream must be cellular, not the HALO hotspot — prove with the public IP seen from the host via usb0 vs. a traceroute/TTL check,
and that host traffic via usb does not re-enter wlo1 (nft/tc counters on wlo1 stay flat for host-originated probes); (2) the phone's test
traffic must leave via Wi-Fi through the laptop — bind iperf3/curl/probe to the phone's Wi-Fi address (-B) and prove with wlo1 CAKE/path
counters + usb-side counters that it traverses HALO; if Android routes it over cellular directly or a loop appears, ABORT that stage, restore,
and record "bypass/loop" as the result (never measure through a bypass). Physical arms off/static/HALO, ≥3 reps, bounded transfers (≤ 40 MB
per arm per direction), latency probes to 1.1.1.1 and the phone-side gateway under load. Class "physical (real phone Wi-Fi, real gateway,
real cellular ISP via USB tether)". Afterwards: hotspot down, reconnect wlo1 to the venue profile (`nmcli con up` the venue profile by its
existing name; do not edit it), verify venue association + internet, then the user may disable tethering.
Both stages: fresh pinned baseline first; restore + diff after each stage; every failure recorded, campaign continues after restore.
Scripts: hw/run_venue_hybrid.sh and hw/run_usb_physical.sh [--dry-run], each printing the exact one-time user step; analysis/score_hw.py
classes. Tests with fake runners (loop detected → abort+restore; data budget stop; forward filter present before NAT). `pytest -q -k hw`.
Write W23_REPORT.md with exact root commands.
