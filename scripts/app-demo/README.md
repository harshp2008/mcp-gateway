# App screenshot demo

Tools to take screenshots of any tagged version of the Gateway app on a USB Android device **without touching the
real app, its data, the release signing key or a live sudo broker**. Made for the Material 3 audit
([record 2026-12-25_0822](../../docs/experiments/2026-12-25_0822_m3-audit.md)); kept so the design review and later
runs do not have to rebuild them.

What it does:

- `demo_patch.py` turns a clone of a tag into a **demo build**: its own application id
  (`dev.harshp.mcpgw.auditNNN`) and label, loopback brokers allowed (`GatewayClient`), built-in Tailscale off by
  default, no `FLAG_SECURE` (so dialogs and the approval screen can be captured), `ApprovalActivity` exported, and
  theme, font scale, setup state and onboarding step read from a `demo` settings file. The font scale is set through
  the activity's `Configuration`, so Android's own non-linear scaling applies, as with the system setting.
- `demo.sh build` builds `packageDebug` (unsigned; `assembleDebug` would sign with the release key) and signs it with
  a throwaway key made in the sandbox.
- `brokers.py` runs two real sudo brokers (`gateway/sudo_broker.py`) on 127.0.0.1:18771 and :18772 with temporary
  homes and a fake `sudo` that checks the password `testpw` and **runs nothing**. Scenarios: `harsh` (both laptops on
  No limit, one chat trusted on the main laptop, some history), `standard`, `empty`.
- `shot.py` writes the demo settings and the paired computers with `run-as`, starts screens with `am start
  --display`, captures with `screencap -d`, taps with `input -d`.
- `capture.py` walks every screen in one variant (size, theme, font) by tapping on-screen text.
- `publish_shots.py` halves the images, reduces them to 256 colours and writes the side-by-side index.

Steps (tablet SM-X616B, serial `R52X708AEHK`; set `SERIAL` for another device):

```bash
S=$(mktemp -d /tmp/w11c-sandbox.XXXXXX)
scripts/app-demo/demo.sh build "$S" v0.7.1 v0.7.0
scripts/app-demo/demo.sh install "$S" v0.7.1 v0.7.0
scripts/app-demo/demo.sh brokers "$S"
# an off-screen display (nothing shows on the device's own screen), in another terminal:
scrcpy -s R52X708AEHK --new-display=1080x2340/450 --no-vd-system-decorations --no-audio --no-window \
       --no-control --max-fps=2 --video-bit-rate=1M --record="$S/vd.mkv"
python3 -I scripts/app-demo/shot.py "$S" display
scripts/app-demo/demo.sh capture "$S" phone v0.7.1 v0.7.0
python3 -I scripts/app-demo/publish_shots.py "$S/out" docs/screenshots/NAME
scripts/app-demo/demo.sh clean "$S" v0.7.1 v0.7.0      # then stop scrcpy, findmnt "$S", remove "$S"
```

To try flows by hand: `shot.py "$S" start PKG --es computer main-laptop`, then `shot.py "$S" dump` for what is on
screen and `shot.py "$S" tap X Y`; `brokers.py "$S" REPO submitwait main` leaves a request waiting.

Limits:

- `uiautomator dump` gives no bounds below the device's real height (1600 px on the tablet), so on a phone-size
  display the scripts scroll a target up before tapping it, and tap the last button of a screen by position.
- While a computer is on bypass, a request runs at once, so the request screens turn the main laptop's bypass off
  for a moment.
- The empty History state cannot be shown: pairing writes a history line.
- The demo's version name is a `-dev` build of the tag, so the App updates screen may say an update is available.
