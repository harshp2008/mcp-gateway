# Claude Code permission prompts on the phone (31 Dec)

- Date: 2026-12-31, start 02:35 IST (end: below)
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

To do:
- App screen (Gateway app shows a Claude Code prompt as its own kind). Docs. PR, report.

Bugs:
1. **Found by the scratch session test, fixed (12f6f20):** Claude Code 2.1.358 shows its own terminal prompt at once,
   while the hook is still waiting, and does not stop the hook when the owner answers there. The phone kept a stale
   prompt until the wait ran out. Fix: the same script also runs on `PostToolUse`/`PostToolUseFailure` (that call's
   prompt) and `Stop`/`StopFailure`/`Interrupt`/`UserPromptSubmit`/`SessionEnd` (the session's prompts).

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
