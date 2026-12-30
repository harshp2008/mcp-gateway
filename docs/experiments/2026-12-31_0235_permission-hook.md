# Claude Code permission prompts on the phone (31 Dec)

- Date: 2026-12-31, start 02:35 IST, end 04:09 IST
- Asked for by: Harsh, 31 Dec 01:51 IST: "Yes, build it." (why Claude Code's permission prompts don't reach the
  gateway; queue runs use `--permission-mode auto`, and a prompt nobody answers stalls them). Work-queue item
  `gateway-permission-hook`, attempt 1.
- Laptop: Main laptop (hostname `harsh`, HP Laptop 15), Intel Core Ultra 7 155H (16 cores, 22 threads), 22 GiB RAM,
  Ubuntu 24.04.5 LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic
- Tools: Python 3.12.3, Claude Code 2.1.358, git 2.43.0
- Repo `harshp2008/mcp-gateway`, branch `gateway-permission-hook` (own worktree), base `origin/main` f748dd3
- Nothing live was touched: the broker in `~/.mcp-gateway`, the gateway, the hub and the phone app on his phone
  were not changed or restarted; every test used a scratch broker in a `/tmp/w11c-sandbox.*` folder.

## Done / To do / Bugs (kept up to date during the run)

Done:
- Read the hooks docs (code.claude.com/docs/en/hooks.md and permissions.md, fetched 31 Dec 02:40 IST), the threat
  model (docs/plans/safe-login.md 6), docs/SUDO.md, the broker's request and answer code, and how the app shows and
  auto-answers requests.
- Broker: new request kind `claude-permission` (commit 0644cd2), hook `gateway/permission_hook.py` and 25 tests
  (61a2cf7), withdrawal after a laptop answer and 3 more tests (12f6f20).
- Scratch Claude Code sessions (below): allow, deny, timeout, broker down, phone never answering, two at once, laptop
  Yes and No, auto mode.

- App: own screen, notification, Home card, history words (2bddcab, fix 2 below); `ClaudePermissionTest` 7/7.
- Docs: docs/PERMISSIONS.md, threat model rows, SECURITY/SUDO/REBOOT/ARCHITECTURE/README/indexes/STATUS/ROADMAP,
  `templates/claude-permission-hooks.json` (52b35c6).

- Full test runs (below), draft PR 48, report, tracker line, cleanup (scratch broker and tmux stopped, sandbox and worktree removed).

To do (later runs):
- After a release: try it with his real phone; then switch it on only where he says (NEEDS_HARSH).
- Bug 4 below (test paths with a space).

Bugs:
1. **Found by the scratch session test, fixed (12f6f20):** Claude Code 2.1.358 shows its own terminal prompt at once,
   while the hook is still waiting, and does not stop the hook when the owner answers there. The phone kept a stale
   prompt until the wait ran out. Fix: the same script also runs on `PostToolUse`/`PostToolUseFailure` (that call's
   prompt) and `Stop`/`StopFailure`/`Interrupt`/`UserPromptSubmit`/`SessionEnd` (the session's prompts).

2. **Found by reading the new screen, fixed:** the "end of the prompt was on screen" check could run before the button
   bar was laid out (its top still `Float.MAX_VALUE`) and enable Allow on a long prompt. Now both positions must be
   known first. `longPromptAllowsOnlyOnceTheEndWasOnScreen` checks it.
3. **Build environment, not code:** the Gradle cache on Main laptop was nearly empty (`modules-2` 22 MB), so the first
   build downloaded everything; one download hung on a dead socket for over 20 minutes with no progress. Stopped and
   rerun with `-Dorg.gradle.internal.http.socketTimeout=30000 -Dorg.gradle.internal.http.connectionTimeout=30000`:
   compiled in 10 min 50 s. Robolectric then failed every test with "Unsupported class file major version 69": the
   default JDK is 25; with `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64` (as earlier records do) all pass.

4. **Open, existing before this branch:** `tests/unit_login_backend.py` (25 of 62) and `tests/unit_setup_reboot.py`
   (3 of 11) fail when the checkout path has a space ("GITHUB PROJECTS"): the printed command quotes the path, and the
   tests' patterns expect none. The same branch passes both (62 with 1 skipped, and 11) from a folder without a space,
   and `origin/main` behaves the same. Not fixed here (outside this item).

## What the docs say (checked, not guessed)

- Input: `session_id`, `transcript_path`, `cwd`, `permission_mode`, `hook_event_name: "PermissionRequest"`,
  `tool_name`, `tool_input` (no `tool_use_id`), optional `permission_suggestions`, `mcp_server` for MCP tools,
  `agent_id`/`agent_type` inside subagents.
- Output: exit 0 with `{"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior":
  "allow"|"deny", ...}}}`. `updatedInput`/`updatedPermissions` only with allow, `message`/`interrupt` only with deny.
  Exit code 2 is not read as a decision on this event.
- A failure (crash, exit other than 0/2, timeout, bad JSON) is a non-blocking error unless `onFailure: "block"` is
  set, which on this event *denies*. So the hook must not set `onFailure`, and it prints nothing to give no decision.
- Default timeout for command hooks: 600 s. In auto mode an allow from a hook in a skill, command or subagent is
  ignored; a hook in a settings file is honoured.
- Not documented: whether the terminal prompt shows while the hook runs. Measured below: it does.

## Scratch session tests (Claude Code 2.1.358, model Haiku, scratch folder, scratch broker on 127.0.0.1:18791)

The broker was this branch's code started from the worktree with its own `MCPGW_HOME` in the sandbox (test mode, a
paired test token as the "phone", answered by a small script over the same HTTP API the app uses). The hooks were
given only with `--settings` on that command line.

