# W22b Wi-Fi AP

The previous root run created `halo_ap` while `wlo1` stayed associated. NetworkManager then refused to activate the AP because it considered the interface unavailable. The Wi-Fi harness now starts hostapd directly on the virtual interface.

- hostapd uses nl80211, WPA2-PSK, and SSID `HALO-Walk-WiFi`. It uses the venue STA's 5 GHz channel and derives HT/VHT settings from the reported channel width and center frequencies. The configuration and control socket live in a private run directory. Startup prints the path to the generated passphrase file, which retains checkout-owner access and mode `0600`.
- `halo_ap` uses `10.43.0.1/24`. dnsmasq binds to that interface, excludes loopback, disables DNS service, and offers `10.43.0.10–10.43.0.50`. DHCP advertises the AP as the router and the IPv4 resolvers reported for `wlo1`. Phone discovery checks the result directory's `dnsmasq.leases` against associated stations before verifying the phone over SSH.
- The temporary `ip halo_wifi_nat` table masquerades `10.43.0.0/24` out `wlo1`. Rollback uses the recorded daemon PIDs and process start times, removes the NAT table and AP address and interface, restores the pinned IPv4 forwarding settings, and verifies the venue association, default route, and gateway. The uplink-loss guard remains active during setup and the campaign and runs separately for the standalone AP.

## Verification

- `python3 -m pytest tests_halo -q -k hw` with the existing `Codebase/.venv` on `PATH` passed with 89 tests and 538 deselected. The default interpreter lacked the dependencies required to collect the suite.
- The fake runner exercises startup through guard-triggered rollback, including daemon receipts, NAT, forwarding restoration, CAKE cleanup, and decimal `freq: 5805.0` output.
- The campaign and standalone `up`, `down`, and `status` dry runs completed. The installed dnsmasq accepted the DHCP arguments with `--test`. An unprivileged process check confirmed that cleanup skipped a mismatched start time and sent SIGTERM for the matching PID.

Live AP startup, phone association, DHCP, forwarded traffic, and host restoration still need the orchestrator's privileged hardware run. Independent review remains pending. Changes are left uncommitted.
