# W22 — Wi-Fi-only physical testbed (HALO-Walk). Codex worker (sandboxed; no root; the orchestrator runs root steps).
Workspace: worktree impl/w22-wifi (from impl/w20-hwfix: W19/W20 hardware tooling under hw/, HALO_LAN/HALO_WAN configurable).
Leave edits uncommitted. Never read or copy SSH private keys or existing Wi-Fi/NetworkManager secrets.
NEW TOPOLOGY (user has no Ethernet): the laptop's only uplink is wlo1 = Wi-Fi CLIENT (managed) of the venue network "REDACTED_VENUE_SSID"
(5 GHz channel 161, 80 MHz). This Claude/Codex session depends on that uplink: it must NEVER drop. The RTL8852AE (rtw89) supports
`#{ managed } <= 1, #{ AP } <= 1, total <= 2, #channels <= 1` → a virtual AP on the SAME channel as the STA.
Design (simple, reversible):
1. hw/wifi_ap.sh up|down|status: `iw dev wlo1 interface add halo_ap type __ap`; create a NEW temporary NM connection
   `halowalk-wifi-test` (ifname halo_ap, mode ap, band a, channel = the STA's current channel read from `iw dev wlo1 info`, SSID
   `HALO-Walk-WiFi`, WPA2-PSK with a freshly generated random passphrase written to a 0600 file under ~/halowalk/.orchestra/runs/hw/ and
   printed once for the user, ipv4.method shared). NEVER modify existing NM profiles (HALO-Walk-AP, the venue profile). `down` deletes
   the temporary profile and the halo_ap interface. Before/after: verify the STA is still associated and can ping its default gateway;
   a background guard pings the uplink gateway every 2 s and, on > 10 s loss, immediately runs `down` + HALO restore.
2. Phone discovery: the OPPO joins HALO-Walk-WiFi (the user does this once); read its address from NM's dnsmasq lease file for halo_ap;
   ssh with exactly: ssh -i REDACTED_SSH_PATH -p 8022 -o BatchMode=yes REDACTED_TERMUX_USER@<leased IP>.
3. Pinned baseline for THIS topology: take a fresh snapshot (existing hw snapshot tooling) before creating halo_ap; final restore must match it.
4. Stages with LAN=halo_ap: (a) hybrid — emulated WAN netns via veth (existing hybrid.sh), arms off/static/HALO, ≥3 reps, path counters
   (own table, from W20) + CAKE tin counters on halo_ap must increase in HALO arms; (b) physical — WAN = wlo1 (real venue Wi-Fi → ISP):
   phone latency probes to the venue gateway and 1.1.1.1 under bounded download/upload (≤ 200 MB per arm per direction), arms
   off/static/HALO, ≥3 reps; HALO shapes halo_ap egress (download) and wlo1 egress (upload) at rates measured once at start (bounded
   speed probe) — label class "physical (Wi-Fi uplink, real gateway, real ISP)"; never relabel. CAKE on wlo1 must be removed on every exit.
5. `hw/run_wifi.sh [--dry-run]`: preflight → snapshot → wifi_ap up → wait for phone lease (print SSID/passphrase file path, wait up to
   10 min) → hybrid → physical → restore → wifi_ap down → final diff vs pinned baseline; every stage failure recorded and the campaign
   continues after restore. Scoring via analysis/score_hw.py; report HW_WIFI_REPORT.md under the results dir.
Tests: dry-run, fake-runner tests (STA-loss guard triggers down; restore removes CAKE from wlo1/halo_ap). `python3 -m pytest tests_halo -q -k hw`.
Write W22_REPORT.md with the exact root command and the one-time phone step for the user.
