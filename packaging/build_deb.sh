#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

allow_dirty=0
for arg in "$@"; do
    case "$arg" in
        --allow-dirty) allow_dirty=1 ;;
        -h|--help)
            echo "Usage: $0 [--allow-dirty]"
            exit 0
            ;;
        *)
            echo "Unknown argument: $arg" >&2
            exit 2
            ;;
    esac
done

if (( ! allow_dirty )) && command -v git >/dev/null 2>&1 && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    if [[ -n "$(git status --porcelain)" ]]; then
        echo "Refusing to build from a dirty git tree (pass --allow-dirty to override)." >&2
        exit 1
    fi
fi

version=$(tr -d '[:space:]' < VERSION)
if [[ -z "$version" ]]; then
    echo "VERSION file is empty." >&2
    exit 1
fi

make

py=${HALO_PYTHON:-}
if [[ -z "$py" ]]; then
    if [[ -x .venv/bin/python ]]; then
        py=.venv/bin/python
    else
        py=python3
    fi
fi

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT

app="$stage/opt/halo-gateway/app"
wheels="$stage/opt/halo-gateway/wheels"
mkdir -p "$app" "$wheels" "$stage/usr/bin" "$stage/usr/share/applications"

tar \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='*.pyo' \
    --exclude='hw/results' \
    -cf - \
    halo \
    hw \
    halo_gateway \
    rig \
    scenarios \
    analysis \
    client/laya_intent \
    scripts/demo.sh \
    scripts/demo_report.py \
    Makefile \
    VERSION \
    LICENSE.md \
    THIRD_PARTY_LICENSES.md \
    | tar -C "$app" -xf -

chmod 0755 "$app/scripts/demo.sh"
install -m 0644 requirements-runtime.txt "$stage/opt/halo-gateway/requirements-runtime.txt"

"$py" -m pip download \
    --only-binary=:all: \
    --python-version 3.12 \
    --platform manylinux2014_x86_64 \
    --platform manylinux_2_17_x86_64 \
    --platform manylinux_2_28_x86_64 \
    --implementation cp \
    --abi cp312 \
    -d "$wheels" \
    -r requirements-runtime.txt

# Explainer site (scroll story + interactive 3D household): the API serves /opt/halo-gateway/halowalk-site at "/".
if ! command -v npm >/dev/null 2>&1; then
    echo "npm (Node.js 22) is required to build the explainer site." >&2
    exit 1
fi
[[ -d ui/node_modules ]] || npm --prefix ui ci
HALO_SITE_OUT="$stage/opt/halo-gateway/halowalk-site" npm --prefix ui run -s build:site

install -m 0755 packaging/halo-gateway "$stage/usr/bin/halo-gateway"
install -m 0644 packaging/halo-gateway.desktop "$stage/usr/share/applications/halo-gateway.desktop"
for size in 48 64 128 256 512; do
    install -D -m 0644 "packaging/icons/halo-gateway-$size.png" \
        "$stage/usr/share/icons/hicolor/${size}x${size}/apps/halo-gateway.png"
done

installed_size=$(du -sk "$stage" | cut -f1)

mkdir -p "$stage/DEBIAN"
sed -e '/^#/d' \
    -e "s/@VERSION@/${version}/g" \
    -e "s/@INSTALLED_SIZE@/${installed_size}/g" \
    packaging/debian/control.in > "$stage/DEBIAN/control"

install -m 0755 packaging/debian/postinst "$stage/DEBIAN/postinst"
install -m 0755 packaging/debian/prerm "$stage/DEBIAN/prerm"
install -m 0755 packaging/debian/postrm "$stage/DEBIAN/postrm"

mkdir -p dist
deb="halo-gateway_${version}_amd64.deb"
dpkg-deb --root-owner-group --build "$stage" "dist/${deb}"
(cd dist && sha256sum "$deb" > SHA256SUMS)
echo "Built dist/${deb} and dist/SHA256SUMS"
