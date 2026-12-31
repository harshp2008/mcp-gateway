# mcp-gateway

`mcp-gateway` puts all your MCP servers (terminal, Figma, gortex, sudo, anything else) behind one OAuth-protected HTTPS address for Claude.ai, Claude Desktop, Claude Code, Gemini web, or any MCP client. Every new app and session needs your click on a popup, and terminal commands pass through [dcg](https://github.com/Dicklesworthstone/destructive_command_guard) first. Built on [hoophq/mcpproxy](https://github.com/hoophq/mcpproxy) (MIT) plus `patches/mcpproxy.patch`.

```text
Claude.ai / Gemini / Desktop / Code
              │  HTTPS (OAuth + popup)
              ▼
    Hub (always-on box, Funnel :443)
              │  private Tailscale network (:8766)
      ┌───────┴───────┐
      ▼               ▼
   Laptop 1        Laptop 2
 (tools, dcg)    (tools, dcg)
```

## Before you start

- **CPUs with prebuilt releases:** Linux `x86_64` (`amd64`) and 32-bit ARM (`armv7`, such as the TV-box hub). Linux `arm64` has no prebuilt release yet (clone and run `./install.sh` to build with Go).
- **Tailscale account:** create one account and use it on every machine. In the Tailscale admin UI (`https://login.tailscale.com/admin/dns`), turn on **MagicDNS** and **HTTPS Certificates**, and enable **Funnel** in your tailnet settings.
- **Required on each machine:** `curl`, `tar`, `gzip`, `python3`, `sha256sum` (`coreutils`).
- **Laptop terminal tool (`open-terminal`):** needs one of `uv`, `pipx`, or `python3-pip` (not checked before install).
- **Optional packages:** `zenity` (desktop approval popups), `libnotify-bin` (down alerts), Node.js/`npx` + internet on first run (Claude Desktop local wiring), `adb` (phone app), `gcc` and `libpam0g-dev` (reboot/crash keyring PAM module).

## Set it up (hub box + laptop)

The guided `setup` command was tested in two Ubuntu 24.04 systemd containers (0.6.0-dev, without real Tailscale, SSH, or a phone). The fresh-laptop Tailscale check (0.7.6) was only run in a plain container without Tailscale, **not** on a real fresh machine.

1. **Set up the hub** (an always-on Linux box; SSH is fine):

   ```bash
   curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash -s -- hub
   ```

   You should see prompts for name, public access (**Tailscale Funnel** by default), own tools (default none), OAuth mode, connect window (on), where popups show (default **laptop** on a box with no screen), and auto-updates (on). It offers to install and start Tailscale, checks health, and ends with a connector URL and a 10-minute one-time pairing code (`ABCD-EFGH`).

2. **Set up each laptop:**

   ```bash
   curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash -s -- laptop
   ```

   You should see it check Tailscale first, list hubs it finds on your tailnet, ask for the pairing code (typed or fetched over SSH), let you pick tools (`terminal` on by default), offer to show the hub's popups here, optionally install the sudo broker (off by default) and "reboot and log in once", wire Claude Desktop/Code, and finish with `mcp-gateway doctor`. If `mcp-gateway` is not found afterwards, open a new shell (or run `~/.local/bin/mcp-gateway`).

3. **Install the phone app (optional, for phone-approved sudo):**

   ```bash
   mcp-gateway setup app
   ```

   You should see `adb` checked, connected phones listed, signature and SHA-256 checks pass, Gateway installed and opened, and the steps to finish on the phone. On the phone, setup's Built-in Tailscale step has you sign in, approve the device if your tailnet asks for that, and turn key expiry off, each from one button (the step stays until all three are done, since 0.7.8). Details: [docs/PHONE_APP.md](docs/PHONE_APP.md#built-in-tailscale-in-setup). Optional, not released yet: give the hub its own Tailscale key and approval and key expiry become one tap in the app ([docs/TAILSCALE_HUB_KEY.md](docs/TAILSCALE_HUB_KEY.md)).

## Only one computer

There is **no** `mcp-gateway setup standalone` command today. Two paths work in code (neither has been run on a real fresh machine):

- **Release installer (`curl | bash`):** run `curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash -s -- laptop --hub none` (or pick **No hub for now**). It installs standalone without Tailscale or Funnel (and still asks for, then discards, a display label). For web apps, install and start Tailscale yourself, then run `mcp-gateway funnel`.
- **Clone and build:** `git clone https://github.com/harshp2008/mcp-gateway && cd mcp-gateway && ./install.sh`, then choose `1) Standalone`. It offers Tailscale install, login, and Funnel, and builds from source with Go (about 70 MB download if missing).

## Connect an app

```bash
mcp-gateway connect open       # hub/public URLs: opens a 10-minute sign-in window
mcp-gateway connect claude     # prints the URL and steps (also: claude-code, gemini, other)
```

Paste the `https://<machine>.<tailnet>.ts.net/mcp` URL into Claude.ai, Claude Desktop, or Gemini (Settings > Connectors > Add custom connector), then approve the popup. If Claude's published identity (CIMD) fails, remove the connector and pick automatic registration (DCR); CIMD has been tested against a local stand-in (`tests/live_cimd.py`), not real Claude.ai. Full steps for every app: [docs/SETUP.md](docs/SETUP.md).

## Check it works

```bash
mcp-gateway doctor             # read-only check; prints a fix line under each WARN/FAIL
```

Inside a chat, ask the AI to call `gateway_status`. It lists every tool server and device even when everything else is down.

## Update

```bash
mcp-gateway update             # gateway, sudo helper and root helper status
mcp-gateway update now         # check and update the gateway now
mcp-gateway update helper      # update the user-owned sudo helper (never automatic)
mcp-gateway app update         # update the phone app over adb (also automatic when plugged in)
```

- **Updates itself:** the gateway (`mcpproxyd`, CLI, approver, updater) on Linux `amd64` and `armv7`, hub first.
- **Does not update itself:** the sudo broker and its tools (`mcp-gateway update helper`, or `mcp-gateway-sudo self-update && mcp-gateway backend restart sudo` from a clone: it takes the newest release; on a broker older than 0.1.8 write `self-update main`), the root helpers for reboot/crash log-in (run the exact `sudo bash ...scripts/linux/reboot-once/install.sh <user>` line printed by `mcp-gateway update`), and `dcg`/`open-terminal`.
- **Phone app:** updates by itself when plugged into a laptop running the gateway, or via Menu > Check for updates inside the app. Details: [docs/UPDATES.md](docs/UPDATES.md).

## If something is wrong

See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) (symptom -> check -> fix, from `doctor` and `LIMITATIONS.md`).

