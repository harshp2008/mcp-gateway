# Claude Code permission prompts on the phone

**Status (2026-12-31): released in 0.7.7 (PR 48), off until switched on per laptop.** Tested with scratch Claude Code
sessions against a scratch broker. The record of the build and the tests:
[experiments/2026-12-31_0235_permission-hook.md](experiments/2026-12-31_0235_permission-hook.md); the release, the
switch-on and the first real-device test: [experiments/2026-12-31_0428_permission-hook-on.md](experiments/2026-12-31_0428_permission-hook-on.md).

When Claude Code is about to ask "Do you want to proceed?", a hook sends the same question to the Gateway app on the
phone, through the sudo broker that already carries sudo approvals. **Allow** or **Deny** on the phone answers it.
Claude Code's own prompt shows on the laptop at the same time; whichever answer comes first counts.

Asked for by Harsh, 31 Dec 01:51 IST ("Yes, build it"), because a prompt nobody answers stalls a queue run.

## What the phone shows

A "Claude Code asks" notification and Home card (title "Claude Code on <computer>"), and, after **Review**, a screen
with:

- the tool ("May Claude Code use Bash?");
- every field of the tool's input, each in full and selectable: the command and Claude's description for Bash, the file
  and the text for Edit and Write, the address for WebFetch, the JSON of each field for an MCP tool, and any field the
  hook does not know by name under its own name. Hidden or direction-changing characters (such as U+202E) are shown as
  `\u202e`, as for sudo commands;
- the folder (`cwd`), and the session: the tmux session name when Claude Code runs in tmux, the first 8 characters
  of the session id, the agent (inside a subagent) and the permission mode;
- how long it still waits.

**Allow** works only once the end of the prompt has been on screen ("Scroll to read all before allowing").
Notifications and Home cards never allow in one tap: they offer **Review** and **Deny**. An Allow covers that one call;
nothing is saved, the next prompt asks again, and it can't be undone once Claude Code has gone ahead.

## What never happens

- **It never allows on its own.** If the broker is not running, the switch is off, no phone answers in time, the
  prompt is too long to show whole (over 20,000 characters), six prompts already wait, the broker is too old, or
  anything errors, the hook prints nothing and exits 0: Claude Code gets no decision from it and its own prompt
  stays. Only a tap on Allow on a paired phone allows.
- Bypass ("Don't ask me for"), a trusted chat and the remembered password play no part: a prompt always waits for a
  tap. The app never answers one with its bypass copy (the broker sends `needs_password: false`, and the app checks
  the kind as well).
- No password is asked for, read or kept. A password an app sends with an Allow is ignored.
- The hook never changes the tool's input (`updatedInput`) and never saves a rule (`updatedPermissions`).
- An older app (without this screen) is never shown a prompt: the broker sends prompts only to apps that ask for
  them (`/v1/pending?kinds=claude-permission`), so an old app cannot show one as a sudo request.

## How it fits together

| Piece | What it does |
| --- | --- |
| `gateway/permission_hook.py` | The Claude Code hook. On `PermissionRequest` it sends the tool, its input, the folder and the session to the broker's socket and waits (`MCPGW_PERMISSION_WAIT`, default 300 s, 10 to 3600). On `PostToolUse`, `PostToolUseFailure`, `Stop`, `StopFailure`, `Interrupt`, `UserPromptSubmit` and `SessionEnd` it tells the broker the prompt was settled on the laptop. |
| Sudo broker (`gateway/sudo_broker.py`) | A new request kind, `claude-permission`, on the owner-only socket. Builds what the phone shows, waits for a phone's answer, withdraws the prompt when the hook hangs up, the switch goes off or it was settled on the laptop. Runs nothing. |
| Gateway app | `ClaudePermissionActivity` (the screen), the notification, the Home card, history words. |

The hook's output, as the Claude Code docs define it (code.claude.com/docs/en/hooks.md, "PermissionRequest decision
control", checked 31 Dec 2026):

```json
{"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}
{"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "deny", "message": "Denied on the owner's phone (MCP gateway). ..."}}}
```

and nothing at all for "no decision".

**Answered on the laptop.** Claude Code 2.1.358 shows its own prompt while the hook waits and does not stop the hook
when you answer there. So the hook also runs on the events that follow a prompt: `PostToolUse` or
`PostToolUseFailure` takes that call's prompt off the phone; `Stop`, `StopFailure`, `Interrupt` (a "No" on the
laptop), `UserPromptSubmit` and `SessionEnd` take off the session's prompts. Measured: off the phone within 2 s.

