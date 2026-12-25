# Status (newest record: 2026-12-25_2334_app-fix.md)

## Done
- [x] On branch `gateway-app-fix` (draft PR, built on `gateway-crash-login`, not released): the design review's app
      fix, app 0.7.2 + broker 0.1.5: amber "not asking" row with Turn off, "Approve + trust 12 h" / "Only this", a
      cut-off command never one tap (card and notification), any length and "until a time" with Custom…, broker-side
      validation, Undo/Redo for Turn off, trust Off, revoke and approve + trust, one help line + (i), one summary
      notification per laptop, offline-at-top rule, 16/14 sp. Q7 (modes) not in it. Record 2026-12-25_2334.
- [x] On branch `gateway-crash-login` (draft PR, not released): safe log-in after a crash (broker 0.1.4, app crash
      screen), the block on the reboot helpers, the login-backend interface with support levels, `mcp-gateway setup
      reboot`, feature switches, watchdog plan. Every new part is Experimental / not tested on a real laptop until the
      manual test in docs/REBOOT.md (record 2026-12-25_1156).
- [x] **Release `v0.7.1` published** (2026-12-25, PR 24): readable text in the app (16 sp body, nothing under 14 sp),
      Material 3 Expressive, empty lists that say why. Installed on the tablet (record 2026-12-25_0255).
- [x] **Release `v0.7.0` published** (2026-12-24): the Gateway app's three sudo settings renamed and explained, card
      screens in UScreen Pro's green, the shown bypass length is the running one, sudo broker 0.1.3 (an expired
      password stays expired). App 0.7.0 installed on the tablet (record 2026-12-24_2222).
- [x] **Release `v0.6.0` published** (2026-12-24): easy setup, "No limit" bypass, two-device fixes, full reboot-once
      installer. Hub and both laptops run it; both sudo brokers 0.1.2. (record 2026-12-24_1117).
- [x] Website on the hub, default computer, relaxed mode, devices_probe, approvals from the website.
- [x] Versioning and automatic updates merged into `main` (PR 1, `365f58b`).
- [x] Two test races fixed (test code only); gate green: 5 `-race` suite runs in a row.
- [x] **Release `v0.1.0` published** (linux amd64 + armv7 + SHA256SUMS), built by the release workflow.
- [x] Rehearsed against the real release in a sandbox: first install, update, rollback, tampered file, pin.
- [x] `docs/RELEASING.md`: cutting a release, rolling back, first manual install.
- [x] First install by hand on all three computers (done 2026-12-05): hub and both laptops report 0.1.0, updater active.
- [x] `"repo_branch"` removed from the box's settings.json (done; the config check printed 0).
- [x] Fixed on branch `fix/0.1.1` (PR 3): the updater restarts the extra remote-approver units.
- [x] Fixed there: an offline computer keeps its last known version across hub restarts.
- [x] Fixed there: one slow or failed call no longer marks a computer offline; heartbeats decide (hub resilience).
- [x] Fixed there: the hub does not use a computer before it has heard its wire protocol.
- [x] PR 3 merged (`34bfd0e`); **release `v0.1.1` published** and its files verified (2026-12-05). PR 4 (its record and
      live checklist) merged; the laptops ran the released 0.1.1.
- [x] Session codes survive hub restarts; an old or unknown code is no longer an error (PR 5, 2026-12-07).
- [x] A partial tool list from a laptop still starting is no longer taken as the whole (PR 6, 2026-12-07).
- [x] **Release `v0.1.2` published** (2026-12-07, PR 8). Main laptop runs it (seen 2026-12-16 and 2026-12-20).
- [x] 2026-12-16, Main laptop only, by hand in the live settings: the gortex backend's `exec` removed so it sees its
      repositories.
- [x] On branch `feat/backend-cwd-reload` (released in 0.1.3): backend `cwd`, `backend restart NAME`, gortex
      template offered by the installer, backend `probe` (2026-12-20).
- [x] On branch `feat/per-chat-sudo` (from `feat/sudo-approval`; released in 0.1.4): per-chat
      sudo approval. The gateway tags each chat's calls in `_meta`; one phone approval lets that chat run sudo on that
      laptop for 12 h while the password is held (2026-12-23, Main laptop; docs/SUDO.md).
- [x] On branch `feat/app-0.4` (from `feat/per-chat-sudo`; released in 0.1.4): app 0.4.0:
      one fingerprint prompt for bypass, boot start + unlock re-send, GitHub self-update, per-chat approval UI,
      optional wireless-debugging onboarding step, schema 3, 24 unit tests (2026-12-23, Main laptop).
- [x] On branch `feat/connect-window` (from v0.1.4; released in 0.1.5): audit D5 connect
      window. New OAuth sign-ins only while the owner opened a window (`mcp-gateway connect open`, hub website button);
      refresh and connected chats unaffected; `"oauth": {"connect_window": false}` turns it off (2026-12-23, Main laptop).
- [x] On branch `feat/app-install-update` (from v0.1.5; released in 0.5.0): roadmap item 1. One version
      0.5.0 (versionCode 500900), app.json, new private app key via v3 rotation (cert ea386e85...), `mcp-gateway app`
      list/identify/install/update/pair/forget, plug-in watcher, in-app updater on app.json (2026-12-23, Main laptop).

