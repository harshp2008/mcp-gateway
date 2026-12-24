# 2026-12-24 02:15 IST: bypass covers reboot-once; keyring unlocks after auto-login

**Laptop:** Main laptop (hostname harsh, Intel Core Ultra 7 155H, 22 GiB RAM, Ubuntu 24.04.5). Branch
`fix/reboot-bypass-keyring`, deployed with `mcp-gateway-sudo self-update fix/reboot-bypass-keyring`.

## Why
Reboot test 01:42 IST: GDM auto-login worked (journal 01:42:56 `gdm-autologin` session opened), but
`gkr-pam: no password is available for user` / `couldn't unlock the login keyring`, so GNOME showed two keyring
password prompts. Also the reboot action asked the phone although bypass was on.

## Changes
1. `Broker._auto`: bypass also approves `reboot-once`; chat grants still never do.
2. `Broker.remember` starts `unlock_keyring_if_locked`: if the login collection is locked, unlock it with
   `org.gnome.keyring.InternalUnsupportedGuiltRiddenInterface.UnlockWithMasterPassword` over a `plain` session;
   log the result; zero the copy of the password after. Setting `unlock_keyring` (default true). Skipped in tests.
3. docs/SUDO.md section "Reboot under bypass, and the login keyring".

## Results
- `tests/unit_sudo_broker.sh`: fails=0, incl. 2 new checks ("bypass runs reboot-once with no phone tap",
  "bypass reboot is logged") and the old "reboot-once is never auto-approved by a chat grant".
- Live on Main: locked the keyring with `Secret.Service.Lock` (`Locked=true`), restarted the broker (self-update),
  the phone re-sent the password 5 s later, log shows `[password re-sent by the phone]` then
  `[login keyring unlocked after auto-login]` 30 ms later; `Locked=false`.
- Not yet: a real reboot (next step).

## Bugs / notes
- `pam_howdy.so` "faulty module": Howdy face-unlock lines in /etc/pam.d/common-auth and /etc/pam.d/sudo point to a
  missing .so. Not ours; left alone (see docs/SUDO.md).

## Undo
`git revert` the two commits on this branch, then `mcp-gateway-sudo self-update main`.

## Real reboot, Main laptop, 2026-12-24 02:16 IST
- Started through the chat tool `reboot_and_log_in_once`: `exit code 0 (approved by bypass)`, no phone tap; log
  `[reboot and log in once]` how=bypass.
- Boot 08b5dcc4 at 02:16:24. `gdm-autologin` session opened 02:16:32 (gkr-pam still can't unlock, as expected).
- Phone re-sent the password 02:17:14; broker logged `[login keyring unlocked after auto-login]` 0.34 s later;
  `Locked=false`. AutomaticLoginEnable back to False, flag file gone.
- Gap: the keyring stays locked for about 40 s after login, until the phone re-sends the password. An app that asks
  the keyring in that window can still show a prompt.
- Created ~/.local/share/cc-prompts/main-reboots.done.
- Bug: the `reboot_and_log_in_once` tool description still says "always asks the owner's phone first, even in
  bypass mode" (gateway/sudo_mcp.py); update it.

## Fix 2: unlock inside the login (2026-12-24 02:20-02:35 IST, Main laptop, same specs)
Owner's yes (02:29 IST): "install the gateway login module in gdm-autologin and remove the stale howdy lines".
- Built `pam_mcpgw_autologin.so` (scripts/linux/reboot-once/pam_mcpgw_autologin.c), TPM seal in mcpgw-reboot-once,
  broker `pass_on`, no-TPM fallback (`mcpgw-wait-keyring`, `mcpgw-keyring-gate`).
- Tests: tests/unit_reboot_once_login.sh fails=0 (module through libpam with a private config dir, waiter, gate,
  helper checks); tests/unit_sudo_broker.sh fails=0.
- Installed with backups in /root/mcpgw-backups-20261224 and revert.sh there. Removed 1 howdy line each from
  common-auth and sudo. The broker's sudo still works through the edited stack.
- No-reboot test: `/etc/mcpgw/reboot-once-dry` + the chat reboot tool sealed the real password (no reboot); locked
  the keyring (`Locked=true`); `pamtester mcpgw-keyring-test harsh authenticate` (module + pam_gnome_keyring):
  journal `login password supplied for the one-time auto-login`, `gkr-pam: unlocked login keyring`;
  `Locked=false`; credential deleted.
- Clean restart test: reboot via the chat tool, bypass, no phone tap, 02:33:57 boot. Journal 02:34:05
  `pam_mcpgw_autologin ... login password supplied`, `gkr-pam: stashed password to try later in open session`,
  session opened, `gkr-pam: unlocked login keyring`. No gcr-prompter process, `Locked=false`, no "faulty module"
  lines, auto-login turned back off 02:34:12, credential gone.
- Waiting on the owner to confirm he saw no prompt on screen.

## Test 1: plain reboot (02:37 IST, Main laptop)
Stopped at the GDM password screen (only the greeter session c1 on seat0), nothing sealed. Bug found: the phone's
re-send at 02:38:08 made the broker start and unlock the keyring before login. Fixed: the in-session unlock needs
/run/mcpgw/autologin-used (written by the reset service) and a running Secret Service.

## Test 2: no-TPM fallback, simulated (09:52 IST, Main laptop): FAILED, fixed
Switch /etc/mcpgw/reboot-once-no-tpm; helper logged "no usable TPM2". Auto-login 09:52:42 (gkr-pam no password).
Keyring watch: goa-daemon (GNOME Online Accounts, Google account) asked at uptime ~9 s, gcr-prompter showed 2
prompts (6 prompt calls). Wrapped autostart apps waited as designed. Phone sent no password until the owner turned
bypass on at 09:55:40 (unlock 0.02 s later). Fixes: GOA D-Bus wait (add-dbus), phone keyring request after the
auto-login, leftover-prompt backstop. Tests fails=0. Retest pending.

## Test 2 retest: no-TPM fallback, simulated (10:01 IST, Main laptop): PASSED, zero prompts (owner confirmed)
- 10:01:31 helper: "no usable TPM2: password not sealed" (one-use switch, now gone). Bypass on.
- 10:02:01 auto-login, gkr-pam no password (expected). 10:02:03 goa-daemon process waiting (D-Bus wait copy).
- 10:02:07 reset service: auto-login off, /run/mcpgw/autologin-used written.
- 10:02:12 broker: keyring locked, asked the phone. 10:02:17 phone re-sent the password, keyring unlocked;
  GNOME Online Accounts started its work at 10:02:17. No gcr-prompter process, nothing to close. 16 s login to unlock.
- After: no-TPM switch gone (next auto-restart uses the TPM). Kept: startup-app and Online Accounts waits (no
  effect when the keyring opens at login). Disabled: the login-time keyring watch autostart (Hidden=true; diagnostic).
- Not yet tested: the one-tap path (bypass off).

## Test 3: no-TPM fallback, one-tap path, bypass OFF (10:06 IST, Main laptop): PASSED
- 10:06:17 owner turned bypass off. 10:06:42 reboot approved on the phone (cached password, one tap).
- 10:07:07 auto-login, gkr-pam no password (expected). 10:07:08 goa-daemon waiting. 10:07:14 reset service done.
- 10:07:19 broker put "[unlock the login keyring after the auto-login]" on the phone; owner approved 10:07:28;
  keyring unlocked the same second; Online Accounts started its work 10:07:29. No gcr-prompter process.
- 21 s from login to unlock, 9 s of it waiting for the tap. No-TPM switch gone afterwards.