| Case | How | Result |
| --- | --- | --- |
| Allow | `claude -p`, phone script taps Allow after 0.5 s | file created; phone saw tool, full command, Claude's description, folder, session id, tmux session; whole run 4.7 s |
| Deny | `claude -p`, phone taps Deny | file not created; `permission_denials` lists the call; Claude said REFUSED |
| Timeout | interactive, `MCPGW_PERMISSION_WAIT=25`, nobody answers | terminal prompt on screen from the start and still there after the 25 s; log `expired`; nothing ran |
| Phone Allow while the terminal prompt shows | interactive | the prompt closed, "Allowed by PermissionRequest hook", file created |
| Answered on the laptop (Yes) | interactive, before the fix | request stayed on the phone (bug 1) |
| Answered on the laptop (Yes), fixed | interactive | off the phone within 1.5 s, hook ended, log `settled` |
| Answered on the laptop (No), fixed | interactive | off the phone within 2 s (Claude Code fires `Interrupt`), log `settled`, nothing ran |
| Gateway down | interactive, scratch broker stopped | normal prompt, hook ended at once, nothing ran after Esc |
| Phone not reachable | broker up, nobody polls | same as timeout (unit test too) |
| Two prompts, one session | `-p`, two parallel Bash calls | Claude Code asks them one after the other; both allowed, both files |
| Two sessions at once | two `-p` runs in parallel | both waiting on the phone together, each got its own Allow |
| Auto mode | `-p --permission-mode auto` | the classifier allowed it: no prompt, the hook never ran (it only runs when a prompt would show) |

## Choices made (each with its undo)

| # | Choice | Why | Undo |
| --- | --- | --- | --- |
| 1 | The prompt travels as a new broker request kind, `claude-permission`, on the existing owner-only socket and the phone's existing `/v1/pending` and `/v1/answer` | "the same approval path sudo approvals use"; no new port, no new token | revert 0644cd2 |
| 2 | A tap is the only answer: no password, no chat grant, bypass and the held password never count | "it never auto-allows"; a sudo password has nothing to do with a Claude Code prompt | (by design) |
| 3 | Off by default, laptop switch `claude_permissions` (`mcp-gateway-sudo features claude_permissions on`) | a second gate besides the settings file; an instant off switch at the laptop | `features claude_permissions on`, or drop the entry from `FEATURES` |
| 4 | Prompts are shown only to apps that ask `?kinds=claude-permission` | an older app would draw one as "sudo on ..." with a one-tap Approve | drop `_seen_by` |
| 5 | Refused when it comes from the gateway's own `sudo_mcp.py` | a chat through the hub must not be able to raise "Claude Code asks" prompts | remove the `_gateway_tool` check in `LocalHandler` |
| 6 | Over 20,000 characters is never sent (no decision) instead of cut | "the phone shows exactly what is being asked"; a cut-off prompt must not be allowed | raise `PERMISSION_TEXT_MAX` |
| 7 | At most six prompts wait at once | a runaway program cannot flood the phone | `PERMISSION_MAX_PENDING` |
| 8 | Default wait 300 s, hook timeout 330 s in the template | long enough to reach for the phone; the hook always ends before Claude Code would kill it | `MCPGW_PERMISSION_WAIT`, template `timeout` |
| 9 | Settle hooks on PostToolUse, PostToolUseFailure, Stop, StopFailure, Interrupt, UserPromptSubmit, SessionEnd (bug 1) | Claude Code does not stop the hook when the laptop answers | remove those blocks from the template; revert 12f6f20 |
| 10 | No "Always allow" or "switch mode" on the phone; the hook never returns `updatedInput` or `updatedPermissions` | a phone tap should never change rules or what runs | (by design) |
| 11 | App: Allow only after the end of the prompt was on screen; notifications and Home cards offer Review and Deny, never one-tap Allow | the sudo screen only hints; a Claude prompt can be a whole file | drop `seenEnd` from the Allow button's `enabled` |
| 12 | Broker `VERSION` stays 0.1.7 (not released yet); apps find the feature by `/v1/info` `claude_permissions: true` | the release run picks the number | bump `VERSION` in the release |
| 13 | History keeps the one-line summary only | a Write's whole content does not belong in the log | log `fields` too |

