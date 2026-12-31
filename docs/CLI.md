# CLI reference

Generated from `bin/mcp-gateway` by `python3 -I scripts/gen_cli_docs.py`. Do not edit by hand.
Check for drift with `python3 -I scripts/gen_cli_docs.py --check`.

For `mcp-gateway-sudo`, see [SUDO.md](SUDO.md) and [REBOOT.md](REBOOT.md).

## Overview

```text
mcp-gateway: manage a shared, OAuth-protected MCP gateway on this PC.

Usage: mcp-gateway <COMMAND> [ARGS...]
       mcp-gateway help [COMMAND [SUBCOMMAND]]
       mcp-gateway -V | --version

Set up
  setup [hub|laptop|app|reboot]    Guided setup (run: mcp-gateway setup; --help for answers)
  name [NAME]                      Show or set this computer's name
  url [URL]                        Show or set the public HTTPS URL
  desktop [--whoami-only]          Wire Claude Desktop (and device_whoami on hub devices)
  extension [--only NAME...]       Build Gemini's auto-allow Chrome extension
  win-setup [--print]              Set up Scheduled Tasks on Windows (not tested on Windows)
  uninstall [--dry-run] [--yes]    Remove this gateway from this computer

Connect apps
  connect [APP|devices]            Step-by-step setup for Claude, Claude Code, Gemini, other
  connect open|close|status        Manage the sign-in connect window (default 10 min)
  funnel                           Expose MCP/OAuth paths publicly via Tailscale Funnel

Health and debugging
  doctor [--no-probe] [--json]     Read-only health check with fixes for each problem
  status                           Show name, version, services, backends, clients and trust
  restart                          Re-render config and restart the gateway service
  logs                             Show recent gateway and approver journal logs
  render [--quiet]                 Write config.yaml and gateway.env from settings.json
  debug trace on|off|show          Record request metadata (no secrets) for 24 hours

Versions and updates
  version                          Show version, wire protocol and platform
  update [status]                  Show gateway, sudo helper and root helper versions
  update now [--force]             Check for and apply a gateway update now
  update helper [--yes|--rollback] Update or roll back the user-owned sudo helper
  update pin VERSION | unpin       (hub) Hold every computer on VERSION, or follow latest
  update rollback | log            Roll back the gateway, or view the updater log

Phone app (Gateway, Android)
  app list | identify | install    List, buzz, or install (mcp-gateway app install [PHONE] [--yes])
  app update | pair | forget       Update, pair over Wi-Fi, or forget a phone
  app watch                        Run the plug-in watcher in the foreground

Backends and access
  backend list|add|remove|restart  Manage MCP tool servers behind the gateway
  client add|token|remove NAME     Manage static bearer tokens
  trust list|add|revoke|reset      Manage trusted sign-ins

Hub and devices
  role [standalone|hub|node]       Show or change this computer's role
  pair [--no-wait|--code-only]     (hub) Create a one-time pairing code for a device
  join HUB_URL CODE                (device) Join a hub with its pairing code
  devices list|default|mode        List devices, pick the default computer, or set mode
  devices rename|forget|footer     Rename, remove, or preview the tool footer
  approver export|remote           Share a headless hub's approval popups with a PC
  whoami-config | whoami-server    Print device_whoami snippets, or run its stdio server
  devwatch status|once|run|proxy|chrome   Optional activity hints for the hub
  tailscale-key set|status|log|wipe       (hub) The hub's own Tailscale key: approve new devices (opt-in)

Options
  -h, --help                       Print help (use after any command for details)
  -V, --version                    Print version

Examples
  First-time setup:   mcp-gateway setup
  Check health:       mcp-gateway doctor
  Connect an app:     mcp-gateway connect claude
  Update everything:  mcp-gateway update
```

## Commands

## `setup`

See `mcp-gateway setup --help` and [SETUP.md](SETUP.md) for every setup flag, answer key and example.

## `name`

```text
Show or set this computer's name (server name becomes mcp-NAME).

Usage: mcp-gateway name [NAME]

Options:
  -h, --help   Print help

Example:
  mcp-gateway name main-laptop
```

## `url`

```text
Show or set the public HTTPS URL (without /mcp).

Usage: mcp-gateway url [URL]

Options:
  -h, --help   Print help

Example:
  mcp-gateway url https://gw.example.com
```

## `desktop`

