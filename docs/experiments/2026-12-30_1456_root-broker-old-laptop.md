# Root-owned sudo broker installed on the old laptop

- Date: 2026-12-30, about 14:51 to 15:00 IST
- Laptop: OLD-LAPTOP (ASUS VivoBook X521FL), Intel Core i7-10510U (4 cores, 8 threads), 7.1 GiB RAM,
  Ubuntu 26.04.1, kernel 7.0.0-56, sudo-rs, Python 3.14.4
- Code: branch `fix/redteam-small-20261230` at 9ed0815, sent as a git bundle over Taildrop. Not released (merged
  later as `fix/sudo-hardening-20261230`, record 2026-12-30_1934).
  Main laptop and hub unchanged.
- Owner's yes: given for this laptop only.
- Undo: `sudo ~/.cache/mcpgw-wt-old/rootbroker/scripts/linux/root-broker/uninstall.sh`, then
  `cp ~/.mcp-gateway/sudo-broker.json.before-root ~/.mcp-gateway/sudo-broker.json` and
  `systemctl --user enable --now mcp-gateway-sudo` (brings back the old settings too).

## Results

- Same container test on ubuntu:26.04 with sudo-rs first: 40 of 40.
- First attempt: the checkout step had not run, so the installer was missing. The automatic undo put the old broker
  back (bypass, features and the login helper unchanged).
- Second attempt: installed and healthy, 2 paired devices kept.
- Checked on the laptop: broker runs as root; the owner cannot read its state or change its code; `features` asks for
  sudo; socket owned by the owner, mode 600; phone port answers; reboot login helper updated; the gateway's sudo tool
  restarted.
- 'Never ask' and crash log-in are off until turned on from the phone.

## To do

- One approval from the phone (needs the owner).
- Crash log-in, reboot and log in once, keyring unlock and camera peek are not retested on this version.
- After testing: a version number, then every device (owner, 2026-12-30).
