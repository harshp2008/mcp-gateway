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

To do:
1. Gate, VERSION 0.7.7, release notes, mark PR 48 ready, merge, tag, `scripts/release.sh --publish-apk`, fresh
   download check.
2. Main laptop: hub and gateway update when quiet (180 s without a tool call), broker, phone app.
3. `claude_permissions` on, hooks in `~/.claude/settings.json` and the queue's command (backups first).
4. One real-phone test.
5. Old laptop (only if 4 passed).

Bugs:
- (none yet)
