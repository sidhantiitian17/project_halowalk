# Credential audit

Git HEAD `d17b63f7486e5b19a002ff9496089656fef63f3c`.
Scanned 3409 worktree files, 101 locally available commits and 2462 distinct Git objects from commit trees, metadata and the index.
Found 0 worktree and 0 Git candidate locations.

Scope includes tracked files, non-ignored untracked files, index stages, commit trees including locally available dangling commits, commit messages and annotated tags. Symlink targets are scanned as text. External submodule repositories and ignored local files are outside the scan.

The scanner checks common private-key delimiters, provider token formats, JWTs, credential-bearing URLs, literal bearer values and conventional credential assignments. Patterns and exact fixture exclusions are in [credential_audit.py](../../scripts/credential_audit.py). Matches identify candidates. Regex coverage is limited to the stated patterns and raw bytes, including raw bytes of binary files. Compressed or encoded secrets may be missed.

Run `python3 scripts/credential_audit.py --out docs/CREDENTIAL_AUDIT.md` from the worktree.
