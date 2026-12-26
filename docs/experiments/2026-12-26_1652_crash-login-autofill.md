# Fingerprint fills the saved password everywhere the app asks for it (2026-12-26)

- **When:** 2026-12-26, started 16:52 IST. End time: about 17:55 IST.
- **Where:** Main laptop, hostname `harsh`: Intel Core Ultra 7 155H (16 cores, 22 threads), 22 GiB RAM, Ubuntu 24.04.5
  LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic.
- **Run:** work-queue item `gateway-crash-login-autofill` (unattended), Claude Opus 5.5, attempt 1. Other runs on the
  laptop at the start: `uscreen-alpha`, `uscreen-decoder-failures` (tmux); 12 claude processes; load 1.0.
- **Repo:** `harshp2008/mcp-gateway`, branch `gateway-crash-login-autofill` (draft PR #35) from `origin/main` `aff67e9` (v0.7.3),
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
| Pairing a new computer | `OnboardingScreen` | n/a: nothing is saved for an unpaired laptop |
| Pairing a paired computer again | `OnboardingScreen` | **no** (typed) |
| Feature switches | none in the app yet | the broker has `POST /v1/features`; the app has no switch (separate item) |

## What changed

### Backend (broker): no code change needed, two refusal tests added
The broker already checks the signature and key id before it looks at the password, and never uses its held password
for a crash log-in. It cannot tell a filled password from a typed one, so nothing there changes. Added to
`tests/unit_crash_login.py` (`Protocol`):
- `test_unsigned_answer_with_the_right_password_is_refused`: the right password with no signature, an empty one, a
  null or a wrong-typed one, with or without the key id: `bad_signature`, the helper never runs, the request stays.
  Checked to fail when the signature check is removed (mutation run: `FAILED (errors=1)`, then restored).
- `test_signed_deny_with_a_password_uses_no_password`: a signed "Not now" that carries a password runs nothing and
  the broker does not keep it.

### App
- New `features/sudo/SavedPassword.kt`: `SavedKind` (NONE, FINGERPRINT, NO_PROMPT), `PasswordStore` with `VaultStore`
  on `PasswordVault`, `SavedPassword.obtain` (typed, else the saved one after its prompt, else "Type the password
  first."), `CrashAnswer` (password first, then the signing fingerprint, then one call) and `CrashSetUp`.
- Crash log-in screen: with a saved password the field is replaced by a card "Your saved password for Main laptop is
  filled in after your fingerprint (or screen lock)" + "Type the password instead"; the text under it says "Two
  fingerprint prompts: the first fills the saved password, the second signs the answer." Nothing saved: the field
  (its old line "Typed every time for this; a saved password is never used." is gone) and "Remember for this
  computer". Progress and success lines are no longer drawn in the error colour (`note` beside `status`).
- Computer page, "Set up this phone" (the 16:49 report): uses the saved password ("Set up with fingerprint"); the
  dialog is now `CrashSetUpDialog` (drawn by the tests).
- Computer page: "X needs the password" after a broker restart under bypass first sends the fingerprint copy (one
  prompt) and keeps the no-prompt copy; the 0.3.0 case "Saved. Tap Change once" became "Tap Fix once (your
  fingerprint)" with a Fix button.
- Pairing a computer again: "Fill with fingerprint" in the password dialog (`PasswordDialog(fill = ...)`).
- Approval screen and Home card: say "no prompt (bypass is on)" when only the bypass copy is saved; they said
  fingerprint although no prompt came.
- `PasswordVault.unlock` takes the prompt's title.

## Emulator check (17:15 to 17:45 IST)

Android 15 emulator (API 35, google_apis x86_64, emulator 37.3.10) sized like the SM-A556E (1080x2340, 450 dpi), on a
private adb server (`adb -P 5038 --one-device none`, ports 5600/5601: the live adb server listed nothing), PIN 1234
and one enrolled emulator fingerprint. App: this branch's debug build (`0.7.4-dev`, commit `c3f9bff`, clean tree).
Laptop side: a **sandbox broker** (`gateway/sudo_broker.py` loaded by the unit test module: fake sudo that takes
`testpw`, fake relogin helper that logs its argument count and password length, fake journal and greeter session, a
fake login backend reporting GDM as supported) on `127.0.0.1:8768`, under `/tmp/w11c-sandbox.vlERsx/emu`. The app
refuses plain HTTP to a non-Tailscale address (correct), so on the rooted emulator image an iptables rule sent
`100.64.77.77:8768` to the host (`10.0.2.2:8768`). Nothing on the laptop's live gateway or broker was touched.

| Step | Seen | Result |
|---|---|---|
| Pair (typed `testpw`, Remember on) | "Save the password for harsh" prompt, fingerprint | paired, password saved |
| Computer page, crash card | "On. This phone is not set up to answer yet." + Set up this phone | ok |
| Set up this phone | dialog: "Your saved password for harsh is filled in after your fingerprint (or screen lock)." / Type the password instead / **Set up with fingerprint** | no field |
| Set up with fingerprint | one prompt "Fill the saved password for harsh", fingerprint | broker log `[crash log-in key set ...]`, card "This phone can answer (fingerprint)" |
| Crash request (`crash_tick`) | Home card "At the login screen. Log it back in?" / Answer | ok |
| Crash screen | saved-password card, "Two fingerprint prompts: the first fills the saved password, the second signs the answer." | no field |
| **Log back in** | prompt 1 "Fill the saved password for Harsh" (fingerprint, face or PIN), prompt 2 "Log Harsh back in" (fingerprint or face, Cancel) | broker `phone-signed`, exit 0; helper `relogin argv=0 pwlen=6` |
| Pair again (paired entry in the list) | "Fill with fingerprint" → dots + "Filled from this phone", Pair | re-paired, no second save prompt |
| Log back in, **cancel prompt 2** | back on the screen, no error line | request still pending, helper not run |
| Log back in, **cancel prompt 1** (Back) | back on the screen | request still pending, helper not run |
| Type the password instead | field, "Typed for this time only; the saved password stays on this phone.", "Your fingerprint then signs the answer." | one prompt, helper ran |
| Forget the saved password, new crash | field + Remember, "The laptop checks it with sudo before it logs you in." | Log back in with an empty field: "Type the password first." |
| Typed + Remember on | sign prompt, then "Save the password for harsh" | logged in, then saved |
| Not now with a saved password | only "Say no to Harsh" | broker `denied`, helper not run |

Not checked on the device: the "X needs the password" path (needs bypass on, a broker restart and no bypass copy),
the approval screen's "no prompt" line, a saved password the laptop refuses (covered by `CrashAnswerTest`). Device
screenshots of the FLAG_SECURE screens and the system prompt are black, as they should be; the UI text above was read
with `uiautomator`. Screenshots: docs/screenshots/0.7.4/.

Found during the check and fixed after it (not re-run on the emulator; `CrashLoginUiTest` covers the dialog): the
set-up dialog named the laptop by the broker's name ("harsh") while the crash screen and the prompts said "Harsh"; it
now uses the same name as the rest of the app.

## Done
- Baseline before any change: `unit_crash_login` 58 OK, `unit_login_backend` 36 OK (1 skipped), `unit_reboot_block`
  7 OK, `unit_setup_reboot` 4 OK.
- Backend tests: `unit_crash_login` 60 OK (2 new).
- App: `testDebugUnitTest` 278 tests, 0 failures, 0 skipped (new: `CrashAnswerTest` 15, `CrashLoginUiTest` +7).
- Docs: REBOOT.md (relogin row Tested on Main laptop with the journal times; old laptop row Experimental; section
  "Saved password on the phone (app 0.7.4)"; manual test steps), plans/safe-login.md (status, 3.5.4, threat model rows,
  6.3, question 2 answered), SUDO.md (table of every password prompt), README, ROADMAP, app README.

- Emulator check: every step above passed. `CardsUiTest` +1 (Fix button).
- Final runs (17:50 IST): `unit_crash_login` 60 OK, `unit_login_backend` 36 OK (1 skipped), `unit_reboot_block` 7 OK,
  `unit_setup_reboot` 4 OK; app `testDebugUnitTest --rerun-tasks` **279 tests, 0 failed, 0 skipped** (24 classes,
  45 s of test time). No timing measurements were taken (none needed), so the QUIET file was not used.
- Screenshots: docs/screenshots/0.7.4/ with its README.
- STATUS.md updated.

## To do
- Draft PR #35 opened 17:47 IST; report and the done mark follow.
- After the release (Harsh's yes): on the phone, a crash log-in with the saved password; "Set up with fingerprint".

## Bugs
1. **Fixed: the computer page's "Set up this phone" said fingerprint but only took a typed password** (Harsh, 16:49
   IST, on 0.7.3). It now uses the saved password after a fingerprint.
2. **Fixed: the crash screen typed the password every time** (by design until now; changed on his ask).
3. **Fixed: "X needs the password" (broker restarted under bypass) asked to type a password the phone had saved**
   with a fingerprint (only the bypass copy was tried).
4. **Fixed: approval screen and Home card said "fingerprint" when only the no-prompt bypass copy was saved** (no prompt
   came).
5. **Fixed: success and progress lines on the crash screen were drawn in the error colour** ("This phone is set up.
   Now log back in." in red).
6. Not a bug in the app: under Robolectric a text field inside a dialog window never goes idle (with or without a
   manual clock), so the typed variant of the set-up dialog is not rendered there.

## Choices (each with its undo)
1. **Two prompts for a crash log-in with a saved password** (unlock the password, then sign), not one. One prompt
   would need the signing key (or a new password copy) to accept any fingerprint from the last few seconds instead of
   one per signature, and every set-up phone would need a new key. Undo: none needed; to get one prompt, see NEEDS_HARSH.
2. **Password first, then the signature.** A Keystore problem with the saved copy shows the field before anything is
   signed; a cancel at either prompt sends nothing. Undo: swap the two calls in `CrashAnswer.approve`.
3. **The no-prompt bypass copy counts as "saved" for the crash log-in while bypass is on** (as for approvals); the
   signature still needs a fresh fingerprint. Undo: return `FINGERPRINT`/`NONE` only in `VaultStore.kind()` for crash
   screens.
4. **Prompt on tap, not when the screen opens** (the crash screen has the camera card to look at first). The bypass
   dialog keeps filling as soon as its password step shows. Undo: call `answer(true)`'s unlock from a `LaunchedEffect`.
5. **"Remember for this computer" on the crash screen and the set-up dialog when nothing is saved** (default on with
   a screen lock), so the next time is fingerprint only. Undo: drop the `RememberRow` calls and `keepTyped`.
6. **A refused saved password is dropped** (fingerprint copy forgotten, or the bypass copy), as approvals already do.
   Undo: remove `dropUsed()` calls in `CrashAnswer`/`CrashSetUp`.
7. **No version bump**: the app shows 0.7.4-dev builds; the release run sets 0.7.4. Undo: none needed.
8. **Gortex not used for reading**: it indexes the main checkout at `3138d4a`, 40+ commits behind; files were read in
   the worktree. Undo: none needed.

## NEEDS_HARSH
- (not blocking) **One fingerprint instead of two** for a crash log-in with a saved password? It would mean the signing
  key accepts a fingerprint from the last ~10 s instead of one per signature (and each phone sets up again once).
  Suggested: keep two (as built).
- **Publishing the next Gateway version** (0.7.4) waits for his yes (as the item says).

## Revert
Nothing is released or installed anywhere. To drop the work: close the draft PR and delete branch
`gateway-crash-login-autofill`. After a merge: `git revert` the merge commit (app and docs only; the broker code is
unchanged, only its tests grew). The emulator, its AVD, the sandbox broker and the private adb server were stopped;
their files are in `/tmp/w11c-sandbox.vlERsx/emu` (throwaway).

## Tracker entry
Written to `~/Documents/project-tracker.md` on Main laptop (append only).
