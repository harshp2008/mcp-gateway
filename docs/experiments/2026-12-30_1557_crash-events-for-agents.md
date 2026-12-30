# Crash events for monitoring agents: hear about a crash in real time, then ask for the log-in (2026-12-30)

- **When:** 2026-12-30, started 15:57 IST. End time: (running).
- **Where:** Main laptop, hostname `harsh`: Intel Core Ultra 7 155H (16 cores, 22 threads), 22 GiB RAM, Ubuntu 24.04.5
  LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic.
- **Run:** work-queue item `gateway-crash-events-for-agents` (unattended), Claude Opus 5.5, attempt 1. At the start:
  load 10.9 (16:01), 12 claude processes, 7 GiB available, other runs in tmux: `wq-cleanup-kairos`,
  `wq-clipsync-shizuku-mode`.
- **Repo:** `harshp2008/mcp-gateway`, branch `gateway-crash-events-for-agents` from `origin/main` `2b6c19f` (0.7.5),
  worktree `/tmp/w11c-sandbox.CKTNuA/wt`. The main checkout (`3138d4a`, far behind) was not switched.
- **Tools:** Python 3.12.3, git 2.43.0, Claude Code 2.1.358.
- **Request:** Harsh, 26 Dec 13:53 IST: monitoring agents (Claude Code, Claude Duet, Grok...) should get "a
  notification or some kind of status update" when a crash happens, "so that they can ask a command to restart the
  laptop or log back in". 14:01: "an indefinite task... completed only when a crash is detected. Then once the crash
  has been fixed... automatically restarted. Is that possible for Claude Code?" 14:02: "why doesn't Claude Duet have
  like proper support for events?"

## What was read first
The item prompt, STATUS.md, ROADMAP.md, ARCHITECTURE.md, REBOOT.md, the records 2026-12-26_1744 (log back in without
asking) and 2026-12-30_1336 (old laptop crash log-in), `gateway/sudo_mcp.py`, `gateway/crash_login.py`, the crash watch
and agent ask in `gateway/sudo_broker.py`, the test harness of `tests/unit_crash_login.py`, the memory notes. Gortex
indexes the main checkout at `3138d4a`, far behind `origin/main`, so code was read from the worktree with plain tools.

Baseline on `2b6c19f`: `unit_crash_login` 80 OK; `unit_sudo_broker.sh` 180 passed, 0 failed.

## Done / To do / Bugs (kept from the start)
- [x] Research (16:00 to 16:20): see docs/AGENT-EVENTS.md "Research"
- [x] Probe of Claude Code 2.1.358's MCP handshake (sandbox config dir, logging stub)
- [ ] Broker: crash event log, socket op `events`
- [ ] Gateway tool `wait_for_crash` (universal blocking fallback)
- [ ] `mcp-gateway crash-watch` (watch / login / wait-back / status) for a watcher on another device
- [ ] MCP events bridge (`crash-watch serve`): SEP-3415 events extension + Claude Code channel
- [ ] Tests: simulated crash, event delivered, agent asks for the log-in, refused when the timer is off
- [ ] Claude Code watcher session test (background task, re-arm), timings, idle cost, watcher death
- [ ] Duet options (PR comment, URL watch, check-ins)
- [ ] Docs page, README, STATUS, ROADMAP, tracker, PR, report

## Bugs
(none yet)

## Choices (each with its undo)
(filled in as made)

## NEEDS_HARSH
(filled in as found)
