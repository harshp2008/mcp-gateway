# Bypass turns itself off after 2 hours (2026-12-23 20:00-20:15 IST)

Branch `feat/bypass-auto-off` from `origin/main` 90c6d8b (v0.1.4), worktree `/tmp/mcpgw-bypass-wt`. Harsh agreed to
the feature (bypass ends by itself, default 2 h, no "forever"). **Pushed as a branch only: no PR merged, no tag, no
release, nothing deployed, installed or restarted** on the hub or either laptop. The signing keystore was used only
by Gradle through `scripts/release.sh --check-apk` (never read, printed or copied).

## Who ran what

| Machine | Specs | What ran there |
|---|---|---|
| Main laptop (hostname `harsh`) | Intel Core Ultra 7 155H, 22 GiB, Ubuntu 24.04.5 LTS | every edit, every test, the APK build |

Android: `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64`, Gradle `--offline`, build-tools 35.0.0. Python 3.12.3.
Go: not touched, not run.

## Commits

| Commit | What |
|---|---|
| `35e1fd9` | sudo broker 0.1.1: `bypass_hours` (default 2, 0.5..24), `bypass_until`/`bypass_since` persisted, checked on every request, `/v1/info` and a timer thread, log `[bypass turned off: time limit]` (how `timer`), old-state migration, `/v1/info` `bypass.until` + `bypass_hours`. Tests section 8. `docs/SUDO.md` "Bypass time limit". `docs/release-notes/0.1.5.md` (draft). |
| `b528440` | Android 0.4.1 (code 9): "Bypass on, turns off at <time>", "Bypass length" chooser, quiet "Bypass turned off on <computer>" notification, History label "Time limit", unit tests, `android/README.md`. |
| (this file) | experiment record |

## Test counts (exact, branch head, Main laptop)

| Suite | Result |
|---|---|
| `tests/unit_sudo_broker.sh` (broker flow, fake sudo) | **105 PASS, 0 FAIL** (was 81; +24 in section 8). Run twice, both 105/0. |
| `tests/unit_backends.py` | 17 OK |
| `tests/unit_multidevice.py` | 27 OK |
| `tests/unit_proxy.py` | 11 OK |
| `tests/unit_remote_approver.py` | 9 OK |
| `tests/unit_versioning.py` | 38 OK |
| `tests/unit_whoami_wiring.py` | 6 OK |
| `tests/unit_windows.py` | 14 OK (1 skipped, as before) |
| Python unit total | **122 run, 0 failed, 1 skipped** |
| Android `./gradlew --offline testDebugUnitTest` | **30 tests, 0 failures, 0 errors** (SudoJsonTest 13, was 8; UpdateLogicTest 11; MigrationsTest 6) |
| `scripts/release.sh --check-apk HEAD` | APK ok, signer pinned cert (below) |

Section 8 checks: default 2 h and no end while off; bounds (0.4, 24.5, 0, -1, true, "2" refused; 0.5 and 24 taken);
on = now + length; persisted; shorter length shortens a running period, longer never extends; log lines; off clears
the end; 4 s test period runs without asking; **restart keeps the same end**; **timer turns it off with no request**
(state file flips); timeout log line with `how: timer`; afterwards sudo asks again with the password back in the
normal window; **turning on again starts a new period**; request after the end is not auto-approved; period that ended
while the broker was down is off at start; **old state file migration** (end = load time + 2 h, logged, kept across
another restart); `MCPGW_SUDO_TEST_BYPASS_SECONDS` ignored without `MCPGW_SUDO_TEST_OWNER_OK=1`; per-request check
alone (no timer) refuses an ended period; no password in any file.

## APK (built from b528440, not uploaded, not installed)

