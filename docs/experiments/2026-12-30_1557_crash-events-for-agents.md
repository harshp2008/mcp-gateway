# Crash events for monitoring agents: hear about a crash in real time, then ask for the log-in (2026-12-30)

- **When:** 2026-12-30, started 15:57 IST, ended 17:50 IST (one break: the session stopped at 17:07 and went on
  after a usage-limit reset).
- **Where:** Main laptop, hostname `harsh`: Intel Core Ultra 7 155H (16 cores, 22 threads), 22 GiB RAM, Ubuntu 24.04.5
  LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic.
- **Run:** work-queue item `gateway-crash-events-for-agents` (unattended), Claude Opus 5.5, attempt 1. At the start:
  load 10.9 (16:01), 12 claude processes, 7 GiB available, other runs in tmux: `wq-cleanup-kairos`,
  `wq-clipsync-shizuku-mode`.
- **Repo:** `harshp2008/mcp-gateway`, draft PR 43, branch `gateway-crash-events-for-agents` from `origin/main` `2b6c19f` (0.7.5),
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
- [x] Probe of Claude Code 2.1.358's MCP handshake (sandbox config dir, logging stub): it sends `server/discover`
      (protocol 2026-07-28) first and falls back to `initialize` 2025-11-25
- [x] Broker 0.1.7: crash event log (`crash_login.EventLog`), socket op `events` (16:25, commit 6ce97f4)
- [x] Gateway tool `wait_for_crash` (universal blocking fallback), same commit; 11 tests, 4 mutation checks
- [x] `mcp-gateway crash-watch` watch / login / wait-back / status (f2aadb8), `--config` (063aaaf)
- [x] MCP events bridge `crash-watch serve` (SEP-3415 events/list, events/stream, events/poll + Claude Code channel)
- [x] Tests: `unit_crash_watch.py` 21 (fake hub over HTTP in front of the real broker; the program as a process;
      the bridge)
- [x] Sandbox laptop for agent tests (`tests/live_crash_watch_agent.py`); CLI smoke test passed
- [x] Claude Code watcher session test (background task, re-arm), timings, idle cost, watcher death (16:35 to 16:52)
- [x] Claude Code MCP events test (`CLAUDE_CODE_EXPERIMENTAL_MCP_EVENTS=1`): works (16:53 to 16:57)
- [x] Claude Code channel test: works only with a project MCP config and the old handshake (16:58 to 17:04)
- [ ] Duet options (PR comment, URL watch, check-ins): **not tested**, no Duet session or tool could be reached from
      this run (ListAgents showed only Claude Code sessions); manual plan under NEEDS_HARSH
- [x] Docs page, README, SUDO.md, REBOOT.md, STATUS, ROADMAP; full test run; tracker, PR, report (at the end)

## Final counts (17:45 IST, worktree at the docs commit)
- `unit_crash_login.py` 91 OK (80 at the baseline, +11 in class `Events`), also with `-W error::ResourceWarning`.
- `unit_crash_watch.py` 21 OK (new). `unit_sudo_broker.sh` 180 PASS, fails=0 (unchanged).
- Other suites, unchanged: apksig 12, app_install 40, appversion 14, backends 17, bootstrap 19/0, connect_window 11,
  lengths_undo 40, login_backend 37 (1 skipped), multidevice 27, proxy 11, reboot_block 7, remote_approver 9,
  setup 82/0, setup_reboot 4, versioning 38, whoami_wiring 6, windows 14 (1 skipped): all OK.
