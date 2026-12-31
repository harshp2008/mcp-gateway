# Status (newest record: 2026-12-31_1545_hub-tailscale-key.md)

## Done
- [x] **The hub's own Tailscale key, built** (31 Dec, branch `gateway-hub-tailscale-key`, draft PR 54, not released, off
      until Harsh gives the hub a key; record 2026-12-31_1545, guide docs/TAILSCALE_HUB_KEY.md): a root service on
      the hub with an OAuth client (`devices:core` only) approves a new Gateway device of his, turns key expiry off
      (one tap from any paired app's Home, or in setup's step when the device can reach the hub) and removes an old
      offline copy after a yes; asked only through the app's pairing (checked with the laptop's sudo broker 0.1.9
      `/v1/whoami`), every action logged and shown. Tested with a fake Tailscale API (31 tests) and on the emulator;
      no real key made or used.
- [x] **Audit decisions D8, D9, D12 and test fixes** (31 Dec, branch `chore/status-tests-d8-d9-d12`, PR 51, released
      in 0.7.8; record 2026-12-31_1026): long arguments show their start and end, all on request (popup and hub
      website, which also showed `&&` as `\u0026\u0026`); `self-update` with no name takes the newest release, never an
      older broker (broker 0.1.8); session codes stored as HMACs; `Close` waits for device checks (the flaky Go test);
      two unit tests run from a path with a space; the fresh-setup container scripts have an exit status.
- [x] **App: setup's built-in Tailscale step stays until the device is usable** (31 Dec, branch
      `gateway-onboarding-tailscale-fix`, PR 50, released in 0.7.8; record 2026-12-31_0608): sign in, approval (one
      button to the Machines page, the app returns by itself) and key expiry (turn off or keep), Next only when done,
      Back keeps it; a second setup after clearing data names the old offline entry. Emulator run against Tailscale's
      test control server; not yet on the tablet or with the real tailnet. The hub minting pre-approved tagged keys
      was researched and not built (tagged devices cannot pair with the sudo broker).
