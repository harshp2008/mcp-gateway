# "Log back in without asking": a bypass timer for the crash log-in, used only when an agent asks (2026-12-26)

- **When:** 2026-12-26, started 17:44 IST. End time: 18:23 IST.
- **Where:** Main laptop, hostname `harsh`: Intel Core Ultra 7 155H (16 cores, 22 threads), 22 GiB RAM, Ubuntu 24.04.5
  LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic.
- **Run:** work-queue item `gateway-crash-login-bypass` (unattended), Claude Opus 5.5, attempt 1. Other runs at the
  start: `uscreen-alpha` (tmux); 11 claude processes; load 0.37 (17:47). 10 GiB memory available.
- **Repo:** `harshp2008/mcp-gateway`, branch `gateway-crash-login-bypass` from `origin/gateway-crash-login-autofill`
  `c0ce4f6` (draft PR #35, the fingerprint-fill item of the same release; not merged), worktree
  `/tmp/w11c-sandbox.YkaZyB/wt`. The main checkout was not switched.
- **Tools:** Python 3.12.3, git 2.43.0, OpenJDK 25.0.5.1 (21 for Robolectric), Compose BOM 2026.12.00 (material3 1.5.0).
- **Request:** Harsh, 26 Dec 13:49 IST: "have a timer setup in the same way we have timer setup for everything, and
  have a for last option as a dangerous option with a red color. For bypass mode, so like it never asks you anything
  like that. But then again, the restart is can only be requested from a trusted device like your phone or your
  tablet, or Claude Duet, who's talking to MCP gateway asking for log back in process... Other devices cannot... It's
  not that it auto logs back in after a crash. That's not how it works. Only when an AI agent asks to be logged into
  the device does it work... If... no AI agent is asking, then you need to click a button on your phone to log back
  in if it has detected a crash... An AI agent can ask you or ask our MCP gateway to log in, and the bypass mode will
  allow it to log in automatically."

## What was read first
The item prompt, STATUS.md, docs/plans/safe-login.md, the records 2026-12-25_1156 (crash log-in) and 2026-12-26_1652
(fingerprint fill), the reports of both runs, the git log of `origin/main` and `origin/gateway-crash-login-autofill`,
the memory notes (heavy Gradle builds with parallel runs, private adb server for emulators, Robolectric native
graphics). Gortex indexes the main checkout, which is at `3138d4a` (far behind both branches), so code was read from
this worktree with plain tools (rule 9: the graph would have returned stale code).

## What changed

### Backend (sudo broker 0.1.6, `gateway/sudo_broker.py`, `gateway/crash_login.py`)
- **A timer** like "Don't ask me for": `crash_bypass_on/since/until` in `sudo-broker.json` (never the password), a
  length setting (default 60 min, 5 min to 7 days, or `none` = No limit), turned off by itself at the end (log line
  "[log back in without asking turned off: time limit]"), on restart, kept with its end. Turning the crash log-in
  feature off turns the timer off too. Undo/Redo tokens as for the other settings; an undo never puts back time that
  has passed (refused with `undo_past`).
- **`POST /v1/crash-login/bypass`** (phone): `on` or more time needs the password (shared lockout); `off` or less
  time never does. `GET /v1/info` gets `crash_login.bypass`.
- **The agent's ask**, socket action `crash-login` (only the gateway's sudo backend and local programs reach the
  socket): needs the feature on, a crash the broker itself detected and not yet closed, the session still at the login
  screen. It goes through without a tap only when **the timer is on, the ask carries the gateway's chat tag, and he
  did not say "Not now" to this crash**. Then: with the broker's held password, at once ("agent-bypass"); else the
  request gets a single-use `fill_nonce` and the phone answers it with its saved password
  (`POST /v1/crash-login/fill`, "phone-fill"). Otherwise the ask becomes the normal phone request with "Asked by
  <chat>" and the agent gets `needs_tap`.
- **The fill is refused** when the timer is off, the request is unknown, expired or answered, it was not an agent's
  ask, the nonce is wrong (counts in the lockout), the phone has no crash key, or the password is wrong.
- **Never twice for one crash**: the boot ledger marks an incident closed after a successful log-in (`Ledger.close`),
  and a crash with no ask never logs in (the crash watch only asks the phone, as before).
- CLI: `mcp-gateway-sudo crash-login keys` prints the timer; `mcp-gateway-sudo crash-login without-asking off`.

### Gateway (`gateway/sudo_mcp.py`)
- New tool **`log_back_in_after_crash`** (shown as `sudo_log_back_in_after_crash` through the hub), no arguments. Its
  description tells the agent to ask the user to tap the phone when it gets `needs_tap`, and not to loop. The
  call waits up to 330 s.

