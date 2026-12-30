# mcp-gateway

One MCP endpoint that fronts all your MCP servers (terminal, Figma, WhatsApp, anything) for **Claude.ai, Claude Desktop, Claude Code, Gemini web, or any MCP client**, protected by OAuth and by a popup on your own computer.

- **Nothing gets in without a click on the computer.** Every new client triggers a popup there. No click, no access.
- **Strangers cannot even ask.** From the public internet, a new app can sign in only while you have opened a *connect window* (`mcp-gateway connect open`, 10 minutes). The rest of the time the public sign-in page only waits and no popup appears, so nobody who finds your URL can make a look-alike popup show up. Your own devices on your tailnet sign in to known AI apps without a window (you still approve). Apps already connected are not affected.
- **Dangerous commands are blocked.** Terminal commands go through [dcg](https://github.com/Dicklesworthstone/destructive_command_guard) (blocks `rm -rf /`-class commands).
- **One broken server never takes the rest down.** If Figma's server crashes, the terminal still works, and Claude can tell you what broke (`gateway_status`).
- **Survives reboots and power cuts** without you doing anything.
- **Back to your desktop after a crash, from your phone** (Linux + GDM; Tested on Main laptop on 26 Dec, Experimental
  elsewhere): when the desktop crashes to the login screen, the laptop asks your phone; a fingerprint-signed yes plus
  your password logs it back in once, without a reboot ([docs/REBOOT.md](docs/REBOOT.md)). Off until you turn it on.
  Since app 0.7.4 a password saved on the phone is filled in after a fingerprint, here and in every
  other password prompt of the app ([docs/SUDO.md](docs/SUDO.md)). Also since 0.7.4 (sudo helper 0.1.6), **Log back in
  without asking**: a timer on the laptop page (Off, 1 h, 4 h, No limit in red, Custom). While it runs, a chat that
  asks through the gateway (`log_back_in_after_crash`) logs the laptop back in after a crash without your tap; with no
  chat asking it still waits for you, and it never logs in by itself because it crashed.
- **Monitoring agents hear about a crash as it happens** (sudo helper 0.1.7, on branch
  `gateway-crash-events-for-agents`, not released; Experimental, tested against a sandbox laptop only): the tool
  `wait_for_crash` blocks until the laptop is at the login screen after a crash, and `mcp-gateway crash-watch` runs
  that from another device (the other laptop), as a Claude Code background task that wakes the session only on a
  crash, or as an MCP events / channel server. The agent then asks with `log_back_in_after_crash`, under the same
  rules ([docs/AGENT-EVENTS.md](docs/AGENT-EVENTS.md)).
- Built on [hoophq/mcpproxy](https://github.com/hoophq/mcpproxy) (MIT) plus a patch set (`patches/mcpproxy.patch`, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)).

## Install

Three roles, one command each. Every question has a default (Enter takes it), menus work with the arrow keys,
and you can run a command again at any time: it shows what is already set up and keeps it unless you change it.
Without a terminal (over `ssh host cmd`, in a script) or with `--yes` it takes the defaults, and any answer can be
given up front (`--KEY VALUE` or an answers file): [docs/SETUP.md](docs/SETUP.md).

**1. The hub** (an always-on computer: a TV box, a mini PC, a desktop; over SSH is fine):

```bash
curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash -s -- hub
```

What you are asked: its name; how web apps reach it (**public URL with Tailscale Funnel**, tailnet only, or your
own URL); tools of its own (default none: it fronts your laptops); OAuth (Claude's identity or automatic
registration); the connect window (on); where approval popups show (its own screen, or **your laptop** for a box
without a screen); automatic updates (on). It installs Tailscale and logs in if you say yes (through `sudo`
itself), then prints exactly what to do next: open a connect window and paste the connector URL into Claude, and
a pairing code for your first laptop.

**2. Each laptop** (finds your hub on the tailnet by itself):

```bash
curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash -s -- laptop
```

What you are asked: its name and how chats show it; which hub (a list of the hubs it found, or type one); the
hub's one-time pairing code (typed, or **fetched from the hub over SSH** for you); its tools (terminal on, gortex
with its folder, FigCraft, ...); whether it shows the hub's approval popups; optionally the **sudo broker** (sudo
approved from your phone) and "reboot and log in once" (needs root once: through `sudo` itself or approved on the
phone; never a password typed into setup); Claude Desktop / Code on it. It ends with `mcp-gateway doctor`.
`mcp-gateway setup reboot` (any time later) shows whether this computer supports "reboot and log in once" and "log
back in after a crash", at which support level (Tested / Experimental), installs it, and sets each feature on or off
([docs/REBOOT.md](docs/REBOOT.md)).

