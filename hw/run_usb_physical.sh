#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
exec "${HALO_PYTHON:-python3}" -B -m hw.run_w23 physical "$@"