`/tmp/mcpgw-bypass-wt-out/mcp-gateway-android-0.4.1.apk`, 39,809,953 bytes,
SHA-256 `ec47dc4f9831e60b4ea04976e5edf8b2a5149e95b160f7b1af0b162c1423a45a`. `dev.harshp.mcpgw` 0.4.1 (code 9), signer
cert SHA-256 `61c2d6f57e8da73418ed6f11b1c79591677a83fe93810511b50c96fabc2b63fa` (the pinned key). Not byte-for-byte
reproducible; a release builds its own from the tag.

## Choices made (minor, each with undo)

1. **Length is a number, 0.5..24**, so the API also takes e.g. 3 or 1.5; the app offers 30 min, 1, 2, 4, 8, 24 h and
   shows any other value as its own chip. Undo: `MIN_/MAX_BYPASS_HOURS`, `DEFAULT_BYPASS_HOURS` in `sudo_broker.py`.
2. **A shorter length shortens a running bypass; a longer one never extends it** (same rule as chat grants). Undo:
   delete the `if bh is not None and BROKER.bypass ...` block in `/v1/settings`.
3. **Timer thread** (`Broker.bypass_timer`) sleeps on the broker's condition until the end, at most 60 s, woken by
   any bypass change. Undo: drop its `threading.Thread(...)` line in `cmd_serve` (request and `/v1/info` checks stay).
4. **At the time limit the password is not dropped**: it goes back to the normal approval window, exactly like
   turning bypass off by hand. Undo: call `self.forget()` in `_bypass_check` instead of `_back_to_window()`.
5. **Old state file** gets end = load time + `bypass_hours` (the broker cannot know when bypass was turned on), log
   `[bypass time limit added: turns off in 2 h]`, `how: timer`. Undo: none needed after the first start.
6. **New log `how` value `timer`** for both broker-made bypass events; the app keys its notification on `how == timer`
   AND the exact text, so a command that prints the same text under bypass does not trigger it.
7. **Broker `VERSION` 0.1.0 -> 0.1.1**; confirm answers `{"ok": true, "until": T}`; the turn-on log line now says the
   length (`[bypass turned on for 2 h]`; nothing parsed the old text). Undo: revert those lines.
8. **App:** "Bypass length" is its own section right under "Approval window"; the end time follows the phone's 12/24 h
   setting ("tomorrow 09:30" / "24 Dec 09:30" when not today); the timeout notification uses the existing quiet
   channel (one per poll, replaces the previous one). Undo: revert b528440's hunks in ComputerScreen/HomeScreen/
   WatchService.
9. **Release notes** written as `docs/release-notes/0.1.5.md` with a DRAFT first line (release.sh only reads the file
   matching `VERSION`, still 0.1.4). Undo: delete the file or the line at release time.

No critical question came up.

## Bugs found during the run

- First draft called `notify_all()` from `Broker.__init__` without holding the lock (would raise on a migrated or
  expired state file at start). Fixed before the first test run: `__init__` takes the lock for the check.

## Not done

- Nothing ran on a phone (screens, notification, 12/24 h display) and nothing against the live brokers.
- Not deployed: broker `self-update`, APK install and merge are Harsh's steps.
- Live tests (`tests/live_*.py`) and Go tests not run (no Go or gateway change).

## Deploy (after review)

1. Merge `feat/bypass-auto-off` into `main` (or test first from the branch).
2. On each laptop: `mcp-gateway-sudo self-update feat/bypass-auto-off` (or `main` after the merge). A bypass that is
   already on gets an end of start time + 2 h.
3. Phone: `adb install -r mcp-gateway-android-0.4.1.apk` (never uninstall), or the app's updater once a release has it.

## Revert

- Code: `git revert <record commit> b528440 35e1fd9`, or simply don't merge.
- Broker already updated: `mcp-gateway-sudo self-update main` on a main without these commits brings 0.1.0 back. Note
  0.1.0 ignores `bypass_until`, so a bypass that is on then stays on until turned off again.
- App: a lower versionCode cannot install over 0.4.1 with `install -r`; ship the revert as 0.4.2 (code 10). Never
  uninstall (it wipes pairings and saved passwords).
