# December 6, 2026 hardware failure and restoration notes

The December 6 campaign log records these attempts and restorations. Original paths are relative
to the HALO-Walk workspace. [PLAN.md](../../../experiments/PLAN.md)

| Evidence class | Attempt or investigation | Observation and restoration |
| --- | --- | --- |
| physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether) | `.orchestra/runs/hw/results/20261206T074250.650954Z` | The harness aborted when the USB upstream matched the venue uplink. Host restoration was verified. |
| physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether) | `.orchestra/runs/hw/results/20261206T075811.239017Z` | The pre-load path check aborted. The phone probe used cellular directly, and product counters and HALO flow counters stayed at zero. Venue Wi-Fi was restored. The recorded diff showed tether DHCP/RA churn and a NetworkManager metric penalty. The next harness revision bound phone traffic to `wlan0`. |
| physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether) | `.orchestra/runs/hw/results/20261206T080749.841164Z` | Path proof passed. All nine load trials failed at the download endpoint with HTTP 403 on 12 MB requests. Trial and stage restores verified. The regulatory domain read `98` after the run instead of the earlier beacon-derived `BR`. A reset to `00` and reassociation did not bring back `BR`. Station connectivity worked, and the log records reboot as the reset point. |
| physical (real phone Wi-Fi, real gateway, real cellular ISP via USB tether) | Guard and module cleanup after a later regulatory-domain restore error | The orchestrator removed the guard table and `nft_ct` and `nft_quota`, then verified cleanup. The regulatory domain still read `98`. |
| physical radio probe (RTL8852AE, Linux `rtw89`) | Six concurrent STA/AP attempts and the 13:20–13:27 IST investigation. Raw logs at `.orchestra/runs/hw/wifi_ap_test*.log`. | The second AP interface failed to come up while the STA was associated. NetworkManager left the vif unavailable, hostapd reported resource busy, and the same-channel P2P group owner dropped within one second. The temporary NetworkManager drop-in was removed and the host was clean. Concurrent STA/AP was infeasible on this tested setup. |