**3. The phone app** (from a laptop, phone on a USB cable or Wi-Fi):

```bash
mcp-gateway setup app
```

It lists the phones on adb (and explains USB debugging when there is none), checks the APK (SHA-256 and this
project's signing key), installs and opens Gateway, and tells you what to tap on the phone.

Where mcp-gateway is installed already, the same is `mcp-gateway setup hub|laptop|app` (or just `mcp-gateway
setup`, which asks). Check everything at any time: `mcp-gateway doctor` (a green/red list per role, with the fix
for each red line).

The installer copes with slow or unstable GitHub: progress bar, stall detection, retries that **resume** where
they stopped (also on the next run), a plain "GitHub is slow from here right now" when it is, SHA-256 checked
before anything runs. 64-bit ARM has no prebuilt release yet (it says how to build from source).

**By hand** (still works): `git clone https://github.com/harshp2008/mcp-gateway && cd mcp-gateway && ./install.sh`
(asks standalone / hub / device), then `mcp-gateway funnel`, `mcp-gateway connect`, `mcp-gateway pair` on a hub and
`mcp-gateway join URL CODE` on a device. A hub on a box without a screen: `mcp-gateway setup hub --approvals laptop`
(or by hand: `ssh <box> mcp-gateway approver export --remote | mcp-gateway approver remote add` on the PC). Popups for
the hub then appear on the PC; with the PC off, the hub refuses everything that needs a click. Notes on the TV-box
hub: [rk3188-tvbox-debian](https://github.com/harshp2008/rk3188-tvbox-debian).

## Supported systems

| System | Status |
|---|---|
| Linux (x86-64; 32-bit ARM such as the TV-box hub) | supported |
| Windows | experimental, not run yet |
| macOS | experimental, not run yet |
| Android | experimental, not run yet |

"Not run yet" means exactly that: no code of this project has run on those systems. (A Windows device installer,
`install.ps1`, is written but has never run on Windows; the updater has only "not implemented" stubs for Windows,
macOS and Android.)

## Versions and automatic updates

The whole system has **one version** (the `VERSION` file; releases are git tags `vX.Y.Z` with a GitHub Release
holding one archive per platform and `SHA256SUMS`). Every computer runs an updater service that keeps it on the
latest release, or on the version the hub **pins**: hub first, devices follow, nobody logs in anywhere.

- It checks at boot, a minute later, when the network comes back, every ~6 hours, and when another computer reports a
  different version (that only *triggers* a check: files always come from the GitHub Release, never from a peer).
- It downloads over HTTPS, verifies SHA-256, waits until no tool call runs, switches versions atomically (the old one
  is kept), restarts through systemd, checks health, and **rolls back by itself** if the new version is not healthy.
- It never downgrades by itself. To go back for every computer: `mcp-gateway update pin 0.1.0` on the hub
  (`update unpin` to follow the latest again).
- A device whose wire protocol the hub cannot serve is refused with "update needed ..." and updates itself at once.
- The **sudo broker** is not in the updater. After a release that changes it (0.7.2 does: broker 0.1.5), run
  `mcp-gateway-sudo self-update main` on each laptop; coming from a broker older than 0.1.4, run it twice
  ([release notes](docs/release-notes/0.7.2.md)).
- `mcp-gateway version`, `mcp-gateway update` (status), `mcp-gateway status` (a `version mismatch` line), and the
  website's Home page (each computer's version) show where everything stands.

How releases are made, what happens offline, and the trust model: [docs/UPDATES.md](docs/UPDATES.md).

## Install the app

The Android app (**Gateway**, package `dev.harshp.mcpgw`, Android 10+, arm64) approves `sudo` on your computers from
the phone. See [android/README.md](android/README.md) for what it does. It is not on the Play Store and the project
is not registered with Google (on purpose): it is installed from your laptop, which you set up anyway.

**From a laptop over adb (the main way, for everyone):**

1. On the phone, turn on USB debugging once: Settings > About phone > tap **Build number** 7 times, then
   Settings > Developer options > **USB debugging**. Plug the phone into the laptop and tap **Allow** on
   "Allow USB debugging?" (tick "Always allow from this computer").
   No cable? Android 11+: `mcp-gateway app pair` shows a QR code to scan in Developer options > **Wireless
   debugging** > Pair device with QR code (or `mcp-gateway app pair --code` with the 6-digit code).
2. On the laptop (needs `adb`: `sudo apt install adb`):

```bash
mcp-gateway app list            # which phones, which app version, update due?
mcp-gateway app identify        # the phone shows "MCP gateway: <model>" and buzzes (which one is it?)
mcp-gateway app install         # first install: asks y/N, then installs and opens the app
```

3. From then on, plugging the phone into a laptop that runs the gateway **updates the app by itself** (the updater
   service watches adb; it never downgrades and waits while a sudo approval is open on the phone). A phone without
   the app gets a popup on the laptop: "Install Gateway on <model>?" with Identify / Install / Not now.
   `mcp-gateway app update` does it by hand; `mcp-gateway app forget PHONE` removes this laptop's Wi-Fi pairing.

Before anything reaches the phone, the laptop checks the release's `SHA256SUMS` and `app.json` and that the APK is
signed by this project's key (pinned: `61c2d6f5...2b63fa` up to 0.4.1, `ea386e85...37cf5e0` with the rotation
lineage from 0.5.0). It always uses `adb install -r` and never uninstalls: pairings and saved passwords stay.

