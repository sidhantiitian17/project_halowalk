# W22b — make the Wi-Fi test AP work without NetworkManager (HALO-Walk). Codex worker, sandboxed (orchestrator runs root).
Workspace: worktree ~/halowalk/work/wt-w22 (branch impl/w22-wifi, your W22 tooling + orchestrator fix b5c245f). Leave edits uncommitted.
Live result (root run log ~/halowalk/.orchestra/runs/hw/wifi_run2.log): preflight passed, `iw dev wlo1 interface add halo_ap type __ap`
worked and the STA uplink stayed associated, but `nmcli connection up ... ifname halo_ap` failed: "device is not available";
`nmcli dev set halo_ap managed yes` keeps it `unavailable` (NM/wpa_supplicant does not take over the externally created vif).
Replace the NM AP path with: hostapd (installed: /usr/sbin/hostapd) on halo_ap (driver nl80211, hw_mode a, channel = STA channel,
ieee80211n/ac as the STA width allows, WPA2-PSK, SSID HALO-Walk-WiFi, generated passphrase file as now, ctrl_interface in a private
run dir), a static address 10.43.0.1/24 on halo_ap, dnsmasq (installed) bound ONLY to halo_ap (bind-interfaces, except-interface=lo,
port=0 i.e. DHCP only, range 10.43.0.10-50, lease file in the result dir, dhcp-option router/dns = 10.43.0.1 and the STA's resolver),
and NAT for 10.43.0.0/24 out wlo1 in a dedicated nft table `ip halo_wifi_nat` (masquerade) + net.ipv4.ip_forward already 1 (record
and restore anyway). Phone discovery from that lease file. `down` must stop hostapd/dnsmasq (pids recorded), delete the nft table,
flush the address and delete halo_ap, then verify the STA is still associated (accept `freq: 5805.0`). Keep the uplink-loss guard.
No NM profile is created anymore (remove that code). Update tests (fake runner) and dry-run. `python3 -m pytest tests_halo -q -k hw`.
Write W22b_REPORT.md.
