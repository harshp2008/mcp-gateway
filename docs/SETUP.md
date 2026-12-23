# Setup: one command per role

```bash
curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash -s -- hub      # the hub
curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash -s -- laptop   # each laptop
mcp-gateway setup app                                                                                    # the phone app
```

Where mcp-gateway is installed already: `mcp-gateway setup hub|laptop|app`, or `mcp-gateway setup` (asks which).
`mcp-gateway setup --help` lists every question's key.

## How it asks

- **Menus**: Up/Down (or j/k), a digit jumps to that line and picks it, Enter picks. **Checklists** (the laptop's
  tools): Space ticks or unticks, Enter goes on. **Text**: Enter takes the default shown in `[brackets]`.
- Questions go to the terminal itself (`/dev/tty`), so they work under `curl | bash` and with the output
  redirected. On a terminal that cannot draw (TERM=dumb, or `MCPGW_PLAIN=1`) you get numbered lists instead.
- **Ctrl-C** stops at once: every finished step is kept, nothing is half-done, and running the same command again
  goes on from there.
- Before anything changes, interactive setup asks "Go ahead with these answers?".
- At the end: a summary of what was done, what is **still to do** (each with its exact command), what to do next,
  and the path of the run's log (`~/.mcp-gateway/logs/setup-<time>.log`; answers and secrets are not in it).

Exit codes: 0 done; 3 done, with steps still to do (listed); 1 a step failed (what happened and the next step are
printed, never a traceback); 2 a missing or wrong answer without a terminal; 130 stopped with Ctrl-C.

## Running it again

Every question's default is what is set now, so Enter (or `--yes`) keeps everything. Setup never overwrites a
setting you did not answer differently, and never reinstalls unless the files it runs from are newer than what is
installed (then it asks "Upgrade ...?", default yes, keeping trust, sign-ins, keys and settings; `--no-upgrade`
skips it). What it looks at:

- hub: the name, public access, OAuth mode, connect window, where popups show, the updater, the default computer
  (asked from two paired computers on);