```text
Wire Claude Desktop to this gateway (and device_whoami on hub devices).

Usage: mcp-gateway desktop [--yes] [--keep-duplicates] [--whoami-only]

Options:
  --yes               Answer yes to prompts (including closing Claude Desktop)
  --keep-duplicates   Leave duplicate direct MCP entries in Claude Desktop
  --whoami-only       Add only device_whoami and leave everything else unchanged
  -h, --help          Print help

Example:
  mcp-gateway desktop --whoami-only --yes
```

## `extension`

```text
Write Gemini's auto-allow Chrome extension into ~/.mcp-gateway/extension/.

Usage: mcp-gateway extension [--only NAME [NAME...]]

Options:
  --only NAME...   Only auto-allow the named mcp-* connector(s)
  -h, --help       Print help

Example:
  mcp-gateway extension --only mcp-main-laptop
```

## `win-setup`

```text
Write Windows runner scripts and register Scheduled Tasks (not tested on Windows).

Usage: mcp-gateway win-setup [--print]

Options:
  --print      Print the scripts and task XML without registering anything
  -h, --help   Print help

Example:
  mcp-gateway win-setup --print
```

## `uninstall` (alias: `remove`)

```text
Remove this gateway's services, Funnel paths, Desktop entry, symlink and data (alias: remove).

Usage: mcp-gateway uninstall [--dry-run] [--yes] [--keep-data] [--keep-desktop]

Options:
  --dry-run        Show what would be removed without changing anything
  --yes            Skip confirmation prompts
  --keep-data      Keep ~/.mcp-gateway (settings, keys, logs)
  --keep-desktop   Leave Claude Desktop and Claude Code configs untouched
  -h, --help       Print help

Example:
  mcp-gateway uninstall --dry-run
```

## `connect` (alias: `info`)

```text
Show how to connect MCP apps, or manage the sign-in connect window (alias: info).

Usage: mcp-gateway connect [claude|claude-code|gemini|other|devices] [--qr] [--json]
       mcp-gateway connect open [--minutes N] [--hub NAME | --local] [--json]
       mcp-gateway connect close [--hub NAME | --local] [--json]
       mcp-gateway connect status [--hub NAME | --local] [--json]

Options:
  --qr          Print a QR code for the connector URL
  --json        Print machine-readable JSON
  --minutes N   Connect window duration (1-60, default 10)
  --hub NAME    Target a hub whose approvals this PC answers
  --local       Target this computer's gateway
  -h, --help    Print help

Example:
  mcp-gateway connect claude
```

### `mcp-gateway connect open`

```text
Open the sign-in connect window so new apps can sign in and raise an approval popup.

Usage: mcp-gateway connect open [--minutes N] [--hub NAME | --local] [--json]

Options:
  --minutes N   Window duration in minutes (1-60, default 10)
  --hub NAME    Target a hub whose approvals this PC answers
  --local       Target this computer's gateway
  --json        Print raw JSON answer
  -h, --help    Print help

Example:
  mcp-gateway connect open --minutes 15
```

### `mcp-gateway connect close`

```text
Close the sign-in connect window immediately (already connected apps keep working).

Usage: mcp-gateway connect close [--hub NAME | --local] [--json]

Options:
  --hub NAME    Target a hub whose approvals this PC answers
  --local       Target this computer's gateway
  --json        Print raw JSON answer
  -h, --help    Print help

Example:
  mcp-gateway connect close
```

### `mcp-gateway connect status`

```text
Show whether the sign-in connect window is open or closed.

Usage: mcp-gateway connect status [--hub NAME | --local] [--json]

Options:
  --hub NAME    Target a hub whose approvals this PC answers
  --local       Target this computer's gateway
  --json        Print raw JSON answer
  -h, --help    Print help

Example:
  mcp-gateway connect status
```

### `mcp-gateway connect devices`

```text
Show one connector URL per paired computer (requires multi-device mode on a hub).

Usage: mcp-gateway connect devices [--qr] [--json]

Options:
  --qr          Print QR codes for each scoped URL
  --json        Print machine-readable JSON
  -h, --help    Print help

Example:
  mcp-gateway connect devices
```

## `funnel`

```text
Expose only the MCP and OAuth paths publicly on port 443 via Tailscale Funnel.

Usage: mcp-gateway funnel [--quiet]

Options:
  --quiet      Do not print the large paste-this block
  -h, --help   Print help

Example:
  mcp-gateway funnel
```

