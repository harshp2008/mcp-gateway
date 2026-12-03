# Wire device_whoami into the Claude apps automatically

## Metadata
- Date: 2026-12-03, about 22:30-22:45 IST (main-laptop install log 22:40:47).
- Model / effort: Claude Sonnet 5.5; the prompt (CC-auto-wire-device-whoami) asked for medium.
- Workspace: mcp-gateway-repo, branch `hub-on-headless-arm-box`, start `a44c70d`.
- Code commit: `1049c30`. **Revert commit:** `git revert 1049c30` (not run).
- Undo on a laptop (not run): `claude mcp remove device-whoami -s user`; delete `device-whoami` from claude_desktop_config.json (a .bak.<time> copy sits next to each edited file).
- Hub (box): not changed. Only `gateway_status` was read through the hub.

## Changed
- `mcp-gateway desktop` and `join` add `device-whoami` on a device, or a hub with a screen; `--whoami-only` adds just that.
- Claude Code: added with `claude mcp add` when `claude` and `~/.claude.json` exist, else skipped with a message.
- `install.sh`: the Claude apps step moved after role/join; a hub gets `--whoami-only`.
- No device env variable in the entry: the server reads the name from settings.json.
- `devices_remove` already existed (no popup). Nothing added.

## Session and device tools
- `devices_list`: computers, which are online, which this chat may use. Read-only.
- `devices_use`: make a computer current for this chat; popup if the chat already uses another.
- `devices_add`: allow one more computer; popup on that computer.
- `devices_remove`: remove a computer from this chat; no popup.
- `device_gateway_status`: gateway status of the chat's computer.
- `gateway_status`: the hub's own status.
- `device_whoami` (local, not on the hub): report this computer with the hub's session code.
- There is no "create" tool. Computers are paired with `mcp-gateway pair` and dropped with `mcp-gateway devices forget`.

## Counts
- unit: multidevice 22/22, proxy 11/11, remote_approver 7/7, windows 14/14, whoami_wiring 6/6 (new).
- live (sandbox): install 18/18, pairing 27/27, multidevice 36/36, resilience 28/28, cimd 36/36.
- Go: `-run 'TestMD|TestDevice'` 34 top-level passes, 0 failures; 1 temporary probe test, removed afterwards. Patch unchanged.
- main-laptop: `install.sh --no-desktop` 8/8 steps ok. Claude Code: added, shows Connected. Claude Desktop: refused to edit while running (no terminal to answer), config unchanged.
- A bad code (000000) through the installed whoami-server: the hub answered "not valid", so the device credential works.
- Hub: 2 of 2 devices up, multi-device on.

## Not done yet
- No new Claude Desktop chat has called device_whoami on either laptop, and `hostname` was not run through the hub.
- old-laptop: not touched.
- The `install.sh` Claude apps step was not run with a real terminal (the sandbox install test skips it).

## Done / to-do / bugs
Continued in 2026-12-03-hub-no-silent-device-guess.md.
### Done
- [x] Auto-wiring, `--whoami-only`, uninstall cleanup, tests, README.
- [x] main-laptop: CLI upgraded, Claude Code wired.
### To do
- [ ] main-laptop: `mcp-gateway desktop --whoami-only` from a terminal outside Claude Desktop.
- [x] old-laptop: device-whoami is already in its Claude Desktop config and Claude Code (seen 2026-12-03 23:25 IST).
- [ ] A new chat on each laptop: device_whoami then `hostname`; then try the other computer and expect a refusal or a popup. Hub side and Claude Code on the main laptop done 2026-12-03 (see 2026-12-03-hub-no-silent-device-guess.md); Claude Desktop chats still by hand.
- [x] L19 fixed in fe0afaf.
### Bugs
1. Fixed in fe0afaf (L19): `devices_remove` then `devices_use` moves a chat to another computer with no popup. Probe: direct `devices_use` of B was declined by the popup; after removing A, the same call bound B.
2. Found while writing this, fixed in 1049c30: `desktop` would have imported a hand-pasted device-whoami entry into the gateway as a backend.
3. Fixed in 1049c30: `install.sh` ran the Desktop step before `join`, so a new device was not yet a device at that point.
4. Open: plain `mcp-gateway desktop` (and so a plain `install.sh`) still imports other local servers (solidcraft on main-laptop) into the gateway, as before.
5. Fixed in fe0afaf: `mcp-gateway pair --help` created a real code.
- Snag: the dcg guard blocked one ssh command that built the CLI path on the box; ssh was dropped and `gateway_status` used.
- Not covered: Windows (install.ps1 does not add the entry).
