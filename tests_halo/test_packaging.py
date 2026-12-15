"""Unit tests for Debian packaging metadata, scripts, wrapper, and runtime pins."""

import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def _parse_pins(path):
    pins = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        name, sep, version = line.partition("==")
        assert sep == "==", f"expected exact pin in {path}: {raw!r}"
        pins[name.strip().lower()] = version.strip()
    return pins


def test_version_file_and_gitignore():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert any(line.strip() in ("dist/", "/dist/") for line in gitignore)


def test_control_in_has_required_fields_and_depends():
    text = (ROOT / "packaging/debian/control.in").read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if not line.startswith("#")]
    joined = "\n".join(lines)
    assert "Package: halo-gateway" in joined
    assert "Architecture: amd64" in joined
    assert "Recommends: linux-modules-extra-generic" in joined
    assert "example.invalid" in joined
    assert "never starts at boot" in joined.lower()

    depends_line = next(line for line in lines if line.startswith("Depends:"))
    required_depends = (
        "python3 (>= 3.12)",
        "python3-venv",
        "hostapd",
        "dnsmasq-base",
        "nftables",
        "iproute2",
        "conntrack",
        "iw",
        "network-manager",
        "iperf3",
        "iputils-ping",
        "fping",
        "ethtool",
        "curl",
        "kmod",
        "procps",
        "util-linux",
        "systemd",
        "make",
        "gcc",
        "libc6-dev",
    )
    for dep in required_depends:
        assert dep in depends_line, f"missing Depends entry: {dep}"


def test_maintainer_scripts_shebang_and_set_e():
    for name in ("postinst", "prerm", "postrm"):
        lines = (ROOT / "packaging/debian" / name).read_text(encoding="utf-8").splitlines()
        assert lines[0] in ("#!/bin/sh", "#!/bin/bash", "#!/usr/bin/env bash")
        assert any(line.strip() == "set -e" for line in lines[:5]), f"{name} must enable set -e"

    postinst = (ROOT / "packaging/debian/postinst").read_text(encoding="utf-8")
    assert "python3 -m venv" in postinst
    assert "--no-index" in postinst
    assert ("--find-links /opt/halo-gateway/wheels" in postinst or '--find-links "$WHEELS"' in postinst)
    assert "requirements-runtime.txt" in postinst

    prerm = (ROOT / "packaging/debian/prerm").read_text(encoding="utf-8")
    assert "systemctl is-active --quiet halo-gateway" in prerm
    assert "/usr/bin/halo-gateway stop" in prerm
    assert "kill" not in prerm and "nft" not in prerm

    postrm = (ROOT / "packaging/debian/postrm").read_text(encoding="utf-8")
    assert "purge)" in postrm and "remove)" in postrm
    assert "/opt/halo-gateway/venv" in postrm
    assert "/opt/halo-gateway/app/hw/results" in postrm
    assert "/opt/halo-gateway/app/demo" in postrm


def test_requirements_runtime_pins_match_requirements_halo():
    full = _parse_pins(ROOT / "requirements-halo.txt")
    runtime = _parse_pins(ROOT / "requirements-runtime.txt")
    assert runtime, "requirements-runtime.txt must not be empty"
    for pkg, ver in runtime.items():
        assert pkg in full, f"{pkg} not in requirements-halo.txt"
        assert ver == full[pkg], f"{pkg} pin {ver} != {full[pkg]}"
    for excluded in ("pytest", "hypothesis", "pandas", "xgboost", "scikit-learn"):
        assert excluded not in runtime


def test_build_deb_has_no_sudo_and_wrapper_targets_opt():
    build_sh = (ROOT / "packaging/build_deb.sh").read_text(encoding="utf-8")
    assert build_sh.splitlines()[0] in ("#!/bin/bash", "#!/usr/bin/env bash")
    assert "set -euo pipefail" in build_sh
    assert "sudo" not in build_sh
    assert "dpkg-deb --root-owner-group --build" in build_sh

    wrapper = (ROOT / "packaging/halo-gateway").read_text(encoding="utf-8")
    assert "cd /opt/halo-gateway/app && exec /opt/halo-gateway/venv/bin/python -B -m halo_gateway \"$@\"" in wrapper

    desktop = (ROOT / "packaging/halo-gateway.desktop").read_text(encoding="utf-8")
    assert "Name=Halo Gateway" in desktop
    assert "sudo halo-gateway setup" in desktop
    assert "Terminal=true" in desktop


def test_packaging_scripts_are_executable():
    for rel in ("packaging/build_deb.sh", "packaging/halo-gateway"):
        assert os.access(ROOT / rel, os.X_OK), f"{rel} must have executable bit set"
