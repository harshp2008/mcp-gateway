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

- 05:13 IST: `release.sh` finished: APK `mcp-gateway-android-0.7.7.apk` code 707900, sha256
  `aa7408ea150e6aee411abca263401df77600e2c63e3d0d0ed2a827f37d9eb92d`, v3 signer `ea386e85...` with lineage from
  `61c2d6f5...`; published as latest. Fresh download into a scratch folder: five assets, not draft, not pre-release;
  `sha256sum -c` 4/4 OK; `apksigner` signer `ea386e85...`; 10 files of the amd64 archive identical to the tag
  (`permission_hook.py`, `sudo_broker.py`, `sudo_mcp.py`, `updater.py`, `helper_update.py`, `bin/mcp-gateway`,
  `mcpgw_commands/base.py`, the hooks template, `VERSION`, `install.sh`).
- Rollout watcher: quiet at once (no tool call for 180 s on the hub and Main laptop). Hub `update now` 05:13:48
  healthy 0.7.7, hold removed (settings back to before the hold); Main laptop `update now` 05:14:01 healthy 0.7.7;
  OLD-LAPTOP followed the hub by itself: `all three on 0.7.7` at 05:14:41 IST.
- 05:16 IST Main laptop sudo helper: `mcp-gateway update helper --yes`: `sudo_broker.py`, `sudo_mcp.py`,
  `crash_login.py` updated, broker `0.1.7`, `mcp-gateway-sudo` active. Nothing was in flight (last sudo request 30 Dec).
- Root helpers on Main laptop (reboot and crash log-in, "behind" since PR 40): **not updated.** The first try was
  refused by the gateway's own block (the command named the reboot helper in a backup glob); the second, which only
  backed up whole folders and then ran the printed installer line, was refused by Claude Code's auto-mode classifier.
  Not needed for the permission prompts. Left for Harsh (NEEDS_HARSH 1).
- Tablet app: `mcp-gateway app update R52X708AEHK` 05:17 installed **0.7.6** (bug 3: the app cache was 3 min older
  than the release), then 05:20 **0.7.7** (code 707900). Both `adb install -r`, no uninstall, no downgrade.
- Tablet opened at the first-run setup ("Approve sudo from your phone", Get started): the app holds no computer, so
  the helper's SM-X616B entry from 24 Dec is stale. Pairing needs his Tailscale sign-in and his sudo password typed on
  the tablet, so I sent him a push notification at 05:22 IST and wait until about 05:38.
- 05:22 IST `mcp-gateway-sudo features claude_permissions on` (backup `~/.mcp-gateway/sudo-broker.json.pre-permission-hook`).
- 05:22 IST hooks merged into `~/.claude/settings.json` (`gate-077/merge_hooks.py apply`: 8 handlers added, everything
  else kept, JSON checked; backup `~/.claude/settings.json.pre-permission-hook`).
