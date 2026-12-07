#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
# Load untracked per-session hardware settings (HALO_PHONE_IP, HALO_PHONE_USER, HALO_VENUE_SSID) if present.
# Variables already set in the environment win over .env.
if [[ -f .env ]]; then
    while IFS= read -r line; do
        [[ $line =~ ^(HALO_[A-Z_]+)=(.*)$ ]] || continue
        name=${BASH_REMATCH[1]} value=${BASH_REMATCH[2]}
        [[ -n ${!name+x} ]] && continue
        [[ $value =~ ^\"(.*)\"$ ]] && value=${BASH_REMATCH[1]}
        export "$name=$value"
    done < .env
fi
exec "${HALO_PYTHON:-python3}" -B -m hw.run_w23 hybrid "$@"
