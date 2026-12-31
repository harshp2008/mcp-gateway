# Troubleshooting

Start with these three commands before guessing:

```bash
mcp-gateway doctor        # read-only check with a fix line under each WARN/FAIL
mcp-gateway logs          # last 80 journal lines of gateway + approver
mcp-gateway update        # gateway, sudo helper and root helper status
```

Inside a chat, ask the AI to call `gateway_status` (always listed, even when every tool server is down). On a hub, call `device_gateway_status` for one device's servers.

Add `--no-probe` to `mcp-gateway doctor` to skip starting tool servers. Add `--json` for structured output.

The tables below cover every check in `mcp-gateway doctor` (`bin/mcp-gateway`) and the known limits in [LIMITATIONS.md](LIMITATIONS.md).

## Services and startup

| Symptom | Check | Fix |
| --- | --- | --- |
| `mcp-gateway` is not running | `mcp-gateway doctor` | `systemctl --user restart mcp-gateway`, then `mcp-gateway logs` |
| `mcp-gateway-approver` is not running | `mcp-gateway doctor` | Log in to the desktop session (popups need a display), then `systemctl --user restart mcp-gateway-approver` |
| Services run now but do not start at boot | `mcp-gateway doctor` | `systemctl --user enable mcp-gateway mcp-gateway-approver` |
| Gateway only starts after login (`linger off`) | `loginctl show-user "$USER" -p Linger` | `loginctl enable-linger "$USER"` |
| Gateway does not answer on `127.0.0.1:8765` | `mcp-gateway doctor` | `systemctl --user restart mcp-gateway`; inspect `mcp-gateway logs` |
| No service installed for this `MCPGW_HOME` | `mcp-gateway doctor` | Re-run `./install.sh` (from a release archive or clone) |
| `mcpproxyd` binary is missing | `mcp-gateway doctor` | Re-run `./install.sh` |
| `mcp-gateway` command not found after fresh install | `echo "$PATH"` | Open a new terminal, or run `~/.local/bin/mcp-gateway` |
| Windows device stops when you log off | `mcp-gateway doctor` | By design: Scheduled Tasks start at logon, not boot (Windows is not tested yet; see [LIMITATIONS.md](LIMITATIONS.md) L7) |

## Config, state files and secrets

| Symptom | Check | Fix |
| --- | --- | --- |
| `config` check fails | `mcp-gateway doctor` | `mcp-gateway render && mcp-gateway restart` |
| `settings.json` is missing | `mcp-gateway doctor` | Re-run `./install.sh` |
| `settings.json` is corrupt | `mcp-gateway doctor` | Run `mcp-gateway status` (restores the last good `.bak` copy if present) |
| `gateway.env` missing or incomplete | `mcp-gateway doctor` | `mcp-gateway restart` (restores from `gateway.env.bak` if present) |
| `trust` file is corrupt (every client gets a popup) | `mcp-gateway doctor` | `mcp-gateway trust reset` (sets the bad file aside), then approve clients again |
| Trust list contains a bare `oauth:https://...` entry (no `#<id>`) | `mcp-gateway doctor` | `mcp-gateway trust revoke oauth:https://...` (bare CIMD ids are ignored for safety) |
| Connector worked, now asks to sign in again | `mcp-gateway doctor` | The signing key was damaged and replaced at restart; reconnect the app once |
| Other state file check fails | `mcp-gateway doctor` | `mcp-gateway restart` (corrupt files are set aside as `.corrupt-<time>`) |
| `backend NAME cwd` or `backend NAME probe` fails | `mcp-gateway doctor` | Fix `"cwd"` or `"probe"` in `~/.mcp-gateway/settings.json`, then `mcp-gateway backend restart NAME` |
| `backend NAME` fails probe (e.g. `cwd` with `$` or missing folder) | `mcp-gateway doctor` | Check the folder exists and has no literal `$` (expanded by YAML, see [LIMITATIONS.md](LIMITATIONS.md) L31), then `mcp-gateway backend restart NAME` |

## Tool servers (backends)

