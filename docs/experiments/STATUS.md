# Status (newest record: 2026-12-24_1117_bypass-setting-release.md)

## Done
- [x] 2026-12-24: outside UX audit of the command and hub website (record 2026-12-24_1630_ux-audit). Open from it:
      a damaged `settings.json` is replaced even by `status`; `client remove` of a mistyped name says it worked; a
      misspelt `--dry-run` with `--yes` uninstalls. Not fixed yet.
- [x] **Release `v0.6.0` published** (2026-12-24): easy setup, "No limit" bypass, two-device fixes, full reboot-once
      installer. Hub and both laptops run it; both sudo brokers 0.1.2. Left: the phone app update and a look at the
      new app screens on a device (record 2026-12-24_1117).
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
- [x] On branch `feat/backend-cwd-reload` (not merged, not released): backend `cwd`, `backend restart NAME`, gortex
      template offered by the installer, backend `probe` (2026-12-20).
- [x] On branch `feat/per-chat-sudo` (from `feat/sudo-approval`; not merged, not released, not deployed): per-chat
      sudo approval. The gateway tags each chat's calls in `_meta`; one phone approval lets that chat run sudo on that
      laptop for 12 h while the password is held (2026-12-23, Main laptop; docs/SUDO.md).
- [x] On branch `feat/app-0.4` (from `feat/per-chat-sudo`; not merged, not released, not on the phone): app 0.4.0:
      one fingerprint prompt for bypass, boot start + unlock re-send, GitHub self-update, per-chat approval UI,
      optional wireless-debugging onboarding step, schema 3, 24 unit tests (2026-12-23, Main laptop).
- [x] On branch `feat/connect-window` (from v0.1.4; not merged, not released, not deployed): audit D5 connect
      window. New OAuth sign-ins only while the owner opened a window (`mcp-gateway connect open`, hub website button);
      refresh and connected chats unaffected; `"oauth": {"connect_window": false}` turns it off (2026-12-23, Main laptop).
- [x] On branch `feat/app-install-update` (from v0.1.5; PR, not merged, not released): roadmap item 1. One version
      0.5.0 (versionCode 500900), app.json, new private app key via v3 rotation (cert ea386e85...), `mcp-gateway app`
      list/identify/install/update/pair/forget, plug-in watcher, in-app updater on app.json (2026-12-23, Main laptop).

- [x] On branch `fix/app-onboarding` (not merged, not released; on the test tablet only): app 0.5.1 fixes the setup
      screens: status after Allow (notifications, battery, Finish setup card), offline sign-in, notifications refused
      twice, invisible button on the last step (record 2026-12-23_2303).
- [x] On branch `fix/signin-return` (PR, not merged, not released; on the test tablet only): app 0.5.2 comes back by
      itself after the Tailscale sign-in (Custom Tab + node-state watch + notification fallback), onboarding goes on
      to pairing (record 2026-12-23_2346).
- [x] On branch `feat/easy-setup` (PR #16, not merged, not released; drafted as 0.6.0): roadmap item 2.
      `mcp-gateway setup hub|laptop|app` with arrow-key menus, answers files and `--yes`; the one-line installer
      (`curl ... install.sh | bash -s -- ROLE`) with resumed retries and slow-GitHub messages; doctor per role. A fresh
      hub + laptop timed in two containers on the old laptop (record 2026-12-24_0150).

## To do
- [ ] 0.6.0: review and merge PR #16, tag v0.6.0, `release.sh --publish-apk v0.6.0`. Then try `setup hub` on the real
      TV box over SSH and `setup app` with a real phone (not done: they were not to be touched; record 2026-12-24_0150).
- [ ] 0.5.2: merge the `fix/signin-return` PR, tag v0.5.2, `release.sh --publish-apk v0.5.2`. Not yet seen on a
      device: a real sign-in end to end (needs a fresh node) and a phone where Android blocks the return (record
      2026-12-23_2346).
- [ ] 0.5.1: merge the `fix/app-onboarding` PR, tag v0.5.1, `release.sh --publish-apk v0.5.1` (record 2026-12-23_2303).
- [ ] 0.5.0: before releasing, install the rotated APK on ONE phone with `mcp-gateway app update` (it must say
      "updated" and keep pairings and saved passwords), then merge, tag, `release.sh --publish-apk v0.5.0`
      (record 2026-12-23_2243). Keep a second, off-laptop copy of the key backups.
- [ ] Connect window: release it as 0.1.5; first time after the hub updates, open a window before connecting or
      reconnecting an app (record 2026-12-23_2020).
- [ ] Per-chat sudo: Harsh to pick (a) keep grants tied to the 15-min password window, (b) hold the password while a
      grant is live, or (c) a longer window in the app (record 2026-12-23_1723).
- [ ] App 0.4.0: install on the phone over 0.3.1 and test the untested list in record 2026-12-23_1830.
- [ ] App releases: upload `mcp-gateway-android-<v>.apk` and its `SHA256SUMS` line by hand (android/README.md), or
      decide to give the release workflow the signing key (moves the key off the laptop).
- [ ] Per-chat sudo: release the gateway (hub + both laptops) and install the new broker + `sudo_mcp.py` on the laptops.
- [ ] Investigate chats that get a new session id after a day or a restart and forget their computers (Harsh,
      2026-12-23); grants follow the same id.
- [ ] Review and merge the `feat/backend-cwd-reload` PR; release it when wanted (RELEASING.md).
- [ ] After that release, on Main laptop: replace the hand-written gortex command with `cwd` and the probe
      (`mcp-gateway backend add gortex --cwd FOLDER`), then check `gateway_status`. Not tried with the real gortex.
- [ ] Decide whether `~/mcp-gateway-repo`, outside the projects folder, should be searchable by gortex (second backend,
      or move it).
- [ ] Confirm the box and the old laptop updated to 0.1.2 (no record of it).
- [ ] Still unrecorded from the 0.1.1 rollout: the extra approver unit restarting on Main laptop; a call longer than
      60 s from a real chat app; the armv7 binary on the box.
- [ ] Delete the merged branches when wanted (`feat/versioning`, `docs/release-0.1.0`, `docs/release-0.1.1`,
      `docs/merge-prs-5-6`, `fix/*`, `release/0.1.2`, `hub-on-headless-arm-box`).
- [ ] Later: signature/attestation check on devices (L24); Windows/macOS/Android adapters and builds (experimental,
      not run yet); arm64 file; Go tests in the release workflow; newer action versions (Node 20 warning).
- [ ] Still open from before: the phone checklist; time a new Claude Desktop chat on the old laptop; delete
      `/tmp/w11c-sandbox.eTsyKG` and `/tmp/w11c-sandbox.rI9txV` on the box; `claude auth login` on the old laptop.

## Bugs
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
