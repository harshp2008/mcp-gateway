# Sudo broker hardening (30 Dec)

- Date: 2026-12-30, about 14:00 to 14:15 IST
- Laptop: Main laptop (HP), Intel Core Ultra 7 155H (16 cores, 22 threads), 22.9 GiB RAM, Ubuntu 24.04.5,
  kernel 7.0.0-56
- Base: `origin/main` cdadb3b, local branch `fix/redteam-small-20261230`. Later rewritten into plain fix notes and
  rebased onto main after PR 40 as branch `fix/sudo-hardening-20261230` (record 2026-12-30_1934). No setting on
  either laptop or the hub was changed.
- Undo: `git revert` the merge of that branch.

## What changed

| Area | Now |
| --- | --- |
| `sudo` and `tailscale` | Run by full system path; `~/.local/bin` is no longer in the user unit's PATH |
| Per-chat grant | Covers only requests made after the approval, never one that was already waiting |
| Request text | A command may not start like one of the broker's own requests (reboot, keyring, crash log-in); it is refused and logged as blocked |
| Password checks | One check at a time, each counted in the shared lockout, none while locked; a password with a line break or NUL is refused |
| Crash log-in chat tag | Counts only when the ask comes from `sudo_mcp.py` started by the gateway (18 of 18 live ones pass the check) |
| Crash detection | The journal line must come from systemd or gnome-shell (journald's `_EXE`) and name an installed unit |
| `self-update` | With no branch it uses `main` |

## Counts

- `tests/unit_sudo_broker.sh`: 180 pass, 0 fail (before and after)
- `tests/unit_reboot_once_login.sh`: 30 pass, 0 fail
- `tests/unit_hardening.py` (new): 8 of 8
- All other `tests/unit_*.py`: pass (2 tests skipped, in `unit_login_backend` and `unit_windows`)

## Bugs met while doing it

- A first baseline run had 9 failures because another session was running the same suite on port 18768. A copy on
  another port passed 180 of 180.

## Next

- The root-owned mode for the broker: record 2026-12-30_1430, docs/ROOT-BROKER.md.
- Further changes to how approval works wait for the owner.
