"""Package the raw inputs to a rebuilt HALO evidence report."""

import argparse
from hashlib import sha256
import io
import ipaddress
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import NamedTemporaryFile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analysis.score_hw import W23_REDACTED_PROBE, W23_REDACTED_SERVER, W23_REDACTION_RECEIPT
from hw.common import ARMS, INTERNET, W19_REPS
from scripts.credential_audit import matches


LIMIT = 2_000_000_000
EMULATION = "emulation (disposable KVM guest)"
SUBMISSION_NAME = "halo-evidence-submission.tar.zst"
LEGACY_TRAINING_CSV = Path("classifier/training_data.csv")
W23_CAMPAIGNS = {"physical": "20261206T081302.271358Z", "hybrid": "20261206T082959.527331Z"}
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?!\d|\.\d)")
IPV6 = re.compile(r"(?<![\w:])[a-fA-F0-9:]*:[a-fA-F0-9:]*:[a-fA-F0-9:]+(?![\w:])")
MAC = re.compile(r"(?<![\da-f:])(?:[\da-f]{2}:){5}[\da-f]{2}(?![\da-f:])|(?<=enx)[\da-f]{12}\b",
                 re.IGNORECASE)
RAW_REP = re.compile(r"(?:^|/)raw/[^/]+/[^/]+/r[0-9]+$")
EXCLUDED = re.compile(
    r"^(?:\.env(?:[._-].*)?|env(?:[._-].*)?|.*(?:auth|credential|secret|passphrase|password|token).*"
    r"|\.ssh|ssh[-_].*|id_(?:rsa|dsa|ecdsa|ed25519).*|authorized_keys|known_hosts"
    r"|.*\.(?:pem|key|p12|pfx)|(?:usb|venue)-public-.*\.txt)$",
    re.IGNORECASE,
)


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def permitted(path):
    return (not path.is_relative_to(LEGACY_TRAINING_CSV)
            and not any(EXCLUDED.fullmatch(part) for part in path.parts))


def w23_members(stage, mode):
    """Select scorer inputs and supporting rule and counter receipts."""
    def restore(folder):
        receipts = sorted(folder.glob("after-*/restore.diff"))
        if not receipts:
            raise ValueError(f"missing W23 restoration receipts under {folder}")
        return receipts

    yield from restore(stage / "host")
    yield from sorted(stage.rglob("*failure.json"))
    if (abort := stage / "abort.json").is_file():
        yield abort
    if mode == "physical":
        for name in ("phone.json", "usb-upstream-verified.json", "mobile-budget.json"):
            yield stage / name
        probe = stage / "phone-path-probe"
        yield from restore(probe / "host")
        for name in ("path.nft", "product-path.nft", "download-delta.json", "download-usb-path.json",
                     "download-before.json", "download-after.json"):
            yield probe / name
    else:
        yield stage / "phone-return-route.json"
        yield from restore(stage / "network-host")

    for arm in ARMS:
        for rep in W19_REPS:
            trial = stage / arm / f"r{rep:02d}"
            yield from restore(trial / "host")
            for name in ("run.json", "path.nft"):
                yield trial / name
            if arm == "halo":
                yield trial / "product-path.nft"
            for direction in ("download", "upload"):
                for suffix in ("", "-before", "-after", "-delta"):
                    yield trial / f"{direction}{suffix}.json"
                if mode == "physical":
                    yield trial / f"{direction}-usb-path.json"
            if mode == "hybrid":
                yield trial / "step-download-window.json"
                for phase in ("before", "after"):
                    for suffix in (".start", ".end", ".tc.json", ".nft.json"):
                        yield trial / f"step-{phase}{suffix}"


def public_addresses(contents):
    for pattern in (IPV4, IPV6):
        for token in {match[0] for match in pattern.finditer(contents)}:
            try:
                address = ipaddress.ip_address(token)
            except ValueError:
                continue
            if address.is_global:
                yield token