## Security in brief

- New apps and sessions need a human click on a popup. Public sign-ins need an open connect window (`mcp-gateway connect open`), except sign-ins from your own tailnet device to known AI apps (0.7.5).
- Terminal commands pass through `dcg`. WhatsApp sends are not filtered.
- Hub-to-laptop traffic, approvals, and the hub website use Tailscale (`:8766`), never Funnel.
- Device scoping is a seatbelt against picking the wrong computer, not a security boundary.
- Sudo broker code and secrets belong to your Linux user, so anything running as you can rewrite them (an optional root-owned broker, released in 0.7.7, is in [docs/ROOT-BROKER.md](docs/ROOT-BROKER.md)).
- The hub's optional Tailscale key is root-only on the hub and acts only on your own new Gateway devices; whoever holds the box can use it on your whole tailnet until you revoke it ([docs/TAILSCALE_HUB_KEY.md](docs/TAILSCALE_HUB_KEY.md#the-risk-in-one-paragraph)). Full notes: [docs/SECURITY.md](docs/SECURITY.md) and [docs/SUDO.md](docs/SUDO.md).

## Supported systems

| System | Status |
| --- | --- |
| Linux `x86_64` (`amd64`) | supported |
| Linux 32-bit ARM (`armv7`, e.g. TV-box hub) | supported |
| Linux `arm64` | no prebuilt release yet (build from source) |
| Windows (gateway) | experimental, not run yet |
| macOS (gateway) | experimental, not run yet |
| Android (gateway) | experimental, not run yet |

## Docs

- Setup and connecting apps: [docs/SETUP.md](docs/SETUP.md)
- Troubleshooting: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
- CLI reference (generated): [docs/CLI.md](docs/CLI.md)
- Gateway MCP tools: [docs/TOOLS.md](docs/TOOLS.md)
- Updates and helpers: [docs/UPDATES.md](docs/UPDATES.md)
- Phone app install and verify: [docs/PHONE_APP.md](docs/PHONE_APP.md) (screens: [android/README.md](android/README.md))
- Roles, hub website and multi-device: [docs/MULTIDEVICE.md](docs/MULTIDEVICE.md)
- Security and revoking access: [docs/SECURITY.md](docs/SECURITY.md)
- Claude Code permission prompts on the phone (0.7.7, off until you switch it on): [docs/PERMISSIONS.md](docs/PERMISSIONS.md)
- The hub's own Tailscale key (optional, off until you give it one; not released yet): [docs/TAILSCALE_HUB_KEY.md](docs/TAILSCALE_HUB_KEY.md)
- Sudo from the phone: [docs/SUDO.md](docs/SUDO.md); the optional root-owned broker (0.7.7, opt-in): [docs/ROOT-BROKER.md](docs/ROOT-BROKER.md)
- Reboot once and crash log-in: [docs/REBOOT.md](docs/REBOOT.md)
- Optional gortex backend: [docs/GORTEX.md](docs/GORTEX.md)
- Architecture, patch and repository layout: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Known limitations: [docs/LIMITATIONS.md](docs/LIMITATIONS.md)
- Multi-device real-app checklist: [docs/MULTIDEVICE-CHECKS.md](docs/MULTIDEVICE-CHECKS.md)
- Releases and signing key: [docs/RELEASING.md](docs/RELEASING.md)
- Roadmap and backlog: [docs/ROADMAP.md](docs/ROADMAP.md)
- Every document, indexed: [docs/README.md](docs/README.md)
