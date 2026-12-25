# UX audit of the Gateway app on the tablet (2026-12-25)

* **Time:** the queue run started 07:32 IST; the Gateway part about 08:05 to 08:20 IST.
* **Model:** Claude Sonnet 5.6 (`claude-sonnet-5-6`), Claude Code.
* **Branch:** `docs/ux-audit-2026-12-24-devices` from `origin/main` `ba3ebe6`. App audited: `0.7.1`.
* **Machine:** hostname `harsh`, HP laptop, Intel Core Ultra 7 155H (22 threads), 22 GiB RAM, Ubuntu 24.04.5 LTS,
  GNOME Shell 46.0, kernel 7.0.0-56-generic. Emulator: Android 36 x86_64, 2560x1600, density 340.

## What was done

The installed APK was copied off the tablet and run in an emulator inside its own network namespace, with fresh data.
Screens: setup steps 1 to 6, pairing with a name that does not exist, pairing by code with a stand-in broker, home
with a short and a long request, the notification, the approval screen, offline, History (empty), dark and portrait at
the largest font.

## Counts

12 findings: 1 broken, 6 confusing, 2 ugly, 3 polish. No test suite was run: no code changed.

## Bugs

B1 in [the audit](../ux-audit-2026-12-24-devices.md): the home card approves a command it shows only in part. Open.

## Choices, and how to undo them

* Screenshots went to `docs/screenshots/ux-audit-2026-12-24-devices/` (made-up data only). Undo: delete the folder.

## Revert

`git revert` the commit of this branch, or close the pull request and delete the branch.

## Not verified

The built-in Tailscale, updates, the computer screen, bypass, fingerprint approval, anything on the phone.