| Symptom | Check | Fix |
| --- | --- | --- |
| A tool says `<server> is down` | `gateway_status` or `mcp-gateway doctor` | Follow the reason in the message (for example, start the FigCraft desktop app); the gateway retries by itself (5 s up to 5 min) |
| `terminal` backend missing or fails on a fresh laptop | `mcp-gateway backend list` | Ensure `uv`, `pipx` or `python3-pip` is installed, then re-run `mcp-gateway backend add terminal` |
| `gortex` shows down | `gortex daemon status` and `gortex repos` | Start the gortex daemon and make sure `--cwd` is a folder with tracked repositories ([GORTEX.md](GORTEX.md)) |
| Changed backend settings did not take effect | `mcp-gateway backend list` | `mcp-gateway backend restart NAME` (for adding/removing backends or non-backend settings, run `mcp-gateway restart`; see [LIMITATIONS.md](LIMITATIONS.md) L29) |
| Tools disappeared or look old in an open chat | `gateway_status` | Start a new chat (apps cache tool lists per chat; [LIMITATIONS.md](LIMITATIONS.md) L13) |
| Same tool has different names on different computers | `devices_list` / `gateway_status` | Expected when one computer has a single backend and another has several ([LIMITATIONS.md](LIMITATIONS.md) L14) |

## Tailscale, public URL and apps

| Symptom | Check | Fix |
| --- | --- | --- |
| "couldn't connect" in Claude.ai or Gemini | `mcp-gateway doctor` | Confirm the computer is on, Tailscale is running, and Funnel is on (`mcp-gateway funnel`) |
| Tailscale is not installed | `mcp-gateway doctor` | `curl -fsSL https://tailscale.com/install.sh | sh && sudo tailscale up` |
| Tailscale is stopped or logged out | `tailscale status` | `sudo tailscale up` |
| `tailscaled` is not enabled at boot | `mcp-gateway doctor` | `sudo systemctl enable --now tailscaled` |
| `no MagicDNS name` | `mcp-gateway doctor` | Enable **MagicDNS** and **HTTPS Certificates** at `https://login.tailscale.com/admin/dns` |
| Funnel is not set for `/mcp` or public URL does not answer | `mcp-gateway doctor` | Enable **Funnel** in Tailscale admin settings, then run `mcp-gateway funnel` |
| Public sign-in page says "Waiting for you to allow new apps" | `mcp-gateway connect status` | Run `mcp-gateway connect open` (10 min default) on the hub, over SSH, or on a laptop that answers the hub's popups |
| Connect window warning in `doctor` ("connect window off") | `mcp-gateway doctor` | Remove `"oauth": {"connect_window": false}` from `~/.mcp-gateway/settings.json`, then `mcp-gateway restart` |
| Claude Desktop local setup fails or cannot download `mcp-remote` | Check `node` / `npx` | Install Node.js (so `npx` exists) and make sure the computer can reach npm on first run ([SETUP.md](SETUP.md)) |
| A fresh laptop cannot find the hub | `tailscale status` | Log in to Tailscale on both machines under the same account first (`sudo tailscale up`), then re-run `mcp-gateway setup laptop` |

## Hub and multiple computers

