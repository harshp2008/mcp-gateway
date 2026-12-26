# App: release notes as Markdown, pinned update button, stuck-install fix, new duration rows (2026-12-26)

- **When:** 2026-12-26 11:49 IST to (running).
- **Where:** Main laptop, hostname `harsh`: Intel Core Ultra 7 155H (16 cores, 22 threads), 22 GiB RAM (23 445 MiB),
  Ubuntu 24.04.5 LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic.
- **Run:** work-queue item `gateway-update-notes-markdown` (unattended), Claude Sonnet 5.6, attempt 1. Other run alive
  at the start: tmux `uscreen-alpha` (13 `claude` processes); 4.5 GB available, load 3.45.
- **Repo:** `harshp2008/mcp-gateway`, branch `gateway-update-notes-markdown`, base `origin/main` `d45705f` (v0.7.2
  released, plus its record). Worktree under `/tmp/w11c-sandbox.Cpzk7x/wt`; the main checkout was not switched.
- **Tools:** Python 3.12.3, OpenJDK 21.0.13 (Robolectric), Gradle 9.5.1, AGP 9.3.3, Kotlin 2.2.21, Compose Material 3
  1.5.0 (checked on Google's Maven today: 1.5.0 newest stable, 1.6.0-alpha03 newest alpha; kept 1.5.0).
- **Read first:** records 2026-12-25_2334 (app fix) and 2026-12-26_0445 (release 0.7.2), STATUS, android/README, the
  git log, the updater and the settings sources.

## Done / To do / Bugs (running)

### Done
- "I quit and now I can't update": reproduced on an emulator, fixed, tested (bug 1 below).
- Release notes drawn as Markdown (`core/Markdown.kt`, `ui/MarkdownText.kt`, commonmark 0.33.0); Download and
  install pinned at the bottom. Screenshots in `docs/screenshots/0.7.3/` (phone width, default and 200 % font).

### To do
1. Duration rows: one group of five with a pencil for Custom; "Custom time" sheet with steppers; note on an old
   sudo helper.
2. Full tests and lint, tablet-size renders, docs, draft PR.

### Bugs
1. **Fixed: quitting during an update locked the screen.** The updater's state lives as long as the process, and the
   watcher service keeps the process alive after the app is swiped away. Android then blocks the confirm dialog
   ("Background activity launch blocked") or the dialog is dismissed with Home: neither sends any answer, so the
   phase stayed "installing" and both buttons stayed off. Reproduced on the unfixed build by swiping the app away
   mid-download (`update-before-stuck.png`). Now the buttons work again 3 s after you are back on the screen with no
   answer; a retry gives up the old session, ignores its late answers and reuses the downloaded file.
2. **Fixed (found while verifying 1, in this run's own first fix): the retry's "Update" did nothing.** A dialog left
   from the earlier attempt keeps the installer's task alive; a plain `NEW_TASK` start only brought it forward, and
   its "Update" approved the abandoned session. The confirm intent now also has `CLEAR_TASK`. Only a real installer
   shows this; Robolectric checks the flags.

### How the fix was verified (emulator, API 35, 1080x2340, 450 dpi; not a real phone)
The emulator ran on its own adb server (`adb -P 5038 --one-device none`, ports 5600/5601), after the live
gateway's device watcher was seen to install the released 0.7.2 on the first one (it was on the default ports).
On the fixed build: Cancel, Home, Back, swiping the app away with the dialog up and mid-download, permission
denied then allowed, retry on a 64 kbit/s network (dialog at once: the file was reused), then "Update" to 702900.

### Next steps
- Duration rows.
