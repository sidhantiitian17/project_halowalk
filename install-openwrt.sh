#!/bin/sh
# Install Halo Gateway on an OpenWrt router (24.10 or 25.x). Run on the router:
#   wget -O- https://raw.githubusercontent.com/sidhantiitian17/project_halowalk/main/install-openwrt.sh | sh
# Downloads the package from the latest GitHub release, checks its SHA-256 and installs it with the router's own
# package manager, which also pulls the official dependencies. Nothing changes the network until you turn Halo on
# in its setup page.
set -e
BASE="https://github.com/sidhantiitian17/project_halowalk/releases/latest/download"
say() { printf '\033[1m==>\033[0m %s\n' "$*"; }
die() { printf 'Halo install stopped: %s\n' "$*" >&2; exit 1; }

[ -f /etc/openwrt_release ] || die "this is not an OpenWrt router"
. /etc/openwrt_release
case "$DISTRIB_RELEASE" in
	24.10.*) PM=opkg; FILE=halo-gateway_all.ipk ;;
	25.*|SNAPSHOT) PM=apk; FILE=halo-gateway.apk ;;
	*) die "OpenWrt $DISTRIB_RELEASE is not supported (24.10 or 25.x needed)" ;;
esac
[ "$(id -u)" = 0 ] || die "run this as root"
TMP=$(mktemp -d /tmp/halo.XXXXXX); trap 'rm -rf "$TMP"' EXIT

say "Downloading Halo Gateway for OpenWrt $DISTRIB_RELEASE"
for f in "$FILE" SHA256SUMS; do
	wget -q -O "$TMP/$f" "$BASE/$f" || uclient-fetch -q -O "$TMP/$f" "$BASE/$f" || die "could not download $f"
done
say "Checking the download"
want=$(grep " $FILE\$" "$TMP/SHA256SUMS" | cut -d' ' -f1)
have=$(sha256sum "$TMP/$FILE" | cut -d' ' -f1)
[ -n "$want" ] && [ "$want" = "$have" ] || die "checksum mismatch for $FILE"

say "Updating package lists and installing (this takes a minute)"
if [ "$PM" = apk ]; then
	apk update >/dev/null
	apk add --allow-untrusted "$TMP/$FILE"
else
	opkg update >/dev/null
	opkg install "$TMP/$FILE"
fi
IP=$(uci -q get network.lan.ipaddr | cut -d/ -f1)
say "Halo Gateway is installed."
echo "Open http://halo.lan:8080 (or http://${IP:-your-router}:8080) on any phone or computer on this network,"
echo "sign in with your router password and follow the short setup."
