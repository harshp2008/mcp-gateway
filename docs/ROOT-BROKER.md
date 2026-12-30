# The root-owned sudo broker (built 2026-12-30, released in 0.7.7; opt-in)

## What it is

An optional way to run the sudo broker as a root-owned system service instead of a user service. The code
(`/usr/local/lib/mcpgw-sudo`), the settings and history (`/var/lib/mcpgw-sudo`), the local socket
(`/run/mcpgw-sudo`) and the service (`/etc/systemd/system/mcpgw-sudo.service`) belong to root, so programs running as
you cannot change the broker's code, read its memory or edit its settings.

## How approval works

The same: a command waits, your phone shows it, you approve with your password, the broker runs `sudo -S` as you. Same
app, same pairing, same per-chat trust and "never ask".

## What changes for you

- Installing is one command you run yourself: `sudo scripts/linux/root-broker/install.sh`. It lists the paired devices
  and asks whether to keep them. Read the change in your checkout first: the installer copies those files into root's
  folders.
- "Never ask", chat trust, crash log-in, camera peek and your time lengths start at their defaults. Turn them on again
  from the phone.
- On the laptop, `pair`, `unpair`, `phones`, `features` and `crash-login` need `sudo`.
- `self-update` and `mcp-gateway update helper` are refused. To update, run the installer again from a checkout you
  have read. `mcp-gateway update status` compares the root-owned copy with the installed release and says so.
- History starts empty. The old log stays in `~/.mcp-gateway/logs/sudo.jsonl`.
- An approved command no longer inherits your desktop variables (for example `DISPLAY`), so a command that opens a
  window as root may not find the screen.
- The keyring unlock after an automatic log-in runs as you, in a short-lived helper process, and only while you have
  a graphical session on a seat. Turn it off with `"unlock_keyring": false` in the broker's settings.
- "Never ask" (bypass) still approves everything while it is on, exactly as in docs/SUDO.md.
- Back to the old way: `sudo scripts/linux/root-broker/uninstall.sh`.

## Testing

`tests/root_broker/run.sh` runs the real installer, broker and `sudo` in a throwaway container (no systemd, no journal,
no keyring, no Tailscale): 40 of 40 on Debian 12 and on Ubuntu 26.04 with sudo-rs. Installed on the old laptop on
2026-12-30 (record `docs/experiments/2026-12-30_1456_root-broker-old-laptop.md`). Not yet retested there: one phone
approval, crash log-in, reboot and log in once, keyring unlock and camera peek.