- [x] On branch `fix/app-onboarding` (released in 0.5.1): app 0.5.1 fixes the setup
      screens: status after Allow (notifications, battery, Finish setup card), offline sign-in, notifications refused
      twice, invisible button on the last step (record 2026-12-23_2303).
- [x] On branch `fix/signin-return` (released in 0.5.2): app 0.5.2 comes back by
      itself after the Tailscale sign-in (Custom Tab + node-state watch + notification fallback), onboarding goes on
      to pairing (record 2026-12-23_2346).
- [x] On branch `feat/easy-setup` (released in 0.6.0): roadmap item 2.
      `mcp-gateway setup hub|laptop|app` with arrow-key menus, answers files and `--yes`; the one-line installer
      (`curl ... install.sh | bash -s -- ROLE`) with resumed retries and slow-GitHub messages; doctor per role. A fresh
      hub + laptop timed in two containers on the old laptop (record 2026-12-24_0150).

## To do
- [ ] **Release 0.7.2: needs Harsh** (merging ships PR 29's crash log-in too, and every laptop updates from `main`):
      merge PR 29, then the `gateway-app-fix` PR, tag `v0.7.2`, `scripts/release.sh --publish-apk v0.7.2`, then
      `mcp-gateway-sudo self-update main` on each laptop (broker 0.1.5). Record 2026-12-25_2334 "NEEDS_HARSH".
- [ ] **0.7.2 on a device**: the demo screenshots on the tablet (`scripts/app-demo`, branch `docs/gateway-m3-audit`)
      and a touch check of the connected button groups' end buttons (Robolectric's legacy shadow drops those touches;
      native graphics does not). Needs `tablet-ok`.
- [ ] **Crash log-in manual test on Main laptop** (docs/REBOOT.md "Manual test of the crash log-in"); needs broker
      0.1.4, the reinstalled reboot helper and the app built from this branch on the phone. Then mark relogin Tested.
- [ ] **Watchdog on Main laptop: needs Harsh's yes** (`sudo scripts/linux/watchdog/install.sh --apply`).
- [ ] App switches for the remote features (gateway-reboot-app-toggle); the rest of item 01m (other login screens,
      KWallet, Windows/macOS stubs in code).
- [ ] **Phone (SM-A556E): update to app 0.7.1.** Open Gateway, menu, **Check for updates** (it had 0.7.0 on 25 Dec
      01:14 IST; not reachable over wireless debugging). Then check that the text reads well.
- [ ] M3 audit of the app: password fields, overflow menu, screen transitions and predictive back, tablet layout, font
      (record 2026-12-25_0255, deviations 7 to 11).
- [ ] **`mcp-gateway-sudo self-update main` on each laptop** (broker 0.1.3; the broker is not in the updater).
- [ ] Try `setup hub` on the real TV box over SSH and `setup app` with a real phone (record 2026-12-24_0150).
- [ ] Not yet seen on a device: a real Tailscale sign-in end to end (needs a fresh node) and a phone where Android
      blocks the return (record 2026-12-23_2346).
- [ ] Keep a second, off-laptop copy of the app signing key backups (record 2026-12-23_2243).
- [ ] Investigate chats that get a new session id after a day or a restart and forget their computers (Harsh,
      2026-12-23); grants follow the same id.
- [ ] On Main laptop: replace the hand-written gortex command with `cwd` and the probe
      (`mcp-gateway backend add gortex --cwd FOLDER`), then check `gateway_status`. Not tried with the real gortex.
- [ ] Decide whether `~/mcp-gateway-repo`, outside the projects folder, should be searchable by gortex (second backend,
      or move it).
- [ ] Still unrecorded from the 0.1.1 rollout: the extra approver unit restarting on Main laptop; a call longer than
      60 s from a real chat app; the armv7 binary on the box.
- [ ] Delete the merged branches when wanted.
- [ ] Later: signature/attestation check on devices (L24); Windows/macOS/Android adapters and builds (experimental,
      not run yet); arm64 file; Go tests in the release workflow; newer action versions (Node 20 warning).
- [ ] Still open from before: the phone checklist; time a new Claude Desktop chat on the old laptop; delete
      `/tmp/w11c-sandbox.eTsyKG` and `/tmp/w11c-sandbox.rI9txV` on the box; `claude auth login` on the old laptop.

## Bugs
- App: Home re-reads each computer every 30 s, so a bypass turned off elsewhere can show for that long
  (pull down or Refresh updates it; 2026-12-24).
- Fixed on `feat/easy-setup`: doctor crashed on a hub with no tools and no devices; a failed `join` left role "node"
  with no hub (record 2026-12-24_0150).
- App: `lintDebug --offline` fails (androidTest dependencies not in the offline cache); online it passes (2026-12-23).
- A computer never reached since pairing has no tool list: a call to it is refused at once with the "offline" sentence,
  without the retry (noticed 2026-12-05, harmless).
- `tests/unit_multidevice.py` fails one test when the shell has `MCP_LABEL` set (2026-12-20, test only).
- `tests/live_pairing.py` 25/27: two "node off" checks still expect the pre-0.1.1 immediate offline (2026-12-20,
  test only; same on unmodified v0.1.2).
- L24-L32.
- From before: merged `terminal_*` descriptions carry the main laptop's text; L20; `live_resilience.py` "call to dead
  backend" flake (did not happen in the 2026-12-05 run); plain `mcp-gateway desktop` still imports other local servers;
  the Funnel check of `/hub` was made from inside the tailnet only.