**Optional: the app's own updater.** Menu > **Check for updates** (and a daily check) downloads the new APK from
GitHub, with the same checks, and asks before a ~40 MB download on mobile data. Android then asks you to confirm.
Note: from 2027 Android wants a one-time "advanced flow" on the phone before an app from a developer that is not
registered with Google can update itself; updating from a laptop over adb never needs it.

**By hand** (no laptop): download `mcp-gateway-android-<version>.apk` from
[GitHub Releases](https://github.com/harshp2008/mcp-gateway/releases) on the phone and open it. To check it first
on a computer: its `sha256sum` must equal its line in the release's `SHA256SUMS`, and
`python3 -I gateway/apksig.py mcp-gateway-android-<version>.apk` (or `apksigner verify --print-certs -v`) must show
the v3 signer `ea386e85c519346d5b2746bb4a100994a86ecc314a8924ff355457efd37cf5e0` with the lineage from
`61c2d6f57e8da73418ed6f11b1c79591677a83fe93810511b50c96fabc2b63fa`. Never uninstall to update: that wipes the
pairings and saved passwords.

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

**Signing in from your own device** (on your tailnet, Tailscale connected): for Claude, Gemini (Google), ChatGPT and command-line apps on your computer, you only approve the popup. **Otherwise open a connect window** (since 0.1.5): `mcp-gateway connect open` on the computer, on the hub over SSH, or on a laptop that answers the hub's popups (it then opens the hub's window); or **Open a connect window** on the hub website's Connect page. It stays open 10 minutes (`--minutes N`, 1 to 60) or until `mcp-gateway connect close`; `mcp-gateway connect status` shows it and how many sign-in attempts were refused while it was closed. Outside the window the sign-in page says "Waiting for you to allow new apps" and nothing pops up; it reloads itself for 10 minutes and links the hub website's Connect page, so opening a window carries the same sign-in on. After that it says "Connecting a new app is closed". A gateway restart closes it. Not affected by a closed window: apps that are already connected, their token refreshes, and Claude Code with a static token. An app that has to **sign in again** (for example after "Connector worked, now asks to sign in again" below) goes through the same rules as a new app. A renewal (refresh) token still works after it was exchanged, until the new one is used and for at most 7 days, so a client that never got the answer, or asked twice, stays signed in. The gateway log says why a renewal was refused (`refresh token refused`, without the token).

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
Settings > Connectors > Add custom connector, Authentication: OAuth, paste the same URL. Gemini registers itself (DCR). Approve the popup (from a device that is not on your tailnet, open a connect window first: `mcp-gateway connect open`). In chats, @mention the connector.

Optional: Gemini shows an "Allow" card for every tool call. `mcp-gateway extension` writes a small Chrome extension that clicks **Allow once** for connectors named `mcp-*`. Load it at `chrome://extensions` > Developer mode > Load unpacked. dcg still blocks dangerous commands.

### Anything else
Streamable HTTP at the same URL, with OAuth 2.1 discovery, or a static header `Authorization: Bearer $(mcp-gateway client token NAME)` (create one first with `mcp-gateway client add NAME`).

## Using several computers

