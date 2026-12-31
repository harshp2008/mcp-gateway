# Gateway (Android companion app)

Phone app for the MCP gateway: **approve or deny `sudo` on your computers from your phone.** Each
laptop runs a small "sudo broker" HTTP API on its Tailscale address; the app watches every paired
laptop and pops a heads-up notification when one wants sudo.

Package `dev.harshp.mcpgw`, minSdk 29, targetSdk 34. Since 0.5.0 its version is the gateway's (the
`VERSION` file): 0.5.0 is versionCode 500900 (0.4.1 was 9); `gateway/appversion.py` computes both when
the APK is built (docs/UPDATES.md, "Version numbers").

> **Updating: always `adb install -r`, never uninstall.** Uninstalling wipes the pairings, the
> saved passwords and the built-in Tailscale node. If it ever says `INSTALL_FAILED_UPDATE_INCOMPATIBLE`,
> the APK was signed with another key: build with the right key, don't uninstall.

**Installing and updating** (no Play Store, no Google developer registration): from a laptop over adb,
`mcp-gateway app install` / `update` (README, "Install the app"). Plugging the phone into a laptop that
runs the gateway updates it by itself. The in-app updater (menu > Check for updates) is optional; from
2027 Android asks for a one-time "advanced flow" before an unregistered app can update itself, adb never does.

**Building** (Main laptop only): `./gradlew assembleDebug` / `assembleRelease` build the APK unsigned and
then sign it (`mcpgwSignDebugApk` / `mcpgwSignReleaseApk`) -> `app/build/outputs/apk/<type>/app-<type>.apk`.
The build needs `python3` and `git` (version) and the signing properties file named by
`MCPGW_SIGNING_PROPERTIES` or `mcpgwSigningProperties` in `~/.gradle/gradle.properties`; without it the
APK build stops with a plain message. `./gradlew testDebugUnitTest` needs no key.

**Signing** (0.5.0): a private 2026 key (RSA 4096) through APK Signature Scheme v3 key rotation: the v2
block is signed by the old key (cert `61c2d6f5...2b63fa`), the v3 block by the new key (cert
`ea386e85c519346d5b2746bb4a100994a86ecc314a8924ff355457efd37cf5e0`) with the lineage old -> new, so
phones with 0.2 .. 0.4.1 update without an uninstall. No password is in this repository. Files and the
recovery note: `docs/RELEASING.md`, "Signing key".

**v0.5.0 (2026-12-23)**:
- One version with the gateway (above). Dev builds are `X.Y.Z-dev.N+<commit>[.dirty]`.
- New signing key through v3 rotation (above); the build has no password any more.
- **Asked by a laptop over adb** (`features/adb/AdbReceivers.kt`, both receivers guarded by the DUMP
  permission, so only adb and the system can call them): `IdentifyReceiver` (a heads-up notification
  "Gateway: <model>", for `mcp-gateway app identify`) and `StatusReceiver` (how many sudo requests wait,
  so a laptop never updates the app while one is open).
- **In-app updater**: reads the release's `app.json` (checked against `SHA256SUMS`) and decides by
  versionCode; asks before a download on mobile data ("Gateway X is ready (40 MB)": Update now / On
  Wi-Fi, which reminds you once the phone is on Wi-Fi); never runs while a sudo request waits; "About
  updates" note on the App updates screen. A laptop that installs the app grants Install unknown apps
  with appops, so the updater no longer sends you to Settings.
- No stored data changed: no migration step (schema stays 3), pairings and saved passwords stay.

**0.7.4 (2026-12-27, v0.7.4)**: record
[2026-12-26_1652](../docs/experiments/2026-12-26_1652_crash-login-autofill.md), screenshots
[docs/screenshots/0.7.4/](../docs/screenshots/0.7.4/).
- **Your fingerprint fills the saved password everywhere** (Harsh, 26 Dec: "my fingerprint is the pseudo password").
  Log back in after a crash: no field when the password is saved, two prompts (unlock it, sign the answer); Set up this
  phone (crash screen and the computer page): "Set up with fingerprint"; "X needs the password" after a broker
  restart and the "Fix" of a 0.3.0 save: one prompt; pairing a computer again: "Fill with fingerprint". Typing stays
  possible ("Type the password instead"); nothing saved means typing, with "Remember for this computer".
- The approval screen and the Home card say "no prompt" when only the bypass copy is saved (they said fingerprint).
- One shared step: `features/sudo/SavedPassword.kt` (`SavedKind`, `PasswordStore`/`VaultStore`, `CrashAnswer`,
  `CrashSetUp`). Tests: `CrashAnswerTest` (fakes for the Keystore and both prompts, a real P-256 signature),
  `CrashLoginUiTest` (7 more cases). No stored data changed: the vault aliases and the crash key alias are the same.
- **Log back in without asking** (needs sudo helper
  0.1.6; record [2026-12-26_1744](../docs/experiments/2026-12-26_1744_crash-login-bypass.md)): a fourth duration row
  on the computer page, the same pattern as the others (Off, 1 h, 4 h, **No limit in red** with a one-line warning,
  pencil for Custom 5 min to 7 days). Turning it on or giving it more time asks for the password (saved one after a
  fingerprint); less time or Off are at once, with Undo. While it is on, the phone keeps one more copy of the password
  (`VaultAliases.crash`, alias `<locked>_c`, no fingerprint, unlocked phone only) and the watcher sends it when a chat
  asks to log the laptop back in, with a notification ("Logging X back in"). The crash notification and screen say
  who asked. The copy is dropped when the timer is off (the watcher checks every 30 s) and on Forget. Hidden for
  older helpers. Tests: `WithoutAskingTest` (8), `CrashNoAskUiTest` (7, the red checked by pixel).

**0.7.3 (2026-12-26, v0.7.3)**: record
[2026-12-26_1149](../docs/experiments/2026-12-26_1149_update-notes-markdown.md), screenshots
[docs/screenshots/0.7.3/](../docs/screenshots/0.7.3/). Released app on the tablet (26 Dec): opens, the new rows
and the update screen (nothing newer) seen. Not yet run on a real phone.
- **An interrupted update can be retried.** Quitting mid-download, leaving Android's dialog with Home or Back, or
  swiping the app away left both buttons off for as long as the process lived (the watcher keeps it alive). They now
  work again 3 s after you are back on the screen with no answer from Android; a retry drops the old install session,
  ignores its late answers, reuses the downloaded file and replaces a dialog left over from the earlier attempt.