## `doctor`

```text
Run a read-only health check grouped by part, with a fix line under each WARN/FAIL.

Usage: mcp-gateway doctor [--no-probe] [--json]

Options:
  --no-probe   Skip starting tool servers to probe them
  --json       Print structured JSON output
  -h, --help   Print help

Example:
  mcp-gateway doctor --no-probe
```

## `status`

```text
Show this computer's name, URL, version, services, backends, clients and trust list.

Usage: mcp-gateway status

Options:
  -h, --help   Print help

Example:
  mcp-gateway status
```

## `restart`

```text
Re-render config.yaml and gateway.env, then restart the gateway service and wait for health.

Usage: mcp-gateway restart

Options:
  -h, --help   Print help

Example:
  mcp-gateway restart
```

## `logs`

```text
Show the last 80 journal lines for mcp-gateway and mcp-gateway-approver.

Usage: mcp-gateway logs

Options:
  -h, --help   Print help

Example:
  mcp-gateway logs
```

## `render`

```text
Generate config.yaml and gateway.env from settings.json without restarting.

Usage: mcp-gateway render [--quiet]

Options:
  --quiet      Do not print the rendered file path
  -h, --help   Print help

Example:
  mcp-gateway render
```

## `debug`

```text
Record and inspect request metadata traces (no tokens or chat content) for 24 hours.

Usage: mcp-gateway debug trace <on|off|show>

Options:
  -h, --help   Print help

Example:
  mcp-gateway debug trace show
```

### `mcp-gateway debug trace`

```text
Turn the 24-hour MCP request trace on or off, or print its summary.

Usage: mcp-gateway debug trace <on|off|show>

Options:
  -h, --help   Print help

Example:
  mcp-gateway debug trace on
```

## `version`

```text
Show this computer's installed version, wire protocol and platform.

Usage: mcp-gateway version

Options:
  -h, --help   Print help

Example:
  mcp-gateway version
```

## `update`

```text
Check and manage updates for the gateway, sudo helper and root helpers.

Usage: mcp-gateway update [COMMAND]

Commands:
  status     Show gateway, sudo helper and root helper versions (default)
  now        Check the release source and update the gateway now
  helper     Update or roll back the user-owned sudo helper
  pin        (hub) Hold every computer on VERSION
  unpin      (hub) Stop pinning and follow the latest release
  rollback   Roll back the gateway to the previous version on this computer
  log        Show the last 60 lines of the updater log

Options:
  -h, --help   Print help

Example:
  mcp-gateway update status
```

### `mcp-gateway update status`

```text
Show gateway, sudo helper and root helper versions, last check and updater state.

Usage: mcp-gateway update status

Options:
  -h, --help   Print help

Example:
  mcp-gateway update status
```

### `mcp-gateway update now`

```text
Check the release source and apply an available gateway update now.

Usage: mcp-gateway update now [--force]

Options:
  --force      Retry a version that previously failed on this computer
  -h, --help   Print help

Example:
  mcp-gateway update now --force
```

### `mcp-gateway update helper`

```text
Copy sudo helper files from current/gateway/ over a user-owned install (never automatic).

Usage: mcp-gateway update helper [--yes] [--rollback]

Options:
  --yes, -y    Skip the y/N confirmation prompt
  --rollback   Restore ~/.local/lib/mcpgw-sudo/previous/ and restart the unit
  -h, --help   Print help

Example:
  mcp-gateway update helper --yes
```

### `mcp-gateway update pin`

```text
(hub) Hold every computer of this system on VERSION (also used to move back to an older release).

Usage: mcp-gateway update pin VERSION

Options:
  -h, --help   Print help

Example:
  mcp-gateway update pin 0.7.4
```

### `mcp-gateway update unpin`

```text
(hub) Clear the version pin so every computer follows the latest release.

Usage: mcp-gateway update unpin

Options:
  -h, --help   Print help

Example:
  mcp-gateway update unpin
```

### `mcp-gateway update rollback`

```text
Roll back this computer's gateway to the previous version immediately.

Usage: mcp-gateway update rollback

Options:
  -h, --help   Print help

Example:
  mcp-gateway update rollback
```

### `mcp-gateway update log`

```text
Show the last 60 lines of ~/.mcp-gateway/logs/updater.log.

Usage: mcp-gateway update log

Options:
  -h, --help   Print help

Example:
  mcp-gateway update log
```

