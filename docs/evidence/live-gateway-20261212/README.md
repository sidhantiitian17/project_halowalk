# Live household gateway test · 2026-12-12

Physical test, not emulation. The laptop ran `hw.gateway` as a real Wi-Fi gateway (hostapd AP `HALO-Walk-WiFi`, 2.4 GHz channel 1, uplink over the home Wi-Fi), with the full HALO-Walk engine (Linux CAKE + nftables) and the live dashboard.

## Devices on the gateway

| Device | Activity | Classification |
| --- | --- | --- |
| Kodak Android TV | YouTube (Auto · 1080p60, QUIC/UDP 443) | Classifier abstained (QUIC); user corrected to STREAMING via the dashboard |
| OPPO phone | WhatsApp video call (peer on mobile data) | CALL, automatic |
| Dell Inspiron laptop | Zoom meeting, camera and mic on | CALL, automatic |

## Files

- `before-*.{txt,json}`: nft, tc, routes and sysctl snapshot before start
- `gateway.log`: gateway run log (start, mode/rate switches, stop and restore)
- `timeline.txt`: timestamped recording timeline with commands and results
- `measurements.json`: 30 ICMP probes from the OPPO phone through the gateway at 10 Mbit/s with six parallel downloads

## Results, stated honestly

- Automatic CALL detection of WhatsApp and Zoom from headers, sizes and timing only (no payload read).
- Laya plain-language intent granted as a bounded 30-minute lease that expires automatically.
- After stop, the host was restored: nft and qdiscs equal the snapshot (13 restores); only the default-route metric differed (600 vs 20600).
- ICMP A/B (`measurements.json`): static CAKE loss 6 %, avg 10.3 ms; HALO loss 0 %, avg 15.7 ms, max 64 ms. ICMP lands in the Best Effort tin, so this does **not** measure call-path latency; it is kept as recorded and is not a HALO latency claim.
- Found and fixed in this test: a rate or mode switch restarts the arm and existing flows were no longer tracked; fix `b58fa6c` flushes household conntrack after each arm start (unit tests pass; independent review pending).

Videos and personal recordings are not committed.
