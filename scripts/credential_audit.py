#!/usr/bin/env python3
"""Scan a worktree and every locally available Git commit for credential indicators."""

import argparse
from collections import defaultdict
import os
from pathlib import Path
import re
import subprocess


PATTERNS = {
    "private-key header": rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----",
    "AWS key ID": rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
    "GitHub token": rb"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{30,})\b",
    "GitLab token": rb"\bglpat-[A-Za-z0-9_-]{20,}\b",
    "Slack token": rb"\bxox[baprs]-[A-Za-z0-9-]{12,}\b",
    "Google API key": rb"\bAIza[A-Za-z0-9_-]{35}\b",
    "service API key": rb"\b(?:sk-(?:proj-|ant-api03-)?[A-Za-z0-9_-]{40,}|[sr]k_live_[A-Za-z0-9]{20,})\b",
    "Hugging Face token": rb"\bhf_[A-Za-z0-9]{30,}\b",
    "JWT": rb"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{12,}\b",
    "credential URL": rb"\b(?:https?|postgres(?:ql)?|mysql|redis)://[^\s:/@`'\"]+:[^\s/@`'\"]{6,}@",
    "literal bearer": rb"\bBearer[ \t]+([A-Za-z0-9][A-Za-z0-9_./+=-]{11,})(?![\w-])",
    "credential assignment": (
        rb"(?i)\b(?:[\w-]*[_-])?(?:password|passwd|api[_-]?key|secret(?:[_-]key)?|access[_-]token|"
        rb"auth[_-]token|api[_-]token|client[_-]secret|token)\b[\x22']?[ \t]*[:=][ \t]*"
        rb"(?:[\x22']([A-Za-z0-9][A-Za-z0-9_./@+=-]{7,})[\x22']|"
        rb"([A-Za-z0-9][A-Za-z0-9_./@+=-]{7,})(?=[ \t]*(?:\r?\n|$|[\x60#])))"
    ),
}
REGEX = {label: re.compile(pattern) for label, pattern in PATTERNS.items()}

# Exact known placeholders and code identifiers, never prefix allowlists.
FIXTURES = {
    b"EXAMPLE-NOT-A-SECRET-0000", b"example_not_a_real_token_12345",
    b"example_not_real_1234", b"secret_test_token_123", b"dev-secret-token-123",
    b"wrong_invalid_token", b"your_api_key_here", b"your_token_here", b"your-password",
}


def git(repo, *args):
    return subprocess.run(["git", "--no-replace-objects", "-C", str(repo), *args],
                          check=True, stdout=subprocess.PIPE).stdout


def paths(raw):
    return [os.fsdecode(name) for name in raw.split(b"\0") if name]


def matches(data):
    for label, pattern in REGEX.items():
        for match in pattern.finditer(data):
            if match.lastindex and any(value in FIXTURES for value in match.groups()):
                continue
            yield label, data.count(b"\n", 0, match.start()) + 1


def tree_blobs(repo, commit):
    for entry in git(repo, "ls-tree", "-rz", commit).split(b"\0"):
        if entry:
            header, _, name = entry.partition(b"\t")
            _, kind, oid = header.split()
            if kind == b"blob":
                yield oid.decode(), os.fsdecode(name)


def object_findings(repo, locations):
    command = ["git", "--no-replace-objects", "-C", str(repo), "cat-file", "--batch"]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as stream:
        for oid, names in sorted(locations.items()):
            stream.stdin.write(oid.encode() + b"\n")
            stream.stdin.flush()
            actual, _, count = stream.stdout.readline().split()
            data = stream.stdout.read(int(count))
            if actual.decode() != oid or len(data) != int(count) or stream.stdout.read(1) != b"\n":
                raise ValueError("incomplete Git object read")
            for label, line in sorted(set(matches(data))):
                yield label, f"{oid[:12]} ({', '.join(sorted(names))})", line
        stream.stdin.close()
        if stream.wait():
            raise ValueError("git cat-file failed")


def scan(repo):
    tracked = set(paths(git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard")))
    findings = []
    files = 0
    for name in sorted(tracked):
        path = repo / name
        if path.is_symlink():
            data = os.fsencode(os.readlink(path))
        elif path.is_file():
            data = path.read_bytes()
        else:
            continue
        files += 1
        findings.extend((label, name, line) for label, line in sorted(set(matches(data))))

    objects = git(repo, "cat-file", "--batch-all-objects", "--batch-check=%(objectname) %(objecttype)")
    locations = defaultdict(set)
    commits = 0
    for oid, kind in (line.split() for line in objects.decode().splitlines()):
        if kind == "commit":
            commits += 1
            locations[oid].add("commit metadata")
            for blob, name in tree_blobs(repo, oid):
                locations[blob].add(name)
        elif kind == "tag":
            locations[oid].add("annotated tag metadata")
    for entry in git(repo, "ls-files", "-z", "--stage").split(b"\0"):
        if entry:
            header, _, name = entry.partition(b"\t")
            mode, oid, _ = header.split()
            if mode != b"160000":  # Gitlink, external repository.
                locations[oid.decode()].add("index " + os.fsdecode(name))
    history = list(object_findings(repo, locations))
    return files, commits, len(locations), findings, history


def render(repo):
    files, commits, objects, worktree, history = scan(repo)
    head = git(repo, "rev-parse", "HEAD").decode().strip()
    lines = ["# Credential audit", "", f"Git HEAD `{head}`.",
             f"Scanned {files} worktree files, {commits} locally available commits and "
             f"{objects} distinct Git objects from commit trees, metadata and the index.",
             f"Found {len(worktree)} worktree and {len(history)} Git candidate locations.", "",
             "Scope includes tracked files, non-ignored untracked files, index stages, commit trees "
             "including locally available dangling commits, commit messages and annotated tags. "
             "Symlink targets are scanned as text. External submodule repositories and ignored "
             "local files are outside the scan.", "",
             "The scanner checks common private-key delimiters, provider token formats, JWTs, "
             "credential-bearing URLs, literal bearer values and conventional credential assignments. "
             "Patterns and exact fixture exclusions are in [credential_audit.py](../scripts/credential_audit.py). "
             "Matches identify candidates. Regex coverage is limited to the stated patterns and raw bytes, "
             "including raw bytes of binary files. Compressed or encoded secrets may be missed.", "",
             "Run `python3 scripts/credential_audit.py --out docs/CREDENTIAL_AUDIT.md` from the worktree.", ""]
    for title, findings in (("Worktree", worktree), ("Git history and index", history)):
        if findings:
            lines.extend([f"## {title}", ""])
            for label, location, line in findings:
                lines.append(f"- {label} at line {line} of {location!r}")
            lines.append("")
    return "\n".join(lines), bool(worktree or history)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="write the redacted Markdown report")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    try:
        report, candidates = render(repo)
        if args.out:
            args.out.write_text(report, encoding="utf-8")
        else:
            print(report, end="")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.error(str(error))
    return int(candidates)


if __name__ == "__main__":
    raise SystemExit(main())
