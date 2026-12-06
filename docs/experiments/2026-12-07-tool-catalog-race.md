# 2026-12-07 Tool catalog race (live_hubweb flake: "LAPTOP-2 has no tool called probe_where")

- Run: CC-mcpgw-tool-catalog-race, Sonnet 5.5, medium effort. Branch `fix/tool-catalog-race`, cut from `fix/session-code-expiry` (PR #5 was still open, not merged).
- Revert point: tag `pre-catalog-race-fix` (= fix/session-code-expiry 55448a4). Box rollback: `previous` -> `versions/0.1.1-sessioncodes-20261206T144907Z` (set `current` back to it and restart `mcp-gateway.service` as user mcpgw). State backup: `backups/pre-catalogfix-20261206T194459Z`.
- Deployed to the box as `versions/0.1.1-catalogfix-20261206T194459Z` (only `bin/mcpproxyd` differs, armv7, sha256 72cc0aa80146...). Laptops NOT updated (no release cut): they keep the old node code, which only lacks the new "incomplete" mark; the hub-side fix works with them.

## Was "laptop-2" real?
No. In live_hubweb `laptop-2` is a node gateway in a throwaway home under `/tmp/w11c-sandbox.*`, on loopback port 18797, paired with a test hub (18795). No real computer was touched. The only real machine used: Main laptop, for the final live check on the box hub (devices_use, devices_probe hostname, gateway_status; nothing written or run).

## How the hub treats a connecting laptop (before)
- Online = the hub's health probe/heartbeat of the node's `/healthz` succeeds. Then `markUp` starts `refreshCatalog` in the background: a short session to the node, `initialize`, `tools/list`, stored with `storeCatalog` (memory + `catalogs/<name>.json`, which is loaded again at hub start).
- A chat's call goes to `route()`. If a cached catalog exists and lacks the tool, the call is refused for good: `Nothing ran: <LAPTOP> has no tool called "x"`. If NO catalog is cached the call is forwarded. So a cached but PARTIAL catalog was worse than none.
- A node lists only its backends that are up in its own session (a backend still starting, or down, is silently left out). Any non-nil list was stored as the truth, replacing a good one, and was written to disk. The hub restart case: the saved partial catalog is loaded again at the next start.
- Reconnect while a chat is open: the node/hub restart makes the hub re-read the catalog at the moment the node's backends may not be up, with the same effect.

## Reproduction (deterministic)
`TestMDPartialCatalogIsNotAHardNoSuchTool` (gateway/catalograce_test.go): a simulated laptop answers `tools/list` with only `gateway_status`, the hub reads it, the laptop's backends come up, a chat that never lists calls `terminal_echo`.
Exact behaviour before the fix: `Nothing ran: LAPTOP-A has no tool called "terminal_echo". It exists on: LAPTOP-B.` (isError true, permanent until something re-lists).

## Two real causes found (the live loop needed both)
1. Hub: trusted a cached catalog on a miss, and stored/persisted partial lists (above).
2. Node: when a client (the hub) hangs up while the node's backend is starting, the node marked that backend DOWN for everybody ("initialize failed: context canceled", retry in 3 s). Then its own `tools/list` was only `gateway_status`, and calls got "not working right now". A hang-up says nothing about the backend.
Plus a third, found only by the live test: `checks/label.go` (and policy/overrides) re-marshalled the `tools/list` result with only `tools` and `nextCursor`, dropping every other field, including the new incomplete mark. Every labelled node (all real ones) lost it. Now `setToolsResult` keeps the other fields.

## Fix (hub behaviour changes: deployed)
- Node: `tools/list` carries `_gw_incomplete: [backends]` when a backend did not answer. Never passed on to chats (`mergeListFields` skips it).
- Hub `storeCatalog`: an incomplete list never replaces a known list and is never written to disk; with nothing known it is kept in memory flagged partial.
- Hub `route()` -> `catalogMiss`: on a miss, read the node's list again now (one read per device at a time, bounded). If the node still says it is incomplete, retry for up to `DeviceRetryFor`. Then: tool found -> run; node still starting -> `Nothing ran: <LAPTOP> is online but is still starting some of its tools ... try the same call again in a few seconds` (decision `refused:tools-starting`); complete fresh list without the tool -> the old hard refusal (unchanged). A device marked down skips the re-read.
- Node `startSlot`: if the caller's context ended, only this session's slot is closed; the backend is not marked down globally.
- Test-only: the strict "PC popup shows too" check now waits for the popup to be visible (the approver polls every 0.2 s) instead of reading at once; the catalog check prints the hub catalog and the node's own list/status when it fails.

## Tests
- New Go tests (gateway/catalograce_test.go, checks/labelfields_test.go): partial catalog is not a hard refusal; call waits for a starting laptop; still-starting laptop gets try-again (never "no tool called"); partial list never replaces a good catalog (mutation checked: fails with the guard off); a labelled node with a down backend sends the mark; client hang-up does not mark the backend down (mutation checked); `setToolsResult` keeps other fields.
- `go test -race -count=1 ./...`: 16 packages pass, 0 fail, 577 top-level tests, 835 including subtests.
- live_hubweb (62 checks per run), full output in `.work/runs` (git-ignored):
  - before (previous session): baseline 11 pass / 3 fail / 1 crashed in setup (15 runs); PR #5 build 9 pass / 6 fail (15 runs).
  - hub fix only (catalog logic): 14 pass / 6 fail (20 runs), all 6 the probe_where check.
  - + label.go keeps the mark: 17 pass / 3 fail (20 runs); the 3 failures were no longer "no tool called" but the node's own backend "down since .. context canceled" (cause 2).
  - + hang-up fix (final build, the one deployed): **20 pass / 0 fail (20 runs, 62/62 each)**.
  - The "PC popup shows too" failure seen once before did not recur (popup wait added).

## Baseline run that crashed in setup (base-08)
Not the shared fixed ports (18795-18799). `laptop-2: render` failed and then every `gw.pid`/`gw.log` of laptop-2 was "No such file or directory": the `laptop-2` home folder was gone while the sandbox root and laptop-1 were fine (laptop-1 started normally, no "address in use"). Nothing in live_hubweb removes a node home before its own exit. What deleted it is NOT identified and it did not recur in 55+ later runs. Suspect: another process cleaning `/tmp/w11c-sandbox.*` while other builds/tests ran on the machine. Fixed ports remain a risk if two runs overlap, but that is not what happened here.

## Live check on the box (Main laptop only)
After the restart (hub active, `current` -> catalogfix, `previous` -> sessioncodes): `devices_use Main laptop` ok, `devices_probe hostname` -> `harsh`, `gateway_status`: Main laptop UP, OLD-LAPTOP offline (as before: off). No codes or tokens printed. OLD-LAPTOP not checked (off).

## Bugs / notes
- Main laptop still runs the older node code: it cannot send the incomplete mark. The hub re-read on a miss covers it. The node-side hang-up fix reaches laptops with the next release.
- The loop run in the 3rd build was not run on the earlier (pre-fix) build in the same hour, so the before/after rates come from different sessions; the machine load differed.
- Guard hook blocked two of my commands (dynamic redirect path, `rm -rf` in a trap); nothing was deleted, I used literal paths and `git worktree remove` instead.
