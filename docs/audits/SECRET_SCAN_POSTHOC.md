# Secret scan of the published repository: two independent scanners (POST-HOC, 2026-12-07)

Requirement: CS3-CN-09.1, "Credentials, private keys and tokens must not be committed to source control."
Gap closed: the earlier audit used a single regex scanner with bounded coverage.

| Scanner | Scope | Result |
| --- | --- | --- |
| `scripts/credential_audit.py` (project regex scanner) | 449 worktree files, 85 locally available commits (incl. dangling), 658 Git objects, commit messages, index, tags | **0 candidates** |
| `detect-secrets` 1.5.0 (Yelp, all default plugins incl. high-entropy, private key, AWS, GitHub, Slack, JWT, keyword) | Fresh `--mirror` clone of `github.com/sidhantiitian17/project_halowalk`: every blob reachable from any ref (555 unique blobs, 46 commits) plus all commit messages | 2376 hits, all high-entropy; **0 suspicious** after triage |

Triage of the 2376 detect-secrets hits ([triage.py](../../experiments/secret-scan/triage.py)): 2257 hex digests of length 32, 40, 64 or 128 (SHA manifests, commit IDs), 2 recorded 16-hex digest prefixes and 117 run or file paths flagged as base64 entropy. No provider-token, private-key or keyword plugin fired.

Reproduce: `python3 scripts/credential_audit.py` and `bash experiments/secret-scan/run.sh <workdir>`. The script exits non-zero if any hit is not classified as benign.
`.env` is git-ignored and was never tracked (`git log --all -- .env` is empty).