### App (0.7.4-dev)
- `WithoutAsking.kt` (texts and the tap logic, pure), `WithoutAskingDialog.kt`, the fourth card in
  `SudoSettingsSection.kt`, `Lengths.Kind.CRASH` for the Custom sheet, `ChoiceButton(danger = true)`.
- `PasswordVault`: a third copy per laptop, `VaultAliases.crash` = `<locked>_c` (own Keystore key, no fingerprint,
  usable only while the phone is unlocked), saved when the timer is turned on, dropped when it is off (the watcher
  checks every 30 s), on Forget and after a refused password.
- `WatchService`: a crash request with a `fill_nonce` is answered from that copy with an ongoing quiet notification
  "Logging X back in" and a result notification. On a locked phone the copy cannot be read: the usual crash
  notification ("<chat> asks to log it back in") is shown once and the fill is tried again at each poll.
- Crash notification and screen: "Asked by <chat>." (and that the phone will send the password by itself).

### Threat model (docs)
- `docs/plans/safe-login.md` 3.8 (design, tests table) and 6.4 (plain risk: while the timer is on, anyone who controls
  a trusted chat or a paired device, phone, tablet or the TV box hub, can log the laptop back in after a crash without
  his tap; No limit keeps that open indefinitely; the chat-tag check is a form check, not a proof). REBOOT.md section
  "Log back in without asking" and a manual test; SUDO.md (pieces, API rows, what it does not protect).

