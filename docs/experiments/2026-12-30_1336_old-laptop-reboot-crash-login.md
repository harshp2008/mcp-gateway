# 2026-12-30 13:36 IST: auto restart and crash log-in on the old laptop

**Laptop:** old laptop (hostname harsh-patel-asus-vivobook, ASUS VivoBook, Intel Core i7-10510U, 7.1 GiB RAM,
Ubuntu 26.04.1 LTS, GNOME + GDM, Python 3.14.4). Gateway 0.7.4 (main cdadb3b).

## Why
Harsh, 30 Dec: "Install the auto restart software as well as the crash software on the old laptop."

## What was already there (installed 26 Dec 13:45 with the 0.7.2 installer, `crash_login` on)
- `/usr/local/sbin/mcpgw-reboot-once`, `mcpgw-relogin-once`, `mcpgw-login-backend`, `mcpgw-autologin-reset`
  (+ enabled service), all identical to the 0.7.4 copies.
- `pam_mcpgw_autologin.so` and its line in `/etc/pam.d/gdm-autologin` before `pam_gnome_keyring.so`.
- `mcpgw-wait-keyring`, `mcpgw-keyring-gate`, the waiting D-Bus copy for `org.gnome.OnlineAccounts`.
- No Howdy lines in PAM. TPM2 present (`systemd-analyze has-tpm2` = yes; on 26.04 `systemd-creds has-tpm2`
  is redirected there and still exits 0).
- Features: remote_restart on, crash_login on (mode relogin), camera_peek off. Crash log-in key: SM-A556E (26 Dec).
- `mcpgw-login-backend detect`: GDM backend built, keyring built, level "Experimental / not tested".

## Changed
- Sudo broker 0.1.5 -> 0.1.6 (the 0.7.4 release) with `mcp-gateway-sudo self-update main`; sudo backend
  restarted. The phone re-sent the password 30 s later (bypass on). Undo: `mcp-gateway-sudo self-update <older ref>`.
- Installed `pamtester` (test tool).

## Tests (no reboot)
- Auto-login keyring path: one-use `/etc/mcpgw/reboot-once-dry`, then `mcp-gateway-sudo run --action reboot-once`
  (bypass): "login password sealed to the TPM for one auto-login", "dry run: restored". Locked the login keyring
  (`Locked=true`). Test PAM service (module + pam_gnome_keyring, test flag) through `pamtester`: journal
  "login password supplied for the one-time auto-login", "gkr-pam: unlocked login keyring"; `Locked=false`;
  credential deleted; no gcr-prompter. Test PAM file and flag removed afterwards.
- Suites on this laptop (main cdadb3b): unit_login_backend.py OK (1 skipped), unit_crash_login.py OK,
  unit_reboot_once_login.sh fails=0, unit_sudo_broker.sh fails=0.

## Not tested yet (needs Harsh)
- A real restart-and-log-in-once on this laptop.
- A real crash log-in (gnome-shell crash, then "Log back in" on the phone with fingerprint).

## Notes
- The old laptop's sudo tools (`sudo_sudo_run`, `sudo_reboot_and_log_in_once`) still don't show through the hub:
  its tool list counts as partial (FigCraft down), so the hub keeps a stale catalog. Used the laptop's own
  `mcp-gateway-sudo run` instead.
- tmux sessions `harsh` and `Win11Clip` from the 27 Dec startup are still open; left alone.
