# Status (newest record: 2026-12-25_1246_app-fix-spec.md)

## Done
- [x] **Design spec for the app fix** (2026-12-25, docs only, branch `docs/gateway-design-review`): Harsh's answers
      to Q1-Q9 as exact M3 Expressive components, type roles (title 16 sp, text 14 sp), an amber `caution` add-on
      role (contrast checked), spacing, the approve rule for cut-off commands, quick lengths plus Custom (picker,
      "until <time>", remembered value, broker limits), the summary notification, the offline rule and the Undo/Redo
      steps, with five SVG wireframes (`docs/design/2026-12-25_app-fix-spec.md`, record 2026-12-25_1246).
- [x] **Independent design review of app 0.7.1** (2026-12-25, docs only, branch `docs/gateway-design-review`):
      10 things to keep, 10 problems ranked by what they cost in daily use (top: bypass drawn as an alarm with no
      Turn off on Home; one-tap approve of a cut-off command that trusts the chat 12 h; no type step and help that
      never goes away; offline shown weaker than bypass; three timers that depend on each other), options with
      mockups, what to bring back from 0.7.0, 9 questions for Harsh (record 2026-12-25_1110).
- [x] **Material 3 Expressive audit of app 0.7.1** (2026-12-25, docs only, branch `docs/gateway-m3-audit`): 32 gaps
      with file:line; Harsh's two complaints mapped (bypass shown in error colours: C1, C2, S1; title and text both
      16 sp: T1, T2, T3); 0.7.1 and 0.7.0 screenshots side by side (record 2026-12-25_0822).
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
- [ ] **Phone (SM-A556E): update to app 0.7.1.** Open Gateway, menu, **Check for updates** (it had 0.7.0 on 25 Dec
      01:14 IST; not reachable over wireless debugging). Then check that the text reads well.
- [ ] **Build the app fix from the spec** (`docs/design/2026-12-25_app-fix-spec.md`; work-queue item
      `gateway-app-fix`, after `gateway-crash-login`). Harsh answered Q1-Q9 on 25 Dec 12:07-12:21 IST; Q7 (modes)
      is a later change of its own.
- [ ] Try the app's daily flows on a device with `scripts/app-demo` when the tablet is free (the review could not:
      another run had the tablet), at Harsh's phone font size (record 2026-12-25_1110, choice 1).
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
- App 0.7.1: the Home card approves (and trusts the chat for 12 h) from a command cut to 3 lines (UX audit B1; design
  review B1, record 2026-12-25_1110).
- App 0.7.1: History labels your own setting changes "Asked you"; during bypass every command posts its own
  ungrouped notification; notifications use the raw computer name; "Nothing waiting" with a green tick while a
  computer is offline (design review B2-B5, record 2026-12-25_1110).
- App 0.7.1: at the largest font on a phone, a trusted chat's id does not fit beside Revoke: its first line ends mid-word at "claude-cod"
  (M3 audit gap L5, record 2026-12-25_0822).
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
