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
#       certificate (must be the pinned key, OLD_APK_CERT / NEW_APK_CERT below), waits for the workflow's release, uploads
#       mcp-gateway-android-<version>.apk and app.json, appends their lines to SHA256SUMS and re-uploads SHA256SUMS
#       (--clobber), re-downloads everything and runs `sha256sum -c`, then publishes the release (the workflow leaves
#       it a DRAFT, so no computer and no phone sees it before the APK is in it). Refuses to finish if any piece is
#       missing, or if the versions disagree: since 0.5.0 the gateway and the app carry ONE version (VERSION), so
#       the APK's versionName must equal the tag and its versionCode must be the one gateway/appversion.py gives
#       for it (docs/UPDATES.md, "Version numbers"). Safe to run again after a failure (identical files are kept).
#       app.json: {app_id, version, version_code, asset, size, sha256, signer_sha256, lineage_sha256, data_schema,
#       min_sdk, broker_api, format}, read by `mcp-gateway app` and the app's updater (docs/UPDATES.md).
#
#   scripts/release.sh --check-apk [REF] [--out DIR]
#       Build and verify the release APK from REF (default HEAD) into DIR (default dist/), with its app.json and
#       a SHA256SUMS for both; upload nothing. A REF that is not a release tag gives a dev build (X.Y.Z-dev.N+sha).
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
# The app's signing certificates (SHA-256 of the cert, lower-case hex), pinned. 0.5.0 rotated the key (APK Signature
# Scheme v3, docs/RELEASING.md "Signing key"). An APK is accepted ONLY as exactly one of:
#   OLD alone, no lineage                  releases up to 0.4.1
#   v3 signer NEW with lineage OLD -> NEW  0.5.0 on (v2 block still by OLD)
# The same pin is in gateway/app_install.py (what `mcp-gateway app install` accepts). The keys stay on Main laptop
# (~/.config/mcpgw-android/, read only by the Android build through the properties file; this script never reads them).
OLD_APK_CERT=61c2d6f57e8da73418ed6f11b1c79591677a83fe93810511b50c96fabc2b63fa
NEW_APK_CERT=ea386e85c519346d5b2746bb4a100994a86ecc314a8924ff355457efd37cf5e0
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
  # Presence only: the files are never read, printed or copied here (the Android build signs with them).
  local props="${MCPGW_SIGNING_PROPERTIES:-}"
  if [ -z "$props" ] && [ -f "$HOME/.gradle/gradle.properties" ]; then
    props="$(sed -n 's/^ *mcpgwSigningProperties *= *//p' "$HOME/.gradle/gradle.properties" | tail -1)"
  fi
  [ -n "$props" ] && [ -f "$props" ] || die_apk "no signing properties (MCPGW_SIGNING_PROPERTIES or mcpgwSigningProperties in ~/.gradle/gradle.properties; docs/RELEASING.md \"Signing key\")"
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
  local f="$1" badge vout certs lout
  badge="$("$BT/aapt2" dump badging "$f" 2>/dev/null)" || die_apk "aapt2 cannot read $f"
  APK_MINSDK="$(sed -n "s/^minSdkVersion:'\([0-9]*\)'.*/\1/p" <<< "$badge")"
  badge="$(head -1 <<< "$badge")"      # not a pipe: with pipefail, head closing early would fail aapt2
  [ "$(sed -n "s/.* name='\([^']*\)'.*/\1/p" <<< "$badge")" = "$APP_ID" ] || die_apk "APK package is not $APP_ID ($badge)"
  APK_VER="$(sed -n "s/.*versionName='\([^']*\)'.*/\1/p" <<< "$badge")"
  APK_CODE="$(sed -n "s/.*versionCode='\([^']*\)'.*/\1/p" <<< "$badge")"
  printf '%s' "$APK_VER" | grep -Eq '^[0-9][0-9A-Za-z.+-]*$' || die_apk "APK versionName '$APK_VER' is not usable in the asset name"
  # One version scheme (gateway/appversion.py): the versionCode must be exactly the one its versionName gives.
  local want_code
  want_code="$(python3 -I "$REPO_DIR/gateway/appversion.py" --code "$APK_VER")" || die_apk "APK versionName '$APK_VER' is not a version of this project"
  [ "$APK_CODE" = "$want_code" ] || die_apk "APK versionCode $APK_CODE does not match its versionName $APK_VER (expected $want_code)"
  case "$APK_VER" in *.dirty) die_apk "APK $APK_VER was built from uncommitted changes";; esac
  vout="$("$BT/apksigner" verify -v --print-certs "$f" 2>&1)" || die_apk "apksigner verify failed: $(grep -v '^WARNING' <<< "$vout" | head -3)"
  grep -Eq '^Verified using v(2|3|3\.1) scheme .*: true' <<< "$vout" || die_apk "APK has no v2/v3 signature"
  [ "$(grep -c '^Signer #[0-9]* certificate SHA-256 digest' <<< "$vout")" = 1 ] || die_apk "APK must have exactly one signer"
  certs="$(sed -n 's/^Signer #1 certificate SHA-256 digest: *\([0-9a-f]*\).*/\1/p' <<< "$vout")"
  # The pin, read from the signing block itself (every scheme, and the v3 lineage): gateway/apksig.py.
  local pin
  pin="$(python3 -I "$REPO_DIR/gateway/apksig.py" --pin "$OLD_APK_CERT" "$NEW_APK_CERT" "$f" 2>&1)" || die_apk "APK signer is not this project's key: $pin"
  read -r _ APK_CERT APK_LINEAGE <<< "$pin"
  # apksigner must agree: same signer, and for a rotated APK the same lineage.
  [ "$certs" = "$APK_CERT" ] || die_apk "apksigner says the signer is $certs, the signing block says $APK_CERT"
  if [ "$APK_CERT" = "$NEW_APK_CERT" ]; then
    lout="$("$BT/apksigner" lineage --in "$f" --print-certs 2>&1)" || die_apk "apksigner lineage failed"
    [ "$(sed -n 's/^Signer #[0-9]* in lineage certificate SHA-256 digest: *\([0-9a-f]*\).*/\1/p' <<< "$lout" | tr '\n' ' ' | sed 's/ $//')" = "$APK_LINEAGE" ] \
      || die_apk "apksigner's lineage differs from the signing block's"
  fi
  echo "APK ok: $APP_ID $APK_VER (code $APK_CODE), signer cert SHA-256 $APK_CERT, lineage $(sed 's/\([0-9a-f]\{12\}\)[0-9a-f]*/\1/g; s/ / -> /g' <<< "$APK_LINEAGE")"
}