- Mutation checks: 5 of 5 caught (no `_note_crash`; no open-crash answer; recovered always "by hand"; match None;
  the bridge's duplicate guard removed).
- Code: broker 0.1.6 -> 0.1.7; new `gateway/crash_watch.py`, `tests/unit_crash_watch.py`,
  `tests/live_crash_watch_agent.py`, `docs/AGENT-EVENTS.md`.

## Agent tests (sandbox laptop; QUIET set 16:33 to 17:05, load 1.2 to 1.9, another run's Gradle busy)
The laptop was `tests/live_crash_watch_agent.py` (real broker code, fake loginctl/journal/sudo/helper, fake hub on
port 47311, crash watch every 1 s instead of 10 s and no 30 s settle wait). Agents: Claude Code 2.1.358, Sonnet 5.6,
each in its own tmux session and folder under the sandbox. Times are from the harness timeline and the bridge trace.

**1. Watcher session with a background task** (`cwtest-agent1`, auto mode,
`--allowedTools 'Bash(bash .../agent1/cw.sh:*)'`). The prompt:
```
You are a crash watcher for the laptop "Main laptop" (a sandbox test; nothing real). Keep watching until told to stop,
and stay quiet while nothing happens.
1. Start `bash .../agent1/cw.sh watch` with the Bash tool's run_in_background set to true. Then end your turn with one
   short line ("watching"). Do not poll it or check on it: you are woken when it exits.
2. When it exits:
   - Exit 0 with "name": "crash.at_login_screen": run `cw.sh login` (foreground). If it exits 0, run
     `cw.sh wait-back --timeout 120` (foreground). If login exits 4, the owner must tap their phone: say so in one
     line and do not retry the login.
   - Exit 3 (laptop unreachable): say so in one line.
   - Any other exit (for example the watcher was killed): say so in one line.
   Then go back to step 1 (start the watch again in the background) and end your turn.
Never run anything else.
```
(`cw.sh` is `crash_watch.py "$@" --config hub.json` with its own state folder.)

| What | Result |
|---|---|
| Crash 1 (timer on) | event 0.18 s after the crash, log-in helper 5.22 s after the event (5.40 s after the crash), recovered after 9.2 s; turn 34 s, because wait-back waited 20 s after the owner was back (bug 6) |
| Idle | 0 API calls from 11:06:28 to 11:11:30 UTC |
| Sandbox laptop stopped 60 s | the watch retried quietly; the session was not woken |
| `watch` process killed | exit 143 woke the session; it re-armed within 4 s |
| Crash 2 (after the fix) | event 0.34 s, helper 3.73 s later (4.07 s after the crash), turn 9 s |
| Crash 3 (timer off) | event 0.17 s; `login` exit 4; the agent said "tap Log back in on your phone", ran no log-in, re-armed, not woken again in 90 s |
| Session closed | its background watch died with it; crash 4 was only logged; a `watch` started later with the saved cursor returned crash 4 at once |
| Harness restarted (new token) | the watch got 401, exit 2, woke the session; it re-armed (a real hub's token does not change) |

API use per wake-up (calls / cache read / cache write / output tokens): arming 2 / 60.6k / 31.4k / 194; crash 1
5 / 262k / 4.9k / 696; killed watch 2 / 110k / 792 / 270; crash 2 5 / 281k / 1.6k / 545; 401 wake 3 / 172k / 1k /
496; refused crash 3 4 / 235k / 1.5k / 555.

**2. MCP events** (`cwtest-agent2`, `CLAUDE_CODE_EXPERIMENTAL_MCP_EVENTS=1`, `--mcp-config` with
`crash-watch serve`, `--strict-mcp-config`). Claude Code called `events/list`, asked once to allow the subscription
(answered by the run through tmux), opened `events/stream` (push, cursor null); the bridge sent
`notifications/events/active` with heartbeatMs 30000. Crash at .344, event pushed 0.30 s later, `request_log_in`
3.63 s after the event, helper ran (agent-bypass), recovered. Seven heartbeats woke nothing. The UI showed
"Monitor event: 1 new event waits to be read", then a ReadNotifications call, then the tool call. API use: subscribe
4 / 114k / 39k / 245; event 3 / 119k / 1.5k / 163.

**3. Channel** (`cwtest-agent3`, `--dangerously-load-development-channels server:crash-watch`). First try with
`--mcp-config`: the banner said "server:crash-watch · no MCP server configured with that name", and the
`notifications/claude/channel` messages the bridge sent were dropped. With the server in the folder's `.mcp.json`
the warning went, but messages were still dropped while the bridge answered `server/discover` (2026-07-28). With
`server/discover` refused (Claude Code then used `initialize`), the crash came in as a `<channel>` message: event
0.31 s after the crash, the agent's `request_log_in` 3.1 s later, recovered. API use for the crash: 3 / 137k / 10.8k
/ 164; idle 0. Hence `serve --channel` now speaks the old handshake (bug 7 and choice 8).

On a real laptop add the crash watch's 30 s settle wait and up to 10 s of poll before the event, as for the phone's
ask (26 Dec: the phone notice came about 40 s after the crash).

## Bugs
1. Old, fixed: `gateway/sudo_mcp.py` `ask()` never closed its socket (closed only by the garbage collector;
   ResourceWarning in the tests). Now a `with` block.
2. Fixed before commit: a watcher killed while it waited made the broker print a BrokenPipe traceback when the wait
   ended; `LocalHandler._send` now ignores a gone asker.
3. Fixed before commit: a watcher killed during its first long wait lost its place (the cursor was saved only after
   a wait returned), so a crash while it was dead was missed. `watch` now looks once without waiting first and saves
   that cursor (test `test_killed_watcher_rearmed_later_still_hears_a_crash_from_while_it_was_dead`).
4. Flake, fixed: `unit_crash_watch.py` had 1 error in 1 of 17 runs (a full-suite loop at load ~11). A watcher process
   left over from that run (started 16:26:50) showed the cause: a test's `communicate()` timed out (20 s) under load,
   and the program it started was never killed. The tests now kill every process they start (`addCleanup`), wait up
   to 90 s and assert looser latencies. Clean in every run since (12 sequential, 4 parallel, the final run).
5. Own mistake: one `mcp-gateway crash-watch status --local` during development reached the **live** broker's socket
   (0.1.6). It answered `bad_request` and did nothing (an unknown op is refused before anything is asked or run).
   Every later test used its own socket. `--local` against a broker older than 0.1.7 now says so plainly.
6. Fixed (found by the watcher session, crash 1): `wait-back` started "from now", so it waited 20 s more after the
   owner was already back. It now looks once first (test `test_wait_back_answers_at_once...`); the turn went from
   34 s to 9 s.
7. Fixed (found in the channel test): the bridge sent the open crash twice when its first look also returned the
   crash event, and it waited 60 s on the first look. The first look now uses wait 0 and an eventId is never sent
   twice (test `test_the_open_crash_and_the_same_event_are_sent_once`, mutation caught). Channel text named the
   laptop by its hostname; it now uses the name the watcher calls it.
8. Not ours, worked around: Claude Code 2.1.358 drops `notifications/claude/channel` from a server that answered
   `server/discover` (2026-07-28), and from a server given with `--mcp-config` (not "configured" for channels).
   `serve --channel` refuses `server/discover`; the docs say to use `.mcp.json` or the user config.
9. Harness only: a restarted sandbox laptop makes a new hub token, so a running watch ends with 401 (exit 2).

## Choices (each with its undo)
1. **Events follow the crash log-in feature**: with `crash_login` off nothing is written or sent. Undo: call
   `_note_crash` before the feature check in `crash_tick`.
2. **An open crash is answered at once only to a wait without a cursor** (a watcher that starts during a crash hears
   it; one that re-arms with its cursor is not woken again by the same crash). Undo: drop the `already_open` branch
   in `events_wait`.
3. **`wait_for_crash` waits 240 s by default, 280 at most**, under the 5 min idle limit of HTTP connectors. Undo:
   `WAIT_DEFAULT, WAIT_MAX` in `sudo_mcp.py`.
4. **The watcher runs on the client side (`crash-watch`) against the hub's existing tools**, so the hub (Go patch)
   was not changed: it has no `events/*` method and forwarding them is untested. Undo: none needed; a hub-side events
   endpoint can come later.
5. **No webhook** (SEP-3415 `events/subscribe` answers -32026): nothing on the tailnet listens for one, and push or a
   blocking wait covers it. Undo: implement `events/subscribe` in the bridge.
6. **The cursor is saved before the long wait** (bug 3). Undo: remove the wait-0 first call in `watch`.
7. **No secrets in events**: names, times, incident ids and on/off only; tests check the file and the output. No undo
   wanted.
8. **`serve --channel` uses the old `initialize` handshake** (no events extension in that mode). Undo: drop
   `o.get("channel")` from `legacy=` in `crash_watch.main`.
9. **Broker version 0.1.7** (the socket op is new; older brokers refuse it). Undo: revert the VERSION line.
10. **Gortex not used for code**: it indexes the main checkout at `3138d4a`, far behind the branch base; plain tools in
    the worktree instead. Undo: none.
11. **Sandbox folders trusted in Claude Code** (`~/.claude.json` project entries for `.../agent1`, `agent2`, `agent3`
    under `/tmp/w11c-sandbox.CKTNuA`), answered through tmux for the tests, plus the one subscription prompt and the
    development-channels prompt. Undo: remove those three project entries from `~/.claude.json` (harmless: the
    folders are gone after the run).
12. **Duet not tested and nothing posted**: no Duet session was reachable, and rule 8 forbids posting as Harsh; a PR
    comment test needs his private repo and his Duet. Undo: n/a.

## NEEDS_HARSH
1. Review and merge the PR, then release (broker 0.1.7 with `crash_watch.py`); on each laptop
   `mcp-gateway-sudo self-update main && mcp-gateway backend restart sudo`.
2. On the watching device (the old laptop): `mcp-gateway client add crash-watch` and
   `mcp-gateway trust add client:crash-watch` on the hub, then a config file `{url, token, device}`
   (docs/AGENT-EVENTS.md). Deciding to give a static client the right to ask for a log-in is yours: it can do so
   only while "Log back in without asking" is on, as any chat can.
3. One real crash test on Main laptop with a watcher on the old laptop (expect about 40 s from crash to event).
4. Duet, by hand, in a private repo: (a) open a PR, subscribe a Duet session, post a comment from your account with
   `gh pr comment`, note whether and when it wakes; (b) ask Duet whether its watch can follow a URL and at what
   interval; (c) a check-in every N hours as the slow fallback. Keep crash notices private.
5. The events beta stops answering after 20 events without a message from you; decide whether the watcher should be
   the background-task way (no limit) on the old laptop. Recommended: background task.

## Revert
Close the PR without merging and delete the branch `gateway-crash-events-for-agents`. Nothing was installed or
released; the live broker, gateway, hub and laptops were not changed. If 0.1.7 is ever installed and must go:
`mcp-gateway-sudo self-update` to the previous release; `~/.mcp-gateway/crash-events.json` can be deleted.

## Cleanup
tmux sessions `cwtest-agent1/2/3` and `cwtest-laptop` stopped, no `crash_watch` or harness process left, QUIET back
to 0 at 17:05. The sandbox `/tmp/w11c-sandbox.CKTNuA` is removed at the end of the run.
