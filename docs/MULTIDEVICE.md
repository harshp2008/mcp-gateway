# Roles and using several computers

## Roles, with examples

| Role | What it is | Example |
| --- | --- | --- |
| **standalone** | This computer is the gateway and the computer it controls. | Your laptop. Claude.ai reaches `https://laptop.<tailnet>.ts.net/mcp` and runs commands on it. |
| **hub** | An always-on computer that fronts your other computers. It can also have its own tools. | A small box at home. Claude.ai has one connector for it, which forwards to your laptops. |
| **node** | A computer controlled through a hub. It still runs its own gateway; the hub talks to it over your private Tailscale network (never the public internet). | Your laptop, joined to the hub. |

Why a hub? When a standalone laptop is off, nothing can answer for it. A hub stays up, keeps the laptop's tools listed, and answers `Device LAPTOP is offline (last seen ...)` instead of a bare connection error. It still **cannot run anything on a device that is off**.

Two standalone computers also work without a hub: one connector each (`mcp-main-laptop`, `mcp-old-laptop`). Every tool description names the computer it runs on.

## Using several computers

When **two or more devices are paired to a hub**, multi-device mode turns on by itself (`"multidevice": {"enabled": false}` in the hub's `settings.json` turns it off; with one device nothing changes).

- **One name per tool.** The hub lists `terminal_run_command` once, not once per computer. Every tool takes an optional `device` argument. The hub's own tools count as one more computer.
- **Each chat has its computer.** If the AI names a computer the chat may not use, nothing runs and it is told so. It never falls back to another computer by itself.
- **How a chat gets its computer.** Never by a guess (not "the computer this sign-in used last", and never the activity hint):
  1. The connector is for one computer (`/mcp/d/<computer>`), or sends an `X-Device` header (or only one computer exists).
  2. With `device_whoami` (Claude Desktop, Claude Code): the hub puts a session code in the chat's instructions; the AI calls `device_whoami` with it before its first tool call.
  3. Otherwise the first tool call is answered at once with nothing run and a session code. If the AI does not have `device_whoami`, repeating the same call runs on the **default computer** you chose (`mcp-gateway devices default "Main laptop"` or website Settings). With no default set, the AI asks you which computer.
  4. Strict mode only: if the chat has not reported its computer after 20 s (`popup_delay_seconds`), a popup on every online computer asks *"Use THIS computer?"* (`"first_call": "code"` turns those popups off).
- **Switching computers.** Pass `device` or call `devices_use`. **Relaxed mode** (default): no popup, including when switching back. **Strict mode**: a popup on the new computer first. In both modes a chat can only use computers you enrolled (`mcp-gateway pair` or website Add device).
- **Result footer.** Every result starts with where it ran: `Ran on Laptop 2 ...` (`"footer": false` turns it off). Every approval popup also names the computer.
- **Read-only check across all computers.** `devices_probe` runs `hostname`, `exists`, `stat`, `list` or `head` across all allowed computers in one table. See [TOOLS.md](TOOLS.md).
- **More than one computer in a chat.** `devices_add` adds a computer without switching current (popup in strict mode). `devices_list` shows all computers and the current chat's allowed set.
- **Names.** On the hub: `mcp-gateway devices rename laptop-1 "Laptop 1"`. `mcp-gateway devices list` shows devices, the default computer, the mode and the website address.

## The hub's website (Tailscale only)

Open `https://<hub>.<your-tailnet>.ts.net:8766/hub/` on any device signed in to your tailnet (`mcp-gateway devices list` on the hub prints the address). Pages:

- **Home**: every computer, online or offline, last seen, which is the default, and its version (mismatches are flagged).
- **Add device**: a one-time code (10 min, single use) with copy-paste commands and a QR. The hub restarts by itself after the computer joins.
- **Connect apps**: the connector URL and short steps for Claude.ai, Claude Desktop/Code and Gemini.
- **Approvals**: Approve / Deny buttons for new apps, tool calls and device questions. Desktop popups keep working; the first answer wins.
- **Chats**: each chat and the computers it may use; Remove / Add per chat.
- **Settings**: the default computer and Relaxed / Strict mode.

The website is never on Funnel. It answers only requests from `tailscale serve` carrying your Tailscale identity, and every POST checks origin and a login-bound form token. Turn it off with `"web": false` in `settings.json`, or restrict logins with `"web_allowed_logins": ["you@example.com"]`.

## What is automatic where

| App | How the computer is known |
| --- | --- |
| Claude Code on a computer | With the local `device_whoami` tool, or a connector for that computer. |
| Claude Desktop | With the local `device_whoami` tool: one extra call per new chat, no question. Without it: the default computer. |
| Claude.ai / Gemini in a browser | The default computer; name another in the chat to switch. Optional: the narrow proxy below. |
| Phone apps | The default computer (every result says `Ran on ...`); name another in the chat to switch. |

## One connector per computer (optional)

`mcp-gateway connect devices` prints `https://<hub>/mcp/d/<computer>` for each computer and `https://<hub>/mcp/all` for all computers. A chat using a per-computer URL can only use that computer, with no popup. A static `X-Device: Laptop 1` header does the same where an app allows headers. Both can only narrow, never widen.

Which apps accept this is **not verified yet**: `mcp-gateway debug trace on` shows what each app sends ([MULTIDEVICE-CHECKS.md](MULTIDEVICE-CHECKS.md)).

## `device_whoami` (Claude Desktop, Claude Code)

`install.sh`, `mcp-gateway join` and `mcp-gateway desktop` add it on every device of a hub and on a hub with a screen: to Claude Desktop (backed up first; asks before closing) and to Claude Code if `claude` and `~/.claude.json` exist. To add only this: `mcp-gateway desktop --whoami-only`. Linux only; on other setups `mcp-gateway whoami-config` on the hub prints a snippet to paste.

The hub's instructions carry a single-use init code (default lifetime `init_code_hours`: 12 h, kept across hub restarts in `device-codes.json` as HMACs under `session-code.key` beside it (audit D12; releases up to 0.7.7 stored plain hashes)). A refusal carries a single-use refusal code (default lifetime `code_seconds`: 900 s / 15 min).

## Activity hint (`devwatch`, Linux)

Runs with the popup service on each computer. Checks only whether a browser or Claude Desktop has a busy connection to claude.ai / anthropic.com / gemini.google.com, how long since you last typed or moved the mouse (GNOME Wayland), and whether the browser opened the gateway recently. Reads no content and needs no root. Sends only a number and signal names to the hub. Since 2026-12-03 it never chooses a computer; `gateway_status` shows the scores. `mcp-gateway devwatch status` shows what it sees.

## Optional narrow proxy (off by default)

`mcp-gateway devwatch proxy setup`, then `mcp-gateway devwatch chrome` opens a separate Chrome profile whose claude.ai/Gemini traffic goes through a local proxy that notices when a chat calls a gateway tool and tells the hub. Its CA uses X.509 name constraints for the AI hosts only and is trusted only in that profile; other sites pass untouched; if the proxy stops, chats keep working. `mcp-gateway devwatch proxy teardown` removes everything.

Tested only against local fake HTTPS servers (pre-versioning, before `0.1.0`; `docs/experiments/2026-12-01-gateway-multidevice.md`, `unit_proxy` 11). The chat format is undocumented and may change. Claude Desktop is not covered.

## What happens when ...

| Event | Standalone | Hub + laptop as a node |
| --- | --- | --- |
| Laptop reboots | Services start at boot before login. Down for ~30–60 s. | Hub keeps answering: tools stay listed, calls say `Device LAPTOP is offline` until back. |
| Power loss | Same as reboot; damaged files are repaired or set aside (`doctor` shows which). Damaged signing key means apps sign in again once. | Same on the laptop; the hub is unaffected. |
| Laptop off, asleep, or offline | Nothing answers. Apps show a connection error. | Hub answers `Device LAPTOP is offline (last seen ...)`. Nothing runs. |
| Hub off | (no hub) | Hub connector fails like an off laptop. A device's own connector still works if added. |
| Tailscale down | Web apps cannot reach it. Local Claude Code works (Claude Desktop uses `npx mcp-remote` on `127.0.0.1`). | Hub sees devices as offline (tools stay listed). |
| One MCP server crashes | Only its tools fail, with a reason and fix. Everything else works. Retried after 5 s up to 5 min. | Same, on whichever computer runs it. |
| Popup service not running | Gated requests fail at once (`systemctl --user start mcp-gateway-approver`). Already-trusted clients keep working. | Same per computer. The hub's access to each device was approved at join time. |

## Multi-device and `devwatch` settings (`settings.json`)

All keys below are from `MD_DEFAULTS` in `bin/mcp-gateway`. Apply changes with `mcp-gateway restart` on the hub.

| Key under `"multidevice"` | Default | Meaning |
| --- | --- | --- |
| `enabled` | `"auto"` | `"auto"` = on with 2+ paired devices, or `true` / `false` |
| `footer` | `true` | Start every result with `Ran on <computer>...` |
| `picker_seconds` | `60` | How long `"Use THIS computer?"` popups wait (no answer = nothing runs) |
| `first_call` | `"popup"` | `"popup"` shows pickers while returning the session code; `"code"` shows no popups |
| `code_seconds` | `900` | Lifetime of the single-use session code in a refusal (15 min) |
| `init_code_hours` | `12` | Lifetime of the single-use session code in the hub's instructions (kept in `device-codes.json`) |
| `sticky_hours` | `4` | How long the last computer of a sign-in is named as a suggestion (0 = off; never chosen) |
| `scope_idle_hours` | `336` | Forget a chat's computer after this many idle hours (14 days; 12 h before 0.1.4) |
| `watchdog` | `true` | Collect `devwatch` activity hints (shown in `gateway_status`; never chooses) |
| `hint_high` / `hint_low` | `0.7` / `0.3` | Kept for old configs; hints never choose a computer |
| `resume` | `true` | A chat keeps its computer across a hub restart |
| `hub_label` | `""` | Display name of the hub itself as a computer (default: its name) |
| `default_device` | `""` | Computer a chat runs on when it does not report its own (`""` = ask in chat) |
| `mode` | `"relaxed"` | `"relaxed"` (no popup between enrolled computers) or `"strict"` (popup for new computers) |
| `popup_delay_seconds` | `20` | Strict mode: wait before showing `"Use THIS computer?"` popups so `device_whoami` can answer first |

Activity hint and proxy keys under `"devwatch"`: `ai_hosts_extra` (list), `proxy` (`false`), `proxy_port` (`18799`), `proxy_patterns` (list).

## Windows device (not tested)

In PowerShell, in the cloned repo:

```powershell
.\install.ps1 -Hub <URL> -Code <CODE>
```

Installs the device role only (no hub, no public access) as two Scheduled Tasks that start when you log in. **Written, NOT tested on a real Windows machine.**

## Honest limits

Device scoping is a **seatbelt against the wrong computer, not a security boundary**: anyone allowed to use the hub can name any computer. Which apps keep one session id per chat is not verified yet. Full list: [LIMITATIONS.md](LIMITATIONS.md).
