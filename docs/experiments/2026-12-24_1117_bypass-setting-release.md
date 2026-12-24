# Bypass "No limit", two paired devices, reboot-once installer, release 0.6.0 (2026-12-24)

- **When:** 2026-12-24, record written 11:20 IST.
- **Where:** Main laptop (hostname `harsh`, Intel Core Ultra 7 155H, 22 GiB RAM, Ubuntu 24.04.5). The old laptop
  (`harsh-patel-asus-vivobook`) and the TV-box hub (`rk3188-box`) were only updated. Nothing was rebooted.
- **Prompt:** `CC-gateway-bypass-setting-release` (Claude Sonnet 5.6).

## What shipped

- PR 17 (keyring work of 2026-12-24_0215) and PR 16 (easy setup) merged.
- PR 18: `bypass_hours` `"none"` = No limit (broker 0.1.2, app 0.6.0, 2 h still the default); fixes for two paired
  devices; `reboot-once/install.sh` installs and `--remove` undoes the whole login-keyring path; stale "a reboot
  always asks" texts fixed; docs and release notes.
- PR 19: `mcp-gateway-sudo self-update` brings `sudo_mcp.py` too (it replaced only the broker).
- **Release v0.6.0** (tag on `4e61800`), published with the signed APK (versionCode 600900, signer `ea386e85…`).

## Tests (exact counts)

| What | Result |
|---|---|
| `tests/unit_sudo_broker.sh` | 148 pass, 0 fail (new: No limit, two phones, self-update) |
| `tests/unit_reboot_once_login.sh` | 30 pass, 0 fail |
| `tests/unit_*.py` (13 files) | 300 checks, all files exit 0 |
| Android `testDebugUnitTest` | 75 tests, 0 failures (5 new) |
| `tests/live_reboot_once_install.sh` (throwaway `ubuntu:24.04` container) | 17 pass, 0 fail |
| Release gate (`docs/RELEASING.md`): Go build, vet, `go test -race` 5 times | 17 packages ok in each of 5 runs |
| CI | green on PRs 16, 17, 18, 19 |

## Two devices on one broker (phone and tablet): what was wrong

Read from the broker and app code and reproduced with two paired fake phones in the broker test.

- A second answer replaced the first (a late deny could override an approve). Now the first answer wins.
- One device's "arm bypass" overwrote the other's countdown. Now one countdown per device.
- The other device's notification stayed for about 30 s. Its long poll now returns at once.
- App 0.3.1 answering by itself under bypass created a per-chat grant. No grant is created while bypass is on.
- An approval or settings change during bypass shortened the password's life to the approval window.
- A wrong password typed on one device dropped the good one. Only the same password as the held one drops it.
- Two devices pairing at once could lose a token; two re-sends could unlock the keyring twice. Both locked now.

## Installed state after the release

- Hub: 0.6.0. Main laptop: 0.6.0, sudo broker 0.1.2. Old laptop: 0.6.0, sudo broker 0.1.2. On both laptops
  `sudo_broker.py` and `sudo_mcp.py` are byte-identical to the released ones.
- Old laptop: bypass stayed on across the broker restart, but no paired device re-sent the password in the minutes
  watched, so the next `sudo` there asks on the phone until one does.
- Tablet (`R52X708AEHK`): app 0.6.0 (`adb install -r --user 0`), its approval watcher running.
- Phone: **not updated**, still 0.3.1; no adb command was sent to it.
- Main's bypass stayed on with its end time across the broker restart, and a paired device re-sent the password.

## Bugs and limits left

- **The new app screens were not looked at on a device.** The tablet had another app in front the whole time and
  this laptop has no emulator. They are covered by unit tests of the text and choices only.
- Two devices with the **same model name** replace each other's pairing.
- The app watcher installs with `adb install -r` without `--user`; on a tablet with several users that can mark the
  app installed for them.
- `mcp-gateway-sudo self-update` still defaults to an old branch (ROADMAP D9): pass `main`.
- The new reboot-once installer has only run in a container. Main has the same files by hand; the old laptop has the
  helpers but has not had the new installer, so no keyring unlock there yet.
- Main's `settings.json` has `"app": {"auto_update": false}` (not set by this run): it does not push app updates.

## Revert

- Code: `git revert -m 1 4e61800 && git revert -m 1 965fb82` (PR 19, then PR 18).
- A computer: `mcp-gateway update rollback` (0.5.2); it then skips 0.6.0.
- A sudo broker: `mcp-gateway-sudo self-update fix/reboot-bypass-keyring` (0.1.1).

## Done / to do / bugs

Done
- [x] Keyring work and easy setup merged.
- [x] No-limit bypass in broker and app, time left and end time in the app, old/new combinations covered by tests.
- [x] Two-device fixes with tests.
- [x] reboot-once installer and `--remove`, tested in a container.
- [x] v0.6.0 released with the APK.

To do (owner)
- [ ] Update the phone app (in the app: Menu > Check for updates).
- [ ] Look at the bypass length chooser and the "No limit" warning on a device.
- [ ] On the old laptop, if wanted: `sudo bash ~/.mcp-gateway/app/reboot-once/install.sh harsh`, then one reboot test.
- [ ] `setup` on the real TV box over SSH and `setup app` with a real phone (left from the easy-setup run).

Bugs: the list under "Bugs and limits left".
