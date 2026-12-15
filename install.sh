#!/usr/bin/env bash
# Install Halo Gateway on Ubuntu 24.04 (amd64) from the latest GitHub Release.
#
#   curl -fsSL https://raw.githubusercontent.com/sidhantiitian17/project_halowalk/main/install.sh | bash
#
# It downloads the package and its checksum, verifies them, and installs with apt.
# It does not change any network settings: the gateway only starts when you run its setup.
set -euo pipefail

REPO="sidhantiitian17/project_halowalk"
BASE="https://github.com/$REPO/releases/latest/download"
DEB="halo-gateway_amd64.deb"

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }

. /etc/os-release 2>/dev/null || die "cannot read /etc/os-release"
[ "${ID:-}" = "ubuntu" ] && [ "${VERSION_ID:-}" = "24.04" ] \
    || die "Halo Gateway supports Ubuntu 24.04 only (this is ${PRETTY_NAME:-unknown})."
[ "$(dpkg --print-architecture)" = "amd64" ] || die "Halo Gateway needs an amd64 (x86-64) machine."
command -v curl >/dev/null || die "curl is required: sudo apt install curl"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
chmod 0755 "$tmp"   # apt's sandbox user must be able to read the package

say "Downloading Halo Gateway"
curl -fL --progress-bar -o "$tmp/$DEB" "$BASE/$DEB"
curl -fsSL -o "$tmp/SHA256SUMS" "$BASE/SHA256SUMS"

say "Verifying checksum"
(cd "$tmp" && grep " $DEB\$" SHA256SUMS | sha256sum -c --quiet -) \
    || die "checksum mismatch: the download is incomplete or altered."
chmod 0644 "$tmp/$DEB"

say "Updating package lists (you may be asked for your password)"
sudo apt-get update -qq

say "Installing Halo Gateway and its dependencies"
# Answer iperf3's install question ahead of time (Halo starts iperf3 on demand, never as a boot service)
# and keep apt non-interactive: when this script is piped from curl, nothing can answer a prompt.
echo "iperf3 iperf3/start_daemon boolean false" | sudo debconf-set-selections
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y "$tmp/$DEB" </dev/null

say "Halo Gateway $(dpkg-query -W -f='${Version}' halo-gateway) is installed."
echo "    Open \"Halo Gateway\" from your app grid, or run: sudo halo-gateway setup"
