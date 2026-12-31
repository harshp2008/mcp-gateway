# Onboarding: the built-in Tailscale step stays until the device is usable (31 Dec)

- Date: 2026-12-31, start 06:08 IST, end 07:05 IST
- Asked for by: Harsh, 31 Dec 05:26 IST: "...You connect your device. The moment you connect your device, it pulls
  you back out before you can do anything further with it... it pulled me back before I could approve it. And then
  after you approve it, then you need to also have a separate setting to disable the key expiry..." and 06:03 IST:
  "...the login process was, I guess, corrupted... because the app wasn't completely clear all the data". Work-queue
  item `gateway-onboarding-tailscale-fix`, attempt 1.
- Laptop: Main laptop (hostname `harsh`, HP Laptop 15-fd1xxx), Intel Core Ultra 7 155H (16 cores, 22 threads),
  22 GiB RAM, Ubuntu 24.04.5 LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic
- Tools: OpenJDK 21.0.13.1 (Gradle, Robolectric), Go 1.27.4 (`~/.mcp-gateway/go`, read only), tailscale.com v1.106.4
  (tsbridge), Compose BOM 2026.12.00 (material3 1.5.0)
- Repo `harshp2008/mcp-gateway`, branch `gateway-onboarding-tailscale-fix` (own worktree
  `~/.cache/mcpgw-wt/onboarding-tailscale-fix`), base `origin/main` 56cd604 (0.7.7)
- App version on the base: 0.7.7 (versionCode 707900)
- Nothing live was touched: no change to the gateway, the hub, his phone or his tailnet.

## Done / To do / Bugs (kept up to date during the run)

Done:
- Read STATUS, the sign-in return record (2026-12-23_2346), the onboarding and pair-list records, the 0.7.7 report,
  the onboarding, sign-in and built-in Tailscale code, and the sudo broker's pairing check.
