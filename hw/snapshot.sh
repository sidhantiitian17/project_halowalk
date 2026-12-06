#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
exec "${HW_PYTHON:-python3}" -B -m hw.state snapshot "$@"