## `app`

See `mcp-gateway app --help` and [PHONE_APP.md](PHONE_APP.md) for the full phone app overview.

### `mcp-gateway app list`

```text
List phones seen on adb with serial, link, Android version, app version and update status.

Usage: mcp-gateway app list [--offline] [--json]

Options:
  --offline    Skip checking the latest release online
  --json       Print machine-readable JSON
  -h, --help   Print help

Example:
  mcp-gateway app list --offline
```

### `mcp-gateway app identify`

```text
Show a notification naming the phone and buzz it so you know which one it is.

Usage: mcp-gateway app identify [PHONE]

Options:
  -h, --help   Print help

Example:
  mcp-gateway app identify 1
```

### `mcp-gateway app install`

```text
Install the Gateway Android app on a phone (or update it) using `adb install -r`.

Usage: mcp-gateway app install [PHONE] [--yes] [--now]

Options:
  --yes, -y    Skip the first-install y/N confirmation
  --now        Update even if a sudo approval is currently waiting on the phone
  -h, --help   Print help

Example:
  mcp-gateway app install 1 --yes
```

### `mcp-gateway app update`

```text
Update phones that already have the Gateway app installed (never downgrades or first-installs).

Usage: mcp-gateway app update [PHONE | --all] [--now]

Options:
  --all        Update every connected phone that has the app
  --now        Update even if a sudo approval is currently waiting on the phone
  -h, --help   Print help

Example:
  mcp-gateway app update --all
```

### `mcp-gateway app pair`

```text
Pair a phone over Android 11+ Wireless debugging using a QR code or pairing code.

Usage: mcp-gateway app pair [--code [HOST:PORT CODE]]

Options:
  --code       Pair with HOST:PORT and 6-digit code instead of a QR code
  -h, --help   Print help

Example:
  mcp-gateway app pair --code
```

### `mcp-gateway app forget`

```text
Disconnect a phone and remove this computer's pairing record (never uninstalls the app).

Usage: mcp-gateway app forget PHONE

Options:
  -h, --help   Print help

Example:
  mcp-gateway app forget 1
```

### `mcp-gateway app watch`

```text
Run the phone plug-in watcher in the foreground (normally run by the updater service).

Usage: mcp-gateway app watch

Options:
  -h, --help   Print help

Example:
  mcp-gateway app watch
```

## `backend`

```text
Manage MCP tool servers behind the gateway.

Usage: mcp-gateway backend [COMMAND]

Commands:
  list       List configured backends, paired devices and known presets (default)
  add        Add a preset or custom stdio backend
  remove     Remove a backend from settings.json
  restart    Restart one backend with its current settings

Options:
  -h, --help   Print help

Example:
  mcp-gateway backend list
```

### `mcp-gateway backend list`

```text
List configured backends, paired devices and known presets.

Usage: mcp-gateway backend list

Options:
  -h, --help   Print help

Example:
  mcp-gateway backend list
```

### `mcp-gateway backend add`

```text
Add a preset backend (terminal, figcraft, gortex) or a custom stdio command.

Usage: mcp-gateway backend add NAME [OPTIONS] [-- COMMAND ARGS...]

Options:
  --optional        Expected to be offline sometimes; never alerts
  --cwd DIR         Working folder for the server (required for gortex)
  --hint TEXT       What to check when the backend is down
  --precheck CMD    Command that must succeed before starting the backend
  -h, --help        Print help

Example:
  mcp-gateway backend add gortex --cwd ~/projects
```

### `mcp-gateway backend remove`

```text
Remove a backend from settings.json, re-render and restart the gateway.

Usage: mcp-gateway backend remove NAME

Options:
  -h, --help   Print help

Example:
  mcp-gateway backend remove figcraft
```

### `mcp-gateway backend restart`

```text
Restart one backend with its current settings without disturbing other backends or chats.

Usage: mcp-gateway backend restart NAME

Options:
  -h, --help   Print help

Example:
  mcp-gateway backend restart sudo
```

## `client`

```text
Manage static bearer-token clients (Claude Code, scripts).

Usage: mcp-gateway client <add|token|remove> NAME

Commands:
  add      Create a named client and generate its token
  token    Print only the client's bearer token (for use in $(...))
  remove   Delete a client and invalidate its token

Options:
  -h, --help   Print help

Example:
  mcp-gateway client add claude-code
```

