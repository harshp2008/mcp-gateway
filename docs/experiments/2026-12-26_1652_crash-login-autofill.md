# Fingerprint fills the saved password everywhere the app asks for it (2026-12-26)

- **When:** 2026-12-26, started 16:52 IST. End time: (running).
- **Where:** Main laptop, hostname `harsh`: Intel Core Ultra 7 155H (16 cores, 22 threads), 22 GiB RAM, Ubuntu 24.04.5
  LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic.
- **Run:** work-queue item `gateway-crash-login-autofill` (unattended), Claude Opus 5.5, attempt 1. Other runs on the
  laptop at the start: `uscreen-alpha`, `uscreen-decoder-failures` (tmux); 12 claude processes; load 1.0.
- **Repo:** `harshp2008/mcp-gateway`, branch `gateway-crash-login-autofill` from `origin/main` `aff67e9` (v0.7.3),
  worktree `/tmp/w11c-sandbox.vlERsx/wt`. The main checkout was not switched.
- **Tools:** Python 3.12.3, OpenJDK 25.0.5.1, Compose BOM 2026.12.00 (material3 1.5.0).
- **Request:** Harsh, 26 Dec 13:41 IST: "for other things, when you click the 24 hours or whatever, if the password is
  saved, so that you can like auto types it with a fingerprint. But for log back in after a crash, it doesn't auto
  type in up with a fingerprint." 13:45 IST, widened: "my fingerprint is the pseudo password... fingerprints for
  anything pseudo password related that needs to be implemented in the next version." 16:49 IST, after installing
  0.7.3: "To set up the restart logic, you still have to put your password instead of it just being fingerprint. It
  says fingerprint over there, but in reality it is just password."

## What was read first
STATUS.md, docs/plans/safe-login.md, docs/REBOOT.md, docs/SUDO.md, records 2026-12-25_1156 (crash log-in),
2026-12-26_1149 and 2026-12-26_1335 (0.7.3), the git log, memory notes (private adb server for emulators, OOM with
parallel Gradle runs, Robolectric native graphics). Gortex indexes the main checkout, which is at `3138d4a` (far
behind `origin/main`), so code was read from this worktree instead (rule 9: it would have returned stale code).

## Every place the app asks for a laptop password (0.7.3)
| Place | File | Saved password used? (0.7.3) |
|---|---|---|
| Approval screen (sudo request) | `ApprovalActivity` | yes: fingerprint, then sent |
| Home card Approve | `HomeScreen` + `Approver.approveWithSaved` | yes |
| "Stop asking" (bypass) dialog: the "24 hours" one | `ComputerScreen.BypassDialog` | yes: filled after a fingerprint |
| Crash log-in screen, Log back in | `CrashLoginActivity` | **no**: typed every time (by design then) |
| Crash log-in screen, Set up this phone | `CrashLoginActivity.setUp` | **no** |
| Computer page, crash card "Set up this phone" dialog | `CrashLoginCard` | **no** (the 16:49 complaint) |
| "needs the password" dialog (broker forgot it under bypass) | `ComputerScreen` PasswordDialog RESUPPLY | bypass copy only; the fingerprint copy **no** |
| "Password for X" (save a password) | `ComputerScreen` PasswordDialog SET | n/a: it is where a password is first saved |
| Pairing | `OnboardingScreen` | n/a: nothing is saved for an unpaired laptop |
| Feature switches | none in the app yet | the broker has `POST /v1/features`; the app has no switch (separate item) |

## Done
- Baseline before any change: `unit_crash_login` 58 OK, `unit_login_backend` 36 OK (1 skipped), `unit_reboot_block`
  7 OK, `unit_setup_reboot` 4 OK.

## To do
- Backend: tests that a password from the phone's store is still only a password (unsigned, replayed refused).
- App: one shared "saved password after a fingerprint" step; crash log-in, both set-up places, resupply use it.
- Tests (app): saved + fingerprint fills and logs in; fingerprint cancelled sends nothing; no saved password falls
  back to typing.
- Docs: safe-login plan, REBOOT.md (manual test row Tested), SUDO.md, threat model, app README, STATUS.
- Screenshots of each screen that mentions a fingerprint.

## Bugs
- (none yet)

## Choices (each with its undo)
- (none yet)

## NEEDS_HARSH
- (none yet)