- Research (agy, then each claim read again on Tailscale's pages): section "Can the hub mint pre-approved keys?".
- tsbridge Go test `TestApprovalThenKeyExpiryOff` against Tailscale's test control server (fadcf9d): the node's
  Status says NeedsMachineAuth after the sign-in, Running after the approval, and keyExpiry 0 after the admin turns
  expiry off. Harness switches `/approval`, `/approve`, `/expiry-on`, `/expiry-off` for device runs (996d918).
- App: `core/TailscaleSetup.kt` (stages, admin-page wait, moving on, old copies) with 22 JVM tests (9c16b0b); the
  onboarding step, SignInReturn and Next (1572eb2).

- Stateless step view and `TailscaleStepUiTest` (9: each stage's buttons, renders light and dark) (e11971c).
- Emulator run of the fresh path and the re-setup path against the harness (section "Emulator run"), screenshots
  in docs/screenshots/onboarding-tailscale (c875cb0).

- Full test runs (below); docs: PHONE_APP "Built-in Tailscale in setup", android/README (sign-in steps, re-setup,
  test control server how-to, file list), README, docs index, ROADMAP backlog proposal, LIMITATIONS L33, STATUS
  (plus four stale device lines brought up to date), experiments index.
- Draft PR, report, tracker line, cleanup.

To do (later runs):
- On the tablet with the real tailnet, after a release (Harsh's yes).
- Release notes and VERSION 0.7.8 come with the release PR (docs/RELEASING.md), not here.
- If Harsh wants it: the hub's `devices:core` client (ROADMAP backlog).

Bugs:
1. **Fixed (1572eb2).** `SignInWatch` brings the app back on `NeedsMachineAuth`; the return uses CLEAR_TOP, which
   closes the Custom Tab the user was in, and the step then showed only a line of text with no way to the approval
   page (Harsh's report).
2. **Fixed (1572eb2).** Setup moved on to pairing at sign-in (`AdvanceFlag`), before approval, and key expiry was only
   a tip; Next was always on.
3. **Explained, not preventable in the app.** A setup after clearing data or reinstalling makes a new node
   (`<host>-1`, as `gateway-sm-x616b-1` on his tablet at 06:05): the old keys are gone with the data, so the old node
   cannot be reused; the app now names the old entry and links the Machines page. Removing his stale
   `gateway-sm-x616b` needs his yes (NEEDS_HARSH 2).
4. **Test setup, documented.** The committed `tsbridge.aar` is arm64 only and Go's runtime dies under arm64
   translation on an x86_64 emulator (signal 4); an x86_64 build was used for the emulator only.
5. **Test code, fixed before commit.** The first `TailscaleStepUiTest` closed each activity before its clicks (8 of
   9 failed with "No compose hierarchies found").
6. **Layout, fixed before commit.** In the first renders the checklist lines started at different places (tick 20 dp,
   dot 12 dp) and the key expiry card's title repeated its first line.

## Emulator run (06:33-06:49 IST)

The tablet was not on adb (Main laptop's adb saw nothing; OLD-LAPTOP's adb holds only the phone SM-A556E, which was
not touched). So: a new AVD in the sandbox (`system-images;android-35;google_apis;x86_64`, pixel_6, 2 GB, headless,
`-ports 5600,5601`) on a private adb server (`adb -P 5038`), so the live gateway's plug-in watcher never saw it.

- First try: built-in Tailscale "Not available" on x86_64. The committed `tsbridge.aar` is arm64 only; forced
  `--abi arm64-v8a` loads it through libndk_translation, and Go's runtime dies there (signal 4, Illegal instruction,
  thread `tailnet`). So an arm64+x86_64 aar was built into the sandbox with the cached NDK 28.2.13676358 and
  gomobile (`-target=android/arm64,android/amd64`), swapped in for the emulator build only and put back at once
  (`git checkout app/libs/tsbridge.aar`, sha256 `3b8d2ae7...` as in android/README.md). APKs signed with a
  throwaway key in the sandbox, not the app key.
- Control server: `TestHarness` (Tailscale's testcontrol) on 192.168.1.32, read by the debug build from
  `no_backup/test-control-url` (new debug-only hook; a release build is not debuggable and ignores it).
- Chrome's first-run screens off (`/data/local/tmp/chrome-command-line`), notifications granted, battery whitelist.

| Path | What happened (app log `mcpgw`, emulator clock) | Result |
|---|---|---|
| Fresh: Tailscale step before sign-in | checklist, Sign in button, Next not clickable, "Finish this step to go on" | pass |
| Sign in, tailnet with device approval (`/approval`) | Custom Tab (Chrome) 06:39:18.4; NeedsMachineAuth 06:39:20.5; back in front 06:39:21.1; screen "Signed in: waiting for approval" with one button "Approve this device" | pass |
| Approve this device | Custom Tab on login.tailscale.com/admin/machines (Tailscale's real console; asks to sign in on the emulator, where no one is) | pass |
| Approved (`/approve`) at 06:40:03, key expiry still on | Running 06:40:03.5; the app stays on the admin page for the 30 s grace (Disable key expiry is in the same menu), back at 06:40:33.6 with "Connected: one thing left", Turn off key expiry, Keep it on | pass |
| Turn off key expiry, then `/expiry-off` at 06:41:21 | back READY at 06:41:21.6 (0.1 s), card green, onboarding moved on to "Pair your computers" 1.5 s later | pass |
| Back from pairing | Tailscale step green, all three ticked, Next clickable, no jump forward in 10 s | pass |
| Re-setup: `pm clear`, set up again; harness `/offline`, `/dedupe` | new node `gateway-sdk-gphone64-x86-64-1`; log "2 peers, 2 offline, 1 older copies of this device"; the card names the old entry (100.64.0.2) and offers the Machines page | pass |
| Keep it on | moved on to pairing; Back shows the step green with "Key expiry is on ... (in 179 days)" and "Turn key expiry off instead"; that tap brings back the key expiry part | pass |
| Approved elsewhere with the app in front, no admin page open | screen changed from "waiting for approval" to "Connected: one thing left" within the 4 s check | pass |

Harness limits: testcontrol does not rename a second node with the same host name and reports every peer online, so
`/dedupe` and `/offline` act that out; on the run without `/dedupe` the two nodes share a name and the app counts
only the "-1" one as old (real Tailscale keeps names unique). The admin page itself was not exercised (no Tailscale
account on the emulator): approval and key expiry were done on the control server, as an admin would do on that page.

## Root cause and fix

Harsh's tablet run (31 Dec 05:26): sign in, Connect, and the app "pulls you back out", then shows only "Signed in.
Your tailnet asks for new devices to be approved: open the Tailscale admin page (Machines) on any device and
approve". Nothing in the app opened that page, nothing mentioned key expiry, and Next was always on.

- `SignInWatch` (0.5.2) brings the app back when the node reaches `NeedsMachineAuth`; `SignInReturn` starts
  MainActivity with CLEAR_TOP, which closes the Custom Tab the user was in. The 0.5.2 record chose that on purpose
  ("the user must see waiting for approval"), but the step then had only text (bug 1).
- The step counted "signed in" as done (`AdvanceFlag` moved onboarding on at `Running`), and key expiry was a tip.

Fix (app only; gateway, broker and hub unchanged):
- `core/TailscaleSetup.kt`: stages SIGN_IN, APPROVAL, KEY_EXPIRY, READY (plus OFF, UNAVAILABLE, STARTING,
  FAILED) from the node's state and its key expiry (`Status.keyExpiry`, 0 = off; tsbridge already reported it).
  Only READY, OFF and UNAVAILABLE let setup go on; Next is disabled otherwise ("Finish this step to go on").
- The sign-in still comes back at "waiting for approval" (kept: the app must show what is next), and the step now
  has one button, **Approve this device**, which opens the Machines page in the same browser as a Custom Tab.
- `AdminWatch`: while that page is open the app watches the node; back when ready; after an approval with key
  expiry still on, it waits 30 s on the page (Disable key expiry is in the same menu), then comes back to the key
  expiry part; **Turn off key expiry** opens the page again and comes back when expiry is off; **Keep it on**
  (stored, undone by "Turn key expiry off instead"; cleared by Sign out).
- `AutoAdvance`: moves on to pairing 1.5 s after the step turns ready, only if the user worked on it there;
  arriving or going Back to a ready step never jumps. Going back keeps everything (state is the node's).
- Clear data / reinstall: the node's keys go with the app's data, so the old node cannot be reused; Tailscale names
  the new one `<host>-1`. Once connected, the step finds offline peers with this device's host name, says what
  happened and offers the Machines page to remove them. Removing needs an API key or the admin page, so the app
  does not do it itself.

## Can the hub mint pre-approved keys? (research, 06:08-06:25)

agy (gemini-helium-medium, `~/agy-runs/onb-ts/answer.md`) answered first; every claim was then read again on
Tailscale's pages (31 Dec 06:20 IST). Two of agy's claims did not hold: a quote on kb/1217 about the `-1` suffix
(not on that page) and a quote on kb/1211 (that URL is now a Pulumi page). Quotes below are from the pages.

| Question | Tailscale says | Source |
|---|---|---|
| OAuth client can make auth keys | "The OAuth client must have the `auth_keys` scope"; "All auth keys created from an OAuth client must use tags" | tailscale.com/kb/1215/oauth-clients |
| Token lifetime | "An API access token expires after one hour." The page does not say the client secret expires | kb/1215 |
| Pre-approved keys | "Pre-approved ... this lets you add a device to your tailnet without further authorization." API field `preauthorized` | kb/1085/auth-keys; API reference (keys) |
| Tagged devices and key expiry | "Key expiry for tagged devices is disabled by default." | kb/1085, kb/1028/key-expiry, kb/1068/tags |
| What a tag takes away | "Applying a tag to a device removes any user-based authentication." | kb/1068/tags |
| Approve / key expiry by API | `POST /api/v2/device/{id}/authorized` `{"authorized": true}`, `POST /api/v2/device/{id}/key` `{"keyExpiryDisabled": true}`, scope `devices:core` | API reference (devices), via agy; not read on the page by me |
| Admin steps | Machines page https://console.tailscale.com/admin/machines; new device "Needs approval", menu, Approve; menu, Disable Key Expiry | device approval page, kb/1028 |
| A page per machine | none documented; only the list | the pages above |

Verdict: **not built.** It does not hold up for this app:
1. The sudo broker pairs a phone only when `tailscale whois` gives the same Tailscale user as the laptop
   (`same_tailnet_owner` in gateway/sudo_broker.py). A tagged device has no user ("removes any user-based
   authentication"), so a phone joined with a tagged key could not pair; making it pair means trusting a tag in
   the sudo path, a security change for Harsh to decide, not a setup convenience.
2. A new phone is not on the tailnet, so it cannot reach the hub to fetch a key; it would need a code shown on a
   laptop or the hub website, i.e. another manual step.
3. The OAuth secret would live on the hub with no expiry; with `auth_keys` anyone who reads it can join devices to
   the tailnet under the tag.
4. The tag must also exist in the tailnet policy's tagOwners.

What would hold up (proposal in ROADMAP backlog, NEEDS_HARSH): the hub holds an OAuth client with only
`devices:core`, and after the phone is approved (it can then reach the hub) the hub turns key expiry off for that one
device, or removes an old copy, on the owner's request. It keeps the user identity. The secret would be kept with
the hub's other secrets in a file only the hub's user can read, and it can approve and delete any device, so the
website action needs the owner's sign-in.

## Choices made without asking (each can be undone)

| Choice | Why | Undo |
|---|---|---|
| Keep coming back from the sign-in at "waiting for approval" | the app then shows the one button; staying in the browser left the user on Tailscale's page with nothing to tell them what is next | `SignInWatch.onState` APPROVAL branch (0.5.2) |
| Admin page = https://login.tailscale.com/admin/machines | the address the Tailscale CLI prints for approval (`ipn.Prefs.AdminPageURL` + /machines) and the one just signed in on, so the browser keeps the sign-in; it forwards to console.tailscale.com (the docs' address); no per-machine address is documented | `TailscaleSetup.ADMIN_MACHINES` |
| 30 s grace on the admin page after an approval with key expiry on | Disable key expiry is in the same menu; coming back at once would make the user open the same page again | `AdminWatch(graceMs)` |
| Next disabled until ready; Skip still leaves setup | Harsh: "Never jump out half finished"; Skip is an explicit choice to stop setup | `blocked` in `OnboardingScreen` |
| Move on 1.5 s after ready, only after work on the step | the 0.5.2 auto-advance Harsh asked for, now at the right moment; 1.5 s to see it green | the `LaunchedEffect(step, stage)` in `OnboardingScreen`; `AutoAdvance` |
| "Keep it on" offered | some tailnets want expiry on; it is stored and can be reversed on the same step | `EmbeddedTailnet.keepKeyExpiry` |
| Old copies found by host name, offline, other DNS name | the app cannot reuse the old node (keys gone); naming it lets the user remove it | `TailscaleSetup.staleCopies` |
| Removed `AdvanceFlag` and its test | replaced by `AutoAdvance`; dead otherwise | revert 1572eb2 |
| Debug-only `no_backup/test-control-url` | the only way to run the step against a control server where approval and expiry can be switched; release builds are not debuggable | `EmbeddedTailnet.testControlUrl` |
| Log line with peer counts (no names) | lets a device run say whether an old copy was seen | `EmbeddedTailnet.staleCopies` |
| No hub OAuth client | see the research | — |

## Material 3 Expressive

Checked against the current guidance before the UI work: Compose BOM 2026.12.00 (material3 1.5.0, the Expressive
APIs) as already used by the app. The new parts reuse the app's components: `Button` with `ButtonDefaults.shapes()`
and `MediumContainerHeight` for the one main action, `OutlinedButton`/`TextButton` for the others,
`LoadingIndicator` while waiting, the existing `StateCard` (secondaryContainer when done, surfaceContainerHigh
before), status ticks in `StatusColors.online`, type roles titleSmall/bodyLarge/bodyMedium, UScreen Pro green from the
theme (`ui/Theme.kt`), light and dark rendered. Deviations:
1. The checklist is a plain column of rows (24 dp slot, dot or tick), not an M3 `ListItem`: three short lines inside
   a step that already has a header and a card; ListItem's 56 dp rows made it longer than the screen on a phone.
2. "Finish this step to go on" beside a disabled button: M3 discourages disabled buttons without a reason; the line
   is the reason.

## Undo and redo

No undo or redo stack was added or changed. "Keep it on" is a stored choice with its own reverse button on the same
step ("Turn key expiry off instead"), so no time-based undo applies.

## Test counts (Main laptop, HEAD 8227cd4 for the code; docs after)

| Suite | Before (base 56cd604) | After |
|---|---|---|
| Android `testDebugUnitTest` (Robolectric, JDK 21) | 301 / 301 in 27 classes (record 2026-12-31_0235) | 331 / 331 in 29 classes, 0 failures, 0 errors, 0 skipped, 123 s; new `TailscaleSetupTest` 22, `TailscaleStepUiTest` 9; `SignInWatchTest` 12 -> 11 (the `AdvanceFlag` test went with it) |
| Go `android/tsbridge` | 7 run + `TestHarness` skipped | 8 pass + `TestHarness` skipped (new `TestApprovalThenKeyExpiryOff`, 0.58 s), 8.8 s |
| Python `tests/unit_*.py` | not touched | 22 files, all pass (unit_login_backend and unit_windows 1 skipped each, as before), 186 s |
| Emulator run | — | 9 paths, all pass (section "Emulator run") |

Load: the builds and tests ran one at a time with `--max-workers=1`, 1.5 GB heap; other queue runs were active
(`wq-clipsync-b81-deploy`, `wq-hotswap-trust-check`; at 06:58 load 12.6, 13 claude processes). No timing measurement
was the aim here; the return times in the emulator table are functional checks (the app is back within about 0.1 to
1 s of the change) and were taken under that load.

## NEEDS_HARSH

1. Release: merge the draft PR and cut 0.7.8 (VERSION, notes, gate) only on your yes.
2. Remove the stale `gateway-sm-x616b` (offline) on the Machines page, if you agree; the tablet is now
   `gateway-sm-x616b-1`. Nothing in your tailnet was changed by this run.
3. Decide on the hub's `devices:core` OAuth client (ROADMAP backlog). Not built.

## State left behind

- Branch `gateway-onboarding-tailscale-fix` pushed, draft PR. Nothing installed on any real device; the tablet was not
  on adb, the phone (on OLD-LAPTOP's adb) was not touched.
- Removed at the end: the sandbox `/tmp/w11c-sandbox.LWvFKG` (AVD, emulator APKs, x86_64 aar, scratch key, harness
  log, screenshots, copied to docs/screenshots/onboarding-tailscale first), the tmux session `onbts-harness`, the
  private adb server, this run's worktree and Gradle build outputs. Kept: `~/agy-runs/onb-ts/answer.md` (agy's
  research answer, 12 KB).

## Revert

`git revert` the app commits (9d2986d c875cb0 e11971c 1572eb2 9c16b0b) or close the PR; the tsbridge test commits
(fadcf9d 996d918) and the docs can stay. Nothing was released or installed, so there is nothing to roll back on a
device.

## Tracker entry

Written to ~/Documents/project-tracker.md on Main laptop (31 Dec).
