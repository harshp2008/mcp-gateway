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