When **two or more devices are paired to a hub**, multi-device mode turns on by itself (`"multidevice": {"enabled": false}` in the hub's settings.json turns it off; with one device nothing changes). Then:

- **One name per tool.** The hub lists `terminal_run_command` once, not once per computer. Every tool takes an optional `device` argument. The hub's own tools count as one more computer.
- **Each chat has its computer.** A chat runs its tools on the computer chosen for it. If the AI names a computer the chat may not use, nothing runs and it is told so. It never falls back to another computer by itself.
- **How a chat gets its computer.** Never by a guess: not "the computer this sign-in used last", not the activity hint.
  1. The connector is for one computer (`/mcp/d/<computer>`, see below), or sends an `X-Device` header (or only one computer exists).
  2. With `device_whoami` (Claude Desktop, Claude Code): the hub puts a session code in the chat's instructions; the AI calls `device_whoami` with it before its first tool call. No question.
  3. Otherwise the first tool call is answered at once, nothing run: *"No computer chosen yet for this chat ... Session code 123456 ... If you do NOT have device_whoami, simply repeat this same call: it will run on Main laptop, the user's default computer."* The repeat runs on the **default computer** you chose (website Settings, or `mcp-gateway devices default "Main laptop"`). The default is a setting, never "the computer used last". With no default set, the AI asks you which computer.
  4. Strict mode only: if the chat has not reported its computer after 20 s, a popup on every online computer asks *"Use THIS computer?"* (`"popup_delay_seconds"`, `"first_call": "code"` turns them off).
- **Naming a computer switches to it.** "Run it on the old laptop" → the AI passes `device` or calls `devices_use`. **Relaxed mode** (the default): no popup, also when going back. **Strict mode**: a popup on the new computer first. In both modes a chat can only use computers you enrolled (`mcp-gateway pair` or the website's Add device); nothing a chat says can enrol one.
- **Every result starts with where it ran**: `Ran on Laptop 2 ...`. (`"footer": false` turns it off.) Every approval popup names the computer too ("LAPTOP-2 wants to run: ...").
- **Ask every computer at once (read-only)**: `devices_probe` (does a path exist, size/date, list a folder, first lines of a file, hostname) returns one small table. It can only read: it uses `read_file` / `list_files` and refuses anything else.
- **More than one computer in a chat**: ask the AI ("also use Laptop 1"). It calls `devices_add`, and a popup on Laptop 1 asks you first. `devices_list` shows everything; `devices_use` switches.
- **Names**: `mcp-gateway devices rename laptop-1 "Laptop 1"` (on the hub). `mcp-gateway devices list` shows them, the default computer, the mode and the website address.

**The hub's website (phone-friendly, Tailscale only).** Open `https://<hub>.<your-tailnet>.ts.net:8766/hub/` on any device signed in to your tailnet (phone included; `mcp-gateway devices list` on the hub prints the address). Pages:
- **Home**: every computer, online or offline, last seen, which is the default, and its version (computers on another version than the hub are flagged).
- **Add device**: a one-time code (10 minutes, works once) with copy-paste commands for a fresh Linux computer and for one that already has mcp-gateway, and a QR. The hub restarts by itself after the computer joins and it shows on Home.
- **Connect apps**: the connector URL and short steps for Claude.ai, Claude Desktop/Code and Gemini.
- **Approvals**: big Approve / Deny buttons for new apps, tool calls and device questions. The popup on your PC keeps working; the first answer wins.
- **Chats**: each chat with the computers it may use; Remove / Add per chat.
- **Settings**: the default computer and Relaxed / Strict.

It is never public: it is served only on the tailnet port (not on Funnel), it answers only requests that carry your Tailscale identity, and every button checks it came from the site itself. `"web": false` in the hub's settings.json turns it off; `"web_allowed_logins": ["you@example.com"]` limits it to your login.

**What is automatic where:**

| App | How the computer is known |
|---|---|
| Claude Code on a computer | It runs there: add the `device_whoami` tool (below) or a connector for that computer. |
| Claude Desktop | With the local `device_whoami` tool: one extra tool call per new chat, no question. Without it: the default computer. |
| Claude.ai / Gemini in a browser | The default computer; name another in the chat to switch. Optional: the narrow proxy (below). |
| Phone apps | The default computer (every result says "Ran on ..."); name another in the chat to switch. |

**One connector per computer (optional).** `mcp-gateway connect devices` prints `https://<hub>/mcp/d/<computer>` for each computer and `https://<hub>/mcp/all` for "all computers". Add the hub several times in an app, one per URL: a chat in the "Laptop 1" connector can only use Laptop 1, with no popup. A static header `X-Device: Laptop 1` does the same where an app lets you set headers. Both can only narrow, never widen. *Which apps accept this is not verified yet*: `mcp-gateway debug trace on` shows what each app sends (see [docs/MORNING-CHECKLIST.md](docs/MORNING-CHECKLIST.md)).

**The `device_whoami` tool (Claude Desktop, Claude Code).** `install.sh`, `mcp-gateway join` and `mcp-gateway desktop` add it by themselves on every device of a hub, and on a hub that has a screen: to Claude Desktop (backed up first; asks before closing the app) and to Claude Code if the `claude` command and `~/.claude.json` are there. To add only this and change nothing else: `mcp-gateway desktop --whoami-only`. Linux only; on other setups `mcp-gateway whoami-config` on the hub prints a snippet to paste. It adds one local tool that tells the hub "this chat is on this computer" with the session code from the hub's message. The code works once, for one chat, for 60 seconds. Nothing is written to your computers; the computer the AI actually called is the one that reports.

**The activity hint (`devwatch`, Linux).** Runs with the popup service on each computer. It looks only at: whether a browser or Claude Desktop has a busy connection to claude.ai / anthropic.com / gemini.google.com, how long since you last typed or moved the mouse (works on GNOME Wayland), and whether the browser opened the gateway recently. It reads no content and needs no root. Only a number and signal names go to the hub. It never runs anything and never chooses a computer (since 2026-12-03); `gateway_status` shows the scores. `mcp-gateway devwatch status` shows what it sees.

**Optional narrow proxy (off by default).** `mcp-gateway devwatch proxy setup`, then `mcp-gateway devwatch chrome` opens a separate Chrome profile whose claude.ai/Gemini traffic goes through a local proxy that notices "this chat just called a gateway tool" and tells the hub. Its certificate authority can only vouch for the AI hosts (X.509 name constraints) and is trusted only in that separate profile; every other site passes untouched; if the proxy stops, chats keep working. `mcp-gateway devwatch proxy teardown` removes everything. *Tested only against a local fake server; the chat format is undocumented and may change. Claude Desktop is not covered.*

**Honest limits:** device scoping is a **seatbelt against the wrong computer, not a security boundary** (anyone who may use the hub can name any computer). The hub cannot run anything on a computer that is off. Which apps keep one session id per chat is not verified yet. The Windows device install is written but **not tested on a real Windows machine**. Full list: [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

**A Windows computer as a device** (written, NOT tested on Windows): in PowerShell, in the cloned repo: `.\install.ps1 -Hub <URL> -Code <CODE>` (both from `mcp-gateway pair` on the hub). It installs only the device role (no hub, no public access) as two Scheduled Tasks that start when you log in.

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
| `mcp-gateway setup [hub\|laptop\|app] [--yes] [--answers FILE]` | set up this computer for its role, or check and change it ([docs/SETUP.md](docs/SETUP.md)) |
| `mcp-gateway connect [app] [--qr] [--json]` | step-by-step setup for each app, one paste value each (alias: `info`) |
| `mcp-gateway connect open [--minutes N]` / `close` / `status [--json]` | the connect window: new apps can sign in only while it is open (10 min default, 1-60); `--hub NAME` / `--local` pick the gateway |
| `mcp-gateway funnel` | public HTTPS URL for web apps (Tailscale Funnel, port 443, only the MCP/OAuth paths) |
| `mcp-gateway doctor [--no-probe] [--json]` | read-only check of everything, in sections per role, with the fix for each problem |
| `mcp-gateway role [standalone\|hub\|node]` | show / change what this computer is |
| `mcp-gateway pair [--no-wait\|--code-only]` / `join URL CODE` | add a device (hub / device side) |
| `mcp-gateway approver export [--remote]` / `approver remote add\|list\|remove` | a hub without a screen: its popups on your PC (hub side / PC side) |
| `mcp-gateway devices list\|rename NAME "Name"\|forget NAME --yes\|footer` | the hub's computers, their display names, the result footer |
| `mcp-gateway connect devices [--qr]` / `whoami-config` | one connector URL per computer / device_whoami snippets |
| `mcp-gateway app list\|identify\|install\|update\|pair\|forget` | the phone app over adb: see, identify, install or update phones; Wireless debugging pairing ([Install the app](#install-the-app)) |
| `mcp-gateway devwatch status\|once`, `devwatch proxy ...`, `devwatch chrome` | activity hint; optional narrow proxy (off by default) |
| `mcp-gateway debug trace on\|off\|show` | record what apps send for 24 h (hashed ids, header names, no secrets) |
| `mcp-gateway backend list\|add NAME [--optional] [--cwd DIR] [--hint TEXT] -- cmd args\|remove NAME` | MCP servers behind the gateway |
| `mcp-gateway backend restart NAME` | apply one server's changed settings; the others and open chats keep working |
| `mcp-gateway client add\|token\|remove NAME` | static tokens (Claude Code, scripts) |
| `mcp-gateway crash-watch watch\|login\|wait-back\|status\|serve --config FILE` | crash events for monitoring agents, from any device of the tailnet ([docs/AGENT-EVENTS.md](docs/AGENT-EVENTS.md)) |
| `mcp-gateway trust list\|revoke SUBJECT\|add SUBJECT [DAYS]\|reset` | who skips the popup |
| `mcp-gateway status\|restart\|logs\|render` | operations |
| `mcp-gateway version` / `update [status]\|now [--force]\|pin VERSION\|unpin\|rollback\|log` | versions and automatic updates ([docs/UPDATES.md](docs/UPDATES.md)) |
| `mcp-gateway desktop`, `extension`, `name`, `url`, `uninstall [--dry-run]` | see `mcp-gateway help` |

Settings that have no command live in `~/.mcp-gateway/settings.json` (applied at the next `mcp-gateway restart`): `"oauth_client_mode": "dcr"` turns CIMD off; `"cimd_hosts": ["example.com"]` allows more identity-document hosts (default: claude.ai only); `"dcr_prune_days": 0` stops removing registered clients unused for 30 days; `"oauth": {"connect_window": false}` turns the connect window off (every new sign-in raises the popup at once, as before 0.1.5; `doctor` warns).

Multi-device settings (`"multidevice": {...}` on the hub; `mcp-gateway doctor` lists them with their current values): `enabled` (`"auto"` = on with 2+ paired devices, or `true`/`false`), `footer` (true), `picker_seconds` (60), `first_call` (a chat with no computer is always answered at once with a session code; `"popup"` also shows the popups meanwhile, `"code"` shows none), `code_seconds` (900: the code in a refusal; single use), `init_code_hours` (12: the code in the hub's instructions; single use, kept in `device-codes.json` as hashes across hub restarts), `sticky_hours` (4, 0 = off: how long the last computer of a sign-in is named as a suggestion; never chosen), `scope_idle_hours` (336 = 14 days: how long a chat keeps its computer without use; 12 before 0.1.4), `watchdog` (true), `hint_high` (0.7), `hint_low` (0.3), `resume` (true: a chat keeps its computer across a hub restart), `hub_label`. Activity hint and proxy: `"devwatch": {"ai_hosts_extra": [...], "proxy": false, "proxy_port": 18799, "proxy_patterns": [...]}`.

Per backend, also in `settings.json` (then `mcp-gateway backend restart NAME`):

- `"cwd": "/folder"`: the folder the server runs in, for the server and for its parent process. The folder must exist.
- `"probe": {"tool": "...", "arguments": {...}, "interval": "5m"}`: a cheap, read-only call that must succeed. If it fails, `gateway_status` shows the server DOWN with the error, even though its process started. The gateway makes this call by itself, without the approval checks, so never name a tool that changes anything.

gortex is an optional preset that uses both: [docs/GORTEX.md](docs/GORTEX.md).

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
- Several computers: choosing the computer per chat is a seatbelt, not a security boundary. Everything not yet verified with real apps is listed, with workarounds, in [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Security notes
- Device scoping (multi-device) only prevents mistakes. Anyone the hub trusts can still name any computer; the popup gate, OAuth and dcg are what protect you. The new `/device/ask` and `/device/report` endpoints are on the tailnet port only (never Funnel); a device proves itself with the token it gave the hub at join time.
- A trusted client has full access to every server (including the terminal). The popup is the gate: only approve what *you* just started.
- **The connect window** (0.1.5, audit D5): the hub's sign-in is on the public internet, so anyone could add its URL as a connector in *their own* Claude account, and the popup would look exactly like yours. Outside a window you opened, `/authorize` answers a fixed "waiting" page before it looks at the client (no popup, no consent slot used, no identity document fetched). One exception, on a hub with the website and a `ts.net` address: a request that `tailscale serve` marks as your own tailnet login (never a Funnel request) and whose callback is claude.ai, claude.com, chatgpt.com, Google's OAuth redirect hosts or your own computer goes to the popup at once. A page planted in your browser could raise that popup, but the sign-in code can only go to those apps, and you still have to approve. Refused attempts are counted (`connect status`) and logged at most once per client per hour and 20 lines per hour in all; more than 30 a minute get a bare 429. Inside the window the popup is still the gate: a stranger who connects during those minutes still needs your Approve. Opening a window needs the approvals token (this computer, a laptop that answers the hub's popups, or the hub website behind its tailnet login), never anything reachable from Funnel.
- **Claude's published identity (CIMD) is shared by every Claude.ai account**, so the gateway never trusts it as a whole. "Approve & trust" trusts that one sign-in (`oauth:https://claude.ai/…#<id>`, kept across token refreshes). `mcp-gateway trust add oauth:https://…` without `#<id>` is refused, and such an entry in trusted.json is ignored (`doctor` warns about it). The alternative, not taken: trusting the app id itself, which would let *any* future Claude.ai account skip the session popup once it got past the consent popup.
- CIMD documents are fetched only from allowlisted hosts (default claude.ai), over https, never from private/loopback/Tailscale addresses, no redirects, at most 64 KiB.
- Device links (hub to node) use the Tailscale network only (`tailscale serve`, port 8766), never Funnel. A hub also serves its approvals API there (bearer token), so a headless hub can be approved from your PC; never over Funnel.
- WhatsApp sends are not filtered by dcg.
- **Sudo from the phone** (optional, [docs/SUDO.md](docs/SUDO.md)): every command asks your phone, unless you say
  otherwise in the Gateway app. Its three settings (0.7.0; any length since app 0.7.2 with broker 0.1.5). Each is one
  row of four choices and a Custom button (a green pencil since app 0.7.3; "Custom…" in 0.7.2):
  - **Remember my password for** 15 min / 1 h / 12 h / Until restart, or Custom (1 minute to 24 hours): how long the
    laptop keeps the password in memory, so a yes is one tap. It never asks you less often.
  - **Don't ask me for** Off / 1 h / 4 h / No limit, or Custom (5 minutes to 7 days, or until a time) (bypass): every
    admin command from every chat runs with no tap. It turns itself off when the time is up; with **No limit**,
    anything running as you gets sudo until you pick Off. It also covers "reboot and log in once". While it is on, Home
    shows an amber "Main laptop: not asking" row with **Turn off**, and one notification per laptop counts what ran.
  - **Trust a chat after one approval for** Off / 1 h / 12 h / 24 h, or Custom (1 minute to 7 days): later commands
    from that chat run without asking. Never covers a reboot.

  With a broker older than 0.1.5 there is no Custom; since app 0.7.3 each row says so and gives the update
  command (`mcp-gateway-sudo self-update main`, twice from before 0.1.4). Also since 0.7.3: the app's update
  screen draws the release notes as Markdown, keeps **Download and install** at the bottom, and lets you retry an
  interrupted install.

  The broker checks every value itself (type, range, one key per setting); the app shows what it refused. Turn off,
  trust Off, revoking a chat and "Approve + trust" can be undone for 30 s from the snackbar; time that has passed
  cannot. **A command the phone cannot show whole is never approvable in one tap** (Home card or notification): it
  opens the full request. A phone and a tablet paired to the same computer share these settings.
- **The reboot helpers never run through plain sudo** (broker 0.1.4): `sudo_run` cannot reach
  `mcpgw-reboot-once` or the crash log-in helper by any spelling, bypass on or not; only their own phone-approved
  actions can. Root can still do anything else; the limits are in [docs/REBOOT.md](docs/REBOOT.md) "The block".
- **Log back in after a crash** asks the phone, even with bypass on or a trusted chat: a signature from the
  phone's fingerprint-locked key, a single-use nonce, a 10-minute expiry and the laptop password (typed, or from app
  0.7.4 the one saved on the phone, after a fingerprint; the broker's own held password never counts). Only the laptop's
  own broker can start such a request. Each laptop has local on/off switches (`mcp-gateway-sudo features`); turning
  one on from the phone needs the password, off never does. **The one exception is "Log back in without asking"**
  (broker 0.1.6, off by default, turned on from the phone with the password): while its timer runs, a chat asking
  through the gateway logs in without the tap, with the broker's held password or the phone's saved one sent without a
  fingerprint. So while it is on, **anyone who controls a trusted chat or a paired device can log the laptop back in
  after a crash without you**; No limit keeps that open until you turn it off. A program on the laptop that does not
  come through the gateway, an unpaired caller, a replayed or wrong answer are refused
  ([docs/plans/safe-login.md](docs/plans/safe-login.md) 3.8 and 6.4). `mcp-gateway-sudo crash-login without-asking off`
  turns it off at the laptop.
- Secrets live in `~/.mcp-gateway/gateway.env` (mode 600). Never commit it.

## Tests
- Go unit tests: apply the patch to upstream `5566d29` and run `go test -race ./...` (see docs/ARCHITECTURE.md).
- `tests/live_resilience.py`: crashes, restarts, damaged files, popup service down (real binary, port 18765, throwaway home).
- `tests/live_pairing.py`: hub and node side by side (ports 18765/18766).
- `tests/live_install.py`: installer fresh install, upgrade in place (keeps trust/OAuth/signing key), forced failures roll back.
- `tests/live_cimd.py`: CIMD and DCR end to end with a local HTTPS stand-in for claude.ai (port 18775).
- `tests/live_multidevice.py`: a real hub and two real devices side by side (ports 18785-18787), paired with `pair`/`join`, in strict mode: one tool name per tool, scoped URLs, the picker popups, device_whoami, a hub restart, a device dying mid-call, doctor, trace.
- `tests/live_hubweb.py`: a headless hub and three devices (ports 18795-18798): default computer, relaxed and strict mode, devices_probe (read-only, checked against a recording file server), the website through a stand-in for `tailscale serve` (refusals, forged posts, approvals, chats, settings, a computer joining with a website code). `--serve` keeps it running for a browser on port 18799.
- `tests/unit_multidevice.py`, `tests/unit_proxy.py`, `tests/unit_windows.py`: activity hint scoring and its privacy schema, popup texts, CLI; the proxy against local fake HTTPS servers; the Windows installer text and generated scripts.
- `tests/unit_remote_approver.py`: the approver's remote mode against a fake hub (trust recorded on the hub, never locally; refusal = approved once), the 32-bit ARM / prebuilt installer path, hub-only tailnet paths.
- `tests/live_backends.py`: a real gateway, three fake servers (port 18811, throwaway home): `cwd` seen by the server and its parent, `backend restart` under open chats, a failing `probe` and its recovery.
- `tests/unit_backends.py`: the CLI and installer side of `cwd`, `probe`, the gortex preset and `backend restart`; settings from 0.1.2 render exactly as before.
- `tests/unit_versioning.py`: the update rule (no downgrade, pin, hub first), HTTPS-only, SHA256SUMS, archive checks, switch and automatic roll back, the per-OS adapter and its honest stubs.
- `tests/live_versioning.py`: a real hub and two real devices with their real updaters (ports 18821-18823) against a local fake "GitHub Releases" server (port 18820), release files built by `scripts/release.sh`: boot while offline, outage and recovery, peer-triggered checks, bad checksum, roll back, pin, protocol refusal.
- `tests/unit_setup.py`: `mcp-gateway setup`: answers files, every question without a terminal, the arrow-key menu and checklist through a real pty, hub discovery, hub and laptop setup in a throwaway home run twice.
- `tests/unit_bootstrap.py`: the one-line installer against a local fake GitHub that is slow, cuts, stalls, refuses ranges, rate-limits or serves a wrong file.
- `tests/unit_sudo_broker.sh`: the sudo broker against a fake `sudo`: approvals, bypass and its time limit (also "No limit"), per-chat grants, two paired phones, and the three settings together on a fake clock (the password is held for a whole bypass), and "log back in without asking" end to end (the real serve, the gateway tool, the phone's fill).
- `android/`: `./gradlew testDebugUnitTest` runs the app's logic tests and the Compose UI tests of the three sudo settings (Robolectric, no device); `./gradlew lintDebug` is Android lint.
- `tests/unit_reboot_once_login.sh`: the login-keyring module through libpam, the waiter and the gate. `tests/live_reboot_once_install.sh`: the reboot-once installer and `--remove` in a throwaway container (needs docker), with the block against the container's real sudo and the crash relogin.
- `tests/unit_login_backend.py`: the login backend per login screen in temporary roots (support levels, GDM relogin and reboot, reset, stubs) and the block on real process chains. `tests/unit_reboot_block.py`: the broker refusing every spelling of a helper in `sudo_run`.
- `tests/unit_crash_login.py`: the crash log-in: P-256 signatures (also from openssl), detection on the real journal lines of 25 Dec, the boot ledger, the whole phone flow over the broker's HTTP API (keys, nonce, replay, expiry, lockout, features, camera), and "log back in without asking" (class `WithoutAsking`: off waits for a tap, an agent's ask logs in while on, unpaired caller, replay, wrong key and wrong password refused, the timer running out, a crash with no ask never logs in, undo), and the crash events (class `Events`: the event log and its cursors, a
  simulated crash delivered to a waiting watcher, an agent's ask refused while the timer is off and logging in while
  on, no secrets in events). `tests/unit_setup_reboot.py`: `mcp-gateway setup reboot` without a terminal.
- `tests/unit_crash_watch.py`: `mcp-gateway crash-watch` against a fake hub in front of the real broker (crash
  wakes the watch, the log-in follows the rules, offline then the unclean boot, wrong token, killed and re-armed
  watcher, SSE answers) and the MCP events / channel bridge. `tests/live_crash_watch_agent.py`: a sandbox laptop for
  timing real agents (docs/AGENT-EVENTS.md "Measurements").
- `tests/qr_selftest.py`: the built-in QR encoder (needs OpenCV).
- `tests/oauth-test.py`: OAuth + consent against an already running *test* gateway (`MCPGW_TEST_URL`, `MCPGW_HOME`); it changes trust entries, so never point it at the live one.

None of them touch the live gateway, its files, or Tailscale.
