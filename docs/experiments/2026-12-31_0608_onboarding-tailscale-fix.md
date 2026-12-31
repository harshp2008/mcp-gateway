# Onboarding: the built-in Tailscale step stays until the device is usable (31 Dec)

- Date: 2026-12-31, start 06:08 IST, end (running)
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

To do:
- Full test runs; docs (PHONE_APP, README, STATUS, ROADMAP, release notes draft); PR; report; tracker; cleanup.

Bugs:
1. (cause found by reading, 06:20) `SignInWatch` brings the app back on `NeedsMachineAuth`; the return uses
   CLEAR_TOP, which closes the Custom Tab the user was in, and the step then shows only a line of text with no way
   to the approval page.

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