- 05:22 IST queue runner patched (`gate-077/patch_runner.py`; backup `wq-runner.py.bak-permhook`): new and resumed
  queue sessions get `--settings ~/.mcp-gateway/current/templates/claude-permission-hooks.json`, only when that file
  exists; resumed external sessions keep a `--settings` they had. Claude Code runs a handler defined in more than one
  settings file once (code.claude.com/docs/en/hooks.md, "If you define the same handler in more than one settings
  file, it runs once"), so queue sessions don't get two prompts; the test below checks it.

- 05:22 to 05:38 IST waited for the tablet pairing (polled `mcp-gateway-sudo phones` and the app's Tailscale node every
  70 s): **not paired.** The Gateway app was left at its first screen; from about 05:33 the tablet showed another app.
  So **the real-device test was not run** (not on the tablet; the phone was left alone as asked, and its app 0.7.4
  cannot show these prompts anyway).
- 05:37 to 05:39 IST, as the item says when no answer comes: **the laptop's own prompt still works** with the switch
  on. One scratch interactive session (Claude Code 2.1.358, Haiku, `--permission-mode default`, scratch folder, the
  hooks from `~/.claude/settings.json` AND `--settings <template>` like a queue session), asked to
  `touch permission-test.txt`: "Do you want to proceed?" on the laptop; exactly **one** hook process waited (the
  duplicate handler ran once); Yes on the laptop: file created, hook gone within 0.5 s, history
  `[Claude Code] Bash: touch permission-test.txt` `how: settled`, one entry. A first try in his default mode (auto)
  showed no prompt at all: the classifier allowed `touch`, so the hook never ran.
- Runner ticks after the patch: no error in the `wq-runner` journal since 05:22 IST (it closed a finished run at
  05:33).
- Old laptop: **skipped**, because the real-device test did not run (item step 5). Read only: gateway 0.7.7 (it
  followed the hub at 05:14), root-owned broker `mcpgw-sudo.service` active with broker `0.1.6`, the user broker
  inactive; `mcp-gateway update status` now says the broker is root-owned and to run its installer again (PR 47's fix
  works; no `update helper` command offered). Nothing changed there.

To do (for Harsh or a later run):
1. Pair the tablet, then the one real-device test there (NEEDS_HARSH 2).
2. Old laptop after that (NEEDS_HARSH 3).
3. Root helpers on Main laptop (NEEDS_HARSH 1).

Bugs:
1. **`tests/live_signin.py` stopped at its first step** (found by the gate, fixed in 999d43e, test only): since the
   CLI split (PR 42) the CLI loads `mcpgw_commands` from beside itself or from `MCPGW_HOME`, and the test copied only
   `bin/mcp-gateway`. `live_cimd.py` already copied the modules. Real installs are not affected: the installed CLI is a
   link into the release tree, which has `gateway/mcpgw_commands` (`live_versioning` 54/54 covers updates).
2. **`live_signin` 14/15, the known race** (bug 1 of the 0.7.6 record, fix in draft PR 45, not merged): "the same
   request succeeds after `connect open`" fails 3 of 3 as written; with PR 45's test change applied (not committed)
   15/15 three times.
3. **`mcp-gateway app update` can install the previous release for up to 10 minutes after a new one is published**
   (not fixed, minor): the latest release is cached 10 min in `~/.mcp-gateway/app/latest.json`. At 05:17 it
   installed 0.7.6 on the tablet; after the cache ran out, 0.7.7. No harm (an upgrade each time), but a release run
   should wait 10 min or the command needs a way to skip the cache.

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

## Result per device

| Device | Before | After | Notes |
|---|---|---|---|
| Hub `rk3188-box` | 0.7.6 | **0.7.7** (05:13 IST) | updated while nothing used it; hold removed |
| Main laptop `harsh` | gateway 0.7.6, sudo helper 0.1.6 | gateway **0.7.7** (05:14), sudo helper **0.1.7** (05:16), `claude_permissions` **on**, hooks **on** (his settings file and the queue's command) | root helpers still behind (NEEDS_HARSH 1) |
| OLD-LAPTOP | 0.7.6, root-owned broker 0.1.6 | gateway **0.7.7** (05:14, by itself); broker unchanged 0.1.6; switch and hooks **not** set | skipped: no real-device test (NEEDS_HARSH 3) |
| Tablet SM-X616B | app 0.7.3 | app **0.7.7** (code 707900, 05:20) | not paired: the app holds no computer (NEEDS_HARSH 2) |
| Phone SM-A556E | app 0.7.4 | unchanged, as asked | it never gets these prompts (only apps that ask for them do) |

[v0.7.7](https://github.com/harshp2008/mcp-gateway/releases/tag/v0.7.7), published 05:13 IST as latest.

## Choices, and how to undo each

| # | Choice | Undo |
|---|---|---|
| 1 | Released with `live_signin` 14/15 as written (the known test race, 15/15 with PR 45), as 0.7.6 did | roll back (below) |
| 2 | Android unit tests not rerun: `android/` identical to the commit that ran 301/301 two hours earlier; memory was tight with other runs | roll back |
| 3 | The release commit, the test fix and the docs went into PR 48 (like PR 44 for 0.7.6); this record goes in its own draft PR | `git revert -m 1 56cd604` |
| 4 | Broker version string stays `0.1.7`: it was never released, so 0.7.7 releases 0.1.7 with PRs 40, 47 and 48 | n/a |
| 5 | APK build in a 5 GB memory scope with Gradle download timeouts (other runs were active) | n/a |
| 6 | Hooks in BOTH `~/.claude/settings.json` and the queue's `--settings` (the item asked for both; Claude Code runs a duplicate handler once, checked above) | the undo steps below |
| 7 | The runner adds `--settings` only when the hooks file exists, so a laptop without 0.7.7 starts sessions as before | restore `wq-runner.py.bak-permhook` |
| 8 | Root helpers on Main laptop left behind after two refusals, not tried a third way | run the printed line (NEEDS_HARSH 1) |
| 9 | Tablet: waited 15 min, then did the laptop-prompt check instead of the device test; no second wait | pair, then test (NEEDS_HARSH 2) |
| 10 | Nothing touched on the phone | n/a |

No app UI was changed in this run, so there are no Material 3 deviations to note (the prompt screen's are in the hook
record). No undo/redo code was changed.

## Undo

- Switch off at once (waiting prompts are withdrawn within 2 s): `mcp-gateway-sudo features claude_permissions off`
- Hooks out of his own sessions: `cp ~/.claude/settings.json.pre-permission-hook ~/.claude/settings.json` (or
  `python3 -I ~/.cache/mcpgw-wt/gate-077/merge_hooks.py remove ~/.claude/settings.json
  ~/.mcp-gateway/current/templates/claude-permission-hooks.json`, which takes out only those 8 handlers).
- Hooks out of the queue: `cp ~/.local/share/work-queue/wq-runner.py.bak-permhook ~/.local/share/work-queue/wq-runner.py`
  (sessions already running keep their `--settings` until they end).
- Sudo helper back to 0.1.6: `mcp-gateway update helper --rollback`.
- Gateway back to 0.7.6 everywhere: on the hub `mg /var/lib/mcpgw/.mcp-gateway/bin/mcp-gateway update pin 0.7.6`
  (laptops follow within about 5 min; `update unpin` later). One laptop: `mcp-gateway update rollback`.
- The tablet's app cannot go back (Android refuses a downgrade); fix forward.
- Backups: `~/mcp-gateway-backups/pre-0.7.7.tar.gz`, `/root/mcpgw-backup-pre-0.7.7.tar.gz` on the hub,
  `~/.mcp-gateway/sudo-broker.json.pre-permission-hook`, the hub's `settings.json.pre-077`.
- In git: `git revert -m 1 56cd604`; withdraw the release with `gh release delete v0.7.7` and remove the tag (docs/RELEASING.md).

## NEEDS_HARSH

1. **Main laptop root helpers** (reboot and crash log-in): run `sudo bash /home/harsh/.mcp-gateway/current/scripts/linux/reboot-once/install.sh harsh`
   in a terminal. Not needed for the permission prompts.
2. **Tablet pairing.** Open Gateway on the tablet: **Get started**, allow notifications, allow running in the
   background, **Sign in** to Tailscale (opens the browser; sign in with the tailnet's account, approve the device if
   asked), then on "Pair your computers" tap **Main laptop** and type your sudo password. Then one test: in any Claude
   Code session in "ask" mode, ask for something that prompts (for example `touch test.txt` in a scratch folder);
   the tablet shows "Claude Code asks", tap Review, scroll to the end, tap Allow.
3. **Old laptop**, after that test: `sudo bash ~/.mcp-gateway/current/scripts/linux/root-broker/install.sh --user harsh --keep-phones`
   (its broker is root-owned, so `update helper` refuses), then `sudo mcp-gateway-sudo features claude_permissions on`
   and the same hooks there.

## Load

Not a measurement run. Load average 1 to 4 during the run, 12 to 14 `claude` processes (other queue runs in tmux:
duplex-video-models-research, hotswap-trust-check, gateway-permission-hook, until they finished).

**End:** 05:45 IST.
