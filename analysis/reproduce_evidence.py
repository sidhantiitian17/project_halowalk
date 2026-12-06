"""Rebuild the evidence from raw guest exports and compare its SHA-256 digests."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import build_evidence


FILES = ("EVIDENCE.md", "evidence.json")
DEFAULT_DIGESTS = build_evidence.REPO / "docs/evidence/DIGESTS.sha256"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, required=True, help="directory containing the raw guest exports")
    parser.add_argument("--prereg-dir", type=Path, help="archived confirmatory registration directory")
    parser.add_argument("--memory-log", type=Path, help="archived registration hash log")
    parser.add_argument("--requirements", type=Path, help="official PDF requirement registry")
    parser.add_argument("--hardware-dir", type=Path, help="archived hardware validation directory")
    parser.add_argument("--digests", type=Path, default=DEFAULT_DIGESTS, help="expected digest manifest")
    parser.add_argument("--record", action="store_true", help="write a reference manifest for these inputs")
    args = parser.parse_args(argv)

    forwarded = ["--runs", str(args.runs)]
    for name in ("prereg_dir", "memory_log", "requirements", "hardware_dir"):
        if value := getattr(args, name):
            forwarded.extend(("--" + name.replace("_", "-"), str(value)))
    try:
        with TemporaryDirectory(prefix=".reproduce-evidence-", dir=build_evidence.REPO) as temp:
            build_evidence.main([*forwarded, "--out", temp])
            actual = {name: sha256((Path(temp) / name).read_bytes()).hexdigest() for name in FILES}
        if args.record:
            if args.digests.suffix == ".json":
                contents = json.dumps(actual, indent=2, sort_keys=True) + "\n"
            else:
                contents = "".join(f"{digest}  {name}\n" for name, digest in sorted(actual.items()))
            args.digests.write_text(contents, encoding="utf-8")
            return 0
        contents = args.digests.read_text(encoding="utf-8")
        if args.digests.suffix == ".json":
            expected = json.loads(contents)
        else:
            expected = {name: digest for digest, name in (line.split(maxsplit=1)
                                                         for line in contents.splitlines())}
        if not isinstance(expected, dict) or set(expected) != set(FILES):
            raise ValueError("digest manifest must identify both evidence files")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    for name in FILES:
        result = "match" if actual[name] == expected[name] else f"mismatch, expected {expected[name]}"
        print(f"{name} {actual[name]} ({result})")
    return int(actual != expected)


if __name__ == "__main__":
    raise SystemExit(main())
