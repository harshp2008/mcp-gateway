# Setup: one command per role

```bash
curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash -s -- hub      # the hub
curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash -s -- laptop   # each laptop
mcp-gateway setup app                                                                                    # the phone app
mcp-gateway setup reboot                                                                                 # optional: reboot once / crash log-in
```

Where `mcp-gateway` is installed already, run `mcp-gateway setup hub|laptop|app|reboot`, or `mcp-gateway setup` (asks which). `mcp-gateway setup --help` lists every question's key.

**Fresh-machine status:** `setup` shipped in `0.6.0` (current `VERSION` is `0.7.5`). It was timed in two Ubuntu 24.04 systemd containers (`0.6.0`-dev; `docs/experiments/2026-12-24_0150_easy-setup.md`), without real Tailscale, SSH, Funnel, or a phone. Running it on a real fresh TV box, a real fresh laptop with the new Tailscale-first check, or a real phone for `setup app` has **not** been done yet.

## Prerequisites

- **Prebuilt release CPUs:** Linux `x86_64` (`amd64`) and 32-bit ARM (`armv7`, such as the TV-box hub). Linux `arm64` stops cleanly in the bootstrap installer and must clone and run `./install.sh` to build from source with Go (about 70 MB download if Go is missing).
- **Tailscale account:** use the same account on every machine. In the Tailscale admin UI (`https://login.tailscale.com/admin/dns`), enable **MagicDNS** and **HTTPS Certificates**, and enable **Funnel** in your tailnet settings.
- **Required tools:** `curl`, `tar`, `gzip`, `python3`, `sha256sum` (`coreutils`).
- **For the laptop `terminal` backend (`open-terminal`):** one of `uv`, `pipx`, or `python3-pip`. `install.sh` does not check for these up front; if all three are missing, installing `open-terminal` fails.
- **Optional tools:** `zenity` (approval popups), `libnotify-bin` (desktop alerts), Node.js/`npx` + internet on first run (Claude Desktop local wiring via `npx -y mcp-remote`), `adb` (phone app), `gcc` and `libpam0g-dev` (reboot/crash keyring PAM module).

## Only one computer (standalone)

There is **no** `mcp-gateway setup standalone` role today (`ROLE_ALIASES` in `gateway/easysetup.py` only accepts `hub`, `laptop`, `app`, and `reboot`). Neither path below has been run on a real fresh machine:

1. **Prebuilt release installer:** run `curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash -s -- laptop --hub none` (or choose **No hub for now**). It installs as `standalone`, skips Tailscale and Funnel, and still asks for (then discards) a display label. For web apps (Claude.ai, Gemini), install and sign in to Tailscale yourself, then run `mcp-gateway funnel`. Do not enable the sudo broker before Tailscale is running (it exits immediately without a Tailscale address).
2. **Legacy clone flow:** `git clone https://github.com/harshp2008/mcp-gateway && cd mcp-gateway && ./install.sh`. Choose `1) Standalone` (default). This flow offers to install Tailscale, run `sudo tailscale up`, and run `mcp-gateway funnel`. It requires `git` and builds from source with Go.

## How `setup` asks

