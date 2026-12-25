#!/bin/bash
# Screenshot DEMO of the Gateway app on a USB tablet: never the real app, never the release key, never a live broker.
# See README.md in this folder. Every step writes only inside $SANDBOX (mktemp -d /tmp/w11c-sandbox.XXXXXX).
#
#   demo.sh build SANDBOX TAG...        clone the repo at each tag (v0.7.1 ...), patch into a demo, build, sign
#   demo.sh install SANDBOX TAG...      install the demo apps (adb install -r --user 0) and the two port forwards
#   demo.sh brokers SANDBOX [SCENARIO]  (re)start two fake-sudo brokers, load a scenario (default: harsh)
#   demo.sh capture SANDBOX SIZE TAG... every screen, dark/light x default/largest font (SIZE: phone | tablet)
#   demo.sh clean SANDBOX TAG...        uninstall the demo apps, remove the forwards, stop the brokers
#
# The off-screen display: start scrcpy yourself first (it needs a video sink, so it records into the sandbox):
#   scrcpy -s SERIAL --new-display=1080x2340/450 --no-vd-system-decorations --no-audio --no-window --no-control \
#          --max-fps=2 --video-bit-rate=1M --record=SANDBOX/vd.mkv          (tablet size: 2560x1600/340)
# then: python3 -I shot.py SANDBOX display
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
SER="${SERIAL:-R52X708AEHK}"
cmd=$1; S=$2; shift 2
case "$S" in /tmp/w11c-sandbox.*) ;; *) echo "SANDBOX must be a mktemp -d /tmp/w11c-sandbox.XXXXXX folder"; exit 2;; esac
id_of() { local v="${1#v}"; echo "dev.harshp.mcpgw.audit${v//./}"; }   # v0.7.1 -> dev.harshp.mcpgw.audit071
dir_of() { local v="${1#v}"; echo "$S/src${v//./}"; }
BT="$(ls -d "$HOME"/Android/Sdk/build-tools/* | sort -V | tail -1)"

case "$cmd" in
build)
  [ -f "$S/demo.jks" ] || keytool -genkeypair -keystore "$S/demo.jks" -alias demo -keyalg RSA -keysize 2048 -validity 30 \
      -storepass demodemo -keypass demodemo -dname "CN=Gateway screenshot demo" >/dev/null 2>&1
  for t in "$@"; do
    d="$(dir_of "$t")"
    [ -d "$d" ] || { git clone -q --no-hardlinks "$REPO" "$d"; git -C "$d" checkout -q "$t"; }
    python3 -I "$HERE/demo_patch.py" "$d/android" "$(id_of "$t")" "Gateway demo ${t#v}"
    echo "sdk.dir=$HOME/Android/Sdk" > "$d/android/local.properties"
    # packageDebug, not assembleDebug: assemble would sign with the release key (app/build.gradle.kts)
    ( cd "$d/android" && JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 ./gradlew -q --offline --no-daemon \
        :app:packageDebug -PmcpgwSigningProperties= )
    "$BT/zipalign" -f -p 4 "$d/android/app/build/outputs/apk/debug/app-debug-unsigned.apk" "$S/$(id_of "$t")-aligned.apk"
    "$BT/apksigner" sign --ks "$S/demo.jks" --ks-pass pass:demodemo --out "$S/$(id_of "$t").apk" "$S/$(id_of "$t")-aligned.apk" 2>/dev/null
    echo "built $S/$(id_of "$t").apk"
  done ;;
install)
  for t in "$@"; do adb -s "$SER" install -r --user 0 "$S/$(id_of "$t").apk"; done
  adb -s "$SER" reverse tcp:18771 tcp:18771; adb -s "$SER" reverse tcp:18772 tcp:18772 ;;
brokers)
  python3 -I "$HERE/brokers.py" "$S" "$REPO" reset
  python3 -I "$HERE/brokers.py" "$S" "$REPO" scenario "${1:-harsh}" ;;
capture)
  size=$1; shift
  for t in "$@"; do
    out="$S/out/$(basename "$(dir_of "$t")" | sed 's/^src//')"; mkdir -p "$out"
    python3 -I "$HERE/brokers.py" "$S" "$REPO" reset >/dev/null
    python3 -I "$HERE/brokers.py" "$S" "$REPO" scenario harsh >/dev/null
    for theme in dark light; do for font in default large; do
      python3 -I "$HERE/capture.py" "$S" "$REPO" "$(id_of "$t")" "$out" "$size" "$theme" "$font"
    done; done
  done ;;
clean)
  for t in "$@"; do adb -s "$SER" uninstall --user 0 "$(id_of "$t")" || true; done
  adb -s "$SER" reverse --remove tcp:18771 || true; adb -s "$SER" reverse --remove tcp:18772 || true
  python3 -I "$HERE/brokers.py" "$S" "$REPO" stop ;;
*) sed -n 2,16p "$0"; exit 2 ;;
esac