**Outcomes in the computer's history:** `allowed` ("You allowed"), `denied`, `expired`, `withdrawn` (the hook went
away or the switch went off) and `settled` ("Answered on the computer"). The history keeps the one-line summary
("[Claude Code] Bash: rm -rf build"), not the whole input.

## Switching it on and off

**On** (per laptop, on 0.7.7 or later):

1. The laptop runs sudo helper 0.1.7 from 0.7.7 or later (`mcp-gateway update helper`; on a root-owned broker, run
   its installer again, docs/ROOT-BROKER.md) and the phone runs app 0.7.7 or later (menu, **Check for updates**).
2. At the laptop: `mcp-gateway-sudo features claude_permissions on` (off by default).
3. Give Claude Code the hooks. Either for every session, in `~/.claude/settings.json`, or only where wanted, with
   `claude --settings ~/.mcp-gateway/current/templates/claude-permission-hooks.json` (for example in the work queue's
   command line). The file is [templates/claude-permission-hooks.json](../templates/claude-permission-hooks.json):
   the `PermissionRequest` hook (timeout 330 s, a little over the hook's own 300 s wait) and the settle hooks (run in
   the background, `async`).

**Off**, any one of these:

- `mcp-gateway-sudo features claude_permissions off` at the laptop: at once; waiting prompts are withdrawn within 2 s
  and every later one gets no decision (Claude Code's own prompt). Or turn it off from the API (`POST /v1/features`;
  OFF needs no password).
- Remove the hooks from the settings file, or drop the `--settings` argument.
- `claude --settings '{"disableAllHooks": true}'` for one run (turns off every hook, his others too).

## Who may send a prompt (threat model)

Plainly: **only programs running as the owner on that laptop can put a Claude Code prompt on his phone, and only his
paired phones can answer one.** That is the same trust as the sudo broker's local socket (docs/SUDO.md), and it adds
rows to the threat model in [plans/safe-login.md](plans/safe-login.md) 6.2:

- The socket is mode 600 and checks the caller's uid; nothing new listens on the network. Answers come only from
  paired phones over the tailnet (token, tailnet address), as for sudo.
- A chat through the hub cannot send one: a request that comes from the gateway's own `sudo_mcp.py` is refused, and
  the gateway offers no tool for it.
- A program running as the owner can send a fake prompt. It gains nothing: an Allow only goes back to that program,
  which could already do anything he can; nothing runs as root and no password is involved. It cannot answer a
  prompt (that needs a phone's token) and it cannot make one look like a sudo request (the screen is chosen by the
  request's kind, not its text). It can take prompts off the phone with a settle message, which only means Claude
  Code's own prompt answers them.
- A sudo command cannot dress up as a Claude Code prompt: a command that starts with `[Claude Code` is refused, like
  the broker's other reserved names.
- A flood is capped: at most six prompts wait at once; more get no decision.
- Two phones: the first answer wins; the other is told the prompt is gone.

## Limits

- The terminal shows its prompt too; both stay until one is answered. This is Claude Code's behaviour (measured with
  2.1.358), not something the hook can change.
- In `claude -p` (no terminal), "no decision" means Claude Code denies the call, as it always does in `-p` without a
  permission host. The hook does not change that; it only adds a way to say yes.
- In auto mode the classifier decides most calls; the hook runs only for a call that would otherwise prompt.
- A prompt over 20,000 characters (a large Write) is never sent: answer it on the laptop.
- Claude Code's other choices ("Yes, and always allow ...", "switch to auto mode") are not offered on the phone.
- Not yet tried with his real phone: the tests used the broker's HTTP API with a test token, the way the app talks to
  it, and Robolectric for the screens.

## Tests

- `python3 -I tests/unit_permission_hook.py`: 28 tests. The real broker (`serve`, loopback, own folder) and the hook run
  as Claude Code runs it: allow, deny, timeout, a late answer, broker down, phone never polling, two at once, first
  phone wins, more than six, the hook killed, the switch turned off, bypass with a held password, a password sent with
  Allow, an older app, hidden characters, every field, MCP input, too long, a sudo command dressed up, junk input,
  odd broker answers, settle per call and per session, and the refusal of the gateway's own tool.
- Android: `ClaudePermissionTest`, 7 tests (JSON, rules, the screen, the Home card). Renders: [screenshots/claude-permissions/](screenshots/claude-permissions/).
- Scratch Claude Code sessions: the table in the record.
