# App onboarding fix, 0.5.1 (2026-12-23 23:03-23:35 IST)

Branch `fix/app-onboarding` (from `origin/main` = `v0.5.0`, b0d2e00), worktree `/tmp/mcpgw-onb-wt`.
**Not merged, not tagged, not released.** Installed only on the test TABLET. The phone (SM-A556E, Harsh's working
app 0.3.1 with pairings and saved passwords) was not touched: no adb command was sent to it.

Harsh's report (tablet, onboarding): "Buttons are not responsive, some do stuff, some don't. Sign in (open the browser)
didn't do anything, gave an error. Allow notifications: the status didn't change from not allowed to allowed. Same for
battery optimisation."

## Who ran what

| Machine | Specs | What ran there |
|---|---|---|
| Main laptop (hostname `harsh`) | Intel Core Ultra 7 155H, 22 GiB, Ubuntu 24.04.5 LTS | every edit, Gradle build (Java 21, Android SDK at `~/Android/Sdk`), all test suites, APK signing, `python3 -m http.server` on its tailnet address to hand the APK over (300 s timeout) |
| OLD-LAPTOP (VivoBook) | i7-10510U, 7.1 GiB, Ubuntu 26.04.1 | adb to the tablet (`~/.local/opt/platform-tools/adb`), APK download + SHA-256 check, UI driving (`uiautomator dump`, `input tap`, logcat). Helper: `~/mcpgw-apk/tab.sh` (tablet serial hard-coded) |

| Device | What |
|---|---|
| Tablet `R52X708AEHK`, Samsung Galaxy Tab S9 FE+ class (SM-X616B), Android 16 (SDK 36), 2560x1600, user 0 (it also has user 150) | test device: released 0.5.0, then 0.5.1-dev.1 and 0.5.1-dev.2 |
| Phone `RZCX809Y0FT` (SM-A556E) | untouched |

## Reproduced on the released 0.5.0

Installed `mcp-gateway-android-0.5.0.apk` from the v0.5.0 release (SHA-256 `6adc9471...dd26c`, matches the release's
`SHA256SUMS`) with `adb install -r --user 0` over the stale `0.5.0-dev.1+c9b0d33.dirty`. Then, starting from a reset
state (`pm revoke` + `clear-permission-flags` for POST_NOTIFICATIONS, `cmd deviceidle whitelist -dev.harshp.mcpgw`):

| Step | Tapped | System side | Screen | Verdict |
|---|---|---|---|---|
| Notifications | Allow notifications, then Allow in Android's dialog | `POST_NOTIFICATIONS: granted=true` | still "Notifications are off" + the button | bug 1 |
| Background | Allow, then OK in "Stop optimising battery usage?" | app in the deviceidle whitelist | still "Battery optimisation is on" | bug 1 |
| Tailscale | Sign in (opens the browser) | tablet Wi-Fi was **off** (`cmd wifi status`: disabled, no default network) | toast "Getting the Tailscale sign-in page...", then 20 s later toast from `startTailnetSignIn` line 105: "Tailscale gave no sign-in page within 20 s" | bug 2 |
| Tailscale, Wi-Fi on | Sign in | | Edge opened `https://login.tailscale.com/...` (stopped there, not signed in) | works |
| Computers | Search again, Type a name (dialog, Cancel) | | respond | ok |
| Wireless debugging | Open Developer options | Developer options opened | | ok |
| Done | top-right corner | | an invisible `TextButton("")` sits there and ends setup when touched | bug 3 (small) |
| Home | Tailscale chip (dialog), Recent sudo uses, More > Run setup again / Add a computer / Check for updates | | all respond; Updates: "You have the newest version (0.5.0)" | ok |
| Home | Finish setup card | | same skipping problem as bug 1 (checked on 0.5.1: now updates on resume) | bug 1 |

## Bugs, root causes, fixes

