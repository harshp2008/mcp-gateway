# Crash events for monitoring agents

A laptop that crashes to the login screen can come back without anyone at it: the crash log-in (docs/REBOOT.md)
logs it back in after the owner's tap on the phone, or, while "Log back in without asking" runs, when an AI agent
asks. This page is about the step before that: **how a monitoring agent hears about the crash when it happens**, so
it can ask (Harsh, 26 Dec 2026 13:53 IST: monitoring agents "are able to have a notification or some kind of status
update such that the crash happens, so that they can ask a command to restart the laptop or log back in").

Since sudo broker 0.1.7 (on branch `gateway-crash-events-for-agents`, not released yet). Experimental: tested in a
sandbox and with real Claude Code sessions against a sandbox laptop, not yet against a real crash (record
`docs/experiments/2026-12-30_1557_crash-events-for-agents.md`).

## The short version

| You run | How it hears | Wakes | Idle cost | Status |
|---|---|---|---|---|
| **Claude Code, a watcher session** (any device of the tailnet) | `mcp-gateway crash-watch watch` as a **background task**; Claude Code wakes the session when it exits | about 0.3 s after the laptop's crash watch sees the crash | **none** (no turns while it waits) | **Recommended** (no beta needed). Tested with Claude Code 2.1.358 against the sandbox laptop |
| Claude Code with **MCP events** (`CLAUDE_CODE_EXPERIMENTAL_MCP_EVENTS=1`, beta) | `mcp-gateway crash-watch serve` as a stdio MCP server; Claude subscribes to `crash.at_login_screen` (push) | about 0.3 s after the crash watch sees it | none while waiting (heartbeats wake nothing) | **Works** with Claude Code 2.1.358 (beta; interactive sessions only) |
| Claude Code with a **channel** (research preview) | `crash-watch serve --channel` | about 0.3 s after | none while waiting | **Works** with `--dangerously-load-development-channels` and a project or user MCP config |
| **Any MCP client** (claude.ai, Desktop, Gemini, Grok's remote MCP, Duet) | the tool `wait_for_crash` through the hub, called in a loop | when the call returns | one tool call per 4 min of waiting | Universal fallback; costs a turn per return |
| **Claude Duet** | scheduled check-ins (every few hours) calling `wait_for_crash` with timeout 0 | at the next check-in | one check-in | Slow fallback; nothing faster is documented (below) |

Nothing here logs anything in by itself. Hearing about a crash gives an agent no new power: it still calls
`log_back_in_after_crash`, whose rules decide (the owner's tap on the phone, or "Log back in without asking" while
its timer runs; docs/REBOOT.md).

## What the laptop says

The laptop's sudo broker writes what its crash watch sees to `~/.mcp-gateway/crash-events.json` (the last 200
events). Each event has the MCP events extension's shape (SEP-3415): `eventId`, `name`, `timestamp` (ISO 8601),
`data`, `cursor`.

| Event | When | `data` |
|---|---|---|
| `laptop.started` | the broker started (the laptop booted, or the broker was restarted or updated) | `boot`, `previous_boot_unclean`, `broker_version` |
| `crash.at_login_screen` | the laptop is at the login screen after a crash the broker detected: a GNOME/KDE shell or session crash in this boot, or an unclean previous boot; after 30 s at the login screen (the same rule as the phone's ask) | `incident`, `kind` (`session` or `boot`), `crash_at`, `text`, `without_asking` |
| `crash.log_in_started` / `crash.log_in_failed` | the crash log-in helper ran (after the phone's yes, or an agent's ask with the timer on) | `incident`, `mode`, `by` (`the owner's phone` or `an agent`), `exit_code` when it failed |
| `crash.recovered` | the owner is in a graphical session again after the crash (not the dying session in the first 30 s) | `incident`, `how` (`crash log-in` or `by hand`), `seconds_since_crash` |

Every event has `laptop` (the laptop's name). **Events carry no secrets**: no password, token, chat tag, command or
journal line beyond the short crash text. Events come only from the crash watch, so they follow its switch: with
`crash_login` off (the default), nothing is detected and nothing is sent.

A cursor is `<log id>.<number>`. An agent passes the last one back to hear only newer events. If the log file was
lost, an old cursor is reported as a gap (`truncated`), never mistaken for a place in the new log.

## The tool `wait_for_crash` (universal fallback)

On each laptop, beside `log_back_in_after_crash` (through the hub: `sudo_wait_for_crash` with `device`).

```
wait_for_crash {"timeout": 240, "cursor": "...", "all_events": false}
```

- Blocks up to `timeout` seconds (0 to 280, default 240: under the hub's 6-minute call floor and Claude Code's 5-minute
  idle limit for HTTP servers), then returns "no crash" with a cursor.
- Returns at once when the laptop is at the login screen after a crash: **without a cursor**, an open crash answers
  at once (a watcher that starts during a crash hears about it); **with the cursor**, only a new event counts, so an
  agent that re-arms after a refused log-in is not woken again by the same crash.
- `all_events: true` returns on any event (broker started, log-in started or failed, owner back).
- The answer is a sentence for the agent and a last line of JSON (`crashed`, `events`, `cursor`, `truncated`,
  `state`: logged in or not, the open crash, whether "Log back in without asking" is on).
- When the laptop itself is down (kernel crash, power cut) the hub answers "Device ... is offline": wait and call
  again. After the laptop boots, the broker sees the unclean previous boot and reports it as `crash.at_login_screen`
  with `kind: boot`.

## `mcp-gateway crash-watch` (a watcher on another device)

A crash can kill the agents on the crashed laptop (and a kernel crash kills everything there), so the watcher should
run somewhere else: the other laptop, or any machine with Python on the tailnet. It talks to the **hub's** MCP
endpoint as a static client, exactly as a chat does, so the hub's rules (session gate, trust) apply.

Setup, once, on the hub:
```
mcp-gateway client add crash-watch          # a static client token, subject client:crash-watch
mcp-gateway trust add client:crash-watch    # so its sessions need no popup (or approve the first popup)
mcp-gateway client token crash-watch        # copy it into the watcher's config file (never on screen in a chat)
```
On the watcher's device, a file only it can read (`chmod 600`):
```json
{"url": "https://<hub>.<tailnet>.ts.net:8766", "token": "<the token>", "device": "Main laptop"}
```
Commands:
```
mcp-gateway crash-watch watch --config FILE [--events all] [--offline-after S] [--fresh]
mcp-gateway crash-watch login --config FILE       # asks the laptop (log_back_in_after_crash); its rules decide
mcp-gateway crash-watch wait-back --config FILE [--timeout S]
mcp-gateway crash-watch status --config FILE
mcp-gateway crash-watch serve --config FILE [--channel] [--offline-after S]
```
(`--hub URL --device NAME` with `MCPGW_CRASH_WATCH_TOKEN` or `--token-file` work instead of `--config`.)

- `watch` blocks until an event and prints **one JSON line**: `name`, `laptop`, `event`, `cursor`, `state`, `next`.
  Exit codes: 0 an event, 3 the laptop stayed unreachable for `--offline-after` seconds (off unless given), 2 setup
  (wrong token, URL, device, or a laptop with a broker older than 0.1.7).
- It keeps its cursor in `~/.cache/mcpgw-crash-watch/<device>.json`, saved **before** it starts waiting, so a watch
  that is killed and started again still hears a crash that happened while it was dead. `--fresh` ignores it.
- While the laptop or hub is unreachable it retries with backoff (2 s to 30 s) and says nothing, unless
  `--offline-after` is given.
- `login` exits 0 logged in, 4 needs the owner's tap (the timer is off, he said Not now, or the ask did not come
  through the gateway), 1 refused or failed. `wait-back` exits 0 once the owner is logged in, 5 on time-out.

## Claude Code: a watcher session that never ends

Harsh, 26 Dec 14:01 IST: "an indefinite task that goes till infinity... completed only when a crash is detected.
Then once the crash has been fixed... the same task is automatically restarted. Is that possible for Claude Code?"
**Yes**, with a background task:

1. On the watcher's device, start an interactive Claude Code session (in tmux so it survives the terminal) and tell
   it, in one prompt: start `mcp-gateway crash-watch watch --config FILE` with the Bash tool's `run_in_background`;
   end the turn. When it exits with `crash.at_login_screen`: run `crash-watch login`; if it logged in, `crash-watch
   wait-back`; if it needs the owner's tap, say so once and do not retry. Then start the watch again.
2. Claude Code wakes the session when the background task exits (it notifies the session; no polling), so the
   session takes no turns while it waits.

The prompt used in the test is in the record. Measured: see "Measurements" below. The session must be allowed to run
the watch command without asking (`--allowedTools 'Bash(mcp-gateway crash-watch:*)'` or the user's auto mode), or
it stops at a permission prompt when it wakes.

What if the watcher dies:
- **The `watch` process dies** (killed, out of memory): the background task ends with a non-zero exit, which also
  wakes the session; it starts the watch again, and the saved cursor makes it catch a crash from the gap.
- **The Claude Code session dies** (closed, the device restarts, the usage limit): nothing starts the watch again,
  and nobody hears the next crash until the session is started again. The phone's own ask (the crash watch asks the
  phone after 30 s) does not depend on any watcher, so the owner still gets the notification.
- **The hub dies**: the watch retries until the hub is back. The laptop's crash watch and the phone's ask keep
  working without the hub (the phone talks to the laptop directly over the tailnet).

## Measurements (30 Dec 2026, sandbox laptop, Claude Code 2.1.358, Sonnet 5.6)

The laptop was the sandbox in `tests/live_crash_watch_agent.py` (the real broker code with fake loginctl, journal,
sudo and log-in helper, behind a fake hub over HTTP); its crash watch looked every **1 s**. On a real laptop the
watch looks every 10 s and waits 30 s at the login screen before it counts a crash (as for the phone's ask), so add
**30 to 40 s** before the event. Load during the runs: 1.2 to 1.4, another run's Gradle busy (two Java processes).

| Way | Crash -> event | Event -> the agent's log-in ask | Crash -> log-in | API calls per crash | Idle |
|---|---|---|---|---|---|
| Background task (`watch` + `login` + `wait-back`), crash 1 | 0.18 s | 5.2 s | 5.4 s | 5 | 0 calls in 5 min |
| Background task, crash 2 (after the wait-back fix) | 0.34 s | 3.7 s | 4.1 s | 5 | 0 calls in 2 min |
| Background task, timer off (refused, "tap your phone") | 0.17 s | (refused, no log-in) | - | 4 | 0 calls in 90 s after it |
| MCP events (push) | 0.30 s | 3.6 s | 3.9 s | 3 | 0 calls in 2.5 min (5 heartbeats) |
| Channel (legacy handshake) | 0.31 s | 3.1 s | 3.4 s | 3 | 0 calls |

- Each wake-up reads the session's cached context (about 50 to 60 thousand tokens from the cache, a few hundred new)
  and writes 150 to 700 output tokens. Arming the watcher once: 2 calls, about 31 thousand tokens written to the
  cache.
- **Watcher dies:** the killed `watch` process (exit 143) woke the session, which started it again within 4 s. When the
  Claude Code session was closed, its background watch ended with it, and the next crash was only logged; a `watch`
  started afterwards caught that crash at once from its saved cursor.
- **Hub or laptop away:** with the sandbox laptop stopped for 60 s, the watch retried quietly and did not wake the
  session. A changed token (each sandbox restart makes a new one) ends the watch with exit 2, which woke the session.
- **Refused log-in:** with the timer off, `login` exited 4; the agent told the owner to tap the phone, re-armed, and
  was not woken again by the same crash.

## MCP events (SEP-3415) and Claude Code channels

`mcp-gateway crash-watch serve` is a stdio MCP server for the watcher's own Claude Code. It runs the same watch, and
offers the result three ways:
- **MCP events extension** (`io.modelcontextprotocol/events`, protocol 2026-07-28): `server/discover` declares it;
  `events/list` offers `crash.at_login_screen` and `laptop.changed` (everything else, including
  `laptop.unreachable`/`laptop.reachable` seen from the watcher's device); `events/stream` (push: `notifications/events/active`,
  `.../event`, `.../heartbeat`, ends on `notifications/cancelled`) and `events/poll` with cursors. Webhook delivery
  (`events/subscribe`) is not offered: the watcher's device has no public HTTPS address, and a webhook would need one.
- **Claude Code channel** (with `--channel`): each event is also sent as `notifications/claude/channel`, which
  Claude Code shows as a `<channel>` message in the session.
- Two tools: `crash_watch_status` and `request_log_in` (the laptop's `log_back_in_after_crash` through the hub).

Add it to the watcher's Claude Code (user scope, so a cloned repository cannot add it):
```
claude mcp add -s user crash-watch -- mcp-gateway crash-watch serve --config FILE
CLAUDE_CODE_EXPERIMENTAL_MCP_EVENTS=1 claude          # then: "subscribe to crash.at_login_screen"
claude --dangerously-load-development-channels server:crash-watch   # the channel variant (research preview)
```
Found in the tests (Claude Code 2.1.358):
- With the events beta on, Claude Code calls `events/list`, asks the user once to allow the subscription ("When an
  event arrives, Claude can act with your current permissions"), then opens `events/stream` (push). The event wakes
  the idle session as a task notification; heartbeats do not. The docs add that it stops answering events after 20
  responses without a message from the user, so a watcher that sees many crashes needs a message now and then.
- A **channel** only works when the server is in a project (`.mcp.json`) or user MCP config: with `--mcp-config` the
  `server:` name was "not configured" and its messages were dropped. And it only works with the **old `initialize`
  handshake**: a server that answers `server/discover` (2026-07-28) had its `notifications/claude/channel` messages
  dropped silently. So `serve --channel` refuses `server/discover` (Claude Code then uses `initialize`), and in that
  mode there is no events extension. Use `serve` (events) or `serve --channel`, not both in one server.
Why a bridge and not the hub itself: Claude Code's events beta does not work with claude.ai connectors (which is how
the gateway is usually connected), and the hub's MCP endpoint is the patched Go proxy, whose patch has no `events/*`
method (it was not tried whether upstream mcpproxy forwards unknown methods). The bridge needs no change to the hub.

## Claude Duet, Grok and others

- **Claude Duet** (Anthropic's proactive agent, out of preview since 10 Dec 2026): its documented triggers are the
  morning brief, check-ins "every few hours", and routines on a schedule; the help center documents no webhook, no
  page watch and no GitHub pull-request subscription for Duet, and no MCP events. So the only documented way for Duet
  is a check-in or routine that calls `wait_for_crash` with `timeout: 0` (one look). Latency: hours. The two faster
  ideas in the item (a comment on a private pull request, a page watch) could not be tested in this run: see the
  record's NEEDS_HARSH.
- **Grok**: xAI documents remote MCP tools in its API (native SDK, Responses API, Voice Agent API) and scheduled
  Automations in the Grok app (16 Jul 2026, email triggers with SuperGrok). Nothing documents an Automation calling a
  remote MCP server or receiving MCP notifications. An API agent can call `wait_for_crash` in a loop. Not tested.
- **Any other MCP client**: `wait_for_crash` in a loop. Each return is a turn, so this costs usage while nothing
  happens (one turn per 4 minutes).

## Research (30 Dec 2026)

Marked **verified** when this run saw it itself, otherwise from the cited page.

1. **SEP-3415, MCP Events.** Exists: Final as a SEP, the extension `io.modelcontextprotocol/events` is Beta, for
   protocol 2026-07-28 and later. Methods `events/list`, `events/poll`, `events/stream`, `events/subscribe` (webhook,
   Standard Webhooks HMAC), `events/unsubscribe`; event fields `eventId`, `name`, `timestamp`, `data`, `cursor`
   ([SEP-3415](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/seps/3415-events-extension.md),
   [overview](https://modelcontextprotocol.io/extensions/events/overview)).
2. **Claude Code's events beta.** `CLAUDE_CODE_EXPERIMENTAL_MCP_EVENTS=1`, Claude Code 2.1.345 or later, public beta;
   needs a Pro/Max/Ultra sign-in, an interactive terminal session with Code Mode off, an HTTP or stdio server on
   2026-07-28; claude.ai connectors not supported yet; Claude cannot subscribe in `bypassPermissions` and `dontAsk`;
   it stops responding to events after 20 responses without a message from the user
   ([Claude Code MCP docs](https://code.claude.com/docs/en/mcp); read through a summary, so the details are from the
   docs' text as summarized, not verbatim). **Verified:** Claude Code 2.1.358 on Main laptop sends `server/discover`
   with protocol 2026-07-28 first and falls back to `initialize` 2025-11-25 when a server does not answer it.
3. **Claude Code channels.** An MCP server declaring `experimental["claude/channel"]` sends
   `notifications/claude/channel` (`content`, `meta`) into a running session; stdio only; research preview; custom
   servers need `--dangerously-load-development-channels`, which is ignored with `-p`; events only arrive while the
   session is open ([channels](https://code.claude.com/docs/en/channels),
   [reference](https://code.claude.com/docs/en/channels-reference)).
4. **Plain fallbacks.** A blocking tool works with every MCP client; Claude Code's limits for a call: about 28 hours
   overall, and an idle limit of 5 minutes on HTTP and claude.ai connectors (30 minutes on stdio) without a response
   or progress ([MCP docs](https://code.claude.com/docs/en/mcp)), hence 240 s. **MCP resource subscriptions**
   (`resources/subscribe`, `notifications/resources/updated`) exist in the base protocol, but nothing documents a
   client that wakes an idle agent on them; not used. **Webhooks** need a public HTTPS receiver; not used. **Claude
   Code hooks** run on the session's own events (tool calls, stop, notifications), not on outside events, so they
   cannot wake an idle session; not used. **Background tasks**: Claude Code wakes the session when a background Bash
   task exits (**verified** in this run). **Verified** too: the events beta (push) and a channel (legacy handshake
   only) with Claude Code 2.1.358.
5. **Claude Duet.** Morning brief, check-ins "every few hours", routines; background work counts toward the weekly
   limit, not the 5-hour one; custom connectors are documented for Claude, Cowork and Desktop, and directory
   connectors "also work in Claude Duet, although some have limited features"
   ([get started with Duet](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet),
   [connectors](https://support.claude.com/en/articles/11176164), [product page](https://claude.com/product/claude-duet)).
   Nothing found on pull-request subscriptions, page watches, webhooks or MCP events for Duet (unverified either
   way).
6. **Grok.** Remote MCP in the xAI API ([docs](https://docs.x.ai/developers/tools/remote-mcp)); Automations with
   schedules and email triggers ([xAI news](https://x.ai/news/grok-automations)); "Grok Bot" webhook routines only
   from third-party pages (unverified).