def sanitized_hardware(root, hardware_files, validation):
    stage = root / W23_CAMPAIGNS["physical"] / "physical"
    server = json.loads((stage / "phone.json").read_text())["server"]
    if server == INTERNET or not ipaddress.IPv4Address(server).is_global:
        raise ValueError("expected a distinct public W23 HTTPS peer")
    ip_aliases = {server: W23_REDACTED_SERVER, INTERNET: W23_REDACTED_PROBE}

    for mode, campaign in W23_CAMPAIGNS.items():
        stage = root / campaign / mode
        label = validation[mode]["class"]
        prefix = Path("hardware-w23") / campaign / mode
        for path in w23_members(stage, mode):
            relative = path.relative_to(root)
            if not permitted(relative) or any(
                entry.is_symlink() for entry in (path, *path.parents) if entry.is_relative_to(root)
            ):
                raise ValueError(f"unsafe hardware input: {relative}")
            hardware_files[(prefix / path.relative_to(stage)).as_posix()] = (path, label)
        yield ((prefix / "address-redaction.json").as_posix(),
               ((json.dumps(W23_REDACTION_RECEIPT) + "\n").encode(), label))

    mac_aliases = {}

    def mask_mac(match):
        value = match[0].lower().replace(":", "")
        alias = mac_aliases.setdefault(value, f"020000{len(mac_aliases) + 1:06x}")
        return ":".join(re.findall("..", alias)) if ":" in match[0] else alias

    for name, (path, label) in sorted(hardware_files.items()):
        contents = path.read_text()
        if path.name in ("download.json", "upload.json"):
            transfer = json.loads(contents)
            if "certs" in transfer["load"]:
                # curl's certificate dump includes identifying metadata and fingerprints.
                del transfer["load"]["certs"]
                contents = json.dumps(transfer) + "\n"
        contents = IPV4.sub(lambda match: ip_aliases.get(match[0], match[0]), contents)
        contents = MAC.sub(mask_mac, contents)
        data = contents.encode()
        if next(public_addresses(contents), None) or next(matches(data), None):
            raise ValueError(f"public address or credential indicator in hardware input: {name}")
        yield name, (data, label)


def inputs(repo, runs, prereg, registry, memory_log, report, hardware_runs):
    files = {}

    def add(root, relative, archive_root, evidence_class):
        path = root / relative
        if not permitted(relative):
            return
        if any(parent.is_symlink() for parent in (path, *path.parents) if parent.is_relative_to(root)):
            raise ValueError(f"symlinks are outside the archive input contract: {path}")
        if path.is_dir():
            for child in sorted(path.iterdir()):
                add(root, child.relative_to(root), archive_root, evidence_class)
        elif path.is_file():
            archive_path = (archive_root / relative).as_posix()
            files[archive_path] = (path, evidence_class)
        else:
            raise ValueError(f"missing archive input: {path}")

    vm_prefix = Path("vmlab")

    def add_vm(relative):
        add(runs, relative, vm_prefix, EMULATION)

    # The report records the exact replicate directories used by all score and
    # traceability sections. Include non-replicate citations such as demo summaries.
    for value in sorted(set(strings(report))):
        relative = Path(value)
        if relative.is_absolute() or ".." in relative.parts or len(relative.parts) < 2:
            continue
        if not (runs / relative.parts[0]).is_dir():
            continue
        if RAW_REP.search(value) or (runs / relative).is_file():
            add_vm(relative)

    # Confirmatory inventory counts all discovered attempts, even those rejected
    # before scoring. These sidecars also supply revisions and missing-job results.
    confirm = [chunk["id"] for chunk in report["confirmatory"]["chunks"]]
    for campaign in confirm:
        for path in (runs / campaign / "cb/results/raw").glob("*/*/r[0-9]*"):
            if path.is_dir() and RAW_REP.search(path.as_posix()):
                add_vm(path.relative_to(runs))
    coverage = json.loads((repo / "analysis/plans/cov_v1.json").read_text())["export"]
    for campaign in (*confirm, "m4diag1", coverage):
        for name in ("host/jobs_rc.txt", "out/runs.txt", "host/source_commit.txt"):
            relative = Path(campaign) / name
            if (runs / relative).is_file():
                add_vm(relative)
    for campaign in {Path(name).parts[1] for name in files}:
        relative = Path(campaign) / "host/source_commit.txt"
        if (runs / relative).is_file():
            add_vm(relative)

    for name in ("PREREG.md", "confirm_v2.json", *(f"chunk{i}.jobs" for i in range(1, 5))):
        add(prereg, Path(name), Path("registration"), "preregistration")
    add(registry.parent, Path(registry.name), Path("requirements"), "official requirement registry")
    if registry.name != "requirements.json":
        files["requirements/requirements.json"] = files.pop(f"requirements/{registry.name}")

    hardware = Path("docs/evidence/hardware")
    validation = report["validation"]
    hardware_classes = {
        source: entry["class"] for entry in validation.values() for source in entry["sources"]
        if source != "README.md"
    }
    for path in sorted((repo / hardware).iterdir()):
        label = hardware_classes.get(path.name)
        if label is None and path.is_dir():
            label = next(entry["class"] for key, entry in validation.items()
                         if key == ("physical" if path.name == "20261206T081302.271358Z" else "hybrid"))
        add(repo, path.relative_to(repo), Path(), label or "validation provenance (multiple classes)")
    hardware_files = {name: files.pop(name) for name in list(files)
                      if Path(name).is_relative_to(hardware)}
    files.update(sanitized_hardware(hardware_runs, hardware_files, validation))

    # Preserve only the original registration records consumed by the builder.
    registration = b"".join(line for line in memory_log.read_bytes().splitlines(keepends=True)
                            if b"Pre-registration hashes" in line)
    if not registration:
        raise ValueError("no registration hash records found")
    files["registration/log.jsonl"] = (registration, "preregistration")
    return files