- **Release notes are drawn as Markdown** (headings, lists, bold, inline code, links, tables that wrap and scroll
  sideways). Parser: commonmark-java 0.33.0 with its GFM tables module (`core/Markdown.kt`); drawing:
  `ui/MarkdownText.kt`. HTML is stripped, images show their alt text, nothing is fetched; only `http(s)` links are
  tappable.
- **Download and install is pinned** at the bottom, with the mobile-data question and the install-permission step.
- **Duration rows**: one connected button group of five per setting, four presets and a green pencil for Custom (two
  rows only when a label would not fit, at large font sizes). A value that is no preset shows the pencil as chosen,
  with "Custom: 2 h 30 min" under the row.
- **Custom time** sheet: cards for days (where the range passes a day), hours and minutes with + and − (minutes in
  fives, hold to repeat, any number can be typed), and one button, "Set 2 h 30 min". "Don't ask me for" also keeps
  "Until" a clock time.
- **A sudo helper older than 0.1.5** has no pencil; each row says Custom needs the newer helper and gives the command.

**0.7.2 (released 2026-12-26, v0.7.2)**: the design review's fixes
([spec](../docs/design/2026-12-25_app-fix-spec.md) on branch `docs/gateway-design-review`; record
[2026-12-25_2334](../docs/experiments/2026-12-25_2334_app-fix.md); screenshots
[docs/screenshots/0.7.2/](../docs/screenshots/0.7.2/)). Needs broker 0.1.5 for Custom… and Undo; with an older
broker those are hidden and the rest works.
- **Home**: a computer that is not asking is an amber caution row, "Main laptop: not asking · Ends 18:40", with
  **Turn off** (no dialog; Undo in the snackbar). An offline computer is at the top ("OLD-LAPTOP can't reach you")
  only if it was online in the last hour; otherwise a grey "Offline since …" line in its card. "Nothing waiting" only
  names computers that are online and asking.
- **Requests**: "Approve + trust 12 h" and "Only this", the same size, Deny under them. **A command that is cut off
  is never one tap** (`features/sudo/Rules.kt` `ApproveRule`): the card measures its text (more than 3 lines, 240
  characters or any overflow means Review only), a notification allows at most 120 characters on one line, otherwise
  it has Review and Deny and no approve intent is built. The approval screen shows the whole request (scrolls,
  selectable, monospace, chat, computer, folder) above buttons that never scroll.
- **Settings**: one help line under each title, the full text behind (i); four quick choices in a connected button
  group; extra chips for the last custom value (kept per computer) and a value set elsewhere; **Custom…**, a bottom
  sheet with days/hours/min or, for "Don't ask me for", until a time (M3 time picker). The broker's refusal is shown as
  "Main laptop said: …".
- **Undo** (`ui/Components.kt` `UndoSnackbars`): the broker's steps in order, its own follow-up first (Turn off:
  "password held again", then "not asking again"), then Redo back. A time that has passed says it can't be undone.
- **Notifications**: one per computer while it is not asking ("Main laptop: 40 ran without asking", the last five
  commands), opening History with the new "Ran without asking" filter; replaces one notification per command.
- **Type**: card titles 16 sp, supporting text 14 sp, nothing under 14 sp; at 200 % font an action at the end of a
  row moves under its text. Amber caution colours (`ui/Theme.kt` `caution`), AA contrast in both themes.
- Tests: `AppFixRulesTest`, `AppFixUiTest` (short, long, multi-line, very long command; notification actions; undo
  walk), `Shots072*` (the screenshots, `ShotsTest.kt` today). No stored data changed (schema stays 3).

**0.7.1 (2026-12-25)**: readable text, and Material 3 Expressive.
- **Sizes** (`ui/Theme.kt` `GatewayType`): the Material 3 type scale as it ships, with `bodySmall`, `labelMedium` and
  `labelSmall` raised to 14 sp, so nothing is smaller. Titles 16 sp and up, card subtitles, body and help text
  `bodyLarge` (16 sp), technical detail `bodyMedium` (14 sp). All in sp: Android's font size applies.
- **Material 3 Expressive** (material3 1.5.0): `MaterialExpressiveTheme`, expressive motion, default shapes, filled
  cards, toggle buttons for the single-choice settings, shape-morphing buttons, wavy progress, loading indicators,
  the flexible large app bar. Colours are a full green scheme built from UScreen Pro's palette (no wallpaper colours).
- **Empty lists** say why: "No chat trusted yet on this computer." and how one gets trusted; the same for History,
  the computer list and the saved password. A failed read says so and retries instead of "Loading...".
- `ThemeTest` checks the sizes and WCAG AA contrast in both themes; `CardsUiTest` checks at most three lines per
  status line at font scale 1.0 and 2.0. No stored data changed, no broker change.

