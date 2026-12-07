#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
status=$(git status --porcelain=v1 --untracked-files=all --ignore-submodules=none)
if [[ -n "$status" ]]; then
    echo "Submission ZIP requires a clean Git worktree." >&2
    exit 1
fi

revision=$(git rev-parse HEAD)
shortrev=$(git rev-parse --short "$revision")
mkdir -p dist
archive="halo-walk-submission-${shortrev}.zip"
tmp=$(mktemp -d dist/.submission.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT

git archive --format=zip --prefix=halo-walk/ -o "$tmp/$archive" "$revision"
(cd -- "$tmp" && sha256sum -- "$archive" > "$archive.sha256")
mv -- "$tmp/$archive" "$tmp/$archive.sha256" dist/
printf '%s\n' "dist/$archive" "dist/$archive.sha256"
