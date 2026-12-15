# Debian packaging for HALO-Walk (`halo-gateway`)

Target platform: **Ubuntu 24.04 LTS (`amd64`)**.

## Build

From the repository root (no `sudo` required; requires `dpkg-deb`, `make`/`gcc`, and Python `pip` with network access to download binary wheels):

```sh
bash packaging/build_deb.sh
```

Pass `--allow-dirty` to build with uncommitted working-tree edits. Outputs:

- `dist/halo-gateway_<version>_amd64.deb`
- `dist/SHA256SUMS`

## Package contents

- `/opt/halo-gateway/app/`: runtime code (`halo/`, including `ui_dist/`, `model.pkl`, `csrc/`, and prebuilt `libhalo_sentinel.so`; `hw/` without `hw/results/`; `halo_gateway/`; `rig/` including `vendor/`; `scenarios/`; `analysis/`; `client/laya_intent/`; `scripts/demo.sh` and `scripts/demo_report.py`; `Makefile`, `VERSION`, `LICENSE.md`, `THIRD_PARTY_LICENSES.md`). Tests, docs, experiments, research, raw results, `ui/` sources, `node_modules`, and `.venv` are excluded.
- `/opt/halo-gateway/requirements-runtime.txt` and `/opt/halo-gateway/wheels/`: pinned runtime wheels for offline installation in `postinst`.
- `/usr/bin/halo-gateway`: wrapper executing `/opt/halo-gateway/venv/bin/python -B -m halo_gateway "$@"` from `/opt/halo-gateway/app`.
- `/usr/share/applications/halo-gateway.desktop`: desktop launcher ("Halo Gateway", with the logo from `/usr/share/icons/hicolor/*/apps/halo-gateway.png`) that runs `sudo halo-gateway setup` in a terminal.
- No systemd unit is installed and nothing starts at boot; the gateway runs on demand via `sudo halo-gateway start`.

## Install

```sh
sudo apt install ./dist/halo-gateway_<version>_amd64.deb
```

During installation, `postinst` creates `/opt/halo-gateway/venv` and installs the vendored wheels offline (`pip install --no-index --find-links /opt/halo-gateway/wheels -r /opt/halo-gateway/requirements-runtime.txt`).

## Remove and purge

- `prerm`: if the `halo-gateway` systemd unit is active, runs `/usr/bin/halo-gateway stop` and aborts removal if it does not stop cleanly so host network state is restored.
- `sudo apt remove halo-gateway`: removes the package files and `/opt/halo-gateway/venv` (created by `postinst`), while preserving `/opt/halo-gateway/app/hw/results` and `/opt/halo-gateway/app/demo`.
- `sudo apt purge halo-gateway`: removes `/opt/halo-gateway/venv`, `/opt/halo-gateway/app/hw/results`, and `/opt/halo-gateway/app/demo`.

## Known items for step 4

- `hw/wifi_ap.py` `password_file()` writes the generated Wi-Fi passphrase file under the home directory of the owner of `ROOT`. When installed under `/opt/halo-gateway/app` (owned by `root`), it writes under `/root/halowalk/.orchestra/runs/hw/` while `GATEWAY READY:` continues to print that path. Step 4 will surface the passphrase/QR directly in the dashboard.
