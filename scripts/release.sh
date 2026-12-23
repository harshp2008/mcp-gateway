#!/usr/bin/env bash
# Release files for mcp-gateway. Three modes:
#
#   scripts/release.sh [--version X.Y.Z] [--out DIR] [--arch amd64,armv7] [--ldflags-extra "..."] [--src DIR]
#       BUILD (the GitHub workflow runs this): the gateway release files for VERSION into dist/:
#       mcp-gateway-<v>-linux-amd64.tar.gz   mcp-gateway-<v>-linux-armv7.tar.gz   SHA256SUMS   RELEASE-NOTES.md
#       Each archive holds one directory mcp-gateway-<v>-<os>-<arch>/ that mirrors the repository (VERSION, bin/,
#       gateway/, templates/, extension/, tests/, docs/, install.sh ...) plus the gateway prebuilt for that platform
#       (bin/mcpproxyd, built from upstream mcpproxy at UPSTREAM_COMMIT + patches/mcpproxy.patch, version stamped in).
#       The updater installs exactly this tree; `./install.sh` inside it installs it by hand (no Go needed).
#         --src DIR          an already patched upstream checkout (default: clone it, MCPGW_UPSTREAM = local clone)
#         --ldflags-extra    extra -X flags (tests build a gateway with another wire protocol)
#       The Android APK is NOT built here (CI has no signing key): see --publish-apk.
#
#   scripts/release.sh --publish-apk vX.Y.Z
#       FINISH A RELEASE (Main laptop only, after the tag's workflow ran). Every release carries the app APK:
#       builds the release APK from the TAGGED commit (JAVA_HOME java-21), checks its package, version and signing
#       certificate (must be in ALLOWED_APK_CERTS below), waits for the workflow's release, uploads
#       mcp-gateway-android-<appVersion>.apk, appends its line to SHA256SUMS and re-uploads SHA256SUMS (--clobber),
#       re-downloads everything and runs `sha256sum -c`, then publishes the release (the workflow leaves it a
#       DRAFT, so no computer and no phone sees it before the APK is in it). Refuses to finish if any piece is
#       missing. Safe to run again after a failure (an identical APK/line already there is kept).
#
#   scripts/release.sh --check-apk [REF] [--out DIR]
#       Build and verify the release APK from REF (default HEAD) into DIR (default dist/), upload nothing.
#
# Not built yet (no code of this project has run there): windows, macOS.
# The build mode never tags, pushes or publishes; --publish-apk only uploads to and publishes the existing release.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="$(tr -d ' \n\r' < "$REPO_DIR/VERSION")"
OUT="$REPO_DIR/dist"
ARCHES="amd64,armv7"
EXTRA=""
SRC=""
MODE=build
APK_TAG=""
APK_REF="HEAD"
GH_REPO="${MCPGW_GH_REPO:-harshp2008/mcp-gateway}"
APP_ID="dev.harshp.mcpgw"
# Signing certificates (SHA-256 of the cert, lower-case hex) an APK may be signed with. The key itself stays on Main
# laptop (~/.config/mcpgw-android/signing.keystore, used only by Gradle; this script never reads it).
# Key rotation later (docs/ROADMAP.md): add the NEW cert here only after `apksigner verify --print-certs -v` on the
# rotated APK shows a v3 lineage that starts at the old cert. The app's updater checks that lineage itself (audit F6).
ALLOWED_APK_CERTS=(
  61c2d6f57e8da73418ed6f11b1c79591677a83fe93810511b50c96fabc2b63fa
)
while [ $# -gt 0 ]; do
  case "$1" in
    --version) VERSION="${2#v}"; shift 2;;
    --out) OUT="$2"; shift 2;;
    --arch) ARCHES="$2"; shift 2;;
    --ldflags-extra) EXTRA="$2"; shift 2;;
    --src) SRC="$2"; shift 2;;
    --publish-apk) MODE=publish-apk; APK_TAG="${2:-}"; shift 2 || { echo "--publish-apk needs vX.Y.Z"; exit 1; };;
    --check-apk) MODE=check-apk; if [ -n "${2:-}" ] && [ "${2#--}" = "$2" ]; then APK_REF="$2"; shift; fi; shift;;
    -h|--help) sed -n 2,28p "$0"; exit 0;;
    *) echo "unknown option: $1"; exit 1;;
  esac