### `mcp-gateway client add`

```text
Create a named static-token client (subject client:NAME).

Usage: mcp-gateway client add NAME

Options:
  -h, --help   Print help

Example:
  mcp-gateway client add claude-code
```

### `mcp-gateway client token`

```text
Print only the bearer token for NAME, for use inside $(...).

Usage: mcp-gateway client token NAME

Options:
  -h, --help   Print help

Example:
  mcp-gateway client token claude-code
```

### `mcp-gateway client remove`

```text
Remove a static-token client and revoke its token.

Usage: mcp-gateway client remove NAME

Options:
  -h, --help   Print help

Example:
  mcp-gateway client remove claude-code
```

## `trust`

```text
Manage trusted sign-ins that skip approval popups.

Usage: mcp-gateway trust [list|add|revoke|reset]

Commands:
  list      List trusted subjects and expiry times (default)
  add       Trust a per-sign-in subject (optional expiry in days)
  revoke    Remove a subject from the trust list
  reset     Move a bad trust list aside and start empty

Options:
  -h, --help   Print help

Example:
  mcp-gateway trust list
```

### `mcp-gateway trust list`

```text
List trusted subjects and when they expire.

Usage: mcp-gateway trust list

Options:
  -h, --help   Print help

Example:
  mcp-gateway trust list
```

### `mcp-gateway trust add`

```text
Trust a subject, optionally for a limited number of days.

Usage: mcp-gateway trust add SUBJECT [DAYS]

Options:
  -h, --help   Print help

Example:
  mcp-gateway trust add client:claude-code 30
```

### `mcp-gateway trust revoke`

```text
Remove a subject from the trust list.

Usage: mcp-gateway trust revoke SUBJECT

Options:
  -h, --help   Print help

Example:
  mcp-gateway trust revoke client:claude-code
```

### `mcp-gateway trust reset`

```text
Keep the current trust file aside and start with an empty trust list.

Usage: mcp-gateway trust reset

Options:
  -h, --help   Print help

Example:
  mcp-gateway trust reset
```

## `role`

```text
Show or change this computer's role (standalone, hub, node, or hub+node).

Usage: mcp-gateway role [standalone|hub|node|hub+node]

Options:
  -h, --help   Print help

Example:
  mcp-gateway role hub
```

## `pair`

```text
Create a one-time pairing code (8 chars, 10 min, single use) on a hub and wait for a device.

Usage: mcp-gateway pair [--yes] [--no-qr] [--no-wait | --code-only]

Options:
  --yes         Make this computer a hub without asking if it is not one yet
  --no-qr       Do not print the join link QR code
  --no-wait     Print the code and exit immediately
  --code-only   Print only the code (for SSH scripting)
  -h, --help    Print help

Example:
  mcp-gateway pair --no-wait
```

## `join`

```text
Join a hub using the URL and one-time pairing code printed by `mcp-gateway pair`.

Usage: mcp-gateway join HUB_URL CODE [--name NAME] [--label LABEL] [--node-url URL]

Options:
  --name NAME       This computer's device id (lowercase letters, digits, dashes)
  --label LABEL     Display name shown in chats and footers
  --node-url URL    Override this computer's tailnet URL
  -h, --help        Print help

Example:
  mcp-gateway join https://hub.example.ts.net:8766 ABCD-EFGH --name laptop-1
```

## `devices`

```text
Inspect and manage computers paired to a hub.

Usage: mcp-gateway devices [COMMAND]

Commands:
  list       List paired devices, status, default computer and mode (default)
  default    Set or clear the default computer for chats that do not pick one
  mode       Set multi-device mode (relaxed or strict)
  rename     Change a device's (or hub's) display name
  forget     Remove a paired device from this hub (requires --yes; alias: remove)
  footer     Preview the tool-result footer line

Options:
  -h, --help   Print help

Example:
  mcp-gateway devices list
```

### `mcp-gateway devices list`

```text
List paired devices, online state, default computer and mode.

Usage: mcp-gateway devices list

Options:
  -h, --help   Print help

Example:
  mcp-gateway devices list
```

### `mcp-gateway devices default`

```text
Set or clear the default computer used when a chat does not report its own.

Usage: mcp-gateway devices default <NAME | none>

Options:
  -h, --help   Print help

Example:
  mcp-gateway devices default laptop-1
```

