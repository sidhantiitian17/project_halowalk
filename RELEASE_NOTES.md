# Halo Gateway 1.0.0

The first installable release of Halo Gateway for **Ubuntu 24.04 LTS (amd64)**. It packages HALO (Household Adaptive
Link Orchestration), an intent-aware adaptive QoS engine for mixed home broadband traffic (Tata Elxsi Case Study 3):
it classifies traffic without reading payloads, follows the link capacity, shapes and schedules fairly with Linux
CAKE, verifies and rolls back its own changes, and lets you prioritise a call for a while without starving bulk traffic.

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/sidhantiitian17/project_halowalk/main/install.sh | bash
```

Or download `halo-gateway_amd64.deb` below, double-click it and press **Install** in App Center.
Then open **Halo Gateway** from the app grid. See [QUICKSTART.md](QUICKSTART.md) for the full walkthrough.

## What's new

- **One package, one launcher.** A Debian package with its own Python runtime, an app-grid launcher with the Halo
  logo, and a `halo-gateway` command (`setup`, `doctor`, `start`, `stop`, `status`, `demo`). Nothing starts at boot.
- **Guided setup.** A five-step setup page checks the laptop, picks the internet connection, asks for the plan speed,
  lists every temporary network change for explicit approval, then starts the gateway.
- **Automatic detection.** The Wi-Fi interface and the network you are connected to are detected; no manual settings.
- **Ethernet uplink.** With a wired internet connection, the Wi-Fi card only hosts HALO-Walk-WiFi, so more laptops work.
- **Dashboard controls.** A Gateway page with the Wi-Fi password and join QR code, Static/HALO switch, plan-speed
  setting, results export and Stop, plus a Live/Emulated banner on every page.
- **Live capacity estimation.** In HALO mode the controller probes public servers' round-trip time to follow the
  real link capacity below your plan speed.
- **Optional IPv6** for devices on HALO-Walk-WiFi (`HALO_IPV6=on`).
- **3D explainer** served by the gateway and linked from the setup and the dashboard.
- **Demo Mode** in an Ubuntu 24.04 VM for laptops that cannot host a network.

## Safety

Network settings are saved before any change and restored and verified on stop, uninstall, crash recovery or uplink
loss. The dashboard API needs a token, controls need an admin token, and exports contain no credentials.

## Tested

- 1274 automated tests pass.
- On a physical Ubuntu 24.04 laptop: an end-to-end check (`scripts/e2e_gateway.py`) started the real gateway, checked
  the network, API, probes, controls and export, then verified the restore, with IPv4 and with IPv6. A phone joined
  HALO-Walk-WiFi and appeared on the dashboard.
- In a clean Ubuntu 24.04 VM: install, compatibility check and a Demo Mode run.

## Known limitations

- Ubuntu 24.04 amd64 only. Only devices joined to HALO-Walk-WiFi are managed.
- Live capacity estimation is validated in emulation only; on a real ISP the plan speed you enter is the ceiling.
- The Ethernet-uplink and IPv6 live paths are not yet tested on hardware.
- Hosting Wi-Fi on the same card that connects to the internet shares airtime; live numbers are demonstrations, not
  benchmarks.

## Files

| File | What it is |
|---|---|
| `halo-gateway_amd64.deb` | The package (same file as `halo-gateway_1.0.0_amd64.deb`) |
| `SHA256SUMS` | Checksums for both package files |
| `QUICKSTART.md` | One-page install and test guide |
| `THIRD_PARTY_LICENSES.md` | Licenses of bundled components |

The full source, tests and experiment evidence are in this repository. The earlier evidence archive is the
`v4-submission` release.
