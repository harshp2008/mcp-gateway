# Gateway MCP tools

These are the tools the gateway itself adds (from `patches/mcpproxy.patch`, `bin/mcp-gateway`, and `gateway/sudo_mcp.py`). Tools from other MCP servers you attach (such as `terminal`, `figcraft`, or `gortex`) are separate.

Every tool call from an untrusted client or new session still passes the gateway's session popup gate first. The "Asks for approval" column below describes whether the tool itself asks on top of that.

## Always listed

### `gateway_status`
Shows which tool servers (and, on a hub, paired devices) are up or down, why, since when, when the next retry is, and what to check. Read-only. Does not ask for approval.

## Multi-device tools (hub with 2+ paired devices)

When multi-device mode is on, the hub adds these tools (`patches/mcpproxy.patch`). Every backend tool also gets an optional `device` argument.

### `device_gateway_status`
Runs `gateway_status` on one chosen computer (the device's own tool servers, instead of the hub's summary). Read-only. Does not ask for approval beyond normal device access. (When multi-device mode is off, a hub prefixes it as `<device>_gateway_status`.)

### `devices_list`
Lists every computer enrolled on the hub, whether it is online, which computers this chat may use, and which one is current. Read-only. Does not ask for approval.

### `devices_use`
Sets the current computer for this chat, so later tool calls without `device` run there.
- **Asks for approval:** in **relaxed** mode (default), no popup for enrolled computers. In **strict** mode, a computer new to this chat shows a popup on that computer first (returning to a computer the chat previously used needs no popup).

### `devices_add`
Adds another computer to this chat's allowed list without changing the current computer.
- **Asks for approval:** in **relaxed** mode (default), no popup. In **strict** mode, a popup on that computer asks you to accept first.

### `devices_remove`
Removes a computer from this chat's allowed list. Does not ask for approval.

### `devices_probe`
Asks every computer this chat may use the same fixed read-only question in one call and returns one table (`hostname`, `exists`, `stat`, `list` up to 40 names, or `head` up to 50 lines). Cannot write, delete, or run commands. Only calls `terminal_read_file` and `terminal_list_files` behind the scenes.
- **Asks for approval:** no (read-only).

## Local `device_whoami` tool

### `device_whoami`
Provided by the separate local stdio server `mcp-gateway whoami-server` (`bin/mcp-gateway`), added to Claude Desktop and Claude Code on hub devices and hubs with a screen. Sends the hub's 6-digit session code back to the hub to say which computer this chat is running on. Runs nothing else.
- **Asks for approval:** no.

## Sudo broker tools (optional, Linux)

Provided by `gateway/sudo_mcp.py` when the optional sudo broker is installed (`mcp-gateway setup laptop --sudo-broker yes`). Details and limits: [SUDO.md](SUDO.md) and [REBOOT.md](REBOOT.md).

### `sudo_run`
Runs one bash command as root (`command`, optional `cwd`, optional `timeout` 5–3600 s, default 600 s). Refuses the reboot and crash log-in helpers by any spelling ("the block"; [REBOOT.md](REBOOT.md)).
- **Asks for approval:** **yes**, on the Gateway phone app (with your password or cached password). Skips asking while the chat has a live per-chat approval grant (and the password is held) or while bypass ("Don't ask me for") is on.

### `reboot_and_log_in_once`
Reboots the computer and turns on auto-login for one boot so the desktop returns without typing the password at the keyboard. Fails if `remote_restart` is turned off on the laptop.
- **Asks for approval:** **yes**, on the Gateway phone app. A per-chat grant never covers it. Bypass ("Don't ask me for") does cover it (since 2026-12-24).

### `log_back_in_after_crash`
Asks the laptop to log back in after a crash it detected itself (never after a plain log-out or while someone is logged in). Fails if `crash_login` is turned off on the laptop.
- **Asks for approval:** **yes**, on the Gateway phone app with a fingerprint-signed answer and the password (typed, or filled from the phone's saved password after a fingerprint since app 0.7.4). Bypass and per-chat grants never cover it.
- **One exception:** if you turned on **"Log back in without asking"** on the laptop page in the app (broker 0.1.6+, off by default), a chat calling this tool logs the laptop back in without a tap while that timer runs. With no chat calling it, the laptop still waits for your tap.
