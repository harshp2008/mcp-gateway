# mcp-gateway

One MCP endpoint that fronts all your MCP servers (terminal, Figma, WhatsApp, anything) for **Claude.ai, Claude Desktop, Claude Code, Gemini web, or any MCP client**, protected by OAuth and by a popup on your own computer.

- **Nothing gets in without a click on the computer.** Every new client triggers a popup there. No click, no access.
- **Dangerous commands are blocked.** Terminal commands go through [dcg](https://github.com/Dicklesworthstone/destructive_command_guard) (blocks `rm -rf /`-class commands).
- **One broken server never takes the rest down.** If Figma's server crashes, the terminal still works, and Claude can tell you what broke (`gateway_status`).
- **Survives reboots and power cuts** without you doing anything.
- Built on [hoophq/mcpproxy](https://github.com/hoophq/mcpproxy) (MIT) plus a patch set (`patches/mcpproxy.patch`, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)).

## Quick start

**One computer (standalone), 3 steps:**

1. `git clone https://github.com/harshp2008/mcp-gateway && cd mcp-gateway && ./install.sh`
2. `mcp-gateway funnel`: gives the gateway a public HTTPS URL so web apps can reach it (needs [Tailscale](https://tailscale.com/download), logged in).
3. `mcp-gateway connect`: step-by-step instructions for each app. Each one has exactly one **PASTE THIS** value. Paste it, click Connect, then approve the popup on the computer.

**Add a second device, 3 steps** (needs a computer that is always on, for example a desktop or a mini PC, to be the *hub*):

1. On the always-on computer: `./install.sh --role hub` (or, if the gateway is already installed: `mcp-gateway role hub`).
2. On the hub: `mcp-gateway pair`. It prints a one-time code (valid 10 minutes, single use) and the exact command for the device.
3. On the device: `./install.sh --role node --hub <URL> --code <CODE>` (or, if already installed: `mcp-gateway join <URL> <CODE>`).

Then add **one** connector for the hub in Claude.ai / Gemini. It shows every device's tools, named like `old-laptop_terminal_run_command`.

Check everything at any time: `mcp-gateway doctor`.

## Roles, with examples

| Role | What it is | Example |
|---|---|---|
| **standalone** (default) | This computer is the gateway and the computer it controls. | Your laptop. Claude.ai reaches it at `https://laptop.<tailnet>.ts.net/mcp` and runs commands on it. |
| **hub** | An always-on computer that fronts your other computers. It can also have its own tools. | A desktop at home. Claude.ai has one connector for the desktop, which forwards to the laptop and the old laptop. |
| **node** | A computer controlled through a hub. It still runs its own gateway; the hub talks to it over your private Tailscale network (never the public internet). | The laptop, joined to the desktop hub. |

Why a hub? When a standalone laptop is off, nothing can answer for it. A hub stays up: it keeps the laptop's tools listed and answers "Device LAPTOP is offline (last seen 14:02)" instead of a bare connection error. It still **cannot run anything on a device that is off**.

Two standalone computers also work without a hub: one connector each (`mcp-main-laptop`, `mcp-old-laptop`). Every tool description says which computer it runs on, so agents don't mix them up.

## Connect your apps

`mcp-gateway connect [claude|claude-code|gemini|other] [--qr]` prints these steps with your own name and URL filled in. Add `--qr` to show the URL as a QR code you can scan on a phone.

### Claude.ai and Claude Desktop
Settings > Connectors > Add custom connector. Paste the URL that `connect` shows (`https://<machine>.<tailnet>.ts.net/mcp`, port 443, no `:10000`). Connectors you add on claude.ai also appear in Claude Desktop.

Which **OAuth client** option to pick:
- **"Use Claude's published identity"** (CIMD): the gateway reads Claude's identity document from claude.ai; nothing is registered on the gateway. *Honest status:* tested end to end against the real gateway with a local stand-in for claude.ai (`tests/live_cimd.py`), **not yet against real Claude.ai**.
- **"Register automatically"** (DCR): Claude registers a client with the gateway. This is the path that has been used with real Claude.ai. Pick it if the first option fails.

Either way, approve the popup on the computer ("Approve & trust"). With CIMD, that trusts **only this one sign-in**: Claude's identity is shared by every Claude.ai account, so another account connecting the same way gets its own popup.

The installer also wires the local Claude Desktop app straight to `127.0.0.1` with its own token (`mcp-gateway desktop` redoes it), so Desktop on this computer keeps working when the internet is down.

### Claude Code
On the gateway computer (`connect claude-code` prints the exact line; the token never appears on screen):
```bash
mcp-gateway client add claude-code
claude mcp add --transport http mcp-<name> http://127.0.0.1:8765/mcp --header "Authorization: Bearer $(mcp-gateway client token claude-code)"
```
The first use shows a popup on the computer: "Trust this client". From another computer, use the public URL instead (`claude mcp add --transport http mcp-<name> https://<machine>.<tailnet>.ts.net/mcp`), then run `/mcp` in Claude Code to sign in with OAuth (the gateway accepts both CIMD and DCR clients; approve the popup).

### Gemini (web)
Settings > Connectors > Add custom connector, Authentication: OAuth, paste the same URL. Gemini registers itself (DCR). Approve the popup. In chats, @mention the connector.

Optional: Gemini shows an "Allow" card for every tool call. `mcp-gateway extension` writes a small Chrome extension that clicks **Allow once** for connectors named `mcp-*`. Load it at `chrome://extensions` > Developer mode > Load unpacked. dcg still blocks dangerous commands.

### Anything else
Streamable HTTP at the same URL, with OAuth 2.1 discovery, or a static header `Authorization: Bearer $(mcp-gateway client token NAME)` (create one first with `mcp-gateway client add NAME`).

## What happens when ...

| Event | Standalone (gateway on the laptop) | Hub on an always-on computer, laptop as a node |
|---|---|---|
| Laptop reboots | Services start by themselves at boot, even before login. Apps reconnect by themselves. Down for about 30-60 s. | Hub keeps answering: the laptop's tools stay listed, and calls say "Device LAPTOP is offline" until it is back. |
| Power loss | Same as a reboot. A file damaged by the power cut is repaired or set aside automatically (`doctor` shows which). If the signing key was damaged, apps sign in again once. | Same on the laptop; the hub is not affected. |
| Laptop off, asleep, or offline | **Nothing answers.** Apps show "couldn't connect". Nothing on the laptop can change that. | Hub answers "Device LAPTOP is offline (last seen …)". Nothing runs, because the laptop is off. |
| Hub off | (no hub) | The hub's connector fails like an off laptop. A device's own connector still works if you added one. |
| Tailscale down | Web apps (Claude.ai, Gemini) can't reach it. Claude Desktop/Code on the laptop itself keep working. | The hub sees devices as offline (tools stay listed). |
| One MCP server crashes (e.g. Figma app closed) | Only its tools fail, with a sentence saying why and what to do. Everything else works. You get a desktop notification. It is restarted by itself (after 5 s, then longer waits up to 5 min). | Same, on whichever computer runs it. |
| Popup service not running | Requests that need a click fail at once with "approval service not running … systemctl --user start mcp-gateway-approver". Clients you already trusted keep working. | Same per computer. The hub's own access to each device was approved at join time, so it needs no popup. |

## Troubleshooting

1. **`mcp-gateway doctor`**: checks services, boot start, every state file, Tailscale, Funnel, the public URL and each MCP server. Every problem line comes with the one command that fixes it. `--no-probe` skips starting the servers; `--json` is for scripts.
2. **Ask Claude to call `gateway_status`.** It is always listed (even when every server is down) and says which servers are up, which are down, why (exit code and last error line), and when the next retry is. On a hub it lists the devices; `<device>_gateway_status` shows that device's servers.
3. `mcp-gateway logs`: the last 80 log lines of both services.

Common cases:
- *"couldn't connect" in Claude.ai/Gemini*: the computer is off/offline, or Funnel is off. Run `doctor` on the computer.
- *Connector worked, now asks to sign in again*: the signing key was renewed (a damaged file after a power cut). Reconnect once.
- *A tool says "<server> is down"*: the sentence names the reason and the fix (e.g. "start the FigCraft app"). It comes back by itself.

## CLI

| Command | What it does |
|---|---|
| `mcp-gateway connect [app] [--qr] [--json]` | step-by-step setup for each app, one paste value each (alias: `info`) |
| `mcp-gateway funnel` | public HTTPS URL for web apps (Tailscale Funnel, port 443, only the MCP/OAuth paths) |
| `mcp-gateway doctor [--no-probe] [--json]` | read-only check of everything, with the fix for each problem |
| `mcp-gateway role [standalone\|hub\|node]` | show / change what this computer is |
| `mcp-gateway pair` / `join URL CODE` / `devices list\|remove NAME` | add and manage devices (hub / device side) |
| `mcp-gateway backend list\|add NAME [--optional] [--hint TEXT] -- cmd args\|remove NAME` | MCP servers behind the gateway |
| `mcp-gateway client add\|token\|remove NAME` | static tokens (Claude Code, scripts) |
| `mcp-gateway trust list\|revoke SUBJECT\|add SUBJECT [DAYS]\|reset` | who skips the popup |
| `mcp-gateway status\|restart\|logs\|render` | operations |
| `mcp-gateway desktop`, `extension`, `name`, `url`, `uninstall [--dry-run]` | see `mcp-gateway help` |

Settings that have no command live in `~/.mcp-gateway/settings.json` (applied at the next `mcp-gateway restart`): `"oauth_client_mode": "dcr"` turns CIMD off; `"cimd_hosts": ["example.com"]` allows more identity-document hosts (default: claude.ai only); `"dcr_prune_days": 0` stops removing registered clients unused for 30 days.

## Revoke access
```bash
mcp-gateway trust list
mcp-gateway trust revoke client:<name>                    # a static-token client
mcp-gateway trust revoke oauth:<client_id>                # an app that registered itself (DCR)
mcp-gateway trust revoke 'oauth:https://claude.ai/...#<id>'  # one Claude sign-in (CIMD)
```

## Uninstall
```bash
mcp-gateway uninstall --dry-run   # shows exactly what would happen
mcp-gateway uninstall
```
Stops and removes the services, turns off only this gateway's Funnel paths, removes its entry from Claude Desktop (asks before closing Desktop), and deletes `~/.mcp-gateway`. Tailscale, open-terminal, Go and the cloned repo stay. Then delete the connector in Claude.ai/Gemini.

## Limits (by design)
- A standalone laptop that is off, asleep or offline cannot answer anything. Apps show a connection error.
- A hub cannot run commands on a device that is off. It can only say so clearly.
- Every new client needs a human click on the gateway computer. That is the security model.
- A hub is one more always-on computer to keep running.
- Claude.ai/Gemini may cache the tool list per chat. If a server comes back mid-chat, its tools may only reappear in a new chat.

## Security notes
- A trusted client has full access to every server (including the terminal). The popup is the gate: only approve what *you* just started.
- **Claude's published identity (CIMD) is shared by every Claude.ai account**, so the gateway never trusts it as a whole. "Approve & trust" trusts that one sign-in (`oauth:https://claude.ai/…#<id>`, kept across token refreshes). `mcp-gateway trust add oauth:https://…` without `#<id>` is refused, and such an entry in trusted.json is ignored (`doctor` warns about it). The alternative, not taken: trusting the app id itself, which would let *any* future Claude.ai account skip the session popup once it got past the consent popup.
- CIMD documents are fetched only from allowlisted hosts (default claude.ai), over https, never from private/loopback/Tailscale addresses, no redirects, at most 64 KiB.
- Device links (hub to node) use the Tailscale network only (`tailscale serve`, port 8766), never Funnel.
- WhatsApp sends are not filtered by dcg.
- Secrets live in `~/.mcp-gateway/gateway.env` (mode 600). Never commit it.

## Tests
- Go unit tests: apply the patch to upstream `5566d29` and run `go test -race ./...` (see docs/ARCHITECTURE.md).
- `tests/live_resilience.py`: crashes, restarts, damaged files, popup service down (real binary, port 18765, throwaway home).
- `tests/live_pairing.py`: hub and node side by side (ports 18765/18766).
- `tests/live_install.py`: installer fresh install, upgrade in place (keeps trust/OAuth/signing key), forced failures roll back.
- `tests/live_cimd.py`: CIMD and DCR end to end with a local HTTPS stand-in for claude.ai (port 18775).
- `tests/qr_selftest.py`: the built-in QR encoder (needs OpenCV).
- `tests/oauth-test.py`: OAuth + consent against an already running *test* gateway (`MCPGW_TEST_URL`, `MCPGW_HOME`); it changes trust entries, so never point it at the live one.

None of them touch the live gateway, its files, or Tailscale.