done
TMPD=$(mktemp -d /tmp/w11c-sandbox.XXXXXX)
cleanup() {
  if [ -d "$TMPD/apk-src" ]; then git -C "$REPO_DIR" worktree remove --force "$TMPD/apk-src" >/dev/null 2>&1 || true; fi
  findmnt "$TMPD" >/dev/null 2>&1 || rm -rf "$TMPD"
  git -C "$REPO_DIR" worktree prune >/dev/null 2>&1 || true
}
trap cleanup EXIT

# ---------------------------------------------------------------------------------------------------------------
# APK: build from a commit, verify, (publish mode) attach to the release.
# ---------------------------------------------------------------------------------------------------------------
die_apk() {
  echo >&2
  echo "########################################################################################" >&2
  echo "##  RELEASE NOT FINISHED: $*" >&2
  echo "##  The release stays a draft (computers and phones do not see it) until this succeeds." >&2
  echo "########################################################################################" >&2
  exit 1
}

apk_tools() {
  export JAVA_HOME="${JAVA_HOME_APK:-/usr/lib/jvm/java-21-openjdk-amd64}"
  [ -x "$JAVA_HOME/bin/java" ] || die_apk "no Java 21 at $JAVA_HOME (set JAVA_HOME_APK)"
  SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}}"
  [ -d "$SDK/build-tools" ] || die_apk "no Android SDK build-tools under $SDK (set ANDROID_HOME)"
  BT="$SDK/build-tools/$(ls "$SDK/build-tools" | sort -V | tail -1)"
  [ -x "$BT/apksigner" ] && [ -x "$BT/aapt2" ] || die_apk "apksigner/aapt2 missing in $BT"
  # Presence only: the file is never read, printed or copied here (Gradle signs with it).
  [ -f "$HOME/.config/mcpgw-android/signing.keystore" ] || die_apk "signing key missing (~/.config/mcpgw-android/signing.keystore); a build would fall back to a debug key"
}

# build_apk COMMIT -> sets APK (path), APK_VER, APK_CODE
build_apk() {
  local commit="$1"
  git -C "$REPO_DIR" worktree add -q --detach "$TMPD/apk-src" "$commit" || die_apk "cannot check out $commit"
  printf 'sdk.dir=%s\n' "$SDK" > "$TMPD/apk-src/android/local.properties"     # temp checkout only (gitignored)
  echo "building the release APK from $(git -C "$TMPD/apk-src" rev-parse --short HEAD) (JAVA_HOME=$JAVA_HOME) ..."
  ( cd "$TMPD/apk-src/android" && ./gradlew --no-daemon -q assembleRelease ) || die_apk "gradle assembleRelease failed"
  APK="$TMPD/apk-src/android/app/build/outputs/apk/release/app-release.apk"
  [ -f "$APK" ] || die_apk "gradle finished but $APK is missing"
  verify_apk "$APK"
}

# verify_apk FILE -> sets APK_VER, APK_CODE; dies unless package, version and signer are right
verify_apk() {
  local f="$1" badge vout certs c ok
  badge="$("$BT/aapt2" dump badging "$f" 2>/dev/null)" || die_apk "aapt2 cannot read $f"
  badge="$(head -1 <<< "$badge")"      # not a pipe: with pipefail, head closing early would fail aapt2
  [ "$(sed -n "s/.* name='\([^']*\)'.*/\1/p" <<< "$badge")" = "$APP_ID" ] || die_apk "APK package is not $APP_ID ($badge)"
  APK_VER="$(sed -n "s/.*versionName='\([^']*\)'.*/\1/p" <<< "$badge")"
  APK_CODE="$(sed -n "s/.*versionCode='\([^']*\)'.*/\1/p" <<< "$badge")"
  printf '%s' "$APK_VER" | grep -Eq '^[0-9][0-9A-Za-z.-]*$' || die_apk "APK versionName '$APK_VER' is not usable in the asset name"
  vout="$("$BT/apksigner" verify -v --print-certs "$f" 2>&1)" || die_apk "apksigner verify failed: $(head -3 <<< "$vout")"
  grep -Eq '^Verified using v(2|3|3\.1) scheme .*: true' <<< "$vout" || die_apk "APK has no v2/v3 signature"
  [ "$(grep -c '^Signer #[0-9]* certificate SHA-256 digest' <<< "$vout")" = 1 ] || die_apk "APK must have exactly one signer"
  certs="$(sed -n 's/^Signer #1 certificate SHA-256 digest: *\([0-9a-f]*\).*/\1/p' <<< "$vout")"
  ok=""
  for c in "${ALLOWED_APK_CERTS[@]}"; do [ "$certs" = "$c" ] && ok=1; done
  [ -n "$ok" ] || die_apk "APK signer cert $certs is not an allowed key (wrong or missing keystore?)"
  APK_CERT="$certs"
  echo "APK ok: $APP_ID $APK_VER (code $APK_CODE), signer cert SHA-256 $APK_CERT"
}

