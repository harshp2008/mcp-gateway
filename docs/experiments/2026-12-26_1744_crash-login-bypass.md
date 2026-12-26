# "Log back in without asking": a bypass timer for the crash log-in, used only when an agent asks (2026-12-26)

- **When:** 2026-12-26, started 17:44 IST. End time: (running).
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

## Done / To do / Bugs (kept from the start)
- [ ] Broker: the timer (setting, on/off, expiry), the agent's ask, the phone's fill, tests
- [ ] Gateway tool `log_back_in_after_crash` (sudo backend)
- [ ] Threat model: safe-login.md, REBOOT.md, SUDO.md
- [ ] App: the duration row (red No limit), turn-on dialog, the no-prompt copy, auto-fill and its notification, tests
- [ ] Record, STATUS, README, android/README, ROADMAP, tracker, draft PR, report
- Bugs: none yet.