## Tests
| Item's case | Where | Result |
|---|---|---|
| off: waits for his tap | `WithoutAsking.test_off_waits_for_a_tap`; e2e "timer off, the agent's ask needs his tap" | pass |
| on with an authorized agent request logs in | `test_on_with_an_agent_ask_logs_in_with_the_held_password`, `test_on_with_an_agent_ask_the_phone_fills_without_a_fingerprint`; e2e fill | pass |
| unpaired caller refused | `test_on_refuses_an_unpaired_caller` (no, empty, random, removed and cut tokens: 401 on fill and on the timer; a paired tablet with no crash key: `no_key`) | pass |
| replay refused | `test_on_refuses_a_replay` (same fill again; an old fill nonce on the next crash); e2e "a replayed fill is refused" | pass |
| wrong key refused | `test_on_refuses_a_wrong_key_or_password` (a stranger's signature: `bad_signature`; wrong or empty password) | pass |
| timer expiring turns it off | `test_the_timer_running_out_turns_it_off`, `test_the_timer_running_out_stops_a_waiting_fill` | pass |
| crash with no request never logs in | `test_a_crash_with_no_request_never_logs_in`; e2e "the crash watch asks the phone by itself" | pass |

Also in the class (19 tests in all): an ask not through the gateway needs a tap, the socket ask with the gateway tag,
the gateway tool, no crash or already logged in, he logged in meanwhile, "Not now", password only to turn on, restart
and feature off, the laptop CLI, undo and redo.

- **Mutation checks** (each broke a test as it should, then restored): the timer ignored, the fill nonce unchecked, a
  fill without the crash key, an untagged ask counted as a chat, the timer never ends, a fill with no ask, a closed
  crash logging in again.
- **Counts at the end (18:20 IST):** `unit_crash_login` 60 → **79 OK**; `unit_sudo_broker.sh` 170 → **180 passed,
  0 failed** (10 new end-to-end checks: the real `serve`, the gateway tool over stdio, the phone's HTTP calls, a P-256
  key from openssl); `unit_lengths_undo` 40 OK; `unit_reboot_block` 7 OK; `unit_login_backend` 36 OK (1 skipped);
  `unit_setup_reboot` 4 OK; app `testDebugUnitTest` 279 → **294 tests, 0 failed, 0 skipped** (`WithoutAskingTest` 8,
  `CrashNoAskUiTest` 7; the red is checked by pixel against the theme's error colour).
- **Not tested on a real laptop or phone**: no device in this run, and the item's live crash would log out the
  laptop. The steps are in docs/REBOOT.md; screenshots (Robolectric renders) in docs/screenshots/0.7.4/.
- No timing measurements, so no QUIET file. Gradle ran once at a time with 10 to 12 GiB free.

## Material 3 Expressive (rule 14)
Same connected button group, pencil and amber "on" state row as the other three settings, in UScreen Pro's green.
Deviations, each with its reason:
1. **No limit uses the error role** (red text unchosen, red container chosen, red confirm button in its dialog), against
   the app's earlier rule "never error red for a chosen state": Harsh asked for red (13:49 IST).
2. **The warning line is always shown** under the row (not only when No limit is chosen), so the risk is read before
   the tap. It is one line on a tablet, two on a phone.
3. **No 25 s countdown** like "Don't ask me for" has on Home: turning on asks for the password (or fingerprint) instead,
   because this one hands out the laptop's log-in.

## Done / To do / Bugs (kept from the start)
- [x] Broker: the timer (setting, on/off, expiry), the agent's ask, the phone's fill, tests (17:44 to 17:58)
- [x] Gateway tool `log_back_in_after_crash` (sudo backend)
- [x] Threat model: safe-login.md, REBOOT.md, SUDO.md
- [x] App: the duration row (red No limit), turn-on dialog, the no-prompt copy, auto-fill and its notification, tests
- [x] End-to-end shell test; screenshots
- [x] Record, STATUS, README, android/README, ROADMAP (OpenCV camera check in the backlog)
- [x] Draft PR #36 (18:33 IST, base `gateway-crash-login-autofill`), tracker entry, report
- [ ] After the release (his yes): the manual test in docs/REBOOT.md on Main laptop with the phone.

## Bugs
1. Not a bug: `test_hub_path_cannot_start_or_answer_a_log_in` expected the socket's `crash-login` action to be
   refused; it is now the agent's ask and answers `needs_tap` (it still cannot answer or start a log-in). Test updated.
2. Own mistakes, fixed before commit: a leftover no-op branch in `_step_crash_bypass`; `CrashLoginActivity` did not
   pass `asked` to its screen (compile error).
3. Limit, not fixed: the phone drops its no-fingerprint copy up to 30 s after the timer goes off (the watcher's poll),
   not at once. The broker refuses any fill once the timer is off, so the copy cannot be used in that time.
4. Limit, not fixed: a locked phone cannot send the copy (Keystore key needs an unlocked phone); the ask waits up to
   90 s with the crash notification up (a tap still works), then the agent gets `phone_did_not_answer`.
5. Not a bug in the app: the typed-password variant of the new dialog cannot be rendered under Robolectric (same
   limit as record 2026-12-26_1652 bug 6).

## Choices (each with its undo)
1. **Only a crash the broker itself detected, not yet logged in**, can be logged in by an agent's ask: an agent cannot
   make up a crash. Undo: none wanted; the check is `crash_agent_ask`'s incident lookup.
2. **The gateway's chat tag is required** for the no-tap path (an ask from a local program without it waits for the
   tap, "a program on this laptop (not through the gateway)"). It is a form check: a local program as the user could
   fake it (safe-login.md 6.4). Undo: drop the `chat` condition in `crash_agent_ask` (makes it weaker).
3. **"Not now" on the phone blocks the no-tap path for that crash.** Undo: remove `_crash_denied` checks.
4. **Held password first, phone fill second.** The held password is never kept longer because of this timer.
   Undo: swap the order in `crash_agent_ask`.
5. **Password (or fingerprint) to turn on or extend; none to shorten or turn off**, as for the other settings. Undo:
   `crash_bypass_action`'s `needs_pw`.
6. **Turning the crash log-in feature off turns the timer off.** Undo: remove the call in `set_feature`.
7. **Presets Off, 1 h, 4 h, No limit; Custom 5 min to 7 days, no "until a time"** (fewer ways to leave it on by
   mistake). Undo: `WithoutAsking.CHOICES`, `Lengths.Kind.CRASH`.
8. **Red uses the theme's error role** (see M3 deviations). Undo: `ChoiceButton(danger = false)` in `CrashNoAskSetting`.
9. **The agent waits up to 90 s for the phone's fill** (`CRASH_AGENT_WAIT`), the gateway call up to 330 s. Undo:
   change the constants.
10. **Stacked on PR #35** (branch from `gateway-crash-login-autofill`), because the item builds on it and both are for
    0.7.4. Undo: rebase onto `main` after #35 merges.
11. **Broker version 0.1.6** (it was 0.1.5 on both branches). Undo: none needed.
12. **Gortex not used to read code**: it indexes the main checkout at `3138d4a`, far behind. Undo: none needed.

## NEEDS_HARSH
- **This is a real loosening of the crash log-in** (it was always one tap): while the timer is on, anyone who controls a
  trusted chat or a paired device can log the laptop back in after a crash. It is off by default and needs the
  password to turn on. Merge and release only if that is what he wants; the risk text is in safe-login.md 6.4.
- **Release 0.7.4** (PR #35 and this) waits for his yes; then the manual test in docs/REBOOT.md.
- (not blocking) Keep red for No limit chosen (filled red), and no countdown for this timer? Suggested: keep as built.

## Revert
Nothing is released or installed: the live broker (`~/.local/lib/mcpgw-sudo`, 0.1.5) and the gateway were not touched.
To drop the work: close draft PR #36 and delete branch `gateway-crash-login-bypass`. After a merge: `git revert` the
merge commit. If 0.1.6 was installed somewhere: `mcp-gateway-sudo crash-login without-asking off` on that laptop
(or turn the row Off), then self-update to the older version; the `crash_bypass_*` keys left in `sudo-broker.json`
are ignored by 0.1.5. The app's extra copy is dropped by Forget in the app.

## Tracker entry
Written to `~/Documents/project-tracker.md` on Main laptop (append only).
