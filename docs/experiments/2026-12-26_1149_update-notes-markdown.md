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
- (none yet)

### To do
1. Bug: "I quit and now I can't update" (reproduce on an emulator, fix, tests).
2. Release notes rendered as Markdown; Download and install pinned at the bottom.
3. Duration rows: one group of five with a pencil for Custom; "Custom time" sheet with steppers; note on an old
   sudo helper.
4. Screenshots (A55 width and tablet, default and 200 % font), docs, draft PR.

### Bugs
- (see below as found)

### Next steps
- Read the updater, write the failing tests.
