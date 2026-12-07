#!/usr/bin/env bash
# POST-HOC second-scanner audit of everything published on GitHub (all refs, full history). Usage: run.sh WORKDIR
set -euo pipefail
W=${1:?workdir}; mkdir -p "$W"
python3 -m venv "$W/ds" && "$W/ds/bin/pip" -q install detect-secrets==1.5.0
rm -rf "$W/pub.git" "$W/blobs"; git clone -q --mirror https://github.com/sidhantiitian17/project_halowalk.git "$W/pub.git"
mkdir -p "$W/blobs"
git -C "$W/pub.git" rev-list --all --objects | awk 'NF==2' | sort -u -k1,1 | while read -r sha path; do
  [ "$(git -C "$W/pub.git" cat-file -t "$sha")" = blob ] || continue
  mkdir -p "$W/blobs/$sha"; git -C "$W/pub.git" cat-file blob "$sha" > "$W/blobs/$sha/$(basename "$path")"
done
git -C "$W/pub.git" log --all --format='%H %B' > "$W/blobs/commit-messages.txt"
(cd "$W/blobs" && "$W/ds/bin/detect-secrets" scan --all-files . > "$W/ds.json")
python3 "$(dirname "$0")/triage.py" "$W/ds.json" "$W/blobs"
