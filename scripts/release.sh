#!/usr/bin/env bash
# Builds the release files for the version in VERSION (or --version) into dist/:
#
#   mcp-gateway-<v>-linux-amd64.tar.gz   mcp-gateway-<v>-linux-armv7.tar.gz   SHA256SUMS   RELEASE-NOTES.md
#
# Each archive holds one directory mcp-gateway-<v>-<os>-<arch>/ that mirrors the repository (VERSION, bin/, gateway/,
# templates/, extension/, tests/, docs/, install.sh ...) plus the gateway prebuilt for that platform (bin/mcpproxyd,
# built from upstream mcpproxy at UPSTREAM_COMMIT + patches/mcpproxy.patch, version stamped in). The updater
# installs exactly this tree; `./install.sh` inside it installs it by hand (no Go needed).
#
# Not built yet (no code of this project has run there): windows, macOS, android.
#
#   scripts/release.sh [--version X.Y.Z] [--out DIR] [--arch amd64,armv7] [--ldflags-extra "..."] [--src DIR]
#     --src DIR          an already patched upstream checkout (default: clone it, MCPGW_UPSTREAM = local clone)
#     --ldflags-extra    extra -X flags (tests build a gateway with another wire protocol)
# Never tags, pushes or publishes anything: the GitHub workflow (.github/workflows/release.yml) does that.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="$(tr -d ' \n\r' < "$REPO_DIR/VERSION")"
OUT="$REPO_DIR/dist"
ARCHES="amd64,armv7"
EXTRA=""
SRC=""
while [ $# -gt 0 ]; do
  case "$1" in
    --version) VERSION="${2#v}"; shift 2;;
    --out) OUT="$2"; shift 2;;
    --arch) ARCHES="$2"; shift 2;;
    --ldflags-extra) EXTRA="$2"; shift 2;;
    --src) SRC="$2"; shift 2;;
    -h|--help) sed -n 2,17p "$0"; exit 0;;
    *) echo "unknown option: $1"; exit 1;;
  esac
done
if ! printf '%s' "$VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$'; then
  echo "VERSION must be X.Y.Z (got '$VERSION')"; exit 1
fi
GO="${GO:-go}"
UPSTREAM="${MCPGW_UPSTREAM:-https://github.com/hoophq/mcpproxy}"
UPSTREAM_COMMIT="$(sed -n 's/^UPSTREAM_COMMIT=//p' "$REPO_DIR/install.sh")"
TMPD=$(mktemp -d /tmp/w11c-sandbox.XXXXXX)
cleanup() { findmnt "$TMPD" >/dev/null 2>&1 || rm -rf "$TMPD"; }
trap cleanup EXIT

if [ -z "$SRC" ]; then
  SRC="$TMPD/src"
  git clone -q "$UPSTREAM" "$SRC"
  git -C "$SRC" checkout -q "$UPSTREAM_COMMIT"
  git -C "$SRC" apply --whitespace=nowarn "$REPO_DIR/patches/mcpproxy.patch"
fi
mkdir -p "$OUT"
# Reproducible archives: fixed owner, order and time (the commit's time when there is one).
EPOCH="${SOURCE_DATE_EPOCH:-$(git -C "$REPO_DIR" log -1 --format=%ct 2>/dev/null || date +%s)}"
LDFLAGS="-s -w -X github.com/hoophq/mcpproxy/gateway.Version=$VERSION $EXTRA"
built=()
IFS=',' read -r -a list <<< "$ARCHES"
for arch in "${list[@]}"; do
  case "$arch" in
    amd64) goarch=amd64; goarm="";;
    armv7) goarch=arm; goarm=7;;
    arm64) goarch=arm64; goarm="";;
    *) echo "unknown arch $arch (amd64, armv7, arm64)"; exit 1;;
  esac
  name="mcp-gateway-$VERSION-linux-$arch"
  tree="$TMPD/$name"
  mkdir -p "$tree/bin"
  for f in VERSION install.sh install.ps1 README.md LICENSE; do cp -p "$REPO_DIR/$f" "$tree/"; done
  printf '%s\n' "$VERSION" > "$tree/VERSION"
  for d in gateway templates extension tests docs patches; do
    mkdir -p "$tree/$d"
    git -C "$REPO_DIR" ls-files -z "$d" | while IFS= read -r -d '' f; do
      mkdir -p "$tree/$(dirname "$f")"; cp -p "$REPO_DIR/$f" "$tree/$f"
    done
  done
  # Files not committed yet are copied too when the tree is not a git checkout's (tests run on work in progress).
  for f in gateway/updater.py gateway/platform_adapter.py templates/mcp-gateway-updater.service; do
    [ -f "$tree/$f" ] || cp -p "$REPO_DIR/$f" "$tree/$f"
  done
  install -m 755 "$REPO_DIR/bin/mcp-gateway" "$tree/bin/mcp-gateway"
  ( cd "$SRC" && CGO_ENABLED=0 GOOS=linux GOARCH="$goarch" GOARM="$goarm" \
      "$GO" build -trimpath -ldflags "$LDFLAGS" -o "$tree/bin/mcpproxyd" ./cmd/mcpproxyd )
  find "$tree" -exec touch -h -d "@$EPOCH" {} +
  tar -C "$TMPD" --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$EPOCH" \
      -cf - "$name" | gzip -n -9 > "$OUT/$name.tar.gz"
  built+=("$name.tar.gz")
  echo "built $OUT/$name.tar.gz"
done
( cd "$OUT" && sha256sum "${built[@]}" > SHA256SUMS )
{
  echo "mcp-gateway $VERSION"
  echo
  if [ -f "$REPO_DIR/docs/release-notes/$VERSION.md" ]; then
    cat "$REPO_DIR/docs/release-notes/$VERSION.md"
    echo
  fi
  echo "| System | Release file | Status |"
  echo "|---|---|---|"
  for b in "${built[@]}"; do echo "| Linux | \`$b\` | supported |"; done
  echo "| Windows | not built yet | experimental, not run yet |"
  echo "| macOS | not built yet | experimental, not run yet |"
  echo "| Android | not built yet | experimental, not run yet |"
  echo
  echo "Verify: \`sha256sum -c SHA256SUMS\`. Devices on an older version update by themselves (docs/UPDATES.md)."
} > "$OUT/RELEASE-NOTES.md"
echo "wrote $OUT/SHA256SUMS and $OUT/RELEASE-NOTES.md"
echo "not built yet: windows, macOS, android (experimental, not run yet)"