### `mcp-gateway devices mode`

```text
Set whether chats move freely between enrolled computers (relaxed) or ask per computer (strict).

Usage: mcp-gateway devices mode <relaxed | strict>

Options:
  -h, --help   Print help

Example:
  mcp-gateway devices mode strict
```

### `mcp-gateway devices rename`

```text
Change a paired device's (or this hub's) display name.

Usage: mcp-gateway devices rename NAME "Display name"

Options:
  -h, --help   Print help

Example:
  mcp-gateway devices rename laptop-1 "Old laptop"
```

### `mcp-gateway devices forget`

```text
Remove a paired device and its credential from this hub (alias: remove).

Usage: mcp-gateway devices forget NAME --yes

Options:
  --yes        Required confirmation to remove the device
  -h, --help   Print help

Example:
  mcp-gateway devices forget laptop-1 --yes
```

### `mcp-gateway devices remove`

```text
Remove a paired device and its credential from this hub (alias for forget).

Usage: mcp-gateway devices remove NAME --yes

Options:
  --yes        Required confirmation to remove the device
  -h, --help   Print help

Example:
  mcp-gateway devices remove laptop-1 --yes
```

### `mcp-gateway devices footer`

```text
Print an example tool-result footer line for a device.

Usage: mcp-gateway devices footer [NAME]

Options:
  -h, --help   Print help

Example:
  mcp-gateway devices footer laptop-1
```

## `approver`

```text
Share a headless hub's approval popups with another computer on your tailnet.

Usage: mcp-gateway approver <export|remote> ...

Commands:
  export   (hub) Print one secret line for a PC (stdout only; pipe over SSH)
  remote   (PC) Add, list or remove a hub's remote approval popups

Options:
  -h, --help   Print help

Example:
  ssh HUB mcp-gateway approver export | mcp-gateway approver remote add
```

### `mcp-gateway approver export`

```text
(hub) Print one secret line containing the hub's tailnet URL and approvals token.

Usage: mcp-gateway approver export [--remote] [--force]

Options:
  --remote     Mark this hub as using remote approvals in settings.json
  --force      Allow printing the secret to an interactive terminal
  -h, --help   Print help

Example:
  ssh HUB mcp-gateway approver export | mcp-gateway approver remote add
```

### `mcp-gateway approver remote`

```text
(PC) Manage remote approval popup services for headless hubs.

Usage: mcp-gateway approver remote <add|list|remove> ...

Commands:
  add      Read the line from `approver export` on stdin and enable popups
  list     List configured remote hubs and their service state
  remove   Stop and remove a hub's remote popup service

Options:
  -h, --help   Print help

Example:
  mcp-gateway approver remote list
```

### `mcp-gateway approver remote add`

```text
(PC) Read a line from `mcp-gateway approver export` on stdin and start popups for that hub.

Usage: mcp-gateway approver remote add [--label LABEL]

Options:
  --label LABEL   Custom label shown in approval popups
  -h, --help      Print help

Example:
  ssh HUB mcp-gateway approver export | mcp-gateway approver remote add --label "Home hub"
```

### `mcp-gateway approver remote list`

```text
(PC) List configured remote hubs and whether their popup service is active.

Usage: mcp-gateway approver remote list

Options:
  -h, --help   Print help

Example:
  mcp-gateway approver remote list
```

### `mcp-gateway approver remote remove`

```text
(PC) Stop and remove the remote popup service and token file for a hub.

Usage: mcp-gateway approver remote remove NAME

Options:
  -h, --help   Print help

Example:
  mcp-gateway approver remote remove home-hub
```

## `whoami-config`

```text
Print Claude Desktop and Claude Code snippets for device_whoami (prints only, changes nothing).

Usage: mcp-gateway whoami-config

Options:
  -h, --help   Print help

Example:
  mcp-gateway whoami-config
```

## `whoami-server`

```text
Run the local device_whoami MCP server over stdio (started by Claude Desktop / Claude Code).

Usage: mcp-gateway whoami-server

Options:
  -h, --help   Print help

Example:
  mcp-gateway whoami-server
```

## `devwatch`