- **Menus**: Up/Down (or `j`/`k`), a digit jumps to that line and picks it, Enter picks. **Checklists** (the laptop's tools): Space ticks or unticks, Enter goes on. **Text**: Enter takes the default shown in `[brackets]`.
- Questions go to `/dev/tty`, so they work under `curl | bash` and with redirected output. On a terminal that cannot draw (`TERM=dumb` or `MCPGW_PLAIN=1`), you get numbered lists.
- **Ctrl-C** stops at once. Finished steps stay, and re-running picks up from there.
- Interactive runs ask "Go ahead with these answers?" before changing anything.
- At the end: a summary of what was done, steps **still to do** (each with its exact command), next steps, and the log path (`~/.mcp-gateway/logs/setup-<time>.log`; answers and secrets are not logged).

Exit codes: `0` done; `3` done with steps still to do; `1` a step failed (never a traceback); `2` missing or wrong answer without a terminal; `130` cancelled with Ctrl-C.

## Running it again

Every question defaults to what is set now, so Enter (or `--yes`) keeps everything. Setup never overwrites a setting you did not change, and never reinstalls unless the files it runs from are newer than what is installed (then it asks "Upgrade ...?", default yes; `--no-upgrade` skips it).

- **hub**: name, public access, OAuth mode, connect window, where popups show, updater, default computer (from 2 paired computers on).
- **laptop**: hub it is joined to (Enter keeps it; never joins twice), tools, hub popups already shown here, installed sudo broker (offers to update when it differs), reboot-once.

## Without a terminal, and scripted setups

Without a terminal (for example `ssh hub mcp-gateway setup hub` without `-t`), or with `--yes` / `--non-interactive`, every question takes its default and prints `(default)`; given answers print `(given)`. A question with no safe default (such as the pairing code) stops before changing anything and names the flag that answers it.

Give answers as flags (`--access tailnet`, `--code=ABCD-EFGH`; a yes/no flag alone means yes: `--sudo-broker`), with `--set key=value`, or in an answers file (`--answers FILE`, repeatable; flags win):

```ini
# ~/gateway.answers   (key = value; keys are the flag names, - and _ are the same; # starts a comment)
updater = yes

[hub]
name = rk3188-box
access = funnel
approvals = laptop
add_laptop = print

[laptop]
hub = rk3188-box
backends = terminal,gortex
gortex_folder = ~/code
hub_approvals = ssh
sudo_broker = yes
```

JSON works too: `{"updater": true, "hub": {"name": "rk3188-box"}, "laptop": {"backends": ["terminal", "gortex"]}}`. A `[role]` section wins over the top level.

```bash
ssh tvbox mcp-gateway setup hub --yes --access funnel --approvals laptop          # headless hub over SSH
mcp-gateway setup laptop --yes --hub rk3188-box --code ABCD-EFGH                   # laptop, code typed
mcp-gateway setup laptop --yes --hub rk3188-box --ssh rk3188-box                   # code fetched over SSH
curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash -s -- laptop --answers ~/gateway.answers --yes
```

Steps that run `sudo` are asked only on a terminal: installing Tailscale, `sudo tailscale up`, `sudo tailscale set --operator=$USER`, installing `adb`, reboot-once with `sudo`. Without a terminal they appear as "still to do" lines with the exact command. Setup never asks for a password itself.

## What each role does

- **hub**: installs (prebuilt for `x86_64` and `armv7`, no Go or git), checks Tailscale (offers install and login), sets up the hub role on the tailnet (`tailscale serve` `:8766`, never public), writes settings, configures public access (Funnel, your own URL, or tailnet only), enables the updater, picks the default computer, runs `mcp-gateway doctor`, and prints a one-time pairing code (`--add-laptop wait` waits until the laptop joins; `print` shows one and exits). Ends with next steps for connecting Claude.
- **laptop**: checks Tailscale first (before hub discovery or `hub_info()`, unless `--hub` is `none`/`no`/`skip`, a loopback URL, or `MCPGW_TAILNET_URL` is set), installs, discovers hubs on your tailnet (online Linux computers of your Tailscale user answering `/pair/info`), joins with the code (typed or `ssh HUB mcp-gateway pair --no-wait --code-only`), sets up tools (`terminal`, `gortex` with `--cwd`, `figcraft`, anything already configured; unticking removes it), starts local popups, optionally shows the hub's popups (`ssh HUB mcp-gateway approver export --remote` or paste), optionally installs the sudo broker (default off; read [SUDO.md](SUDO.md)) and "reboot and log in once", wires Claude Desktop/Code, runs `mcp-gateway doctor`.
- **app**: checks/offers `adb`, lists phones (or explains USB debugging and Wi-Fi QR pairing), installs or updates with every check of `mcp-gateway app install`, and lists the phone steps. See [PHONE_APP.md](PHONE_APP.md).
- **reboot**: detects login screen and support level (`Tested` or `Experimental / not tested`), offers install / status / remove for "restart and log in once" and "log back in after a crash", and toggles `remote_restart`, `crash_login`, and `camera_peek` in the sudo broker. See [REBOOT.md](REBOOT.md).

## By hand and headless hub popups

Legacy manual clone install:

```bash
git clone https://github.com/harshp2008/mcp-gateway && cd mcp-gateway && ./install.sh
```

Then `mcp-gateway funnel`, `mcp-gateway connect`, and `mcp-gateway pair` on a hub; `mcp-gateway join URL CODE` on a device.

For a hub without a screen, `mcp-gateway setup hub --approvals laptop` configures remote approvals. By hand:

```bash
ssh <box> mcp-gateway approver export --remote | mcp-gateway approver remote add
```

Hub popups then appear on that PC; while the PC is off, the hub refuses everything that needs a click (unless you answer on the hub website's Approvals page). Notes on the TV-box hub: [rk3188-tvbox-debian](https://github.com/harshp2008/rk3188-tvbox-debian).

## Connect your apps

Run `mcp-gateway connect [claude|claude-code|gemini|other] [--qr]` to print steps with your name and URL filled in (`--qr` prints a scannable QR code).

### Claude.ai and Claude Desktop

Settings > Connectors > Add custom connector. Paste `https://<machine>.<tailnet>.ts.net/mcp` (port 443, no `:10000`). Connectors added on claude.ai also appear in Claude Desktop.

- **Connect window (since 0.1.5):** signing in from your own tailnet device to Claude, Gemini (Google), ChatGPT, or command-line apps goes straight to the popup (since 0.7.5). From anywhere else, open a connect window first: `mcp-gateway connect open` (10 min default, `--minutes N` 1–60; close with `connect close`; check with `connect status`), or use the hub website's Connect page. Outside the window, the sign-in page waits 10 minutes with no popup and continues automatically once you open a window. A restart closes the window. Already-connected apps and token refreshes are unaffected. A rotated refresh token stays usable until its successor is used (up to 7 days and 5 renewals).
- **OAuth client option:**
  - **"Use Claude's published identity" (CIMD):** reads Claude's identity document from `claude.ai`; nothing is registered on the gateway. Tested end to end with a local stand-in (`tests/live_cimd.py`, 36/36, pre-versioning before `0.1.0`; `docs/experiments/2026-11-30-gateway-resilience.md`), **not yet against real Claude.ai**. "Approve & trust" trusts only that one sign-in (`oauth:https://claude.ai/...#<id>`).
  - **"Register automatically" (DCR):** Claude registers a client with the gateway. This path has been used with real Claude.ai. Pick it if CIMD fails.
- **Local Claude Desktop wiring:** the installer configures Claude Desktop to talk to `http://127.0.0.1:8765/mcp` via `npx -y mcp-remote` with its own token (`mcp-gateway desktop` redoes it). This requires Node.js/`npx` and internet access on first run to fetch `mcp-remote` if not already cached.

### Claude Code

On the gateway computer:

```bash
mcp-gateway client add claude-code
claude mcp add --transport http mcp-<name> http://127.0.0.1:8765/mcp --header "Authorization: Bearer $(mcp-gateway client token claude-code)"
```

The first use shows a popup: "Trust this client". From another computer, use `https://<machine>.<tailnet>.ts.net/mcp` and run `/mcp` in Claude Code to sign in with OAuth (open a connect window first if needed).

### Gemini (web)

Settings > Connectors > Add custom connector, Authentication: OAuth, paste the same URL, and approve the popup. In chats, `@mention` the connector.

Optional: `mcp-gateway extension` writes a small Chrome extension that clicks **Allow once** for `mcp-*` connectors. Load it at `chrome://extensions` > Developer mode > Load unpacked. `dcg` still blocks dangerous commands.

### Anything else

Streamable HTTP at the same URL, with OAuth 2.1 discovery, or `Authorization: Bearer $(mcp-gateway client token NAME)` (create one with `mcp-gateway client add NAME`).

## Extra `settings.json` options

Apply changes with `mcp-gateway restart` (or `mcp-gateway backend restart NAME` for a backend's `cwd` or `probe`):

- `"oauth_client_mode": "dcr"`: turn CIMD off.
- `"cimd_hosts": ["example.com"]`: allow more identity-document hosts (default: `claude.ai` only).
- `"dcr_prune_days": 0`: stop removing registered clients unused for 30 days.
- `"oauth": {"connect_window": false}`: turn the connect window off (`doctor` warns).
- Per backend: `"cwd": "/folder"` (must exist; see [GORTEX.md](GORTEX.md)) and `"probe": {"tool": "...", "arguments": {...}, "interval": "5m"}` (must be read-only; skips approval checks).
- Multi-device and `devwatch` keys: see [MULTIDEVICE.md](MULTIDEVICE.md).

## The one-line installer and slow GitHub

`install.sh` run on its own is a bootstrap: it finds the latest release, downloads `SHA256SUMS` and the archive for this computer, verifies SHA-256, and runs `mcp-gateway setup` with your arguments (`--version X.Y.Z` picks a release). Inside a clone or unpacked release, `./install.sh` is the normal installer. The installer's own downloads (`dcg` and Go) use the same downloader.

| What happens | What it does and says |
| --- | --- |
| a terminal | curl's progress bar; without one, a line every 15 s with size so far and speed |
| slower than 100 KB/s after 20 s | "GitHub is slow from here right now (about N KB/s). The download keeps going and resumes by itself if it stops." |
| less than 1 KB/s for 30 s (a stall) | stops that attempt and resumes where it stopped |
| connection drop, HTTP 5xx / 429 | retries with backoff 2, 4, 8 ... up to 30 s |
| attempts that made progress | do not count: 8 attempts in a row without a new byte (at most 48 in all) end it |
| gives up | keeps the partial file (`~/.cache/mcp-gateway/downloads/`) to resume on the next run |
| server cannot resume | restarts that file from zero |
| SHA-256 mismatch | downloads once more from zero; a second mismatch stops with nothing installed |
| 404, rate limit, DNS, TLS | one plain sentence each with what to do |

Environment knobs: `MCPGW_DL_ATTEMPTS` (8), `MCPGW_DL_STALL_SECONDS` (30), `MCPGW_DL_STALL_BYTES` (1024), `MCPGW_DL_CONNECT_TIMEOUT` (20), `MCPGW_DL_SLOW_AFTER` (20), `MCPGW_DL_SLOW_RATE` (102400), `MCPGW_DL_BACKOFF_MAX` (30), `GITHUB_TOKEN`, `MCPGW_MIRROR=https://host/path` (`SHA256SUMS` still comes from GitHub). HTTPS only (plain http only to `127.0.0.1` for tests). Downloads are deleted after a successful setup.

## Uninstall

```bash
mcp-gateway uninstall --dry-run   # shows what would happen
mcp-gateway uninstall             # flags: --yes, --keep-data, --keep-desktop
```

Stops and removes the services, turns off only this gateway's Funnel paths, removes its Claude Desktop entry (asks before closing Desktop), and deletes `~/.mcp-gateway`. Tailscale, `open-terminal`, Go, and the cloned repo stay. Delete the connector in Claude.ai/Gemini afterwards.

## Tests

`tests/unit_setup.py` and `tests/unit_bootstrap.py` run in CI. Fresh-setup container run: `docs/experiments/2026-12-24_0150_easy-setup.md`.
