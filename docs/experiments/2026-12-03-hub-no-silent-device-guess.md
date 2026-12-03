# Hub: no silent device guess (CC-hub-no-silent-device-guess)

## Metadata
- Date: 2026-12-03, about 22:50-23:35 IST (17:20-18:05 UTC).
- Model / effort: Claude Opus 5.5, high.
- Workspace: /home/harsh/mcp-gateway-repo, branch `hub-on-headless-arm-box`, start `9004c7c`.
- Code commit: `fe0afaf`. Record + README wording: the commit after it.
- **Revert commit:** `git revert fe0afaf` (not run). On the box, roll back with the backup (below).
- Hub (rk3188-box, armv7, Debian): binary and CLI swapped at 17:50:23-17:50:37 UTC.
  New `mcpproxyd` sha256 `b91daa35ae4a27f8...`, was `9f6800a08cf96fce...`; CLI now `9224f1b0e5cfd0e8...`, was `a11d197b96926...` (the `a44c70d` CLI).
  Backup: `/var/lib/mcpgw/.mcp-gateway/backups/hubswap-20261203T175023Z/` (both binaries, config.yaml, gateway.env, settings.json, device-scopes.json, device-sticky.json, SHA256SUMS, state before/after).

## The bug, and why device_whoami was not called
- Hub log, 17:31:46 UTC: `device chosen for a chat ... device=old-laptop how=sticky`. A new Claude Desktop chat on the main laptop was bound to the computer "this sign-in used last" (an earlier test chat had added the old laptop at 16:58:56). No refusal was ever sent, so the chat never saw a session code and had no reason to call device_whoami.
- device_whoami itself was fine: Claude Desktop on the main laptop had started it and listed its tool at 17:26:42 UTC (Desktop's `mcp-server-device-whoami.log`); the old laptop's Desktop has it too (listed 17:30:47 UTC). Neither was ever called.
- Two more things stood in the way once the guess was gone:
  1. In `first_call: popup` mode (the box's setting) the first call was HELD up to 60 s for the popups; the session code arrived only after that.
  2. Each refusal made a new code and voided the old one, so two parallel calls could void the code the AI was about to report.
- In Claude Code the hub's tools and device_whoami are deferred (tool search). The headless test below shows the model finding device_whoami by search, which the refusal now tells it to do.

## Changed (`fe0afaf`)
- A chat with no computer: every tool call is refused at once with the code: "call device_whoami ... then repeat this same call; do not ask the user first when you have that tool. Otherwise ask the user ... devices_use". Popups (popup mode) run in the background only.
- "Last used" is only named as a suggestion in that text; the activity hint never chooses. Scopes chosen by either in an older build are forgotten when the hub loads them.
- Scope field `bound`: every computer the chat had. After `devices_remove`, `devices_use` of another computer needs the popup there; device_whoami from another computer is refused. (L19 closed.)
- A live code is reused while it has a third of its life left.
- Tool descriptions: "(Executes on MAIN-LAPTOP (hostname harsh) only.)" is gone from every tool that takes `device` (the label's own parentheses broke the old strip). When computers describe a tool differently, the description says whose it is.
- Hub instructions: device_whoami first, ask only without it.
- `mcp-gateway <cmd> --help` / `-h` prints help and never runs the command.
- Docs: README, LIMITATIONS (L19 fixed, new L20), ARCHITECTURE, MORNING-CHECKLIST.

## Counts
- Go, fresh clone of upstream `5566d29` + new patch: `go build ./...` ok; `go test ./...` 16/16 packages ok.
  Device tests (`TestMD|TestDevice|TestScope|TestSticky`, gateway + cmd): 41 passed, 0 failed. `TestMD*` functions: 29.
  `-race`: device tests ok; whole gateway package 1 failure, `TestConcurrentPumpsKeepDropOldestOrder` ("1101 events, want 64"), a stream-timing test unrelated to devices: passes 3/3 alone on the old and the new code (load flake, not fixed).
- New tests that fail on the old code: Go 11 failing tests with the old `devices.go`/`devscope.go` (6 new: NewChatNeverRunsOnTheLastUsedComputer, WatchdogHintNeverChooses, RefusalsInARowKeepTheCode, RemoveThenUseAnotherComputerNeedsThePopup, DescriptionsDropTheDeviceOnlySuffix, WhoamiEndsThePopups; + ScopeLoadForgetsGuessedComputers; 4 rewritten). Python 2 (pair --help: old CLI hangs until the 60 s timeout; instruction order).
- Python unit: multidevice 24/24, proxy 11/11, remote_approver 7/7, windows 14/14, whoami_wiring 6/6.
- Live (sandbox, loopback): multidevice 42/42 (6 new checks), pairing 27/27, resilience 28/28, cimd 36/36, install 18/18.
- Box spare-port test (new build on 127.0.0.1:18765, own state files, `first_call: code`, no session popups): up, `-check` ok, 43 of 45 tools take `device`, none of them says "Executes on" a laptop, new chat refused in 0.01 s with a code, 0 devices chosen. Stopped and removed.
- Swap checks: service active, /healthz ok, main-laptop and old-laptop up (status file rewritten after restart), boot id `aa98d0e4...`, kernel `6.18.66-kiui-test21`, tailscaled pid 353 (started 15:30:42), `nft -s list ruleset` sha `ee0e52f2...`, /etc/nftables.conf sha `1c7f454a...`, `tailscale serve status` sha `d1851994...`: all unchanged. Uptime 2:20, no reboot. Only `MCP_INSTRUCTIONS` changed in gateway.env; config.yaml and settings.json identical. No WARN/ERROR in the hub log after the restart.

## Real runs after the swap (codes shown as NNNNNN)
1. This Claude Code session (main laptop; its tool list was loaded before the swap):
   - `terminal_run_command hostname`, no device → "No device chosen yet for this chat, so nothing ran. Session code NNNNNN: if you have a tool named device_whoami (...), call it now with code NNNNNN, then repeat this same call. Do not ask the user first when you have that tool. Otherwise ask the user which computer to use (Main laptop, OLD-LAPTOP), then call devices_use with their answer and try again. A popup "Use THIS computer?" is showing on Main laptop, OLD-LAPTOP; the user can also click Accept there. If you ask the user, you may mention that this sign-in last used OLD-LAPTOP (a suggestion only: do not pick it without the user's answer)."
   - `device_whoami NNNNNN` → "Done: this chat now runs its tools on Main laptop. Try the call again." Hub: `how=whoami` at 17:51:06. The old laptop's pick popup closed by itself (its approver: "device-pick CLOSED (question gone)", 23:21:07 IST).
   - `hostname` → `harsh`.
   - `hostname` with `device: old-laptop` → "Nothing ran: OLD-LAPTOP is not allowed in this chat. Allowed: Main laptop. To use OLD-LAPTOP too, call devices_add with device "OLD-LAPTOP" (a popup on OLD-LAPTOP asks the user first)."
   - The L19 hole: `devices_remove main-laptop`, then `devices_use old-laptop` → the hub asked on the old laptop's popup; it was approved there ("device-add APPROVED", 23:22:29 IST; hub `how=add` 17:52:29). Only then: `hostname` → `harsh-patel-asus-vivobook`.
   - `devices_use main-laptop` while the old laptop was current → a popup on the main laptop (approved). Stricter than needed, safe; README says so.
2. A NEW headless Claude Code chat on the main laptop (`claude -p`, only the hub's terminal tool, devices_list and device_whoami allowed), prompt "What is this computer's hostname? Run `hostname` with the mcp gateway's terminal_run_command tool.":
   ToolSearch ×3 → `terminal_run_command` → refusal with code → ToolSearch `device_whoami` → `device_whoami` → "Done ... Main laptop" → `terminal_run_command` → `harsh`. Final answer: "The hostname is **`harsh`**." No question to the user.
3. The same on the old laptop (run through the hub): Claude Code there is signed out ("this login reached its time limit and cannot be renewed"). Not run.
4. Claude Desktop chat tab, either laptop: not run by me (no tool here can type into Claude Desktop). See "To do".

## Bugs and snags
1. Fixed: new chats bound to the sign-in's last computer (sticky), and to a clear activity hint (watchdog).
2. Fixed: popup mode held the first call up to 60 s, so the code came too late.
3. Fixed: every refusal voided the previous code.
4. Fixed: "(Executes on MAIN-LAPTOP (hostname harsh) only.)" kept on unified tools.
5. Fixed: `pair --help` created a real code (any `<cmd> --help` now only prints help).
6. Fixed: L19, devices_remove + devices_use moved a chat with no popup.
7. Open: the merged `terminal_*` descriptions carry the main laptop's text ("This system is running Linux ... on harsh as user 'harsh'"); now marked "This description is Main laptop's; ... differ on the other computers".
8. Open: in Claude Code the "Ran on <computer>" footer was not visible in the tool results I saw (they showed only the tool's JSON). Not investigated.
9. Open: a chat whose app changes its MCP session id is asked again (LIMITATIONS L20).
10. Open, pre-existing: `TestConcurrentPumpsKeepDropOldestOrder` flakes under `-race` with the whole package.
- Snags: the dcg guard blocked a truncating redirect onto the patch file, `git checkout -f` in a fresh clone, an unverifiable inline script and a dynamic redirect path; each was redone the safe way it suggested. My probe on the old laptop stopped at a `git log` pager and was killed before its next part (the old CLI's `desktop --help`) ran; the old laptop's Desktop config was not changed (mtime 23:00:42, before this run).
- Old laptop facts seen: `~/mcp-gateway` is on `main` at `4ef1d1c`; Claude Desktop config has `mcp-old-laptop` and `device-whoami`; Claude Code 2.1.335 has `device-whoami` (user scope).

## Roll back
- Code: `git revert fe0afaf`.
- Box (as root):
  `B=/var/lib/mcpgw/.mcp-gateway/backups/hubswap-20261203T175023Z; H=/var/lib/mcpgw/.mcp-gateway;`
  `install -o mcpgw -g mcpgw -m 755 $B/bin_mcpproxyd $H/bin/mcpproxyd; install -o mcpgw -g mcpgw -m 755 $B/bin_mcp-gateway $H/bin/mcp-gateway;`
  `runuser -u mcpgw -- env XDG_RUNTIME_DIR=/run/user/$(id -u mcpgw) systemctl --user restart mcp-gateway`
  (the old CLI re-renders the old instructions at start; config.yaml/settings.json did not change).

## Done / to-do / bugs (running record; carries on from 2026-12-03-auto-wire-device-whoami.md)
### Done
- [x] New chats never run on a guessed computer; refusal with code at once; last used = suggestion only.
- [x] device_whoami end to end through the live hub on the main laptop (this session, and a new headless chat).
- [x] L19 closed; description suffix; `pair --help`.
- [x] Hub on the box swapped with backup; laptops online; firewall, kernel, tailscaled, serve unchanged.
### To do (by hand)
- [ ] Claude Desktop chat tab, main laptop: NEW chat, "run hostname" (no computer named). Expect: a device_whoami call, then `harsh`, no question.
- [ ] Same on the old laptop. Expect `harsh-patel-asus-vivobook`.
- [ ] From the main-laptop Desktop chat: "now run hostname on the old laptop". Expect a refusal naming devices_add, or a popup on the old laptop.
- [ ] Old laptop: `claude auth login` (Claude Code is signed out there).
- [ ] Main laptop: `mcp-gateway desktop --whoami-only` from a terminal (still open from the last record; the entry is already there, so likely nothing to do).
### Bugs
- Open: 7, 8, 9, 10 above; plain `mcp-gateway desktop` still imports other local servers (from the auto-wire record).