if [ "$MODE" = check-apk ]; then
  apk_tools
  commit="$(git -C "$REPO_DIR" rev-parse --verify "$APK_REF^{commit}")" || die_apk "unknown ref $APK_REF"
  build_apk "$commit"
  mkdir -p "$OUT"
  name="mcp-gateway-android-$APK_VER.apk"
  cp "$APK" "$OUT/$name"
  ( cd "$OUT" && sha256sum "$name" )
  echo "checked only: nothing was uploaded"
  exit 0
fi

if [ "$MODE" = publish-apk ]; then
  printf '%s' "$APK_TAG" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$' || die_apk "usage: --publish-apk vX.Y.Z"
  command -v gh >/dev/null || die_apk "gh (GitHub CLI) is not installed"
  gh auth status >/dev/null 2>&1 || die_apk "gh is not logged in"
  apk_tools
  git -C "$REPO_DIR" fetch -q origin main "+refs/tags/$APK_TAG:refs/tags/$APK_TAG" || die_apk "cannot fetch main and tag $APK_TAG"
  commit="$(git -C "$REPO_DIR" rev-parse --verify "refs/tags/$APK_TAG^{commit}")" || die_apk "no tag $APK_TAG"
  git -C "$REPO_DIR" merge-base --is-ancestor "$commit" origin/main || die_apk "$APK_TAG is not on origin/main"
  [ "v$(git -C "$REPO_DIR" show "$commit:VERSION" | tr -d ' \n\r')" = "$APK_TAG" ] || die_apk "VERSION at $APK_TAG does not match the tag"
  V="${APK_TAG#v}"
  build_apk "$commit"
  NAME="mcp-gateway-android-$APK_VER.apk"
  mkdir -p "$TMPD/up"; cp "$APK" "$TMPD/up/$NAME"
  SUM="$(cd "$TMPD/up" && sha256sum "$NAME" | cut -d' ' -f1)"

  # Wait for the workflow's release with both archives and SHA256SUMS (default up to 40 min).
  want=("mcp-gateway-$V-linux-amd64.tar.gz" "mcp-gateway-$V-linux-armv7.tar.gz" "SHA256SUMS")
  deadline=$(( $(date +%s) + ${MCPGW_RELEASE_WAIT:-2400} ))
  while :; do
    assets="$(gh release view "$APK_TAG" -R "$GH_REPO" --json assets --jq '.assets[].name' 2>/dev/null || true)"
    missing=0; for a in "${want[@]}"; do grep -qxF "$a" <<< "$assets" || missing=1; done
    [ "$missing" = 0 ] && break
    concl="$(gh run list -R "$GH_REPO" --workflow release.yml --branch "$APK_TAG" --limit 1 --json conclusion --jq '.[0].conclusion // ""' 2>/dev/null || true)"
    case "$concl" in failure|cancelled|timed_out|startup_failure) die_apk "the release workflow for $APK_TAG ended: $concl";; esac
    [ "$(date +%s)" -lt "$deadline" ] || die_apk "timed out waiting for the workflow's release $APK_TAG (assets now: $(tr '\n' ' ' <<< "$assets"))"
    echo "waiting for the workflow's release $APK_TAG ..."; sleep 20
  done

  # The APK: upload, or keep an identical one already there (re-run); a different one is an error.
  if grep -qxF "$NAME" <<< "$assets"; then
    mkdir -p "$TMPD/have"; gh release download "$APK_TAG" -R "$GH_REPO" -D "$TMPD/have" -p "$NAME" || die_apk "cannot download the existing $NAME"
    [ "$(sha256sum "$TMPD/have/$NAME" | cut -d' ' -f1)" = "$SUM" ] || die_apk "$NAME is already on the release with other bytes; delete that asset by hand first"
    echo "$NAME already on the release (identical)"
  else
    gh release upload "$APK_TAG" -R "$GH_REPO" "$TMPD/up/$NAME" || die_apk "uploading $NAME failed"
  fi

  # SHA256SUMS: add the APK's line (or keep the identical one), re-upload.
  mkdir -p "$TMPD/sums"; gh release download "$APK_TAG" -R "$GH_REPO" -D "$TMPD/sums" -p SHA256SUMS || die_apk "cannot download SHA256SUMS"
  if grep -Eq "^[0-9a-f]{64} [ *]$NAME\$" "$TMPD/sums/SHA256SUMS"; then
    grep -qxF "$SUM  $NAME" "$TMPD/sums/SHA256SUMS" || die_apk "SHA256SUMS already has another line for $NAME"
  else
    printf '%s  %s\n' "$SUM" "$NAME" >> "$TMPD/sums/SHA256SUMS"
    gh release upload "$APK_TAG" -R "$GH_REPO" "$TMPD/sums/SHA256SUMS" --clobber || die_apk "re-uploading SHA256SUMS failed"
  fi

  # Re-download everything and check it as a user would.
  mkdir -p "$TMPD/check"; gh release download "$APK_TAG" -R "$GH_REPO" -D "$TMPD/check" || die_apk "cannot re-download the release"
  ( cd "$TMPD/check" && sha256sum -c SHA256SUMS ) || die_apk "sha256sum -c failed on the re-downloaded release"
  for f in "$TMPD/check"/*; do
    b="$(basename "$f")"; [ "$b" = SHA256SUMS ] && continue
    grep -Eq "^[0-9a-f]{64} [ *]$b\$" "$TMPD/check/SHA256SUMS" || die_apk "$b is on the release but not in SHA256SUMS"
  done
  for a in "${want[@]}" "$NAME"; do [ -f "$TMPD/check/$a" ] || die_apk "$a is missing from the release"; done
  cmp -s "$TMPD/check/$NAME" "$TMPD/up/$NAME" || die_apk "the downloaded APK differs from the one built"
  verify_apk "$TMPD/check/$NAME"

  # Publish (the workflow leaves it a draft) and check that it is the latest release.
  if [ "$(gh release view "$APK_TAG" -R "$GH_REPO" --json isDraft --jq .isDraft)" = true ]; then
    gh release edit "$APK_TAG" -R "$GH_REPO" --draft=false --latest >/dev/null || die_apk "publishing the draft failed"
  fi
  latest="$(gh api "repos/$GH_REPO/releases/latest" --jq .tag_name 2>/dev/null || true)"
  [ "$latest" = "$APK_TAG" ] || die_apk "releases/latest is '$latest', not $APK_TAG"
  echo "release $APK_TAG finished: $NAME ($SUM, signer $APK_CERT) attached, SHA256SUMS checked, published as latest"
  exit 0
fi

# ---------------------------------------------------------------------------------------------------------------
# BUILD: the gateway archives (CI and tests).
# ---------------------------------------------------------------------------------------------------------------
if ! printf '%s' "$VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$'; then
  echo "VERSION must be X.Y.Z (got '$VERSION')"; exit 1
fi
GO="${GO:-go}"
UPSTREAM="${MCPGW_UPSTREAM:-https://github.com/hoophq/mcpproxy}"
UPSTREAM_COMMIT="$(sed -n 's/^UPSTREAM_COMMIT=//p' "$REPO_DIR/install.sh")"
APP_VERSION="$(sed -n 's/^ *versionName *= *"\([^"]*\)".*/\1/p' "$REPO_DIR/android/app/build.gradle.kts" 2>/dev/null | head -1)"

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
  echo "| Android | not built yet | experimental, not run yet (the gateway itself; the phone app is the next row) |"
  if [ -n "$APP_VERSION" ]; then
    echo "| Phone app (Gateway, Android 10+, arm64) | \`mcp-gateway-android-$APP_VERSION.apk\` | built and signed on Main laptop, attached before the release is published |"
  fi
  echo
  echo "Verify: \`sha256sum -c SHA256SUMS\`. Devices on an older version update by themselves (docs/UPDATES.md)."
} > "$OUT/RELEASE-NOTES.md"
echo "wrote $OUT/SHA256SUMS and $OUT/RELEASE-NOTES.md"
echo "not built yet: windows, macOS (experimental, not run yet)"
cat <<EOF

######################################################################################################
##  REMINDER: these files do NOT include the Android APK (mcp-gateway-android-${APP_VERSION:-?}.apk).
##  Every release must carry it. After the tag's workflow has made the (draft) release, on Main laptop:
##      scripts/release.sh --publish-apk v$VERSION
##  It builds and checks the APK, attaches it, fixes SHA256SUMS and publishes the release.
######################################################################################################
EOF