1. **Status never changed after Allow (notifications, battery, Home's Finish setup card).**
   Root cause: Kotlin 2.1.20's Compose compiler (strong skipping on by default) skips a composable whose parameters did
   not change when its parent redraws. `NotificationsStep()`, `BackgroundStep()` (no parameters) and `SetupCard(nav)`
   (same `nav` instance) never read `Live.tick` themselves; only their parent did. `MainActivity.onResume` and the
   permission callback did bump `Live.tick`, the parent redrew, the steps were skipped, so the old "off" text stayed.
   Fix: `liveTick()` (`@ReadOnlyComposable`, reads `Live.tick` in the caller's scope), called in NotificationsStep,
   BackgroundStep, DoneStep, SetupCard, RequestCard, ComputerRow (the last two show "password saved" state).
   Verified on the tablet: dialog Allow -> "Notifications are on" at once; battery OK -> "Runs in the background";
   Home's card dropped the battery line after the whitelist was removed in the background and the app resumed, and
   dropped it again after the in-app Allow.
2. **Sign-in "didn't do anything, gave an error".** Root cause: the tablet had no internet (Wi-Fi off). The node
   cannot reach Tailscale, so `signIn` waited 40 x 500 ms and then failed with a vague message; each extra tap queued
   another 20 s wait on the single tailnet thread, so the button looked dead. The browser intent itself was fine on
   Android 16 (no `<queries>` needed for `startActivity`). Fix: `SetupLogic.signInGate` + `EmbeddedTailnet.signIn`
   check first: offline -> fail at once with "This device is offline. Turn on Wi-Fi or mobile data, then tap Sign in
   again."; a sign-in already waiting -> the tap is ignored and a spinner "Getting the sign-in page..." is shown;
   offline while waiting -> fail at once. `TailnetSignInButton` (onboarding + Tailscale dialog) shows "No internet
   connection" with **Open Wi-Fi settings** (`Settings.Panel.ACTION_INTERNET_CONNECTIVITY`) and redraws on network
   changes (`registerDefaultNetworkCallback`). Verified: Wi-Fi off -> the line shows, Sign in toasts the offline text
   within 0.1 s; Open Wi-Fi settings -> Internet panel; Wi-Fi switched on in the panel -> the line goes away; Sign in
   -> Edge on `login.tailscale.com` 32 ms after the tap (stopped there).
3. **Allow notifications after refusing twice did nothing.** Android shows no dialog then ("don't ask again") and
   returns "denied" in about 0.1 s. Fix: `SetupLogic.afterRequest`: denied, answered in under 500 ms, and no rationale
   -> open the app's notification settings. Also an "Open notification settings" button, and before Android 13 the
   button opens settings (there is no runtime permission there). `notificationsAllowed` also checks
   `areNotificationsEnabled()`. Verified: Don't allow twice (dialogs answered in ~4.5 s, nothing opened), third tap
   answered in 118 ms -> Gateway's notification settings opened; toggled on there, Back -> "Notifications are on".
4. **Invisible button on the last step.** Fix: `SetupLogic.skipLabel` returns null on the last step; a spacer keeps the
   layout. Verified: the Done step's dump shows only Back and Done.

Also added: "Open the app's settings" on the background step (Samsung: Battery > Unrestricted).

## Choices made without asking (each can be undone)

| Choice | Why | Undo |
|---|---|---|
| Version 0.5.1 (`VERSION`) + `docs/release-notes/0.5.1.md` in this PR | RELEASING.md step 1: a patch release changes VERSION and adds notes on the branch | set VERSION back to 0.5.0, delete the notes file |
| Always ask Android first, open settings only on a sub-500 ms denial (first build used a saved "asked before" flag) | the flag sent users whose permission was reset (adb, Settings) to Settings instead of the one-tap dialog | revert b410422 |
| 500 ms "no dialog" threshold | measured: no-dialog answer 118 ms; a person needs well over 500 ms to read and tap | change `SetupLogic.NO_DIALOG_MS` |
| Offline = "no non-VPN network with INTERNET" (same rule the node uses, `DefaultNetwork.current()`) | matches what the node can use; a VPN alone is no route for it | `EmbeddedTailnet.online()` |
| One log line `onboarding: notification request answered in N ms` | to see the no-dialog case in logcat; no personal data | delete the `Log.i` |
| Tablet: Wi-Fi left **on** ("Patel Wifi") | it was off when I started (the cause of bug 2); the in-app Open Wi-Fi settings test switched it on | switch Wi-Fi off on the tablet |

## Exact test counts (Main laptop)

| Suite | Before (b0d2e00, from record 2026-12-23_2243) | After (b410422) |
|---|---|---|
| Android `./gradlew testDebugUnitTest` | 37 tests, 0 failures | 46 tests, 0 failures, 0 skipped (new SetupLogicTest 9) |
| Python `tests/unit_*.py` | 11 files, 199 tests | 11 files, 199 tests, 0 failed |
| `tests/unit_sudo_broker.sh` | 105 PASS, fails=0 | 105 PASS, 0 FAIL, fails=0 |
| Go | not touched | not run |

## APKs (signed release builds, Main laptop)

| File | versionName / code | SHA-256 | Signer |
|---|---|---|---|
| mcp-gateway-android-0.5.1-dev.1.apk | 0.5.1-dev.1+2501d06 / 501001 | `0377dee38db9bbbdfb164efbf8e980c0e9923d67d260b364c9a23ce63670b547` | v3 `ea386e85...cf5e0`, lineage from `61c2d6f5...63fa` (`gateway/apksig.py --pin`: ok) |
| mcp-gateway-android-0.5.1-dev.2.apk (on the tablet now) | 0.5.1-dev.2+b410422 / 501002 | `9a065b3efd6f62a8cf6fc4903b4f849a7eda7e08c8af4d79c716e0869efa8088` | same, pin ok |

Signing shape compared with the released 0.5.0 APK: same (`apksigner`: v3 true, signer `ea386e85...`).

## State left behind

- Tablet: 0.5.1-dev.2 installed (`install -r`, nothing uninstalled, no `pm clear`), notifications granted (by the
  toggle in Gateway's notification settings, reached from the app), battery exemption on (in-app Allow + OK),
  Wi-Fi on, app open on the onboarding screen ("Run setup again"; the app's `onboarded` flag is set, so a cold start
  opens Home with a Finish setup card for the Tailscale sign-in). Edge has an unused Tailscale sign-in tab open.
  Built-in Tailscale not signed in.
- Old laptop: `~/mcpgw-apk/` has the 0.5.0 release APK + `SHA256SUMS-0.5.0`, the two dev APKs, `tab.sh`, screenshots.
- Main laptop: `/tmp/mcpgw-onb-wt` (worktree), `/tmp/mcpgw-onb-apk` (APKs + a copy of the 0.5.0 release APK).

## Not done / open

- The spinner while the sign-in page is fetched was not seen on screen (the node already had its page, the browser
  opened in 32 ms); the busy gate is covered by SetupLogicTest.
- Sign-in itself, machine approval, pairing a computer: need Harsh's Tailscale account (not done on purpose).
- clipsync-lab's `TailnetSetupActivity` (same tsbridge.aar) was looked at: it has its own setup screen (browser or
  auth key) and no offline check either; nothing copied.

## Revert

`git revert b410422 2501d06` (and this record's commit), or close the PR. On the tablet: install the 0.5.0 release APK
again is NOT possible over 0.5.1-dev.2 (lower versionCode 500900 < 501002) without uninstalling; install a later build
instead.
