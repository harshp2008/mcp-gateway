# 2026-12-30 13:36 IST: auto restart and crash log-in on the old laptop

**Laptop:** old laptop (hostname harsh-patel-asus-vivobook, ASUS VivoBook, Intel Core i7-10510U, 7.1 GiB RAM,
Ubuntu 26.04.1 LTS, GNOME + GDM, Python 3.14.4). Gateway 0.7.4 (main cdadb3b), then branch
`fix/crash-watch-any-shell-unit` (6f020fc) for the crash retest.

**Result:** restart-and-log-in-once passed first time. Crash log-in failed first (two bugs), passed after the fixes
at 14:06. The retest found two smaller bugs, also fixed. Counts: 1 restart test, 2 crash tests (1 failed, 1 passed),
4 bugs.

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
- Sudo broker 0.1.5 -> 0.1.6 (the 0.7.4 release) with `mcp-gateway-sudo self-update main`, then to the fix branch
  with `mcp-gateway-sudo self-update fix/crash-watch-any-shell-unit`; sudo backend restarted each time. The phone
  re-sent the password about 30 s later (bypass on). Undo: `mcp-gateway-sudo self-update main` (or an older ref).
- Installed `pamtester` (test tool).
- Put `/etc/gdm3/custom.conf` and `/var/lib/mcpgw/custom.conf.orig` back to mode 0644 (bug 4). Undo: none needed.
- Not changed: `/usr/local/sbin/mcpgw-login-backend` is still the 0.7.4 copy without the bug 4 fix. The helpers
  can't be updated through `sudo_run` (by design, docs/REBOOT.md "The block") and auto mode refused running
  `install.sh` through the broker, so it lands with the next release or `sudo scripts/linux/reboot-once/install.sh
  harsh` typed by Harsh. Until then each crash or reboot log-in leaves custom.conf at 0600 again (GDM reads it as
  root, so log-in still works).

## Tests
1. **No-reboot keyring test (13:42), passed.** One-use `/etc/mcpgw/reboot-once-dry`, then `mcp-gateway-sudo run
   --action reboot-once` (bypass): "login password sealed to the TPM for one auto-login", "dry run: restored".
   Locked the login keyring (`Locked=true`). Test PAM service (module + pam_gnome_keyring, test flag) through
   `pamtester`: "login password supplied for the one-time auto-login", "gkr-pam: unlocked login keyring";
   `Locked=false`; credential deleted; no gcr-prompter. Test PAM file and flag removed afterwards.
2. **Suites (main cdadb3b), passed:** unit_login_backend.py OK (1 skipped), unit_crash_login.py OK,
   unit_reboot_once_login.sh fails=0, unit_sudo_broker.sh fails=0.
3. **Real restart (13:50), passed.** Reboot at 13:50:30; `pam_mcpgw` supplied the password and the keyring unlocked
   at 13:50:38; no prompt window; auto-login back off at 13:50:44; custom.conf the same as before; remie-bridge,
   mcp-gateway, mcp-gateway-sudo and clipsync-daemon active; tmux `harsh` and `Win11Clip` restarted by their own
   startup.
4. **Crash (13:57:58), failed.** `systemctl --user kill --signal=SIGABRT org.gnome.Shell@ubuntu.service`. The
   session ended and the laptop sat at the login screen; the phone was never asked. Bugs 1 and 2.
5. **Crash retest (14:05, same crash, fixed broker), passed.** The two incidents that bug 2 closed were reopened in
   `~/.mcp-gateway/boots.json` (test helper; nothing else in it touched). Phone asked at 14:06:04 ("GNOME crashed at
   13:58"); Harsh tapped Log back in with fingerprint; `[log back in after a crash (relogin)]` phone-signed, exit 0,
   at 14:06:16; "auto-login armed for one log-in (harsh, relogin, password sealed: True)"; at 14:06:17 "login
   password supplied" and "gkr-pam: unlocked login keyring"; logged in at 14:06:25; no prompt window; auto-login
   off at 14:06:23; tmux sessions still there. Found bugs 3 and 4.
6. **Suites after the fixes (branch 6f020fc), passed:** unit_login_backend.py 37 OK (1 skipped; the new mode test
   fails on the old backend), unit_crash_login.py OK, unit_reboot_once_login.sh fails=0, unit_sudo_broker.sh fails=0.

## Bugs
1. **The crash watch didn't know 26.04's shell unit.** 26.04 names it `org.gnome.Shell@ubuntu.service` (after the
   session), the regex only knew `@wayland` and `@x11`. Fix: any `org.gnome.Shell@<name>.service` (commit 92f4c37),
   with a test line. Revert: `git revert 92f4c37`.
2. **The dying session counted as "he's back".** For about 5 s after the crash loginctl still listed the old session
   (seat0 sessions: 1 at 13:58:14, 0 from 13:58:19), so `crash_tick` saw the owner logged in and closed both
   incidents (`ceb65fcf:s:1798619278`, `ceb65fcf:s:1798619294`). Fix: an incident closes only once it is 30 s old
   (`CRASH_CLOSE_GRACE`), with a test (commit bc464d7). Revert: `git revert bc464d7`.
3. **The keyring unlocked at the login screen.** At 14:06:07, before the log-in, the phone's password re-send
   unlocked the login keyring with nobody logged in, because this boot's auto-login marker was still there from the
   13:50 restart. Fix: `unlock_keyring_if_locked` also needs the owner on a seat with a graphical session (commit
   6f020fc). Revert: `git revert 6f020fc` (shared with bug 4).
4. **custom.conf left root-only.** Arming saved `custom.conf.orig` under sudo's umask 077 (0600), and the reset
   copied it back, so `/etc/gdm3/custom.conf` became 0600. Fix: the saved copy keeps the original's mode
   (`shutil.copymode`), with a test (commit 6f020fc).

## Still to do
- Main laptop needs the same fixes (next release). Main's unit is `@wayland`, so bug 1 doesn't hit it there; bugs
  2-4 can.
- Install the bug 4 fix on this laptop (see "Not changed").

## Notes
- The old laptop's sudo tools (`sudo_sudo_run`, `sudo_reboot_and_log_in_once`) still don't show through the hub:
  its tool list counts as partial (FigCraft down), so the hub keeps a stale catalog. Used the laptop's own
  `mcp-gateway-sudo run` instead.
- Bypass never covers the crash log-in: it needs the phone's fingerprint-signed answer every time.
- tmux sessions `harsh` and `Win11Clip` from the 27 Dec startup are still open; left alone.