# write_app_json APK_FILE ASSET_NAME OUT_FILE: the release's app.json (after verify_apk). Sorted keys, so a re-run
# writes the same bytes. data_schema comes from the app's Migrations.CURRENT at the built commit; broker_api is the
# sudo broker's API (/v1).
write_app_json() {
  local f="$1" asset="$2" out="$3" schema
  schema="$(sed -n 's/^ *const val CURRENT *= *\([0-9]*\).*/\1/p' "$TMPD/apk-src/android/app/src/main/java/dev/harshp/mcpgw/core/Migrations.kt" 2>/dev/null | head -1)"
  [ -n "$schema" ] || die_apk "cannot read the data schema (Migrations.CURRENT)"
  python3 -I -c '
import json, os, sys, hashlib
f, asset, out, app_id, ver, code, signer, lineage, schema, minsdk = sys.argv[1:11]
h = hashlib.sha256(open(f, "rb").read()).hexdigest()
d = {"format": 1, "app_id": app_id, "version": ver, "version_code": int(code), "asset": asset,
     "size": os.path.getsize(f), "sha256": h, "signer_sha256": signer, "lineage_sha256": lineage.split(),
     "data_schema": int(schema), "min_sdk": int(minsdk or 0), "broker_api": 1}
open(out, "w").write(json.dumps(d, indent=2, sort_keys=True) + "\n")
' "$f" "$asset" "$out" "$APP_ID" "$APK_VER" "$APK_CODE" "$APK_CERT" "$APK_LINEAGE" "$schema" "$APK_MINSDK" \
    || die_apk "writing app.json failed"
}

