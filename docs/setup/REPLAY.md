# Replay the HALO-Walk evidence

The Release asset is named `halo-evidence-submission.tar.zst`. Its size is
**126,080,368 bytes** and its SHA-256 is
`5df04f9d5c6260b40c1bf8cd9d36160cafca3f2f11178a1a98f3f3f2a625fd15`.
Place it at `dist/halo-evidence-submission.tar.zst` or set `archive` to its path.
The filename is independent of Git HEAD. [Pinned checksum](../evidence/ARCHIVE.sha256)

The evidence archive supplies the VM exports, registration inputs, requirement registry and hardware inputs. The byte-identical report replay also needs the tagged source paths and earlier raw experiments (`results/raw`) of `v4-submission` (`f0749ea`) in their original layout. They are shipped as the second Release asset `halo-frozen-inputs-f0749ea.tar.zst` (6,682,987 bytes, [pinned checksum](../evidence/FROZEN_INPUTS.sha256)): a deterministic `git archive` of exactly those paths with the redacted harness, test and setup files listed in [PROVENANCE.md](../../PROVENANCE.md) overlaid; the evidence digests are identical with them. Place it in `dist/` or set `frozen` to its path. With access to the original repository you can instead `git archive` the same paths at `f0749ea` into `$replay_dir/frozen`.

Run from the consolidated repository root in Bash. Activate the Python environment from the
setup guide and make `zstd` available to `tar`. The commands run offline without root.

```bash
set -eo pipefail
repo="$PWD"
archive="${archive:-$repo/dist/halo-evidence-submission.tar.zst}"
expected="$(awk 'NR == 1 { print $1 }' "$repo/docs/evidence/ARCHIVE.sha256")"
printf '%s  %s\n' "$expected" "$archive" | sha256sum --strict --check
mkdir -p "$repo/dist"
replay_dir="$(mktemp -d "$repo/dist/replay.XXXXXX")"
inputs="$replay_dir/inputs"
mkdir "$inputs"
tar -xf "$archive" -C "$inputs"
(cd "$inputs" && sha256sum --strict --check --quiet SHA256SUMS)

frozen="${frozen:-$repo/dist/halo-frozen-inputs-f0749ea.tar.zst}"
expected_frozen="$(awk 'NR == 1 { print $1 }' "$repo/docs/evidence/FROZEN_INPUTS.sha256")"
printf '%s  %s\n' "$expected_frozen" "$frozen" | sha256sum --strict --check
tar -xf "$frozen" -C "$replay_dir"
mv "$replay_dir/halo-frozen-inputs-f0749ea" "$replay_dir/frozen"
(
  cd "$replay_dir/frozen"
  python3 -m analysis.build_evidence \
    --runs "$inputs/vmlab" \
    --prereg-dir "$inputs/registration" \
    --memory-log "$inputs/registration/log.jsonl" \
    --requirements "$inputs/requirements/requirements.json" \
    --hardware-dir "$inputs/docs/evidence/hardware" \
    --out "$replay_dir/rebuilt"
)
(cd "$replay_dir/rebuilt" && sha256sum --strict --check "$repo/docs/evidence/DIGESTS.sha256")
```

The final check prints `OK` for **`EVIDENCE.md` and `evidence.json`**.
`MANIFEST.json` in the archive records each payload member's path, size in bytes, SHA-256
and evidence class. `SHA256SUMS` covers archive members and the manifest. The separate
W17 JSON digest applies to its historical packet.

## Rescore the final hardware campaigns

The W23 inputs under `hardware-w23/` include trial metadata, transfer JSON, path rules,
counter and CAKE deltas, hybrid step readbacks and host restore receipts. The physical
HTTPS peer and public ICMP target use the RFC 5737 aliases `192.0.2.1` and `192.0.2.2`.
The scorer recognizes the archive's address-redaction receipt and checks that the aliases
match across run metadata, transfers and probe samples. MAC addresses and MAC-derived interface
names use consistent locally administered aliases. The selected inputs omit curl's certificate
dump, public-IP trace files, SSH material, passphrases and full host snapshots. The legacy
`classifier/training_data.csv` is excluded from the evidence archive.

Run from the consolidated repository root after the archive verification and extraction commands above. This step can run before the tagged-source export. The comparison normalizes the ICMP target label
and filesystem paths embedded in the hybrid report. All verdicts and measurements must match.
The hybrid command exits 1 because its nested host restore checkpoint recorded a diff.
The outer restore receipts are included and the hybrid campaign retains its INCOMPLETE verdict.

```bash
for id in 20261206T081302.271358Z 20261206T082959.527331Z; do
  expected_rc=0
  if [[ "$id" == 20261206T082959.527331Z ]]; then expected_rc=1; fi
  rc=0
  python3 -m analysis.score_hw --w23 "$inputs/hardware-w23/$id" \
    > "$replay_dir/$id.md" || rc=$?
  test "$rc" -eq "$expected_rc"
  normalize() {
    sed -E \
      -e 's/ICMP RTT to 1\.1\.1\.1/ICMP RTT to 192.0.2.2/g' \
      -e "s@(host restoration is unverified: |See ).*/$id/hybrid/network-host@\1<campaign>/hybrid/network-host@" "$1"
  }
  diff -u <(normalize "docs/evidence/hardware/$id/W23_RESULTS.md") \
    <(normalize "$replay_dir/$id.md")
done
```

## Build the archive from the original workspace

Use the freshly rebuilt evidence report. The script selects the referenced VM replicate
directories and sidecars. It defaults to the original HALO-Walk source paths, with overrides
for each external input listed in `--help`. The estimated-size guard stops the build if it
would exceed 2 GB. Use `--name` to choose a basename ending in `.tar.zst` or `.tar.gz`, or
`--rev` to embed a revision label in a zstd archive name.

```bash
scripts/make_evidence_archive.sh --estimate
scripts/make_evidence_archive.sh
```
