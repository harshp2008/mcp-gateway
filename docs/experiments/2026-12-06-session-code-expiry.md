# 2026-12-06 Session code expiry (device_whoami stale code)

- Run: CC-mcpgw-session-code-expiry, Sonnet 5.5, medium effort. Started about 19:55, deployed to the box 14:49Z (20:19 local), finished about 20:30 (laptop time).
- Revert point: tag `pre-session-code-expiry-2026-12-06` (= main 6603aa2). Box rollback: `current` -> `versions/0.1.1-20261205T072433Z` (it is also `previous`); state backup in `backups/pre-sessioncodes-20261206T144907Z`. Revert commit: `git revert <the fix commit on fix/session-code-expiry>` (the commit hash is in the final report).
- Deployed to the box as `versions/0.1.1-sessioncodes-20261206T144907Z` (VERSION still 0.1.1, armv7 built from the patched tree). Laptops NOT updated (no release cut).

## What was wrong (hypotheses checked against the code)
1. Code in the instructions at initialize: CONFIRMED. `initInstructions` puts it there (`InitCodeTTL`, 30 min). Not 60 s, so "wait over 60 s" alone does not break it; the 60 s (`code_seconds`) is the code in a refusal.
2. 60 s TTL, single use: PARTLY. Both true, but the error text always printed `CodeTTL` ("expired after 1m0s") even for a code that was unknown. A single use + a new refusal code deleted the chat's older code (newCode dropped every older code of that session).
3. Mapping only in memory: PARTLY REFUTED. The device scope IS persisted (`device-scopes.json`) and a chat with the same session id resumes with its device. What was only in memory: the CODES. After a hub restart every code was "wrong/expired/used". A NEW connection (new session id) has no scope at all, and the MCP protocol gives no stable chat key, so it cannot be restored by the hub (the hub must not guess a computer; see 2026-12-03-hub-no-silent-device-guess).
- Root cause of the screenshot: a resumed old chat held an old code; the hub had restarted or the code had been replaced/expired. The error told the model to ask the user.

## Fix
- Codes are kept on disk (`device-codes.json`, mode 0600) as SHA-256 hashes keyed by the session's hashed key. No code and no session id in clear on disk or in logs.
- Spent and expired codes stay as 24 h tombstones, so the hub can say why.
- A chat may hold up to 3 live codes; a refusal code no longer kills the instructions code.
- TTL: instructions code 12 h (`init_code_hours`), refusal code 15 min (`code_seconds` 900, max 3600). Still single use, still 6 random digits, per-session, 10 reports/min and now 30 failures/hour per computer.
- Unknown / expired / used code is no longer an error: `ok:true`, says the reason, which computer this is, and a next step (devices_use with the label; or repeat the call for a fresh code or the default computer). "The user does not need to be asked."
- Reuse of a spent code from the computer the chat is on: "Nothing to do".
- `device_whoami` code is optional (CLI schema and hub): no code gives the computer and the next step. The hub still never binds a chat it cannot identify.
- Files: gateway/devcodes.go (new), gateway/devices.go, devweb.go, devscope.go, config, cmd/mcpproxyd/devices.go, bin/mcp-gateway, patches/mcpproxy.patch, README.

## Tests
- New Go tests (gateway/devcodes_test.go, 7): stale code, no code, expired code (and the fresh refusal code works), reused code (same and other computer), instructions code survives a refusal code, hub restart + resumed chat + second restart (spent stays spent, no clear-text code/session id on disk or in logs), code of an older connection does not bind a new chat, failure budget.
- Mutation check: disabling `loadCodes` makes the restart test fail; restored.
- Existing tests updated for the new contract (invalid code is ok:true "no longer valid"): multidevice_test, devices_test, unit_multidevice, live_multidevice.
- Results: Go `go test -race ./...` all 17 packages ok. Python unit: multidevice 27, proxy 11, remote_approver 7, whoami_wiring 6, windows 14, versioning ok. Live (new binary): multidevice 42/42, hubweb 62/62 (first run 61/62, one check failed once and passed on rerun; the failing check was not captured), migration 16/16, pairing 27/27, install 18/18, cimd 36/36, resilience 28/28, qr ok. live_versioning not run.

## Live on the box
- Hub restarted active; config.yaml has code_ttl 900s, init_code_ttl 720m, code_file.
- This chat's pre-restart code (977408), used with device_whoami: "no longer valid ... NOT an error ... devices_use ..." (before: fatal "ask the user"). devices_use "Main laptop" and devices_probe hostname worked; the code is not in the code file or the hub log.
- Main laptop works. OLD-LAPTOP was already OFFLINE (last seen Dec 5 08:28, 30 h) before the deploy: NOT verified live. Relaxed-mode switching (devices_use, device argument) is unchanged and covered by the live_multidevice suite.

## Bugs / notes
- Bug found in my own run: first deploy attempt blocked by a guard (my stray rm -rf and a redirect); nothing deleted, no impact.
- `.work/src` is stale (53 of 90 files); the fresh tree is `.work/fresh`.
- A new connection that keeps an old code cannot be re-bound by the hub; it gets the next step instead. A stable chat key does not exist in MCP.
- Laptops keep the old CLI until the next release; they already get the new hub messages. Optional-code and the relaxed schema reach them with the release.
