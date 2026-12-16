#!/usr/bin/env bash
# Build the Halo Gateway router package with an OpenWrt SDK.
#   openwrt/build.sh <path-to-extracted-openwrt-sdk> [out-dir]
# OpenWrt 25.x SDKs produce halo-gateway-<ver>-r1.apk, 24.10 SDKs halo-gateway_<ver>-r1_all.ipk.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SDK=$(cd "${1:?usage: openwrt/build.sh <sdk-dir> [out-dir]}" && pwd)
OUT=${2:-$ROOT/dist/openwrt}
VERSION=$(cat "$ROOT/VERSION")
PKG="$SDK/package/halo-gateway"

rm -rf "$PKG"
mkdir -p "$PKG/src/payload/halo" "$OUT"
cp "$ROOT/openwrt/halo-gateway/Makefile" "$PKG/"
cp -a "$ROOT/openwrt/halo-gateway/files" "$PKG/"
echo "$VERSION" > "$PKG/src/VERSION"
cp "$ROOT/LICENSE.md" "$PKG/src/"

# Python payload: the runtime modules only (no tests, C sources, numpy model, laptop wizard)
(cd "$ROOT/halo" && find . -name '*.py' -not -path './csrc/*' -print0 | cpio -0pdm --quiet "$PKG/src/payload/halo")
cp -a "$ROOT/halo/router/static" "$PKG/src/payload/halo/router/"
cp "$ROOT/halo/model.json" "$PKG/src/payload/halo/"
cp -a "$ROOT/halo/ui_dist" "$PKG/src/payload/halo/"
mkdir -p "$PKG/src/payload/client" && cp -a "$ROOT/client/laya_intent" "$PKG/src/payload/client/" 2>/dev/null || true
find "$PKG/src/payload" -name '__pycache__' -prune -exec rm -rf {} +
cp "$ROOT/client/__init__.py" "$PKG/src/payload/client/" 2>/dev/null || true

# 3D explainer site
[[ -d "$ROOT/ui/node_modules" ]] || npm --prefix "$ROOT/ui" ci
HALO_SITE_OUT="$PKG/src/payload/site" npm --prefix "$ROOT/ui" run -s build:site

cd "$SDK"
# build only this package (SDK defaults also repackage every kernel module)
printf 'CONFIG_ALL=n\nCONFIG_ALL_KMODS=n\nCONFIG_ALL_NONSHARED=n\nCONFIG_PACKAGE_halo-gateway=m\nCONFIG_SIGNED_PACKAGES=n\n' > .config
make defconfig >/dev/null
make package/halo-gateway/clean >/dev/null 2>&1 || true
make package/halo-gateway/compile V=s > "$OUT/build.log" 2>&1 || { tail -40 "$OUT/build.log"; exit 1; }
find "$SDK/bin" -name 'halo-gateway*' \( -name '*.apk' -o -name '*.ipk' \) -newer "$PKG/Makefile" -exec cp {} "$OUT/" \;
(cd "$OUT" && ls halo-gateway* | grep -E '\.(apk|ipk)$' | xargs sha256sum > SHA256SUMS)
ls -la "$OUT"
