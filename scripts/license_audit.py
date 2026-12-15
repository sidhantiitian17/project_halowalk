#!/usr/bin/env python3
"""Check pinned dependency notices and record the repository redistribution inventory."""

import argparse
from importlib.metadata import distributions
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
VENDOR = "rig/vendor/cake-autorate"
MEDIA = {".png", ".svg", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".mp3", ".mp4", ".wav", ".webm",
         ".woff", ".woff2", ".ttf", ".otf", ".eot"}
PROJECT_MEDIA = {
    "docs/images/dashboard-guest-s6.png": "Chrome capture of the halo/ui_dist dashboard with the archived final-w28 S6/C3/r971 metrics",
    "docs/images/evidence-traceability.png": "scripts/make_readme_figures.py: render_traceability_excerpt",
    "docs/images/kvm-follow-ups.png": "scripts/make_readme_figures.py: plot_follow_up",
    "docs/images/kvm-registered.png": "scripts/make_readme_figures.py: plot_registered",
    "docs/images/presentation-title.png": "Chrome capture of slide 1 in docs/presentation/index.html",
    "docs/images/module-architecture.svg": "Direct SVG module and data-flow diagram of the emulated rig",
    "docs/images/readme-v4-architecture.svg": "Direct SVG redraw of docs/ARCHITECTURE_V2.md (e63251b)",
    "docs/images/readme-v4-follow-ups.svg": "Direct SVG chart from the per-run scores in experiments/w27/W27_REPORT.md (e63251b)",
    "docs/images/readme-v4-hybrid.svg": "Direct SVG chart from docs/evidence/hardware/w23_hybrid_summary.txt (e63251b)",
    "docs/images/readme-v4-kvm.svg": "Direct SVG chart from the registered S1 and M4 evidence in docs/evidence/EVIDENCE.md (e63251b)",
    "docs/images/readme-v4-physical.svg": "Direct SVG chart from docs/evidence/hardware/w23_physical_summary.txt (e63251b)",
    "packaging/icons/halo-gateway-48.png": "Halo Gateway logo supplied by the team, resized to 48 px with Pillow",
    "packaging/icons/halo-gateway-64.png": "Halo Gateway logo supplied by the team, resized to 64 px with Pillow",
    "packaging/icons/halo-gateway-128.png": "Halo Gateway logo supplied by the team, resized to 128 px with Pillow",
    "packaging/icons/halo-gateway-256.png": "Halo Gateway logo supplied by the team, resized to 256 px with Pillow",
    "packaging/icons/halo-gateway-512.png": "Halo Gateway logo supplied by the team, resized to 512 px with Pillow",
    "docs/images/halo-gateway-icon.png": "Copy of packaging/icons/halo-gateway-256.png (team-supplied logo)",
    "docs/images/setup-check.png": "Chrome capture of halo_gateway/wizard_static step 1 with this laptop's real doctor report",
    "docs/images/setup-running.png": "Chrome capture of halo_gateway/wizard_static step 5 with sample ready-line text",
    "docs/images/visualizer.png": "Chrome capture of the 3D scene in the ui/ explainer site build",
    "docs/images/w23-hybrid.png": "scripts/make_readme_figures.py: plot_hardware (hybrid)",
    "docs/images/w23-physical.png": "scripts/make_readme_figures.py: plot_hardware (physical)",
    "ui/public-site/media/architecture.jpg": "Team-drawn system architecture diagram (Eraser), supplied by the team",
    "ui/public-site/media/assembly.mp4": "AI-generated illustration (router assembly) made by the team with Google Flow, corner mark covered; labelled on the page, not evidence",
    "ui/public-site/media/assembly-start.jpg": "Poster frame (start) extracted with ffmpeg from ui/public-site/media/assembly.mp4",
    "ui/public-site/media/assembly-end.jpg": "Poster frame (end) extracted with ffmpeg from ui/public-site/media/assembly.mp4",
    "ui/public-site/media/bufferbloat.mp4": "AI-generated illustration (bufferbloat) made by the team with Google Flow, corner mark covered; labelled on the page, not evidence",
    "ui/public-site/media/bufferbloat-start.jpg": "Poster frame (start) extracted with ffmpeg from ui/public-site/media/bufferbloat.mp4",
    "ui/public-site/media/bufferbloat-end.jpg": "Poster frame (end) extracted with ffmpeg from ui/public-site/media/bufferbloat.mp4",
    "ui/public-site/media/household.mp4": "AI-generated illustration (household) made by the team with Google Flow, corner mark covered; labelled on the page, not evidence",
    "ui/public-site/media/household-start.jpg": "Poster frame (start) extracted with ffmpeg from ui/public-site/media/household.mp4",
    "ui/public-site/media/household-end.jpg": "Poster frame (end) extracted with ffmpeg from ui/public-site/media/household.mp4",
    "ui/public-site/media/static-rules.mp4": "AI-generated illustration (static rules) made by the team with Google Flow, corner mark covered; labelled on the page, not evidence",
    "ui/public-site/media/static-rules-start.jpg": "Poster frame (start) extracted with ffmpeg from ui/public-site/media/static-rules.mp4",
    "ui/public-site/media/static-rules-end.jpg": "Poster frame (end) extracted with ffmpeg from ui/public-site/media/static-rules.mp4",
    "ui/src/assets/earth-bg.jpg": "Artwork supplied in the unified frontend handoff (8d005c2)",
    "ui/src/assets/loading/01-outer-frame.png": "Artwork supplied in the unified frontend handoff (8d005c2)",
    "ui/src/assets/loading/02-internal-elements.png": "Artwork supplied in the unified frontend handoff (8d005c2)",
    "ui/src/assets/loading/03-secondary-circles.png": "Artwork supplied in the unified frontend handoff (8d005c2)",
    "ui/src/assets/loading/04-central-module.png": "Artwork supplied in the unified frontend handoff (8d005c2)",
    "halo/ui_dist/assets/01-outer-frame-DrJxrMVr.png": "Vite copy of ui/src/assets/loading/01-outer-frame.png",
    "halo/ui_dist/assets/02-internal-elements-DmfyEInT.png": "Vite copy of ui/src/assets/loading/02-internal-elements.png",
    "halo/ui_dist/assets/03-secondary-circles-DJQMkss5.png": "Vite copy of ui/src/assets/loading/03-secondary-circles.png",
    "halo/ui_dist/assets/04-central-module-lzow_Iod.png": "Vite copy of ui/src/assets/loading/04-central-module.png",
    "halo/ui_dist/assets/earth-bg-BXKXtHPs.jpg": "Vite copy of ui/src/assets/earth-bg.jpg",
}
VENDOR_DIAGRAMS = {f"{VENDOR}/images/{name}.png" for name in (
    "bandwidth-compromise", "cake-bandwidth-adaptation", "cake-bandwidth-autorate-rate-control",
)}
VISUALIZER_ASSETS = {"visualizer/public/favicon.svg", "visualizer/public/icons.svg",
                     "visualizer/src/assets/hero.png", "visualizer/src/assets/react.svg",
                     "visualizer/src/assets/vite.svg"}
