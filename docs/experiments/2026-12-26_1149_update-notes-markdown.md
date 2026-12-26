# App: release notes as Markdown, pinned update button, stuck-install fix, new duration rows (2026-12-26)

- **When:** 2026-12-26 11:49 IST to 13:10 IST.
- **Where:** Main laptop, hostname `harsh`: Intel Core Ultra 7 155H (16 cores, 22 threads), 22 GiB RAM (23 445 MiB),
  Ubuntu 24.04.5 LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic.
- **Run:** work-queue item `gateway-update-notes-markdown` (unattended), Claude Sonnet 5.6, attempt 1. Other run alive:
  tmux `uscreen-alpha` (13 `claude` processes); 4.5 GB available and load 3.45 at the start, load 3.49 / 6.20 / 6.91
  near the end. No timing measurements were taken.
- **Repo:** `harshp2008/mcp-gateway`, branch `gateway-update-notes-markdown`, base `origin/main` `d45705f` (v0.7.2
  released, plus its record). Code head `eaaaf19`; the docs commit after it is the branch head. Worktree under
  `/tmp/w11c-sandbox.Cpzk7x/wt`; the main checkout was not switched. Not released, version not bumped.
- **Tools:** Python 3.12.3, OpenJDK 21.0.13 (Robolectric), Gradle 9.5.1, AGP 9.3.3, Kotlin 2.2.21, Compose Material 3
  1.5.0 (checked on Google's Maven today: 1.5.0 newest stable, 1.6.0-alpha03 newest alpha; kept 1.5.0),
  commonmark-java 0.33.0 (newest), Android emulator 37.3.10 with `system-images;android-35;google_apis;x86_64`
  (both installed for this run into `~/Android/Sdk`; remove with `sdkmanager --uninstall`).
- **Read first:** records 2026-12-25_2334 (app fix) and 2026-12-26_0445 (release 0.7.2), STATUS, android/README, the
  git log, the updater and the settings sources.

## Done / To do / Bugs

### Done
1. "I quit and now I can't update": reproduced, fixed, tested (bug 1).
2. Release notes drawn as Markdown; Download and install pinned at the bottom.
3. Duration rows as approved: one row of five with a pencil for Custom; "Custom time" sheet; note on an old helper.
4. Tests, lint, screenshots ([docs/screenshots/0.7.3/](../screenshots/0.7.3/)), docs, PR.

### To do (not done here)
- Tablet screenshot and a try on the phone: `~/.local/share/work-queue/state/tablet-ok` was absent and the tablet was
  in use, so nothing was installed on it.
- Release (the next one picks this up).

### Bugs
1. **Fixed: quitting during an update locked the screen.** The updater's state lives as long as the process, and the
   watcher service keeps the process alive after the app is swiped away. Android then blocks the confirm dialog
   ("Background activity launch blocked") or the dialog is left with Home: neither sends any answer, so the phase
   stayed "installing" and both buttons stayed off. Reproduced on the unfixed build by swiping the app away
   mid-download (`update-before-stuck.png`).
2. **Fixed (in this run's own first fix, found on the emulator): the retry's "Update" did nothing.** A dialog left from
   the earlier attempt keeps the installer's task alive; a plain `NEW_TASK` start only brought it forward, and its
   "Update" approved the abandoned session. The confirm intent now also has `CLEAR_TASK`. Robolectric checks the flags;
   only a real installer shows the effect.
3. **Fixed: an old sudo helper gave no reason for the missing Custom** (Harsh, 11:41).
4. **Fixed (there since 0.7.2): at 200 % font the clock dial's numbers overlap** in "Until". Large fonts now get M3's
   `TimeInput`.
5. **Fixed before commit:** "minutes" would have been clipped in its card on a 360 dp phone at 200 % font.
- Open, cosmetic: at 200 % font a table column with one long cell takes much of the width; the table scrolls.
- Open, cosmetic: on an old helper the same note stands on all three rows (asked for that way).

## What changed
- **Updater** (`core/Updater.kt`, `InstallReceiver.kt`, `BootReceiver.kt`): the state knows the session and whether it
  was handed to Android. 3 s after the screen is in front with no answer it offers a retry. A retry or a check abandons
  the old session and ignores its late answers; a downloaded file that still matches `SHA256SUMS` is reused; it is
  deleted after the update or when nothing is newer. Any error resets the screen.
- **Notes** (`core/Markdown.kt`, `ui/MarkdownText.kt`): commonmark to blocks, drawn with the app's type and colours.
- **Screen** (`UpdateScreen.kt`): stateless `UpdateContent`; action area in the Scaffold's bottom bar.
- **Rows and sheet** (`SudoSettingsSection.kt`, `CustomTimeSheet.kt`, `Lengths.kt`, `SudoSettings.kt`).
- **Tests:** new `UpdateScreenTest` (15), `MarkdownTest` (10), `CustomTimeSheetTest` (10); `Shots072Test` renamed to
  `ShotsTest` with the new states.

## Counts
- Android unit tests: **257 run, 257 passed, 0 failed, 0 skipped** (23 classes, 96 s of test time; 203 at v0.7.2).
- `lintDebug`: 0 errors, 45 warnings, 3 hints; none on a line added here.
- Python and Go tests: not run here (no Python or Go file changed); CI runs them on the PR.
- 6 code and docs commits plus this one; app sources 21 files, +1936 / −421.

## Verification on the emulator (API 35, 1080x2340, 450 dpi; not a real phone)
Android's own installer, the real v0.7.2 release, a fake paired computer so the watcher keeps the process alive, and
a build numbered below the release (702032, made from a clone without the v0.7.2 tag).
- Unfixed build: raw Markdown, button off screen, permission refused, and the stuck screen exactly as reported.
- Fixed build: permission refused then allowed; Cancel; Home; Back; swipe away with the dialog up; swipe away
  mid-download (throttled network); retry at 64 kbit/s (dialog at once, so the file was reused); "Update" to 702900.

**Live-system side effect:** the first emulator was on the default ports, so the live adb server saw it. The gateway's
plug-in watcher updated its app to the released 0.7.2 (as designed for any plugged-in device) and recorded it:
`EMULATOR37X3X10X0` in `~/.mcp-gateway/app/phones.json`. The UScreen Pro daemon also logged it ("connected but not
paired"). Nothing else changed and the run did not edit those files. Remove the record with
`mcp-gateway app forget EMULATOR37X3X10X0`. The second emulator ran on its own adb server
(`adb -P 5038 --one-device none`, ports 5600/5601), which the live server does not see. Emulators and that server are
stopped.

## Choices, with how to undo each
| # | Choice | Undo |
|---|--------|------|
| 1 | commonmark-java (BSD-2, parser only) and own Compose drawing, not a Markdown UI library | revert `0297f39` and the screen's `MarkdownText` call |
| 2 | Retry offered 3 s after the screen is in front with no answer | `Updater.ANSWER_GRACE_MS` |
| 3 | A retry makes a new session; it does not reopen the old dialog | `Updater.dropInstall` |
| 4 | `CLEAR_TASK` on the confirm intent (also closes any other dialog left in the installer's task) | the flag in `InstallReceiver.kt` |
| 5 | Notes: HTML stripped, images become alt text, only `http(s)` links | `core/Markdown.kt` |
| 6 | Notes kept up to 20,000 characters (was 4,000), cut at a line end | `UpdateLogic.MAX_NOTES_CHARS` |
| 7 | Extra value chips removed: a value that is no preset shows on the pencil and in a line under the row; the sheet opens on the value set last | revert `eaaaf19` |
| 8 | Unchosen pencil: green tonal (`secondaryContainer`) with a `primary` icon; chosen: like any chosen button | `Pencil` in `SudoSettingsSection.kt` |
| 9 | Row margins 12 dp and button padding 4 dp; "15 m", "Restart"; two rows only when a label would not fit | `GroupInset`, `ButtonInset`, `rememberShort` |
| 10 | Sheet: minutes step in fives, hold repeats, opens on 1 h the first time, no Cancel (swipe down, Back or tap outside), "Set until 18:00" in Until | `CustomTimeSheet.kt`, `Lengths.step` |
| 11 | The old-helper note is a sentence plus the command on its own line (one paragraph ran to 5 lines at 200 %) | `DurationLines` |
| 12 | Version not bumped; docs say "next release" (screenshots filed under 0.7.3) | rename the folder |
| 13 | `Shots072Test` renamed to `ShotsTest` instead of adding a second copy | `git mv` back |

## Material 3 Expressive: deviations and why
- M3 has no duration picker: the stepper cards are a custom component, built as Harsh approved in the mockup.
- Connected button groups use 4 dp side padding (below the default) so five fit at the app's text size.
- The pencil is a toggle button that opens a sheet rather than selecting itself.
- Compose Material 3 has no data table: the notes' tables are a custom layout with M3 colours and shapes.
- The pinned update action is a tonal surface in the Scaffold's bottom bar, not a toolbar or bottom app bar component:
  it holds a full-width button with a question or status above it.
- Earlier deviation D7 stands: a chosen "Don't ask me for" is amber (a chosen risk), the pencil included.

## Revert
Before merge: close the PR. After: `git revert -m 1 <merge commit>`. No stored data, broker or wire change.
