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

## Hybrid inner-checkpoint defect: root cause and fix (post-hoc, 2026-12-07, branch `polish/final`)

**Root cause.** `hw.state.restore(path, active=True)` rolled back every active checkpoint whose `path.parent` lay under
the restoring checkpoint's `path.parent`. The stage checkpoint `hybrid/host` and the nested `hybrid/network-host`
share the parent `hybrid/`, so leaving `network-host` also rolled back the outer checkpoint's ownership. That included
its module claim, measured against the outer baseline taken *before* the guard table was installed. The harness
therefore tried to unload `nft_nat`/`nft_ct` while the guard table still held them, and the inner restore failed. This
was a harness ordering defect, not host residue: the outer snapshot verified clean.

**Fix.** `hw/state.py` `restore()` now rolls back only the restoring checkpoint and the checkpoints opened after it.
Regression test: `tests_halo/test_hw.py::test_hw_inner_sibling_checkpoint_does_not_roll_back_outer_ownership`. It
failed before the fix and passes after it.

**Re-run (POST-HOC, 2026-12-07, branch `polish/final`).** Hybrid (physical phone over venue Wi-Fi, emulated WAN),
3 arms × 3 reps, same harness settings as `20261206T082959.527331Z`. Phone and gateway addresses come from DHCP, so the
harness now reads them from `HALO_PHONE_IP` and the live interface, and the scorer anchors trial identity to the stage's
own `phone-return-route.json`. Archived campaigns rescore byte-identically.
- `20261207T112413.560789Z`: aborted in preflight. A USB tether held the default route, not `wlo1`. Host restored and verified.
- `20261207T112925.103356Z`: aborted in preflight. The operator's `.env` named the wrong SSID. Host restored and verified.
- `20261207T112945.008092Z`: **9/9 trials verified, every trial checkpoint, `network-host` and the stage `host` restored
  and verified, campaign COMPLETE.** The harness's own scorer at run time still used the fixed placeholder addresses and
  reported identity mismatches ([as written](20261207T112945.008092Z/W23_RESULTS_harness_scorer.md)). The rescored report with the corrected
  scorer is [W23_RESULTS.md](20261207T112945.008092Z/W23_RESULTS.md).
