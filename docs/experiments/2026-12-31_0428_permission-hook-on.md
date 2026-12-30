# Release 0.7.7 and switch the Claude Code permission hook on (31 Dec)

- Date: 2026-12-31, start 04:28 IST, end at the bottom
- Asked for: Duet, 31 Dec ~04:25 IST, switch the hook on so Claude Code permission prompts show in the Gateway app
  with Allow or Deny, for his own sessions and the queue's sessions. Harsh, 31 Dec 04:26 IST: "Switch the hook on".
  That yes covers, for this item only: merging PR 48, releasing the next version with the signed APK, updating the
  broker and the app, turning on `claude_permissions` and adding the hooks. Work-queue item
  `gateway-permission-hook-on`, attempt 1.
- Laptop: Main laptop (hostname `harsh`, HP Laptop 15-fd1xxx), Intel Core Ultra 7 155H (16 cores, 22 threads),
  22 GiB RAM, Ubuntu 24.04.5 LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic
- Old laptop: `harsh-patel-asus-vivobook`, i7-10510U, 8 threads, 7.1 GB RAM, Ubuntu 26.04 (from the item; read
  again before touching it)
- Tools: Python 3.12.3, Claude Code 2.1.358, gh 2.45.0, Go 1.27.4 (`~/.mcp-gateway/go`)
- Repo `harshp2008/mcp-gateway`, branch `gateway-permission-hook-on` (own worktree
  `~/.cache/mcpgw-wt/gateway-permission-hook-on`), base `origin/main` f748dd3, PR 48 head 2fbe5ec (already on top
  of `main`, no rebase needed)
- Before: gateway 0.7.6 on Main laptop, broker `0.1.6` (user unit `mcp-gateway-sudo`)

## Done / To do / Bugs (kept up to date during the run)

Done:
- Read the prior report (`state/gateway-permission-hook.report.md`), docs/PERMISSIONS.md, docs/RELEASING.md, the
  0.7.6 release record and its gate and rollout scripts (`~/.cache/mcpgw-wt/gate-076/`).

- VERSION 0.7.7 and docs/release-notes/0.7.7.md (db3459b); version lines in LIMITATIONS, RELEASING, UPDATES.
- Gate on db3459b (`~/.cache/mcpgw-wt/gate-077/gate.sh`, log `gate.log` beside it), 04:30 to 04:48 IST: see
  "Release gate" below. Bug 1 found and fixed (999d43e).
- Hub held (`update.auto=false`, `settings.json.pre-077` kept) at 04:55 IST. Backups:
  `~/mcp-gateway-backups/pre-0.7.7.tar.gz` (Main laptop: `~/.mcp-gateway` without versions/logs/go, the sudo helper,
  the user units, `~/.claude/settings.json`), `/root/mcpgw-backup-pre-0.7.7.tar.gz` (hub).
- Pushed to PR 48's branch.
- 04:34 IST, new from Duet (from Harsh): install 0.7.7 on his **tablet** (SM-X616B, adb `R52X708AEHK`), pair it for
  approvals, and run the real-device test there, not on the phone. Leave the phone and its setup as they are.

- Docs brought to the 0.7.7 state before the merge (e69e29c): PERMISSIONS, README, docs index, ROADMAP, ROOT-BROKER,
  SUDO, STATUS, records index.
- PR 48: CI `test` passed (8 min), marked ready, renamed "0.7.7: Claude Code permission prompts on the phone (off by
  default)", merged with a merge commit at 05:07 IST: `56cd604`. Tag `v0.7.7` = `56cd604` pushed; the release
  workflow started.
- The tablet was plugged in at about 05:00 IST: adb `R52X708AEHK`, app 0.7.3 (code 703900). It is already paired with
  Main laptop's sudo helper (SM-X616B, since 24 Dec, from its app's Tailscale address 100.65.153.68), whose Tailscale
  node was offline (app not running).
- 05:09 IST: `scripts/release.sh --publish-apk v0.7.7` started (in a 5 GB memory scope, Gradle download timeouts,
  log `gate-077/publish.log`), and the rollout watcher `mcpgw-rollout-077` (user unit; `gate-077/rollout.py`, the
  0.7.6 one with the versions changed; log `rollout.log`).

To do:
1. Publish finished, fresh download check.
2. Main laptop: hub and gateway update when quiet (180 s without a tool call), broker.
3. Tablet: install 0.7.7 (never uninstall or downgrade), pair for approvals.
4. `claude_permissions` on, hooks in `~/.claude/settings.json` and the queue's command (backups first).
5. One real-device test, on the tablet.
6. Old laptop (only if 5 passed).

Bugs:
1. **`tests/live_signin.py` stopped at its first step** (found by the gate, fixed in 999d43e, test only): since the
   CLI split (PR 42) the CLI loads `mcpgw_commands` from beside itself or from `MCPGW_HOME`, and the test copied only
   `bin/mcp-gateway`. `live_cimd.py` already copied the modules. Real installs are not affected: the installed CLI is a
   link into the release tree, which has `gateway/mcpgw_commands` (`live_versioning` 54/54 covers updates).
2. **`live_signin` 14/15, the known race** (bug 1 of the 0.7.6 record, fix in draft PR 45, not merged): "the same
   request succeeds after `connect open`" fails 3 of 3 as written; with PR 45's test change applied (not committed)
   15/15 three times.

## Release gate (head db3459b, then 999d43e for the live tests)

| Suite | Result |
|---|---|
| Go `go test -race -count=1 ./...`, 5 runs, then 1 verbose | all pass; 642 top-level pass (900 with subtests), 0 fail, 1 skip, 17 packages |
| `tests/unit_*.py` (22 files) | all exit 0, including `unit_permission_hook` 28/28, `unit_crash_login` 81/81, `unit_login_backend` 62 (1 skipped), `unit_setup_reboot` 11/11 (from a path without a space; bug 4 of the hook record) |
| `tests/unit_sudo_broker.sh`, `tests/unit_reboot_once_login.sh` | pass |
| `scripts/gen_cli_docs.py --check`, armv7 cross-build | pass |
| `tests/live_versioning.py` | 54/54 (223 s) |
| `tests/live_signin.py` | first stopped (bug 1); after the fix 14/15 x3, with PR 45 applied 15/15 x3 |
| `tests/live_cimd.py` (real HOME, read only, as in 0.7.6) | 40/40 |
| Android `testDebugUnitTest` | not rerun: `android/` is identical to 267b19e, which ran 301/301 at 03:50 IST (hook record). The release build compiles it again |