**0.7.0 (2026-12-24)**: clear sudo settings ([docs/SUDO.md](../docs/SUDO.md#the-three-settings-in-the-gateway-app-app-070)).
- Three settings on the computer screen, each with a line of help and the same text behind an (i): **Remember my
  password for** (15 min / 1 h / 12 h / Until restart), **Don't ask me for** (Off / 30 min / 1 h / 4 h / 24 h / No
  limit) and **Trust a chat after one approval for**.
- "Don't ask me for" replaces the bypass switch and the Bypass length chooser. Off is instant, a shorter time applies
  at once, turning on or a longer time goes through the warning, the 25 s countdown and the password.
- History names these changes the same way. Same broker API and keys, no stored data changed (schema stays 3).
- **Cards** (`ui/Components.kt` `SectionCard`, `IconRow`, `CardColumn`; column at most 640 dp): Home
  (`ui/HomeScreen.kt` `HomeContent`, words in `features/sudo/HomeText.kt`) and the computer screen
  (`ComputerContent`). No status line wraps past three lines at 384 dp (`CardsUiTest`, which also renders both
  screens at phone size into `app/build/outputs/shots/`).
- **Colours, shapes, type** (`ui/Theme.kt`; 0.7.1 kept the colours and replaced the shapes and type, above) were
  UScreen Pro's: `android/app/src/main/java/com/uscreen/ui/Theme.kt`
  (`DarkPalette`, `LightPalette`, `colorScheme()`, radii 4/6/8/12, its type scale), which mirrors
  `uscreen-pro-gui/src/index.css`. Primary `#34D399` dark, `#047857` light; surfaces `#0C1513`/`#141D1B` dark,
  `#F5FBF7`/`#ECF6F1` light. Fixed scheme: Material You's wallpaper colours are no longer used.
- UI tests on the JVM: `app/src/test/.../SudoSettingsUiTest.kt` (Robolectric and Compose's test rule; the first run
  downloads Robolectric's Android jar).

**0.6.0 (2026-12-24)**: "No limit" for bypass, and two devices on one computer (needs broker 0.1.2).
- The **Bypass length** chooser has **No limit**; choosing it asks first ("Anything running as you on <computer>
  gets sudo with no tap until you turn bypass off."). The turn-on pop-up repeats it while No limit is set.
- While bypass is on, the computer screen and home list show **"1 h 12 min left, until 14:05"**, or
  **"Bypass on, no limit"**. The computer screen looks again every 10 s, so a change made on another device shows.
- A notification that another device answered is cleared within seconds.
- Against an older broker the No limit chip is hidden.

**v0.4.1 (2026-12-23)**: bypass time limit (needs broker 0.1.1, `docs/SUDO.md` "Bypass time limit").
- Each computer shows **"Bypass on, ... left, until <local time>"** (home list and computer screen; the
  phone's own 12/24-hour setting; "tomorrow ..." or a date when it is not today).
- **Bypass length** chooser under the approval window: 30 min, 1 h, 2 h (default), 4 h, 8 h, 24 h
  (`POST /v1/settings {"bypass_hours"}`). A length set another way shows as its own chip. The bypass
  pop-up says how long it will stay on.
- When the broker's timer turns bypass off (log entry `[bypass turned off: time limit]`, `how: timer`),
  the watcher posts a quiet notification **"Bypass turned off on <computer>"** (within its 30 s log poll).
  History shows such entries as "Time limit". The saved no-prompt bypass copy is then dropped or turned
  into the fingerprint copy exactly as when bypass is turned off by hand.
- Against an older broker (no `bypass.until`, no `bypass_hours` in `/v1/info`) all of this is hidden and
  the app behaves as 0.4.0. No stored data changed: no migration step, pairings and saved passwords stay.

**v0.4.0 (2026-12-23)**:
- **One fingerprint prompt to turn on bypass.** 0.3.1 asked twice within seconds (once to prefill the
  password from the fingerprint copy, once more to re-encrypt the same password into it). Now the
  prefill is the only prompt: if the computer accepts the prefilled password, the fingerprint copy is
  kept as is; a typed or changed password goes into the no-prompt bypass copy only, and the
  fingerprint copy is (re)created from it with one prompt when bypass is turned off
  (`Approver.saveForBypass`). If bypass was turned off elsewhere, opening that computer's screen
  does the same; the watcher drops the bypass copy by itself when "Remember" is off.
- **Starts at phone boot and after updates** (it already had the receiver): `BOOT_COMPLETED` and
  `MY_PACKAGE_REPLACED` start the watcher, which starts the built-in Tailscale node. Not
  `LOCKED_BOOT_COMPLETED`: pairings, Tailscale keys and passwords are in credential-encrypted
  storage, so nothing useful can run before the first unlock. The automatic password re-send waits
  for an unlocked phone: the watcher listens for `USER_PRESENT` and `USER_UNLOCKED` and also tries
  once when it starts on an unlocked phone. The watch notification stays on its low-importance
  channel (`setOnlyAlertOnce`).
- **Self-update from GitHub Releases** (Wi-Fi or mobile data): Home menu > Check for updates, plus a
  daily background check (JobScheduler, any network, one quiet notification per new version; switch
  in App updates). Source `releases/latest`, falling back to the newest of the last 15 releases that
  carries `mcp-gateway-android-<version>.apk` (so a gateway-only release does not hide the app).
  Download only on tap. Before installing: SHA-256 must match the APK's line in the release's
  `SHA256SUMS` (no file or no line = refused), the APK's package must be this app's, its versionCode
  higher, and its signing certificate(s) exactly the installed app's (read from PackageManager at
  run time, nothing hardcoded). Then a PackageInstaller session with `USER_ACTION_REQUIRED`:
  Android's own prompt is the confirmation. https only; every redirect must stay on `api.github.com`,
  `github.com` or `*.githubusercontent.com`. The first time, the app sends you to Settings >
  Install unknown apps for Gateway. Release notes are drawn as Markdown (plain text up to 0.7.2); the
  first 20,000 characters are shown.
- **Per-chat approval** (broker API in `docs/SUDO.md`): the approval screen, the notification and
  the Home card show the asking chat's label and, when a yes would allow that chat, "Approving also
  lets this chat run sudo ... for N h"; the approval screen has **Approve once** (`"grant": false`).
  History shows the chat and "Chat allowed" runs; runs allowed by a chat get the same quiet
  notification as bypass runs. Each computer has **Per-chat approval** (Off / 1 h / 4 h / 12 h /
  24 h / 7 days, `chat_grant_hours`) and **Chats allowed** (`/v1/grants`, Revoke per chat, Revoke all
  chats). The watcher's automatic bypass answer always sends `"grant": false`, so no chat is ever
  allowed without a person. All of it is hidden against an older broker (no `chat_grants` in
  `/v1/info`, no `chat` in requests).
- **Optional onboarding step: Install builds without a cable** (Wireless debugging + `adb pair`,
  wording from UScreen's pairing guide). Skippable; normal updates come through the updater.
- **Saved-data schema 3** (`core/Migrations.kt`): 2 -> 3 is a no-op (new prefs file `updates`).
  The steps now run on a small `Store` interface, so unit tests cover 0.3.0/0.3.1 -> 0.4.0.
  Keystore aliases unchanged and pinned by a test.
- **Unit tests** (new): `./gradlew testDebugUnitTest` runs `app/src/test` (migrations, broker JSON
  old and new, update checks) on the JVM.
- Release build (`assembleRelease`, not minified, same signing key) is what gets published as
  `mcp-gateway-android-<version>.apk`.

**Publishing an app release.** Every gateway release carries the APK. The GitHub workflow can't sign
it (the key stays on the laptop), so it leaves the release a draft, and on Main laptop
`scripts/release.sh --publish-apk vX.Y.Z` builds the release APK from the tag, checks package,
version and signing certificate, uploads `mcp-gateway-android-<version>.apk`, adds its line to
`SHA256SUMS`, re-checks the downloaded files and publishes the release (`docs/RELEASING.md`).
Without the `SHA256SUMS` line the app refuses to install it. `scripts/release.sh --check-apk` builds
and checks only.

**v0.3.1 (2026-12-23)**:
- **One signing key** (0.3.1 .. 0.4.1): `~/.config/mcpgw-android/signing.keystore`, a copy of the
  debug key the 0.2/0.3 installs used (cert SHA-256
  `61c2d6f57e8da73418ed6f11b1c79591677a83fe93810511b50c96fabc2b63fa`). 0.5.0 rotated it to a private
  key ("Signing" above); the old key is kept because it signs the rotation.
- **Saved-data schema version** (`core/Migrations.kt`, prefs `app` key `schema`, now 2). The one
  place to convert saved data in a later version; 1 -> 2 is a no-op.
- **Bypass is a pop-up.** Turning the switch on opens a red warning dialog with a 25 s countdown
  (the broker's `confirm_after`). Leaving the screen (other app, recents, screen off) or Back
  cancels it, so it has to be watched in one go. At 0 it asks for the sudo password (prefilled from
  this phone, with fingerprint, if saved) and "Turn on bypass" sends it with `confirm`. The switch
  only shows ON when the computer says bypass is on. Status: "Bypass on: sudo runs without asking"
  or "Bypass on, but the computer needs the password again (tap to fix)".
- **Set / change password** per computer (Computer screen, "Password" row): checked with
  `/v1/check` (wrong tries count toward the broker's lockout), then saved.
- **Automatic re-supply.** While bypass is on, the password is also kept under a second Keystore
  key with no per-use prompt but `setUnlockedDeviceRequired(true)`. When the watcher sees
  `bypass.on && !ready` (broker restarted) or a non-reboot request that still needs the password,
  it sends it back (`/v1/resupply`, or `/v1/answer` approve with it) and posts a quiet
  "Password re-sent to <computer>". It only works while the phone is unlocked; it retries every
  30 s and right after unlock. A rejected password is never re-sent (lockout) until you set it
  again. Reboot requests are never answered automatically. Turning bypass off deletes that copy
  (the fingerprint copy stays, or is created with one prompt, if "Remember" is on).
  Passwords saved by 0.3.0 are fingerprint-only: tap **Change** once on a computer with bypass on
  to create the no-prompt copy.
- **Notification buttons: Deny, Approve.** Approve needs the phone unlocked
  (`setAuthenticationRequired`, API 31+) and opens the approval screen in "answer now" mode: it
  approves at once in the approval window or with the bypass copy, goes straight to the
  fingerprint prompt with a saved password, else shows the password field. Tapping the body opens
  the full command. Reboot requests always show the full screen.
- **History**: all computers' `/v1/log` merged, newest first, filter chip per computer; rows show
  computer, command (tap to expand), "2 min ago", how (Asked you / One tap / Bypass / Denied /
  Expired), exit code. Linked from Home and from each computer.
- **Flatter layout**: computers, settings and history are plain list rows with dividers; cards only
  for requests waiting for an answer.

**v0.3 (2026-12-23)**: new Jetpack Compose + Material 3 UI (Material You colours, edge-to-edge,
big rounded cards), first-run onboarding, background reliability (battery exemption + watchdog
alarm), password saved in the Android Keystore behind fingerprint / screen lock, and the
per-computer approval-window setting. Libraries: Compose BOM 2026.12.00 (material3 1.5.0, the first
stable release with the Material 3 Expressive APIs),
activity-compose 1.10.1, material-icons-core, and the built-in Tailscale node. Still no
Firebase, no WorkManager, no androidx.biometric (framework `BiometricPrompt`), no OkHttp. The debug
APK is ~44.7 MB (unminified Compose + the arm64 Tailscale library; version not recorded for this figure). For `0.7.4`, `mcp-gateway-android-0.7.4.apk` is 46,266,469 bytes (~44.1 MiB; `docs/experiments/2026-12-26_2339_release-0.7.4.md`).

## Built-in Tailscale (v0.2)

The app runs its **own Tailscale node**, so sudo requests reach the phone even when the
Tailscale app is switched off (it does not start by itself after a reboot). Reused from
clipsync-lab's built-in Tailscale spike (`feat/embedded-tailscale`):

- `app/libs/tsbridge.aar` is a gomobile library built from `android/tsbridge` with
  `scripts/build_tsbridge.sh` (sha256 `3b8d2ae70479a18e74a0806d202306b321caceb8bade8cf71081f67893ea22d8`). It is Tailscale's
  `tsnet`: userspace networking, **no VpnService**, so it does not take Android's one VPN slot and
  works next to the Tailscale app. arm64 only, API 29+. The Go source was copied from clipsync-lab
  (`android/tsbridge`, b46c3a8; same Go modules, so the same Tailscale version); 0.5.2 added
  `Node.Peers()` (name, host, IP, OS, online, same Tailscale user of every peer) for the computer
  list. Build: Go 1.27.4 and NDK 28.2.13676358, e.g. on Main laptop
  `GO=~/go-toolchains/go1.27.4/bin TSBRIDGE_TOOLS=~/.cache/tsbridge-tools ANDROID_NDK_HOME=~/.cache/tsbridge-tools/sdk/ndk/28.2.13676358 scripts/build_tsbridge.sh`;
  Go tests: `cd android/tsbridge && go test -tags "$(cat build_tags.txt)" .`.
  **A device against a test control server** (0.7.8): `TestHarness` in `harness_test.go` runs Tailscale's
  testcontrol on the laptop's LAN address; its loopback admin URL switches device approval (`/approval`,
  `/approve`), key expiry (`/expiry-on`, `/expiry-off`) and acts out a device set up twice (`/dedupe`,
  `/offline`). A debuggable build reads the control URL from `no_backup/test-control-url`
  (`echo URL | adb shell "run-as dev.harshp.mcpgw tee no_backup/test-control-url"`); release builds ignore it. An
  x86_64 emulator needs an aar built with `-target=android/arm64,android/amd64` (Go dies under arm64 translation);
  never commit that one. Steps and results: record 2026-12-31_0608. Its Java package is still
  `app.clipsync.tsnet` (renaming it would change nothing for users and is not worth a migration).
- `core/EmbeddedTailnet.kt` is the Android glue, adapted from clipsync's `tailnet/Tailnet.kt`:
  starts the node in `App.onCreate` (so with the app, the watcher service and after
  `BOOT_COMPLETED`), hands Go the interface list and the default non-VPN network, and turns the
  node's status into the main-screen row.
- Node name: `gateway-<phone model>` (e.g. `gateway-sm-a556e`), so the phone and the tablet get
  different names. Keys live in `noBackupFilesDir/tailscale` (app-private, out of backups, not
  Keystore-encrypted), so it stays signed in across restarts and reboots.

**How requests go.** `GatewayClient` tries two routes:

1. Built-in node, while it is connected: a plain `http://` request to a tailnet host goes to a
   `127.0.0.1` port that the node carries over WireGuard to that one `host:port` (with the real
   `Host` header). Tailnet host here means `100.64.0.0/10`, `fd7a:115c:a1e0::/48` or `*.ts.net`,
   judged by text, because the node resolves MagicDNS names itself (the phone's DNS can't when
   the Tailscale app is off). The Go side refuses any target that is not a peer of this node, so
   the port never reaches the open internet.
2. The Tailscale app's VPN, exactly as in v0.1 (the host must *resolve* to a Tailscale address),
   when the built-in node is off, not signed in, or could not carry the connection.

A read timeout on route 1 is not retried on route 2, because the request may already have
reached the computer (a long-poll, an approve). The laptops' brokers see the phone's new
tailnet IP (still in `100.64.0.0/10`, so their peer check passes).

**Sign in once (per phone).**

1. Open **Gateway**. Onboarding's Built-in Tailscale step (or the Tailscale chip on Home) says
   "Not signed in". The step lists three parts: sign in and connect, approved on your tailnet, key
   expiry off (or kept on by you). **Next stays off until all three are done** (0.7.8).
2. Tap **Sign in (opens the browser)**. A Tailscale page opens in a tab over the app; sign in with
   the account that owns the tailnet and tap Connect. The app comes back by itself.
3. If the tailnet asks for new devices to be approved, the step says so and has one button,
   **Approve this device**. It opens the Machines page (login.tailscale.com/admin/machines, in the same
   browser, so you are still signed in): the device is at the top, marked Needs approval; its menu
   has Approve and, in the same menu, Disable key expiry. The app comes back by itself once the
   device is approved and key expiry is off, or 30 s after the approval if key expiry is still on.
   Approving from another device works too: the step turns green by itself.
4. Key expiry: if it is still on, the step shows the date the device would be signed out and
   **Turn off key expiry** (the same page, menu, Disable key expiry; the app comes back when it is off)
   or **Keep it on**. A kept expiry shows **Turn key expiry off instead** later. Tailscale has no
   setting the device can change itself; doing it from the hub is a proposal in record
   2026-12-31_0608.
5. Ready: the card turns green and setup moves on to pairing after 1.5 s. Going Back keeps all of it.
6. Test: switch the Tailscale app off, run `sudo true` through the gateway on a laptop, and the
   approval notification should still arrive.

**Set up again after clearing the app's data or reinstalling.** The node's keys go with the app's data, so the
device joins as a new machine and Tailscale names it `gateway-<model>-1`. Once connected, the step says so and
names the old entry (offline, no longer used), with a button to the Machines page to remove it. The app cannot
remove it itself (that needs a Tailscale API key); the old entry does no harm meanwhile. The laptops still list
the old pairing until the device pairs again.

If your tailnet has access rules narrower than allow-all, the new machine needs access to the
laptops' port 8768.

**Turn it off.** Tap the Tailscale chip on Home, **Turn off (use only the Tailscale app)**; the app then behaves like
v0.1. **Sign out and forget this phone** (on the same dialog, when connected) removes the node
from the tailnet and deletes its keys; also delete the machine in the admin page if it is still
listed. To remove it from the code: drop `implementation(files("libs/tsbridge.aar"))`, delete
`core/EmbeddedTailnet.kt`, the `EmbeddedTailnet` lines in `App.kt`, `MainActivity.kt` and
`GatewayClient.kt` (route 1), `app/libs/`, `assets/third_party_licenses.txt` and `NOTICE`.

**Untested so far (still recorded as of 0.7.5, 2026-12-30):** sign-in against the real Tailscale control server from this app, and a
real request over the built-in node (clipsync tested the same library on the tablet against a
test control server only). Tested 2026-12-31 on an emulator against the test control server: device
approval, key expiry turned off, and a second setup after clearing data (record 2026-12-31_0608). Mobile data, Doze with the screen off, and node-key expiry also
untested. Licences: `NOTICE` and `app/src/main/assets/third_party_licenses.txt`.

## What it does

- **Onboarding** (first run; again from Home > menu > Run setup again): Welcome -> Notifications
  permission -> Keep running in the background (asks for the battery-optimisation exemption with
  `ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`, and explains why) -> Built-in Tailscale (live
  status; sign in, approval and key expiry each with its button, the app returning by itself after
  each; Next only once the device is usable, see "Sign in once" above) -> Pair your computers (found automatically, see below; tap one, type its sudo
  password, repeat) -> Done. Skip is always there. An upgrade from 0.2.x with a computer already
  paired goes straight to Home, which shows a **Finish setup** card while notifications, the
  battery exemption or the Tailscale sign-in are missing.
- **Home**: Tailscale status chip (tap: sign in / sign out / turn off), "Waiting for you" cards
  with the command, a countdown and Approve / Deny, the Computers list (online dot, how long the
  password is remembered and whether it is held, bypass in red with the time left, "password saved on
  this phone"), Add a computer.
- **Approval screen** (from the notification or a card): computer, exact command in a monospace
  card, cwd, countdown bar, big Approve, Deny.
  - `needs_password: false` (the computer still holds the password): one-tap Approve.
  - `needs_password: true` and a saved password: **Approve with fingerprint** (fingerprint, face or
    screen lock unlocks the saved password, which is sent in the answer). "Type the password
    instead" is there too. If the computer says `wrong_password`, the saved copy is dropped.
  - `needs_password: true`, nothing saved: password field + **Remember for this computer**
    (default on when the phone has a screen lock). After a successful approve, one more
    fingerprint / screen-lock prompt saves it.
- **Computer screen** (tap a computer):
  - **Remember my password for**: 15 min (broker default) / 1 h / 12 h / Until restart
    (`POST /v1/settings {"cache_minutes": 15|60|720|0}`). While it is held sudo **still asks the phone
    for every command**, but `needs_password` is false, so it is a one-tap Approve. "Forget now"
    calls `/v1/forget`.
  - **Don't ask me for** (bypass): a time -> `arm` -> red warning + countdown (server's
    `confirm_after`, ~25 s) -> `POST /v1/settings {"bypass_hours"}` then `confirm`. Bypass means **no
    prompt at all**; each use shows only a quiet notification (from the log). Off is instant.
  - **Trust a chat after one approval for** (`chat_grant_hours`) and the chats allowed, with Revoke.
  - **Password on this phone**: saved or not; Forget saved password.
  - History, Remove this computer (also forgets its saved password).
- **Log screen**: last 50 events (`phone` / `cached` / `bypass` / `denied` / `expired`, exit code).
- **Background**:
  - Foreground service `WatchService` (type `dataSync`, START_STICKY, persistent low-importance
    "Watching N computers" notification). Per computer: a long-poll loop on
    `GET /v1/pending?wait=25` (backoff 1 s doubling to 60 s) -> HIGH importance notification with
    Deny / Open; `GET /v1/log` every 30 s -> quiet notification per new `bypass` entry (the first
    poll ever only sets a baseline).
  - It keeps the built-in Tailscale node started while it runs (`EmbeddedTailnet.start()`, a no-op
    when already up).
  - Restarted on `BOOT_COMPLETED` and `MY_PACKAGE_REPLACED`, and by a **watchdog alarm**
    (`AlarmManager.setAndAllowWhileIdle`, every ~15 min, ~1 min after the app is swiped away), which
    also restarts any poll loop that died. Starting a foreground service from that alarm is allowed
    once the app is battery-exempt; if Android refuses, the next alarm tries again.

## Pair a computer

**By password (normal way).** The app asks `GET /v1/hello?computers=1` of every online
linux/windows/macOS peer of its built-in Tailscale node that is signed in as the same Tailscale user
(tsbridge `Node.peers()`, 0.5.2), plus every known host: prefs `pairing`/`seeds` and the paired
devices' hosts (same storage as 0.2.x; a `mcpgw-pair://HOST` link adds a seed). All at once, 3 s
connect / 6 s read, 15 s overall; each answer is shown as it comes, and one broker's answer lists the
other gateway computers too. Logic: `core/PairList.kt` (tests `PairListTest`). The finder searches
again when the node becomes connected and, while nothing is found, every 15 s for up to 5 minutes.
An empty list says why (built-in Tailscale off, not signed in / waiting for approval / starting, no
computers on the tailnet, another Tailscale account, all offline, no `mcp-gateway-sudo` running).
With built-in Tailscale off there is no peer list, so the screen asks for one computer's Tailscale
name (MagicDNS, e.g. `laptop.tailXXXX.ts.net`) or IP, as before; "Type a name" is always there.
Tap a computer, type its sudo password: `POST /v1/pair {"password","phone"}`. The broker checks the
password with sudo and that the phone is the same Tailscale user, and returns a token. Errors shown:
wrong password (tries left), locked (retry time), not your tailnet.

**By code (older brokers).** Add a computer > "Or paste a pairing code":

```
mcpgw-sudo://HOST:8768?device=NAME&token=TOKEN
```

A tapped `mcpgw-sudo://` link opens that screen prefilled; nothing is saved until you press Add.

## Build and install

Build with Java 21 (the laptop's default `java` is 25):

```
cd android
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 ./gradlew assembleDebug --offline
adb install -r app/build/outputs/apk/debug/app-debug.apk     # -r ALWAYS; never uninstall
```

Check the signature before installing (must print the cert above):
`~/Android/Sdk/build-tools/35.0.0/apksigner verify --print-certs app/build/outputs/apk/debug/app-debug.apk`

`local.properties` (`sdk.dir=/home/harsh/Android/Sdk`) is git-ignored. Gradle 9.5.1, AGP 9.3.3 (built-in Kotlin),
Kotlin and the Compose compiler plugin 2.2.21, compileSdk 37.1 (SDK package `platforms;android-37.1`; Material 3
1.5.0 needs it). minSdk and targetSdk did not move. `--offline` works once these artifacts are cached.

## API the app expects (sudo broker, port 8768, plain HTTP inside the tailnet)

Every request carries `Authorization: Bearer TOKEN`. Times are Unix seconds. 401/403 means the
token was rejected.

| Call | Reply |
|---|---|
| `GET /v1/info` | `{"device","version","bypass":{"on","ready","confirm_after"\|null,"arm_expires"\|null,"until"\|null},"bypass_hours","cache":{"minutes","cached","expires_in"}}`; `ready` = bypass on AND the broker holds the password; `until` / `bypass_hours` since broker 0.1.1 (optional) |
| `GET /v1/pending?wait=25` (long-poll) | `{"requests":[{"id","cmd","cwd","requested_at","expires_at","needs_password"}]}` |
| `POST /v1/answer {"id","action":"approve"\|"deny","password"?}` | `{"ok", "error"?}`; `error:"wrong_password"` re-prompts |
| `POST /v1/bypass {"action":"arm"}` | `{"confirm_after","arm_expires"}` |
| `POST /v1/bypass {"action":"confirm","password"}` | `{"ok":true}` (only after `confirm_after`); errors `not_armed_or_too_early`, `password_needed`, `wrong_password` |
| `POST /v1/check {"password"}` | `{"ok":true}` or `{"ok":false,"error":"wrong_password","tries_left"}` / `"locked"` |
| `POST /v1/resupply {"password"}` | same answers as check; on success the broker holds the password again (bypass ready) |
| `POST /v1/bypass {"action":"off"}` | `{"ok":true}` |
| `POST /v1/forget` | `{"ok":true}` (drop the held password now) |
| `POST /v1/settings {"cache_minutes"}` | `{"ok", "cache_minutes"}`; 0..1440, 0 = until turned off |
| `POST /v1/settings {"bypass_hours"}` (broker 0.1.1) | `{"ok", "bypass_hours", "bypass_until"}`; 0.5..24, or `"none"` = no limit (broker 0.1.2, announced by `bypass_no_limit` in `/v1/info`) |
| `GET /v1/log?limit=100` | `{"entries":[{"time","cmd","how","exit_code"\|null}]}`; `how`: phone, cached, bypass, denied, expired, chat, timer (0.1.1) |

The app never answers a `[reboot and log in once]` request (`action` `reboot-once`) by itself. With bypass on, the
broker runs it without asking.

**Log back in after a crash** (broker 0.1.4, v0.7.2; full field list in docs/SUDO.md "Phone API fields"): a
request with `action` `crash-login` opens its own screen (`features/sudo/CrashLoginActivity.kt`), never the normal
approval screen, and has no quick actions in its notification. The answer is `POST /v1/crash-login/answer` with an
ECDSA P-256 signature from the Keystore key `mcpgw-crash:<device>` (`CrashKey.kt`: fingerprint or face every use,
BIOMETRIC_STRONG only, StrongBox when the phone has it) over `CrashLogin.signedText`, plus the password for a yes:
typed, or (0.7.4) the one saved on this phone, unlocked by its own prompt first (`CrashAnswer`). Bypass, the
laptop's held password and chat grants never answer it. The computer page has a card for it (on/off at the laptop,
support level, "Set up this phone" = `POST /v1/crash-login/key` with the password, the saved one after a
fingerprint since 0.7.4). With
camera peek on, "Show the camera" fetches one picture about every 1.5 s while the screen is open
(`GET /v1/crash-login/camera`); it is kept in memory only, and the screen has FLAG_SECURE.

Notes for the broker side:
- A non-2xx reply with a JSON body that has `"error"` is passed to the app as `{"ok":false,"error":...}`.
- If `/v1/pending` returns at once while something is pending, the app waits 2 s between polls
  (no busy loop).
- `error` values `expired` / `not_found` on `/v1/answer` are shown as "request is gone".
- The `password` field is sent only when `needs_password` is true.

## Security notes

- **Typed passwords** live only in Compose state (never saved instance state), are cleared the
  moment Approve / Pair is pressed and when the approval screen stops, and are never logged. Best
  effort only: Kotlin/Java strings can't be wiped, so a copy lives briefly in the request body.
- **Saved passwords (v0.3, opt-in per computer)**: `core/PasswordVault.kt`. One AES-256-GCM key per
  computer in the Android Keystore (`mcpgw_pw_<sha256(name)[:12]>`), `setUserAuthenticationRequired`
  with `setUserAuthenticationParameters(0, BIOMETRIC_STRONG | DEVICE_CREDENTIAL)` on Android 11+ (auth
  per use, the prompt is bound to the cipher through `CryptoObject`), and a 15 s validity window on
  Android 10. Only IV + ciphertext are stored (prefs `vault`, MODE_PRIVATE, no backup). New
  fingerprints or a removed screen lock invalidate the key: the saved password is dropped and asked
  again. Needs a screen lock; without one the Remember switch is disabled.
- **FLAG_SECURE** on the approval screen (no screenshots, no recents thumbnail) and on every
  password dialog (`DialogProperties(securePolicy = SecureOn)`).
- **Cleartext only inside the tailnet.** Android's network security config can't express IP
  ranges, so `base-config` allows cleartext (plus an explicit `ts.net` domain-config). The real
  limit is in `GatewayClient`: through the Tailscale app it resolves the host and refuses unless
  every address is in Tailscale's ranges (100.64.0.0/10 or fd7a:115c:a1e0::/48); through the
  built-in node the host must be a tailnet IP or `*.ts.net` name and the node only carries
  connections to its own peers. WireGuard encrypts the traffic either way. The built-in node's
  loopback port can be opened by any app on the phone, but it only reaches that one laptop port,
  and the broker still needs the token.
- **Tokens** are in normal `SharedPreferences` (`MODE_PRIVATE`): `androidx.security`
  (EncryptedSharedPreferences) isn't in the offline Gradle cache. `allowBackup=false` keeps them
  out of cloud backups. Upgrade path: add `androidx.security:security-crypto` and swap
  `DeviceStore.prefs()`.
- Notifications are `VISIBILITY_PRIVATE` with a public version ("sudo request on <device>"), so
  the command isn't shown on the lock screen.

## Code layout (built so later features slot in)

```
app/src/main/java/dev/harshp/mcpgw/
  App.kt                      notification channels, starts the Tailscale node, UI refresh hooks
  BootReceiver.kt             restart watcher + watchdog after boot / update
  core/GatewayClient.kt       THE http client: bearer auth + tailnet-only check, two routes
  core/EmbeddedTailnet.kt     built-in Tailscale node (tsbridge.aar, built from android/tsbridge)
  core/DeviceStore.kt         paired computers (+ Pairing string parser)
  core/Discovery.kt           peers + seeds, /v1/hello?computers=1 discovery, /v1/pair
  core/PairList.kt            pure list logic: whom to ask, merging answers, why the list is empty
  core/PasswordVault.kt       Keystore AES-GCM + BiometricPrompt for saved passwords (VaultAliases: never change)
  core/UpdateLogic.kt         v0.4 pure update rules (asset name, SHA256SUMS, versions, hosts, signer match)
  core/Updater.kt             v0.4 GitHub check, download, verification, PackageInstaller session, daily job
  core/Markdown.kt            release notes: Markdown to blocks (commonmark), safe links only
  features/update/            UpdateScreen, UpdateJob (+ notifications), InstallReceiver
  ui/MarkdownText.kt          draws those blocks (headings, lists, code, tables)
  core/Notifications.kt       channel ids
  ui/Theme.kt                 Material 3 theme (UScreen Pro colours, shapes, type), Live refresh tick, formatters
  ui/Components.kt            status dot, Tailscale chip/dialog, secure password dialog
  ui/MainActivity.kt          Compose host + tiny back stack (Route / Nav)
  ui/HomeScreen.kt            Home (requests, computers, setup card)
  ui/OnboardingScreen.kt      onboarding steps (TailscaleStepContent), ComputerFinder, Add a computer
  core/TailscaleSetup.kt      0.7.8 Tailscale step stages, AdminWatch (admin page), AutoAdvance, old copies
  core/HubKey.kt              the hub's Tailscale key helper: find it via a paired computer, card, actions
  ui/HubKeyCard.kt            Home card "New devices on your tailnet" (Approve, key expiry, Remove old copy)
  ui/SignInReturn.kt          opens the sign-in and admin pages, comes back by itself
  features/sudo/              SudoApi, WatchService, Watchdog(+Receiver), ApprovalActivity,
                              Approver, ComputerScreen, SudoSettingsSection, CustomTimeSheet,
                              HistoryScreen, SudoState (Infos), DenyReceiver, PendingStore
```

A new feature gets its own package under `features/`, its own API class on top of
`GatewayClient`, a `Route` in `ui/MainActivity.kt` and an entry on Home.

## Known limits / untested: update screen and duration rows (0.7.3)

- The interrupted-install cases ran on an emulator (API 35) with Android's own installer, not on Samsung's: One UI's
  install screen may behave differently when left or retried.
- The duration rows were seen on the tablet (26 Dec, default font). The Custom time sheet was checked only as
  Robolectric renders at the A55's and the tablet's size, not on a device. Holding + or − to repeat has only run in a
  test.
- The release notes as Markdown and the pinned button show only when a newer release exists, so on a device they are
  first seen at the next release.
- The update **from** 0.7.2 still runs 0.7.2's updater, without the fix: if 0.7.2 is stuck on "Android will ask you
  to confirm", **Force stop** Gateway in Android's app settings, open it again and retry (the watcher restarts with it).

## Known limits / untested: the saved password after a fingerprint (0.7.4)

- "Log back in without asking" has run only in tests (Robolectric, and a sandbox broker with a fake `sudo`):
  not on a phone and not on a real laptop.
- Robolectric renders and unit tests on the laptop; the two real prompts in a row (Keystore AES unlock, then the
  EC signature) are checked on an emulator only if the record says so. A crash log-in with the saved password on a
  real laptop is not tested yet.
- The typed variant of the "Set up this phone" dialog cannot be rendered under Robolectric (a text field in a dialog
  window never goes idle); 0.7.3's dialog had the same field and works on the tablet.
- Two fingerprint prompts for a crash log-in with a saved password: one prompt would need the signing key to accept a
  recent fingerprint (a time window) instead of one per signature. Kept per signature (record, NEEDS_HARSH).

## Known limits / untested: crash log-in screen (v0.7.2)

- Built and tested on the laptop only: `CrashLoginTest` (signed text, key id and a Java signature checked against
  the broker's own vector, JSON) and `CrashLoginUiTest` (Robolectric, phone size: set up, answer, expired, dark).
  The Keystore key, the fingerprint prompt, the notification and the camera have not run on a phone (the tablet was
  offline). Device steps for later: docs/experiments/2026-12-25_1156_crash-login.md "Device steps".
- Material 3 Expressive as in the rest of the app (toggle-button shapes, wavy countdown, tonal cards, green primary).
  The error colour appears only on an error message; "Not now" is a neutral outlined button, not red.
- Turning the features on or off from the app is not built yet (gateway-reboot-app-toggle); the card says how to do it
  at the laptop.

## Known limits / untested in v0.4.1

- Built and unit-tested on the laptop only (JSON parsing of old/new broker, length labels, the timeout
  log entry); the screens and the "Bypass turned off" notification have not run on a phone yet.
- The notification comes from the 30 s log poll, so it can be up to about 30 s after the end.

## Known limits / untested in v0.4.0

- Built and unit-tested on the laptop only; **nothing of 0.4.0 has run on a phone yet**: not the
  single-prompt bypass flow, boot start, the updater (no release carries an APK yet), the per-chat
  screens against a live broker, or the onboarding step.
- The self-update needs the repository's releases to be public (unauthenticated GitHub API, 60
  requests per hour per IP).
- Installing the 0.4.0 release build over a 0.3.1 debug build: same key and package, so it updates in
  place; the app just stops being debuggable (`run-as` no longer works).

## Known limits / untested in v0.3.1

- Tested on the phone: install -r over 0.3.0 (same cert), launch, no crash, both computers still
  paired, Home / Computer / History render. **Not tested on the phone**: the bypass pop-up (both
  computers had bypass on, so opening it would have meant turning bypass off first), Set/Change
  password, automatic re-supply after a broker restart (needs `/v1/resupply` live and a
  bypass copy), the Approve notification button, the "Password re-sent" notification.

## Known limits / untested in v0.3

- Tested on the phone (SM-A556E): install over 0.2.3, launch, no crash, watcher in the foreground,
  both paired computers kept, Home and Computer screens render. **Not tested on the phone**: the
  onboarding screens, the battery-exemption dialog, saving / unlocking a password with
  fingerprint, approving through the new screens, the approval-window chips against the broker,
  the bypass arm/confirm flow in the new UI, the watchdog alarm firing in Doze.
- Doze: with the battery exemption the long-poll keeps network access; without it Android may
  still delay it. Vendor battery managers (Samsung "Sleeping apps") can still kill the app; set it
  to Unrestricted.
- targetSdk 34: on Android 15 a `dataSync` service is capped at 6 h/day only for apps targeting
  35+, so it doesn't apply yet. Moving to targetSdk 35 needs a different service type (and
  BOOT_COMPLETED can no longer start `dataSync` there).
- Clock skew between phone and laptop shifts the countdowns; the server is the judge.
- Material 3 Expressive is in since 0.7.1 (material3 1.5.0). Still to do for a full audit: the deviations listed in
  [the 0.7.1 record](../docs/experiments/2026-12-25_0255_text-size.md).