- laptop: the hub it is joined to (Enter keeps it; it never joins twice), its tools, the hub's popups already shown
  here, an installed sudo broker (an update is offered only when this release's broker differs), reboot-once.

## Without a terminal, and scripted setups

No terminal (for example `ssh hub mcp-gateway setup hub` without `-t`), or `--yes` / `--non-interactive`: every
question takes its default and prints it with `(default)`; answers you gave print with `(given)`. A question that
has no safe default (the pairing code) stops before anything is done and names the flag that answers it. Setup
without a role and without a terminal stops and asks you to name the role.

Give answers as flags (`--access tailnet`, `--code=ABCD-EFGH`; a yes/no flag alone means yes: `--sudo-broker`),
with `--set key=value`, or in an answers file (`--answers FILE`, may be given more than once; flags win):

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
gortex_folder = ~/Documents/GITHUB PROJECTS
hub_approvals = ssh
sudo_broker = yes
```

The same as JSON: `{"updater": true, "hub": {"name": "rk3188-box"}, "laptop": {"backends": ["terminal", "gortex"]}}`.
A `[role]` section (or nested object) applies only to that role and wins over the top level.

Examples:

```bash
ssh tvbox mcp-gateway setup hub --yes --access funnel --approvals laptop          # a headless hub over SSH
mcp-gateway setup laptop --yes --hub rk3188-box --code ABCD-EFGH                   # a laptop, code typed
mcp-gateway setup laptop --yes --hub rk3188-box --ssh rk3188-box                   # code fetched over SSH
curl -fsSL .../install.sh | bash -s -- laptop --answers ~/gateway.answers --yes   # a fresh computer, no questions
```

Asked only on a terminal (they run `sudo`, which asks for your password itself): installing Tailscale,
`sudo tailscale up`, `sudo tailscale set --operator=$USER`, installing adb, reboot-once with sudo. Without a
terminal they become "still to do" lines with the exact command. Setup never asks for a password itself.

## What each role does

**hub**: installs (no Go, no git: the release has the gateway prebuilt for x86-64 and 32-bit ARM), checks
Tailscale (offers to install it and log in), the hub role on the tailnet (`tailscale serve`, never public), the
settings, public access (Funnel, your own URL, or tailnet only), the updater, the default computer, `mcp-gateway
doctor`, and a one-time pairing code with the laptop's command (`--add-laptop wait` shows a code and waits until
the laptop joined; `print` shows one and finishes; a code nobody waits for is applied by the hub itself when its
website is on, otherwise `mcp-gateway restart` on the hub after the join). It ends with the next steps: open a
connect window and add the connector URL in Claude.

**laptop**: installs, finds hubs on your tailnet by itself (online Linux computers of your Tailscale user whose
tailnet port answers `/pair/info`; nothing secret is asked), joins with the code (typed, or fetched with
`ssh HUB mcp-gateway pair --code-only`), its tools (terminal, gortex with its folder, FigCraft, anything already
set up; unticking one removes it, `mcp-gateway backend add NAME` brings it back), its own popups, the hub's popups
(`ssh HUB mcp-gateway approver export --remote` or a pasted line), the sudo broker (optional, off by default: read
docs/SUDO.md "What it does NOT protect against" first) with its `sudo` tool server, "reboot and log in once"
(optional: with `sudo` here, approved on the phone through the broker, or the command shown), Claude Desktop /
Code, `mcp-gateway doctor`.

**app**: adb (offers `sudo apt install adb`), the phones on adb (no phone: what to turn on, Search again, or pair
over Wi-Fi with a QR), install or update with every check of `mcp-gateway app install`, and what to tap on the
phone (notifications and background, built-in Tailscale sign-in, pairing each computer).

## The one-line installer

`install.sh` run on its own (piped, or downloaded alone) is a bootstrap: it finds the latest release (GitHub's API;
when that is rate-limited, the releases/latest redirect), downloads `SHA256SUMS` and the archive for this computer,
checks the SHA-256 and runs `mcp-gateway setup` from the unpacked release with your arguments. `--version X.Y.Z`
picks a release. Inside a clone or an unpacked release, `./install.sh` is the normal installer, as before. The
installer's own downloads (the command guard dcg from GitHub, Go when it builds from source) use the same
downloader.

Slow or unstable GitHub, step by step:

| What happens | What it does and says |
|---|---|
| a terminal | curl's progress bar; without one, a line every 15 s with the size so far and the speed |
| slower than 100 KB/s after 20 s | "GitHub is slow from here right now (about N KB/s). The download keeps going and resumes by itself if it stops." |
| less than 1 KB/s for 30 s (a stall) | stops that attempt: "the download stalled ... Trying again in Ns, resuming where it stopped" |
| the connection drops, HTTP 5xx / 429 | the same, with the reason; waits 2, 4, 8 ... up to 30 s between attempts |
| attempts that made progress | do not count: 8 attempts in a row without a new byte (at most 48 in all) end it |
| it gives up | keeps the part (`~/.cache/mcp-gateway/downloads/`) and says "Run the same command again: it resumes where it stopped" |
| the server cannot resume | starts that file again from zero |
| the file does not match SHA-256 | downloads it once more from the start; a second mismatch stops, nothing installed |
| 404, rate limit, DNS, TLS | one plain sentence each, with what to do |
| it took long | "Downloaded 7.4 MB in 34s (about 223 KB/s): GitHub was slow; that happens, nothing is wrong here." |

Settings (environment): `MCPGW_DL_ATTEMPTS` (8), `MCPGW_DL_STALL_SECONDS` (30), `MCPGW_DL_STALL_BYTES` (1024),
`MCPGW_DL_CONNECT_TIMEOUT` (20), `MCPGW_DL_SLOW_AFTER` (20), `MCPGW_DL_SLOW_RATE` (102400), `MCPGW_DL_BACKOFF_MAX`
(30), `GITHUB_TOKEN` (a higher API limit), `MCPGW_MIRROR=https://host/path` (the archive from there as
`<mirror>/vX.Y.Z/<file>`; `SHA256SUMS` is still read from GitHub, so a mirror cannot change what is installed).
Only https addresses (plain http only to 127.0.0.1, for tests). `| sh` instead of `| bash` prints the right command.
After a successful setup the download is deleted.

Until a release with `setup` (0.6.0) is published, the bootstrap installs the latest release with that release's
own installer and says so; `mcp-gateway setup` then comes with the next automatic update.

## Tests

`tests/unit_setup.py` (answers, every question with and without a terminal, the menu through a real pty, discovery,
hub and laptop setup twice in a throwaway home) and `tests/unit_bootstrap.py` (the installer against a local fake
GitHub: slow, cut, stalled, no ranges, rate-limited API, wrong file, 404). Both run in CI. The fresh-setup run in two
containers: `docs/experiments/2026-12-24_0150_easy-setup.md`.