| Symptom | Check | Fix |
| --- | --- | --- |
| Hub has no tailnet address (`pair/info` does not answer) | `mcp-gateway doctor` | `mcp-gateway role hub` (re-applies `tailscale serve` on port 8766) |
| Hub is not reachable from a device | `tailscale status` | Confirm both machines are online on the same tailnet |
| Device missing hub credential | `mcp-gateway doctor` | On the hub: `mcp-gateway pair`; on the laptop: `mcp-gateway setup laptop` |
| Device is marked OFFLINE on the hub | `mcp-gateway devices list` | Start the device or check `tailscale status` on it (heartbeats detect outages after 10–19 s; [LIMITATIONS.md](LIMITATIONS.md) L17) |
| No default computer set (with 2+ paired devices) | `mcp-gateway doctor` | `mcp-gateway devices default NAME` (or set it in the hub website's Settings) |
| Hub has no tools and no paired devices | `mcp-gateway doctor` | `mcp-gateway pair` and join a device |
| Multi-device is on, but `/device` is not on the tailnet port | `mcp-gateway doctor` | `mcp-gateway role hub` (or `mcp-gateway role node` on a device) |
| Remote approval popups for a headless hub are stopped | `mcp-gateway approver remote list` | Log in to the PC desktop and run `systemctl --user restart mcp-gateway-approver-<hub>` (while off, gated requests fail closed; [LIMITATIONS.md](LIMITATIONS.md) L18) |
| Picker popups block the popup service | Wait or answer on another device | One popup shows at a time for up to 60 s; answering elsewhere closes it ([LIMITATIONS.md](LIMITATIONS.md) L15) |
| Chat keeps forgetting its computer | `mcp-gateway debug trace on`, then `show` | Check if the app changes `Mcp-Session-Id` per turn ([LIMITATIONS.md](LIMITATIONS.md) L2, L20); use `device_whoami`, a default computer, or a scoped connector URL |
| A chat runs on the wrong computer in relaxed mode | `mcp-gateway devices list` | Switch to strict mode: `mcp-gateway devices mode strict` (or website Settings; [LIMITATIONS.md](LIMITATIONS.md) L22) |
| Activity hint (`devwatch`) shows missing signal | `mcp-gateway doctor` | Nothing to do: since 2026-12-03 activity hints never choose a computer; they are only displayed in `gateway_status` |

## Updates and helpers

| Symptom | Check | Fix |
| --- | --- | --- |
| Updater service is off or not running | `mcp-gateway update status` | `systemctl --user enable --now mcp-gateway-updater`; inspect `mcp-gateway update log` |
| `release X has no file for this computer` | `mcp-gateway update log` | Only Linux x86-64 and armv7 have prebuilt releases; arm64 and other OSes must install by hand ([LIMITATIONS.md](LIMITATIONS.md) L25) |
| Device waits for hub to update | `mcp-gateway update status` | Normal for up to 24 h ("hub first"); run `mcp-gateway update now` on the hub ([LIMITATIONS.md](LIMITATIONS.md) L26) |
| Hub refuses device with `update needed` | `mcp-gateway status` | Run `mcp-gateway update now` on the device (or update the hub first if the device is newer) |
| Bad release installed or update rolled back | `mcp-gateway update log` | On the hub: `mcp-gateway update pin <old-version>`; on one machine: `mcp-gateway update rollback` ([UPDATES.md](UPDATES.md)) |
| Sudo helper says `behind` in `mcp-gateway update status` | `mcp-gateway update status` | `mcp-gateway update helper` (add `--rollback` to revert; [UPDATES.md](UPDATES.md)) |
| Sudo helper says `cannot check` | `mcp-gateway update status` | On a flat install without `~/.mcp-gateway/current/`, update the gateway first or re-run `mcp-gateway setup laptop`; if non-user-owned or a symlink, re-run its installer |
| Root helpers say `behind` in `mcp-gateway update status` | `mcp-gateway update status` | Run the exact `sudo bash ...scripts/linux/reboot-once/install.sh <user>` line printed by `update status` |
| Busy computer restarted mid-call for an update | `mcp-gateway update log` | Wait timeout is 15 min; to update only by hand, set `"update": {"auto": false}` in `settings.json` ([LIMITATIONS.md](LIMITATIONS.md) L27) |

## Sudo broker, crash log-in and phone app

| Symptom | Check | Fix |
| --- | --- | --- |
| Sudo broker installed but not running | `systemctl --user status mcp-gateway-sudo` | `systemctl --user restart mcp-gateway-sudo`; inspect `journalctl --user -u mcp-gateway-sudo -n 30` (it exits if Tailscale is not running) |
| Sudo broker runs, but chats have no `sudo` tools | `mcp-gateway doctor` | Run `mcp-gateway setup laptop` to add the `sudo` tool server |
| Sudo broker differs from this release | `mcp-gateway update status` | Run `mcp-gateway update helper` (and `mcp-gateway backend restart sudo` if `sudo_mcp.py` changed) |
| Sudo helper on older version lacks Custom times / `log_back_in_after_crash` | `mcp-gateway-sudo status` | Run `mcp-gateway update helper` (or `mcp-gateway-sudo self-update && mcp-gateway backend restart sudo` from a clone; on a broker older than 0.1.8 write `self-update main`, and run it twice if coming from before 0.1.4) |
| `reboot_once` installer exits on Fedora/Arch | Check `/etc/gdm3/custom.conf` | `scripts/linux/reboot-once/install.sh` currently requires `/etc/gdm3/custom.conf` ([REBOOT.md](REBOOT.md)) |
| `adb` not found when running `setup app` | `mcp-gateway doctor` | `sudo apt install adb`, then `mcp-gateway setup app` |
| Phone app update stuck on "Android will ask you to confirm" (app 0.7.2) | Check app version on phone | Open Android Settings > Apps > Gateway > **Force stop**, open Gateway again, and retry (fixed in 0.7.3) |
| Phone lost pairings or saved passwords | Did someone uninstall the app? | Never uninstall to update; always use `mcp-gateway app update` or `adb install -r` ([PHONE_APP.md](PHONE_APP.md)) |
| No desktop alerts when a backend goes down | `mcp-gateway doctor` | `sudo apt install libnotify-bin` |