```text
Optional activity hint helper for multi-device hubs (never decides alone).

Usage: mcp-gateway devwatch [status|once|run|proxy|chrome]

Commands:
  status    Show available signals, current score and target hub (default)
  once      Sample once and send one hint to the hub
  run       Run the continuous hint loop
  proxy     Manage the optional narrow web-chat proxy (off by default)
  chrome    Launch the dedicated Chrome profile for the optional proxy

Options:
  -h, --help   Print help

Example:
  mcp-gateway devwatch status
```

### `mcp-gateway devwatch status`

```text
Show available activity-hint signals, current score and hub target.

Usage: mcp-gateway devwatch status

Options:
  -h, --help   Print help

Example:
  mcp-gateway devwatch status
```

### `mcp-gateway devwatch once`

```text
Sample activity hints once and send the payload to the hub.

Usage: mcp-gateway devwatch once

Options:
  -h, --help   Print help

Example:
  mcp-gateway devwatch once
```

### `mcp-gateway devwatch run`

```text
Run the activity-hint loop until stopped.

Usage: mcp-gateway devwatch run

Options:
  -h, --help   Print help

Example:
  mcp-gateway devwatch run
```

### `mcp-gateway devwatch proxy`

```text
Manage the optional narrow web-chat proxy (off by default).

Usage: mcp-gateway devwatch proxy <setup|start|stop|status|teardown>

Options:
  -h, --help   Print help

Example:
  mcp-gateway devwatch proxy status
```

### `mcp-gateway devwatch chrome`

```text
Launch Chrome with the dedicated profile configured for the optional web-chat proxy.

Usage: mcp-gateway devwatch chrome

Options:
  -h, --help   Print help

Example:
  mcp-gateway devwatch chrome
```

## `tailscale-key`

```text
(hub) The hub's own Tailscale key: approve new devices of yours, key expiry off, old copies.

Off until you store a key. The hub then approves a new phone or tablet with one tap in the Gateway app, turns its
key expiry off, and (after you say yes in the app) removes its old offline copy. Guide: docs/TAILSCALE_HUB_KEY.md.
Runs as root (sudo asks for your password); the secret stays in /etc/mcpgw-tskey/, readable by root only.

Usage: mcp-gateway tailscale-key [set|status|log|update|wipe]

Commands:
  set       Store an OAuth client (asks for its ID and secret), check it with Tailscale, start the helper
  status    Show on or off, the client ID's start, the owner and the newest actions (default)
  log       Show the newest actions (approve, key expiry, removals, refusals)
  update    Copy the helper again after a gateway update and restart it
  wipe      Stop the helper and delete the stored secret (then revoke the client in the admin console)

Options:
  -h, --help   Print help

Example:
  mcp-gateway tailscale-key set
```

### `mcp-gateway tailscale-key set`

```text
Store the hub's Tailscale OAuth client and start the helper.

Asks for the client ID and the secret (not shown as you type), or reads them as two lines from stdin. Tailscale
must accept it (one test call) or nothing is stored. The secret never goes on a command line or in the environment.

Usage: mcp-gateway tailscale-key set [--owner LOGIN] [--no-check]

Options:
  --owner LOGIN   Your Tailscale login, when the hub is not signed in as you (for example a tagged hub)
  --no-check      Store it without asking Tailscale first
  -h, --help      Print help

Example:
  mcp-gateway tailscale-key set
```

### `mcp-gateway tailscale-key status`

```text
Show whether the hub holds a Tailscale key, and its newest actions.

Usage: mcp-gateway tailscale-key status

Options:
  -h, --help   Print help

Example:
  mcp-gateway tailscale-key status
```

### `mcp-gateway tailscale-key log`

```text
Show the newest actions of the hub's Tailscale key (no secrets in it).

Usage: mcp-gateway tailscale-key log [N]

Options:
  -h, --help   Print help

Example:
  mcp-gateway tailscale-key log 50
```

### `mcp-gateway tailscale-key update`

```text
Copy the helper from the installed gateway again and restart it.

Usage: mcp-gateway tailscale-key update

Options:
  -h, --help   Print help

Example:
  mcp-gateway tailscale-key update
```

### `mcp-gateway tailscale-key wipe`

```text
Stop the helper and delete the stored secret from this hub.

Then delete the client itself in the admin console (Settings > Trust credentials > the client > Revoke), which also
ends any token made from it. The list of past actions stays.

Usage: mcp-gateway tailscale-key wipe

Options:
  -h, --help   Print help

Example:
  mcp-gateway tailscale-key wipe
```