- [x] **Release 0.7.7** (31 Dec, record 2026-12-31_0428_permission-hook-on): PR 48 merged with PRs 40, 47 and 42
      already on `main`; hub, Main laptop and OLD-LAPTOP on 0.7.7, Main laptop's sudo helper 0.1.7, tablet app 0.7.7.
      **Claude Code permission prompts switched on on Main laptop** (`claude_permissions` on, hooks in
      `~/.claude/settings.json` and in the queue's command). Not yet: the tablet's pairing and the first real-device
      test, OLD-LAPTOP's root-owned broker (still 0.1.6, switch off), Main laptop's root helpers.
- [x] **Claude Code permission prompts on the phone, built** (PR 48, released in 0.7.7): a PermissionRequest hook asks the phone through the sudo broker; Allow or Deny there
      answers; anything else gives no decision (docs/PERMISSIONS.md, record 2026-12-31_0235). Tested with scratch
      Claude Code sessions and a scratch broker; not yet with his real phone.
- [x] **Codebase cleanup, no behaviour change** (PR 42, branch `cleanup/2026-12`, rebased onto main after PR 40
      and the sudo broker hardening, merged 30 Dec, released in 0.7.7): dead code removed, the CLI split into
      `gateway/mcpgw_commands/` (redone on 0.7.6's CLI; help texts in `helptext.py`), a purpose comment on every
      public definition, shared test helpers, documentation indexes, the stale `live_pairing.py` checks fixed
      (records 2026-12-30_1210 and 2026-12-30_1934).
- [x] **Sudo broker hardening and an optional root-owned broker** (branch `fix/sudo-hardening-20261230`, merged
      into main 30 Dec, released in 0.7.7): full paths, grants for later requests only, one counted lockout, stricter
      crash checks; `scripts/linux/root-broker` (docs/ROOT-BROKER.md); `update helper` knows a root-owned install
      (records 2026-12-30_1415, 1430, 1456, 1934). The old laptop runs the root-owned broker from the earlier
      local branch; Main laptop and the hub are unchanged.
- [x] **Every login screen behind the one interface** (PR 40, branch `gateway-reboot-setup`, merged into main
      30 Dec, released in 0.7.7): SDDM, LightDM, greetd and KWallet built and container-tested (Experimental / not
      tested on hardware), Windows and macOS stubs in code, the installer and `setup reboot` for any login screen
      (session, keyring step, explicit yes for Experimental), more block tests, sudo broker 0.1.7 (`/v1/features`
      levels), the relogin row Tested in the code too (record 2026-12-30_1102).
- [x] **0.7.6** (branch `feat/first-run-and-docs`): a fresh laptop gets Tailscale ready before it looks for the hub;
      `mcp-gateway update` shows the sudo and root helpers, new `update helper [--rollback]`; help for every command;
      README and guides rewritten (records 2026-12-30_1550 and 2026-12-30_1722). The new setup order has not run on a
      real fresh laptop with real Tailscale. Published 30 Dec 19:06 IST. The hub and Main laptop run it, Main laptop's
      sudo helper and root helpers are up to date; OLD-LAPTOP followed by itself at 19:23.
- [x] **0.7.5** (branch `fix/google-signin`): the first Gemini sign-in no longer ends on the closed page, and a
      repeated or unanswered token renewal no longer signs the app out (record 2026-12-30_1340). Not tried with a
      real Gemini sign-in yet.
- [x] **Old laptop (Ubuntu 26.04) tested** (2026-12-30): restart and log in once passed with 0.7.4 (13:50 IST);
      crash log-in failed on 0.7.4 and passed at 14:06 IST with four fixes on branch
      `fix/crash-watch-any-shell-unit` (record 2026-12-30_1336). Main laptop needs them in the next release, and the
      old laptop's installed `mcpgw-login-backend` still needs the custom.conf mode fix (`install.sh`).
- [x] **Release `v0.7.4` published** (2026-12-27 00:08 IST, PRs 35, 36 and 37): the saved password filled in after a
      fingerprint everywhere, "Log back in without asking" (off until turned on), sudo broker 0.1.6, tool
      `log_back_in_after_crash`. Assets and APK signature checked from a fresh download. Not installed on the tablet
      (offline) or the phone yet (record 2026-12-26_2339).
- [x] **Crash log-in manual test passed on Main laptop** (26 Dec 13:43 IST, password typed; gateway 0.7.2, broker
      0.1.5): the relogin row in docs/REBOOT.md is Tested. The old laptop has the helper with `crash_login` on but no
      test yet: Experimental there.
- [x] Merged (PR 35), in v0.7.4: **the saved password
      is filled in after a fingerprint everywhere the app asks for one** (crash log-in, its Set up on both screens,
      the broker-forgot-it fix, pairing again); approval/Home text says "no prompt" for the bypass copy; two broker
      refusal tests (record 2026-12-26_1652).
- [x] Merged (PR 36), in v0.7.4: **Log
      back in without asking** (sudo broker 0.1.6, app row with No limit in red): while its timer runs, a chat asking
      through the gateway (`log_back_in_after_crash`) logs the laptop back in after a crash without his tap; never by
      itself; unpaired callers, replays and wrong keys refused; threat model in safe-login.md 3.8/6.4, REBOOT.md,
      SUDO.md (record 2026-12-26_1744).
- [x] **Release `v0.7.3` published** (2026-12-26, PRs 32 and 33). App only: an interrupted or cancelled app update
      can be retried at once; release notes drawn as Markdown; Download and install pinned; each duration row is one
      group of five with a pencil for Custom, a new "Custom time" sheet, and an old sudo helper says how to update
      (record 2026-12-26_1149). Released app installed on the tablet, not yet on the phone (record 2026-12-26_1335).
- [x] The stray emulator record `EMULATOR37X3X10X0` removed from Main laptop's phone list (2026-12-26).
- [x] **Release `v0.7.2`** (2026-12-26, PRs 29 and 30). App 0.7.2 + sudo broker 0.1.5: the design review's app fix
      (amber "not asking" row with Turn off, "Approve + trust 12 h" / "Only this", a cut-off command never one tap,
      any length with Custom…, Undo/Redo; record 2026-12-25_2334). Safe log-in after a crash, the block on the reboot
      helpers, `mcp-gateway setup reboot`, feature switches, watchdog plan (record 2026-12-25_1156); every new part
      is Experimental / not tested on a real laptop until the manual test in docs/REBOOT.md. Released app installed
      on the tablet (record 2026-12-26_0445).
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
- [ ] **Tablet (SM-X616B): the new Tailscale step with the real tailnet** after a release of branch
      `gateway-onboarding-tailscale-fix` (Harsh's yes): Run setup again (or clear data), sign in, Approve this
      device, Disable key expiry. And remove the stale `gateway-sm-x616b` node (offline, left by the re-setup of
      31 Dec 06:05) on the Machines page, with Harsh's yes.
- [ ] **Release the D8/D9/D12 work** (Harsh's yes): merge PRs #49 and #50, then this branch's PR (it contains both),
      tag, then `mcp-gateway update helper` on each laptop for broker 0.1.8; then look at a long command's popup and the
      hub's approvals page.
- [ ] PR 43 (crash events) also calls itself broker 0.1.7: it needs a rebase and a new broker number.
- [ ] **The hub's Tailscale key** (Harsh): release the branch's PR, then the tag, the OAuth client and
      `mcp-gateway tailscale-key set` on the hub (docs/TAILSCALE_HUB_KEY.md); check whether the hub's user has sudo
      without a password; accept or not the risk in LIMITATIONS L37.
- [ ] OLD-LAPTOP runs 0.7.7 since 31 Dec (record 2026-12-31_0428), which has the fix for the root-owned helper check
      (PR 47); its root-owned broker is still 0.1.6 (that record's NEEDS_HARSH 3).
- [ ] **Phone (SM-A556E): update to app 0.7.7 (it has 0.7.4, record 2026-12-31_0428).** Open Gateway, menu, **Check for updates** (from 0.7.2, if it sticks on
      "Android will ask you to confirm": Force stop in Android's app settings, open, retry). Then look at the duration
      rows and the Custom time sheet, and tap the first and last button of each setting's group (the touch check below).
- [ ] **Tablet (SM-X616B)**: has app 0.7.7 (31 Dec, record 2026-12-31_0428); Harsh set it up again at 06:03 (new node `gateway-sm-x616b-1`); pairing and the permission prompt test are open.
- [ ] With an app update, on a device: the notes as Markdown, the pinned button, quit mid-download and retry.
- [ ] **0.7.2 on a device, the rest**: the home screen was seen on the tablet (26 Dec). Still open: the other screens
      (`scripts/app-demo`, branch `docs/gateway-m3-audit`) and a touch check of the connected button groups' end
      buttons (Robolectric's legacy shadow drops those touches; native graphics does not).
- [ ] **On the phone and Main laptop**: a crash log-in with the saved password (two fingerprint prompts) and
      "Set up with fingerprint" on the computer page (docs/REBOOT.md manual test, step 4).
- [ ] **"Log back in without asking" on a device** (Main laptop has the sudo helper it needs): turn it on for
      1 h, crash GNOME (docs/REBOOT.md manual test), ask from a chat with `log_back_in_after_crash`; check the phone's
      "Logging Main laptop back in" notification, then turn it off. Not tested on a real laptop or phone yet.
- [ ] **Watchdog on Main laptop: needs Harsh's yes** (`sudo scripts/linux/watchdog/install.sh --apply`).
- [ ] App switches for the remote features (gateway-reboot-app-toggle; what it needs: docs/REBOOT.md "Turning features
      on and off"). A hardware test of SDDM, LightDM or greetd.
- [ ] M3 audit of the app: password fields, overflow menu, screen transitions and predictive back, tablet layout, font
      (record 2026-12-25_0255, deviations 7 to 11).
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
- [ ] Delete the merged branches when wanted (also `gateway-reboot-setup`, `fix/sudo-hardening-20261230`,
      `cleanup/2026-12`, merged 30 Dec).
- [ ] Later: signature/attestation check on devices (L24); Windows/macOS/Android adapters and builds (experimental,
      not run yet); arm64 file; Go tests in the release workflow; newer action versions (Node 20 warning).
- [ ] Still open from before: the phone checklist; time a new Claude Desktop chat on the old laptop; delete
      `/tmp/w11c-sandbox.eTsyKG` and `/tmp/w11c-sandbox.rI9txV` on the box; `claude auth login` on the old laptop.

## Bugs
- `tests/live_signin.py` can score 14/15 on an idle machine (a race in the test; fix in PR 45, not merged).
- `update helper` on a brand-new install: `current/` does not exist until the first update, so it should say "cannot
  check" until then (found by reading, 2026-12-30; not run).
- App: for the first seconds after a cold start Home lists each computer as "Offline" while its Tailscale is still
  connecting (tablet, 26 Dec: "Offline" at 8 s, "Connected" by 35 s; cosmetic, not compared with 0.7.1).
- App: Home re-reads each computer every 30 s, so a bypass turned off elsewhere can show for that long
  (pull down or Refresh updates it; 2026-12-24).
- App: `lintDebug --offline` fails (androidTest dependencies not in the offline cache); online it passes (2026-12-23).
- A computer never reached since pairing has no tool list: a call to it is refused at once with the "offline" sentence,
  without the retry (noticed 2026-12-05, harmless).
- Open limitations: docs/LIMITATIONS.md (newest: L32-L36).
- From before: merged `terminal_*` descriptions carry the main laptop's text; L20; `live_resilience.py` "call to dead
  backend" flake (did not happen in the 2026-12-05 run); plain `mcp-gateway desktop` still imports other local servers;
  the Funnel check of `/hub` was made from inside the tailnet only.