Undo and redo (rule 15): an Allow lets Claude Code go ahead at once, which is in the past, so nothing can be undone;
the answer says so (`cannot_undo`) and the screen says it before the tap. Deny has nothing to undo either. No undo
step was added.

## Material 3 Expressive (rule 14)

Checked 31 Dec: the app is on Compose BOM 2026.12.00 = material3 1.5.0, the newest stable (1.6.0 is alpha03). The new
screen reuses the sudo screen's parts: `headlineMedium` computer name, `labelLarge` kind label, `surfaceContainerHighest`
card with `labelMedium` labels and monospace `bodyLarge` text, `LinearWavyProgressIndicator` for the wait, a fixed
bottom bar with `ButtonDefaults.shapes()` (shape morphing) at `MediumContainerHeight`, Deny as an `OutlinedButton` in
the error colour, Allow as the filled `Button` in the primary (his green) colour. Deviations:
- The kind label uses the **tertiary** role (sudo uses primary), M3's role for contrasting accents. In his green
  theme tertiary is also a green, so the renders look alike; the role is kept so a later theme can tell them apart.
- Deny is on the left, Allow on the right, in one row (the sudo screen stacks Deny under Approve). M3 dialogs put the
  confirming action last (end side); a two-button row matches that.
- Not checked on a device; renders only (Robolectric).

## NEEDS_HARSH

- Whether to switch it on, and where: his own sessions (`~/.claude/settings.json`), only the queue's sessions
  (`--settings` in the queue's command line), or neither. Steps in docs/PERMISSIONS.md "Switching it on and off".
- A real-phone test after the broker and app are released (the tests here used a scratch broker and Robolectric).

## Counts (31 Dec, Main laptop)

| Suite | Result |
| --- | --- |
| `tests/unit_permission_hook.py` (new) | 28 / 28, 55.7 s |
| `tests/unit_sudo_broker.sh` | 180 PASS, 0 FAIL |
| `tests/unit_reboot_once_login.sh` | 30 PASS |
| `tests/unit_crash_login.py` | 81 / 81 (one expected list of default features updated for the new switch) |
| Other `tests/unit_*.py` | apksig 12, app_install 40, appversion 14, backends 17, bootstrap 19, cli_help 8, connect_window 11, hardening 10, helper_update 33, lengths_undo 40, multidevice 27, proxy 11, reboot_block 10, remote_approver 9, setup 89, versioning OK, whoami_wiring 6, windows 14 (1 skipped): all pass |
| `tests/unit_login_backend.py`, `tests/unit_setup_reboot.py` | pass from a path without a space (62 with 1 skipped; 11); fail from the worktree's path with a space (bug 4, existing) |
| Android unit tests (Robolectric, JDK 21) | 301 / 301 in 27 classes, among them `ClaudePermissionTest` 7 / 7 |
| Scratch Claude Code sessions | 12 cases in the table above, plus the template with the hook file missing (fails closed: the call is denied in `-p`, nothing created) |

Builds: `:app:compileDebugUnitTestKotlin` 10 min 50 s (cold cache, one worker, 1.5 GB heap); the full app test run
1 min 24 s after that. Load while building: other queue runs in tmux (`wq-hotswap-trust-check`,
`wq-win11clip-small-bugs`, `wq-keepalive`), about 5 to 8 GB available. No timing or soak measurement was part of this
item.

## Revert

`git revert` the merge of the PR (or of each commit from 0644cd2 on). Nothing outside the repository was changed:
the hooks are in no settings file, the switch is on in no broker, no app was installed.