class DigestReader:
    def __init__(self, stream):
        self.stream = stream
        self.digest = sha256()

    def read(self, size):
        data = self.stream.read(size)
        self.digest.update(data)
        return data


def add_member(archive, path, stream, size):
    member = tarfile.TarInfo(path)
    member.size = size
    archive.addfile(member, stream)


def write_archive(archive, files):
    manifest = []
    for name, (source, evidence_class) in sorted(files.items()):
        size = len(source) if isinstance(source, bytes) else source.stat().st_size
        with (io.BytesIO(source) if isinstance(source, bytes) else source.open("rb")) as stream:
            reader = DigestReader(stream)
            add_member(archive, name, reader, size)
        manifest.append({"path": name, "size": size, "sha256": reader.digest.hexdigest(),
                         "evidence_class": evidence_class})
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
    checksums = "".join(f"{entry['sha256']}  {entry['path']}\n" for entry in manifest)
    checksums += f"{sha256(manifest_bytes).hexdigest()}  MANIFEST.json\n"
    checksum_bytes = checksums.encode()
    add_member(archive, "MANIFEST.json", io.BytesIO(manifest_bytes), len(manifest_bytes))
    add_member(archive, "SHA256SUMS", io.BytesIO(checksum_bytes), len(checksum_bytes))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    workspace = Path.home() / "halowalk"
    parser.add_argument("--runs", type=Path, default=workspace / ".orchestra/runs/vmlab")
    parser.add_argument("--prereg-dir", type=Path, default=workspace / ".orchestra/runs/impl/confirm")
    parser.add_argument("--requirements", type=Path, default=workspace / "analysis/requirements.json")
    parser.add_argument("--memory-log", type=Path, default=workspace / ".orchestra/memory/log.jsonl")
    parser.add_argument("--hardware-runs", type=Path, default=workspace / ".orchestra/runs/hw/evidence")
    naming = parser.add_mutually_exclusive_group()
    naming.add_argument("--name", help=f"archive basename (default: {SUBMISSION_NAME})")
    naming.add_argument("--rev", help="revision label for a halo-evidence-<rev>.tar.zst basename")
    parser.add_argument("--estimate", action="store_true", help="inventory inputs without writing an archive")
    args = parser.parse_args()

    repo = Path.cwd()
    report = json.loads((repo / "docs/evidence/evidence.json").read_text())
    files = inputs(repo, args.runs.resolve(), args.prereg_dir.resolve(), args.requirements.absolute(),
                   args.memory_log, report, args.hardware_runs.resolve())
    payload = sum(len(source) if isinstance(source, bytes) else source.stat().st_size
                  for source, _ in files.values())
    # Budget for tar headers, padding, both inventories and compression framing.
    estimate = payload + sum(4096 + 4 * len(path.encode()) for path in files) + 1024 * 1024
    print(f"{len(files)} inputs, {payload:,} payload bytes, {estimate:,} estimated maximum archive bytes", flush=True)
    if estimate > LIMIT:
        parser.exit(1, "Archive skipped: estimate exceeds 2 GB.\n")
    if args.estimate:
        return

    name = args.name or (f"halo-evidence-{args.rev}.tar.zst" if args.rev else SUBMISSION_NAME)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.tar\.(zst|gz)", name):
        parser.error("archive name must be a basename ending in .tar.zst or .tar.gz")
    zstd = shutil.which("zstd")
    compress_zstd = name.endswith(".zst")
    if compress_zstd and not zstd:
        parser.error("zstd is required for .tar.zst output")
    dist = repo / "dist"
    dist.mkdir(exist_ok=True)
    destination = dist / name
    with NamedTemporaryFile(dir=dist, delete=False) as temp:
        temporary_path = Path(temp.name)
        try:
            if compress_zstd:
                with subprocess.Popen([zstd, "-q"], stdin=subprocess.PIPE, stdout=temp) as compressor:
                    with tarfile.open(fileobj=compressor.stdin, mode="w|") as archive:
                        write_archive(archive, files)
                    compressor.stdin.close()
                    if compressor.wait():
                        raise ValueError("zstd compression failed")
            else:
                with tarfile.open(fileobj=temp, mode="w|gz") as archive:
                    write_archive(archive, files)
            temporary_path.replace(destination)
        finally:
            temporary_path.unlink(missing_ok=True)
    print(f"{destination.relative_to(repo)} ({destination.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
