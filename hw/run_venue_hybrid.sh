#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
# Load untracked per-session hardware settings (HALO_PHONE_IP, HALO_PHONE_USER, HALO_VENUE_SSID) if present.
if [[ -f .env ]]; then set -a; . ./.env; set +a; fi
exec "${HALO_PYTHON:-python3}" -B -m hw.run_w23 hybrid "$@"