LEGACY_LICENSES = {
    "cycler": "BSD-3-Clause",
    "kiwisolver": "BSD-3-Clause",
    "matplotlib": "Matplotlib License (PSF-based, BSD-compatible)",
    "pandas": "BSD-3-Clause",
    "scipy": "BSD-3-Clause",
}
ALIASES = {"xgboost": "xgboost-cpu"}


def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def pin_notices(repo):
    notices = {}
    for line in (repo / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("|"):
            _, name, license_name, *_ = line.split("|")
            notices[canonical(name.strip())] = license_name.strip()
    pins = {}
    for line in (repo / "requirements-halo.txt").read_text(encoding="utf-8").splitlines():
        record = line.partition("#")[0].strip()
        if not record:
            continue
        if not (match := re.fullmatch(r"([\w.-]+)==([^\s]+)", record)):
            raise ValueError(f"Expected a pinned dependency in requirements-halo.txt, got {record!r}")
        name, version = match.groups()
        pins[canonical(name)] = version
    client = repo / "client" / "requirements-laya-client.txt"       # user-device pins: notice required, never installed here
    for line in (client.read_text(encoding="utf-8").splitlines() if client.is_file() else []):
        record = line.partition("#")[0].strip()
        if record:
            if not (match := re.fullmatch(r"([\w.-]+)==([^\s]+)", record)):
                raise ValueError(f"Expected a pinned dependency in {client.name}, got {record!r}")
            if not notices.get(canonical(match.group(1))):
                raise ValueError(f"Missing THIRD_PARTY_LICENSES.md entry for client pin {match.group(1)}")
            for need in ("model weights",):
                if not any(need in n for n in notices):
                    raise ValueError("THIRD_PARTY_LICENSES.md must record the model weights license")
    missing = sorted(name for name in pins if not notices.get(name))
    if missing:
        raise ValueError(f"Missing THIRD_PARTY_LICENSES.md entries for {', '.join(missing)}")
    return [(name, version, notices[name]) for name, version in sorted(pins.items())]


def installed_licenses(venv):
    if venv is None:
        return {}
    sites = sorted(venv.glob("lib/python*/site-packages"))
    if not sites:
        raise ValueError(f"No readable site-packages under {venv}")
    installed = {}
    for dist in distributions(path=sites):
        metadata = dist.metadata
        name = canonical(metadata["Name"])
        legacy = metadata.get("License", "")
        classifiers = [c.rsplit(" :: ", 1)[-1] for c in metadata.get_all("Classifier", [])
                       if c.startswith("License ::") and " :: " in c]
        license_name = metadata.get("License-Expression") or LEGACY_LICENSES.get(name)
        if not license_name and legacy and len(legacy) < 80 and "\n" not in legacy:
            license_name = {"MIT License": "MIT", "Apache 2.0": "Apache-2.0"}.get(legacy.strip(), legacy.strip())
        if not license_name:
            license_name = ", ".join(classifiers)
        if not license_name:
            raise ValueError(f"No license recorded for installed distribution {name}")
        installed[name] = (dist.version, license_name)
    if not installed:
        raise ValueError(f"No readable distribution metadata under {venv}")
    return installed


def tracked_assets(repo):
    result = subprocess.run(["git", "ls-files", "-z"], cwd=repo, capture_output=True, text=True)
    if result.returncode == 0:
        tracked = set(result.stdout.rstrip("\0").split("\0"))
    else:   # not a git checkout (e.g. an exported copy): every present file counts as shipped
        tracked = {str(p.relative_to(repo)) for p in Path(repo).rglob("*") if p.is_file()}
    required = {f"{VENDOR}/{file}" for file in ("VENDORED_FROM.txt", "LICENCE.md", "cake-autorate.sh")}
    required.add("halo/model.pkl")
    if missing := (required - tracked) | {path for path in required if not (repo / path).is_file()}:
        raise ValueError(f"Missing tracked audit inputs: {', '.join(sorted(missing))}")
    if ("GPL-2.0" not in (repo / VENDOR / "VENDORED_FROM.txt").read_text()
            or "GNU General Public License" not in (repo / VENDOR / "LICENCE.md").read_text()):
        raise ValueError("cake-autorate provenance or GPL license text is missing")
    media = {p for p in tracked if Path(p).suffix.lower() in MEDIA}
    project = media & PROJECT_MEDIA.keys()
    upstream = media & VENDOR_DIAGRAMS
    visualizer = media & VISUALIZER_ASSETS
    if other := media - project - upstream - visualizer:
        raise ValueError(f"Media provenance needs review for {', '.join(sorted(other))}")
    return sorted(project), len(upstream), len(visualizer)


def generate(repo, venv=None):
    pins = pin_notices(repo)
    installed = installed_licenses(venv)
    project, upstream, visualizer = tracked_assets(repo)
    lines = [
        "# Third-party license audit", "",
        "Scope covers the tracked HALO-Walk worktree, the pinned Python requirements and the distribution metadata "
        "of the inspected project environment. Python packages and system tools are installed separately.", "",
        "## Pinned Python dependencies", "",
        "Every pin in [requirements-halo.txt](../../requirements-halo.txt) has a license entry in "
        "[THIRD_PARTY_LICENSES.md](../../THIRD_PARTY_LICENSES.md). Wheel metadata can list additional licenses for "
        "components bundled with a distribution.", "",
        "| Dependency | Pinned version | Project license in notices | Installed distribution and version |",
        "|---|---|---|---|",
    ]
    for name, version, license_name in pins:
        distribution = name if name in installed else ALIASES.get(name, name)
        actual = "Metadata unavailable"
        if venv is not None:
            if distribution not in installed:
                raise ValueError(f"Missing installed metadata for {name}")
            installed_version, installed_license = installed[distribution]
            components = re.split(r"\s+(?:AND|OR)\s+", installed_license)
            if license_name not in components:
                raise ValueError(f"License mismatch for {name}: notices say {license_name}, metadata says {installed_license}")
            actual = f"{distribution} {installed_version}"
            if version != installed_version:
                actual += " (pin differs)"
        lines.append(f"| {name} | {version} | {license_name} | {actual} |")
    lines.extend(["", "## Project environment", ""])
    if installed:
        lines.extend([
            "The inventory includes transitive dependencies and tooling. License names come from the installed "
            "distribution metadata or the accompanying license files for legacy metadata.", "",
            "| Distribution | Version | License |", "|---|---|---|",
        ])
        for name, (version, license_name) in sorted(installed.items()):
            lines.append(f"| {name} | {version} | {license_name.replace('|', '&#124;')} |")
        lines.append("")
    else:
        lines.extend(["The project virtual environment metadata was unavailable for this audit run.", ""])
    lines.extend([
        "## Vendored cake-autorate", "",
        "The repository redistributes the unmodified v3.2.2 source at upstream revision `495038f` as the C2U "
        "baseline. The upstream attribution and version are recorded in [VENDORED_FROM.txt]"
        f"(../../{VENDOR}/VENDORED_FROM.txt). The [GPL-2.0 license text](../../{VENDOR}/LICENCE.md), copyright "
        f"notices, [shell source](../../{VENDOR}/cake-autorate.sh), and accompanying configuration and installation "
        "files ship together. This source distribution preserves the notices and GPL terms and supplies the source "
        "directly. The repository distributes this baseline as source.", "",
        "## Classifier and data provenance", "",
        "- [The active HALO-Walk bundle](../../halo/model.pkl) is produced by "
        "[train_classifier.py](../../analysis/train_classifier.py). Its [training record](../../results/classifier/README.md) "
        "identifies 628 labeled flows from 24 synthetic DATAGEN batches. The generator emits synthetic bytes. "
        "Training joins generator labels with flow metadata and uses packet sizes, timing and counters.",
        "- The legacy model, its feature CSV without a per-capture manifest, and legacy packet captures "
        "are omitted. [Consolidation provenance](../../PROVENANCE.md)", "",
        "## Fonts and media", "",
        f"The tracked media inventory contains {len(project)} project images, {upstream} "
        f"upstream baseline illustrations and {visualizer} checked-in visualizer assets. "
        "The HALO-Walk dashboard and deck use system fonts. The dependency notices retain the historical "
        "IBM Plex Sans and Mono (OFL-1.1) and Chart.js (MIT) references.", "",
        "| Project image | Generator or source |", "|---|---|",
        *(f"| [{path}](../../{path}) | {PROJECT_MEDIA[path]} |" for path in project), "",
        "To regenerate with the inspected environment, run "
        "`python3 scripts/license_audit.py --venv /path/to/Codebase/.venv` from the worktree root.", "",
    ])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, help="read installed .dist-info metadata from this virtual environment")
    parser.add_argument("--check", action="store_true", help="validate audit inputs without writing the report")
    args = parser.parse_args(argv)
    venv = args.venv
    if venv is None:
        if (ROOT / ".venv").is_dir():
            venv = ROOT / ".venv"
        elif sys.prefix != sys.base_prefix:
            venv = Path(sys.prefix)
    try:
        audit = generate(ROOT, venv)
        if not args.check:
            (ROOT / "docs/audits/LICENSE_AUDIT.md").write_text(audit, encoding="utf-8")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