if [ "$MODE" = check-apk ]; then
  apk_tools
  commit="$(git -C "$REPO_DIR" rev-parse --verify "$APK_REF^{commit}")" || die_apk "unknown ref $APK_REF"
  build_apk "$commit"
  mkdir -p "$OUT"
  name="mcp-gateway-android-$APK_VER.apk"
  cp "$APK" "$OUT/$name"
  write_app_json "$OUT/$name" "$name" "$OUT/app.json"
  ( cd "$OUT" && sha256sum "$name" app.json | tee SHA256SUMS.apk )
  echo "checked only: nothing was uploaded ($OUT/app.json, $OUT/SHA256SUMS.apk)"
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
  # One version (0.5.0+): the app built from the tag must carry exactly the tag's version, as a release build.
  [ "$APK_VER" = "$V" ] || die_apk "versions disagree: the tag is $APK_TAG but the APK says $APK_VER (it must be $V)"
  [ "$APK_CODE" = "$(python3 -I "$REPO_DIR/gateway/appversion.py" --code "$V")" ] || die_apk "APK versionCode $APK_CODE is not the release code of $V"
  NAME="mcp-gateway-android-$APK_VER.apk"
  mkdir -p "$TMPD/up"; cp "$APK" "$TMPD/up/$NAME"
  write_app_json "$TMPD/up/$NAME" "$NAME" "$TMPD/up/app.json"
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

  # The APK and app.json: upload, or keep identical ones already there (re-run); different bytes are an error.
  mkdir -p "$TMPD/sums"; gh release download "$APK_TAG" -R "$GH_REPO" -D "$TMPD/sums" -p SHA256SUMS || die_apk "cannot download SHA256SUMS"
  sums_changed=""
  for up in "$NAME" app.json; do
    usum="$(sha256sum "$TMPD/up/$up" | cut -d' ' -f1)"
    if grep -qxF "$up" <<< "$assets"; then
      mkdir -p "$TMPD/have"; rm -f "$TMPD/have/$up"
      gh release download "$APK_TAG" -R "$GH_REPO" -D "$TMPD/have" -p "$up" || die_apk "cannot download the existing $up"
      [ "$(sha256sum "$TMPD/have/$up" | cut -d' ' -f1)" = "$usum" ] || die_apk "$up is already on the release with other bytes; delete that asset by hand first"
      echo "$up already on the release (identical)"
    else
      gh release upload "$APK_TAG" -R "$GH_REPO" "$TMPD/up/$up" || die_apk "uploading $up failed"
    fi
    # SHA256SUMS: add the file's line (or keep the identical one).
    if grep -Eq "^[0-9a-f]{64} [ *]${up//./\\.}\$" "$TMPD/sums/SHA256SUMS"; then
      grep -qxF "$usum  $up" "$TMPD/sums/SHA256SUMS" || die_apk "SHA256SUMS already has another line for $up"
    else
      printf '%s  %s\n' "$usum" "$up" >> "$TMPD/sums/SHA256SUMS"; sums_changed=1
    fi
  done
  if [ -n "$sums_changed" ]; then
    gh release upload "$APK_TAG" -R "$GH_REPO" "$TMPD/sums/SHA256SUMS" --clobber || die_apk "re-uploading SHA256SUMS failed"
  fi

  # Re-download everything and check it as a user would.
  mkdir -p "$TMPD/check"; gh release download "$APK_TAG" -R "$GH_REPO" -D "$TMPD/check" || die_apk "cannot re-download the release"
  ( cd "$TMPD/check" && sha256sum -c SHA256SUMS ) || die_apk "sha256sum -c failed on the re-downloaded release"
  for f in "$TMPD/check"/*; do
    b="$(basename "$f")"; [ "$b" = SHA256SUMS ] && continue
    grep -Eq "^[0-9a-f]{64} [ *]$b\$" "$TMPD/check/SHA256SUMS" || die_apk "$b is on the release but not in SHA256SUMS"
  done
  for a in "${want[@]}" "$NAME" app.json; do [ -f "$TMPD/check/$a" ] || die_apk "$a is missing from the release"; done
  cmp -s "$TMPD/check/$NAME" "$TMPD/up/$NAME" || die_apk "the downloaded APK differs from the one built"
  cmp -s "$TMPD/check/app.json" "$TMPD/up/app.json" || die_apk "the downloaded app.json differs from the one written"
  verify_apk "$TMPD/check/$NAME"

  # Publish (the workflow leaves it a draft) and check that it is the latest release.
  if [ "$(gh release view "$APK_TAG" -R "$GH_REPO" --json isDraft --jq .isDraft)" = true ]; then
    gh release edit "$APK_TAG" -R "$GH_REPO" --draft=false --latest >/dev/null || die_apk "publishing the draft failed"
  fi
  latest="$(gh api "repos/$GH_REPO/releases/latest" --jq .tag_name 2>/dev/null || true)"
  [ "$latest" = "$APK_TAG" ] || die_apk "releases/latest is '$latest', not $APK_TAG"
  echo "release $APK_TAG finished: $NAME ($SUM, signer $APK_CERT) and app.json attached, SHA256SUMS checked, published as latest"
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
# 0.5.0+: the app carries the same version as the gateway (gateway/appversion.py).
APP_VERSION="$VERSION"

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
  for d in gateway templates extension tests docs patches scripts/linux; do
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
##  REMINDER: these files do NOT include the Android APK (mcp-gateway-android-${APP_VERSION:-?}.apk, app.json).
##  Every release must carry it. After the tag's workflow has made the (draft) release, on Main laptop:
##      scripts/release.sh --publish-apk v$VERSION
##  It builds and checks the APK, attaches it, fixes SHA256SUMS and publishes the release.
######################################################################################################
EOF
