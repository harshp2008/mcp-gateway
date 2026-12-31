# Sudo through the gateway (Linux)

Gateway shells run with `NoNewPrivileges=yes`, so `sudo` cannot work in them. Root commands go through a separate
user service, the **sudo broker** (`gateway/sudo_broker.py`, unit `mcp-gateway-sudo`), and the owner approves each
one on the phone (Gateway app). Pieces:

| Piece | What it does |
| --- | --- |
| `gateway/sudo_broker.py serve` | Unix socket `~/.mcp-gateway/sudo.sock` (mode 600, peer uid must be the owner) for callers; HTTP on this computer's Tailscale address, port 8768, for the phone only. Runs `sudo -S -k -- /bin/bash -c CMD` with the password on a pipe. |
| `gateway/sudo_mcp.py` | Stdio MCP backend with `sudo_run(command, cwd, timeout)`, `reboot_and_log_in_once` and (broker 0.1.6) `log_back_in_after_crash`. Talks to the socket only; it can approve nothing. |
| `mcp-gateway-sudo run -- CMD` | The plain CLI client (same socket). |
| Gateway app | Lists pending requests, approves or denies them, pairs, bypass mode, settings, history. |
| `gateway/permission_hook.py` | A Claude Code hook (31 Dec, off by default): sends a Claude Code permission prompt to the phone as a `claude-permission` request; Allow or Deny only, no password, never bypass. [PERMISSIONS.md](PERMISSIONS.md). |

Security rules, short form (note: `gateway/sudo_broker.py`'s docstring still says default cache TTL 10 min, but the
code default for `cache_minutes` is `15`): the password is never
written to disk, a log, a command line, the environment or an answer; it is held in memory for the "Remember my
password for" time (`cache_minutes`; while bypass is on, until it goes off) and dropped when `sudo` refuses it, on
`/v1/forget` and on restart. `sudo -k` on every run. The phone needs a bearer token (only its SHA-256 is stored) and a tailnet address.
The `reboot-once` action asks the phone, except while bypass is on; a per-chat grant never covers it.
Since broker 0.1.4: plain `sudo_run` can never reach the reboot/log-in helpers (the block), each laptop has local
on/off switches for its remote features, and the broker can ask the phone to log the laptop back in after a crash
(signed answer, always asks, even in bypass). All three: [REBOOT.md](REBOOT.md). Since broker 0.1.6
one exception, which he turns on himself: **"Log back in without asking"**, a timer on the laptop page; while it
runs, an AI agent's ask through the gateway logs the laptop back in after a detected crash without his tap
([REBOOT.md](REBOOT.md) "Log back in without asking").

## The saved password and your fingerprint (app 0.7.4)

Harsh, 26 Dec 13:45 IST: "my fingerprint is the pseudo password... fingerprints for anything pseudo password related".
Every place in the app that needs a laptop's sudo password uses the one saved on the phone (if there is one) after a
fingerprint, face or screen lock; typing stays possible ("Type the password instead"), and is the only way when
nothing is saved. The broker cannot tell a filled password from a typed one and checks both with sudo.

| Where | With a saved password | Since |
|---|---|---|
| Approval screen, Home card Approve | unlocked after a fingerprint and sent | 0.3 |
| "Don't ask me for" (bypass) dialog | filled in after a fingerprint when the password step shows | 0.4 |
| Log back in after a crash | no field; two prompts: unlock the password, then sign the answer | 0.7.4 |
| Set up this phone (crash screen, computer page card) | "Set up with fingerprint" | 0.7.4 |
| "X needs the password" (the broker restarted under bypass) | the fingerprint copy is sent after one prompt | 0.7.4 |
| "Saved. Tap Fix once" (a 0.3.0 save while bypass is on) | Fix: one prompt, no typing | 0.7.4 |
| Pairing a computer again | "Fill with fingerprint" in the password dialog | 0.7.4 |
| Feature switches | not in the app yet; when they come they use the same step (`SavedPassword.obtain`) | |
| "Log back in without asking" (turn on, more time) | filled in after a fingerprint; then a no-prompt copy is kept while it is on | 0.7.4 |

While bypass is on, the no-prompt bypass copy is used instead (the screens say "no prompt"). A password the laptop
refuses (changed there) is dropped from the phone and the field comes back. For the crash log-in the broker's held
password still never counts: the password must come in the phone's signed answer (docs/REBOOT.md "Saved password on
the phone").

## The three settings in the Gateway app (app 0.7.0; rows since 0.7.3)

Tap a computer. Each setting is a card with one line of help under its name and the full text behind an (i) button
(0.7.2), four quick choices, and on broker 0.1.5 Custom: a green pencil that opens the **Custom time** sheet (0.7.3;
"Custom…" in 0.7.2). Pictures of the 0.7.3 rows and sheet: [screenshots/0.7.3/](screenshots/0.7.3/); the three below are
0.7.2.

| Home, not asking | The computer screen | The same, not asking |
| --- | --- | --- |
| ![Home with bypass on](screenshots/0.7.2/phone-default-home-bypass-offline-dark.png) | ![The three settings](screenshots/0.7.2/phone-default-computer-asking-dark.png) | ![Bypass running](screenshots/0.7.2/phone-default-computer-not-asking-dark.png) |

More (every changed screen at phone and tablet size, light and dark, default and largest font):
[screenshots/0.7.2/](screenshots/0.7.2/) (Robolectric renders, see its README); the 0.7.1 device captures are in
[screenshots/0.7.1/](screenshots/0.7.1/).

Under **Trust a chat after one approval for**, the list of trusted chats says "No chat trusted yet on this computer."
until the first approval (0.7.1; before, "No chat is allowed right now.").

| In the app | Broker key | Choices | What it does |
| --- | --- | --- | --- |
| **Remember my password for** | `cache_minutes` | 15 min, 1 h, 12 h, Until restart (`0`); Custom… 1 min to 24 h | How long the laptop keeps your sudo password in memory, so you only tap Approve instead of typing it. It asks nothing less often: every command still comes to the phone. Never saved to disk by this setting, so a restart forgets it. |
| **Don't ask me for** | `bypass_minutes` (0.1.5; `bypass_hours` before) + the bypass switch | Off, 1 h, 4 h, No limit (0.7.2; 30 min and 24 h before); Custom… 5 min to 7 days, or until a time (`bypass_end`) | Every admin command from every chat runs without asking. It turns itself off when the time is up. |
| **Trust a chat after one approval for** | `chat_grant_minutes` (0.1.5; `chat_grant_hours` before) | Off (`0`), 1 h, 12 h, 24 h (0.7.2; 4 h and 7 days before); Custom… 1 min to 7 days | After you approve one command from a chat, later commands from that chat run without asking for this long, as long as the laptop still remembers your password. Never covers a reboot. |

The two combinations the owner asked for:

| | Remember my password for | Don't ask me for | What happens |
| --- | --- | --- | --- |
| **Full bypass** | Until restart | No limit | Nothing asks until you pick Off. |
| **Partial bypass** | Until restart | 4 h (or another time) | Nothing asks for 4 hours; after that each command needs a tap, no password typing. |

- **While "Don't ask me for" is on, the password is held for its whole length**, also when "Remember my password for"
  is shorter, so it cannot break halfway (checked by `tests/unit_sudo_broker.sh` section 9). When it ends, the
  password is held for one more "remember" time, then forgotten. A restart of the computer or the broker still
  forgets it; the phone re-sends it while bypass is on.
- **Choosing while it is on:** Off is instant. A **shorter** time applies at once and is counted from when bypass was
  turned on (off right away if that has passed). A **longer** time or No limit shows the warning again, with the 25 s
  countdown and the password, and starts a new period then. The chosen chip and the time left are always those of
  the bypass that is running: a longer length set some other way (an older app, a cancelled pop-up) does not change
  what the screen shows until bypass is turned on again (broker 0.1.3).
- The one disk exception to "never saved to disk" is not this setting: "reboot and log in once" seals the password to
  the TPM for the one auto-login (below).
- "Remember my password for" does not cover the copy **the phone** keeps (Password on this phone), which is its own
  switch.

## What it does NOT protect against (read this)

Found in the 2026-12-23 security audit (`docs/experiments/2026-12-23_1833_security-audit.md`, D1 and D2). Plainly:

- **Anything running as your user can do much more than "ask".** Every chat's shell, every backend and any other
  program started as you runs as the same Linux user as the broker. Such a process can:
  - **rewrite the broker itself**: `~/.local/lib/mcpgw-sudo/sudo_broker.py` and the user unit are owned by you, so a
    process can replace them, restart the user service, and capture the password the next time the phone approves;
  - **read every file you own**, including `~/.mcp-gateway/remote-approvers/*.env` (the hub's approval token, which
    can approve calls held on the hub), `~/.mcp-gateway/sudo-broker.json` and any other secret in your home folder;
  - **talk to the broker socket** and ask for any command, like any caller.
  The audit's fixes (non-dumpable broker, shared password lockout, cached approvals bound to the phones paired when
  the password was given) close the easy shortcuts, not this. Treat "same user" as "can do what you can do". The
  real fix (broker as a system service with root-owned code and state, secrets out of the user's reach) is on the
  roadmap, not done.
- **"Log back in without asking" logs in without you (broker 0.1.6).** While that timer is on, anyone who controls a
  trusted chat or device (your phone, your tablet, Duet, the hub, or a program running as you that sends a chat tag)
  can have the laptop log back in after a crash it detected, with no tap and no fingerprint. **No limit keeps that
  open until you turn it off.** docs/plans/safe-login.md 6.4.
- **Hardening of 2026-12-30 (released in 0.7.7).** The broker runs `sudo` and `tailscale` by full path; one approval
  covers only that request and later ones from the chat, never one already waiting; a command may not start like a
  reboot, keyring or crash log-in request; every password check is counted in one lockout, one at a time; a crash
  log-in ask keeps its chat tag only when it comes from the gateway's `sudo_mcp.py`; a crash counts only when
  systemd or gnome-shell wrote the journal line about an installed unit; `self-update` uses `main` unless told
  otherwise (record `docs/experiments/2026-12-30_1415_sudo-broker-hardening.md`; since broker 0.1.8, released in 0.7.8, it
  takes the newest release instead and never an older broker, [UPDATES.md](UPDATES.md)). An optional root-owned mode moves
  the broker's code, settings and history to root: [ROOT-BROKER.md](ROOT-BROKER.md).
- **Bypass approves everything.** With bypass on, every `sudo_run` command runs without the phone, **including the
  reboot-and-log-in-once action** (since 2026-12-24, owner's call), editing `/etc/gdm3/custom.conf`, adding users,
  anything root can do. A per-chat grant never covers the reboot action. Keep bypass for short, deliberate windows and
  turn it off afterwards. Since broker 0.1.1 it also turns itself off after `bypass_hours` (default 2 h), unless you
  chose **No limit** (broker 0.1.2), see below.

## Reboot under bypass, and the login keyring (2026-12-24)

- **Install:** `sudo scripts/linux/reboot-once/install.sh USER` (or `mcp-gateway setup laptop`). It installs the root
  helpers and the reset service, builds `pam_mcpgw_autologin.so` and adds its line to `/etc/pam.d/gdm-autologin`
  (needs `gcc` and `libpam0g-dev`; without them it says so and installs the rest), puts `mcpgw-wait-keyring` and
  `mcpgw-keyring-gate` in the user's `~/.local/bin`, and makes GNOME Online Accounts wait for the keyring.
- **Remove:** `sudo scripts/linux/reboot-once/install.sh --remove` undoes all of it, including entries you wrapped
  with `mcpgw-keyring-gate`. Tested in a throwaway container: `tests/live_reboot_once_install.sh`.
- **Bypass covers reboot-once.** With bypass on, `reboot_and_log_in_once` runs with no phone tap and is logged as
  `[reboot and log in once]` with `"how": "bypass"`. A per-chat grant still never covers it.
  Undo: revert commit "bypass covers reboot-once" (one `if` in `Broker._auto`).
- **The login keyring unlocks inside the one-time auto-login (no prompts).** GDM's auto-login has no password, so
  `pam_gnome_keyring` alone cannot unlock the "login" keyring and apps that start right after login show
  "Authentication required" (seen twice on Main laptop, 2026-12-24; exact gateway version not recorded). The fix has three parts:
  1. When the reboot action runs, the broker sends the password a second time on the helper's stdin (never argv).
     `mcpgw-reboot-once` seals it to this machine's TPM2 with `systemd-creds encrypt --with-key=tpm2` into
     `/var/lib/mcpgw/autologin-once.cred` (root, 0600). Setting `seal_for_autologin` (default true).
  2. `pam_mcpgw_autologin.so` sits in `/etc/pam.d/gdm-autologin`, right before `pam_gnome_keyring.so` in the auth
     stack. At the one auto-login it decrypts the credential once, deletes it, and sets `PAM_AUTHTOK`, so
     `pam_gnome_keyring` unlocks the keyring exactly as on a password login. It acts only when the one-boot flag
     exists, the file is root-only, under 30 minutes old and the user is the one in `/etc/mcpgw/autologin-user`. It
     always returns `PAM_IGNORE`, so it can never make a login fail.
  3. Fallback (in-session): when the phone re-sends the password and the keyring is still locked, the broker
     unlocks it over D-Bus (`UnlockWithMasterPassword`). Off switch: `unlock_keyring` false.
- **No TPM2?** `mcpgw-reboot-once` checks `systemd-creds has-tpm2`; without it nothing is sealed or written, and the
  keyring waits for the phone (about 40 s). To stop apps prompting in that time, wrap their autostart entries:
  `mcpgw-keyring-gate add NAME` (makes them start through `mcpgw-wait-keyring`, which waits for the unlock, at most
  120 s and only in the first 10 minutes after boot); `mcpgw-keyring-gate remove NAME` puts them back exactly.
- **No TPM2, in more detail (after test 2, 2026-12-24 09:52 IST).** GNOME starts some background services itself, not
  from autostart; GNOME Online Accounts (your Google account) asked the locked keyring 3 s after login. So:
  `mcpgw-keyring-gate add-dbus org.gnome.OnlineAccounts` writes a user copy of its D-Bus service file
  (`~/.local/share/dbus-1/services/`, preferred by the session bus) that starts it through `mcpgw-wait-keyring`
  (at most 100 s; the bus allows 120). `remove-dbus` deletes that copy. And the phone: with bypass off it holds no
  password it can send unasked, so after the auto-login the broker puts `[unlock the login keyring after the
  auto-login]` on the phone (waits 10 minutes); approving it sends the password and the keyring unlocks. With
  bypass on, the app answers it by itself.
- **Backstop:** whenever the broker unlocks the keyring after an auto-login, it closes any keyring prompt still on
  screen (ends this user's `gcr-prompter`, logged as `[closed N leftover keyring prompt(s)]`). The app that asked
  gets "dismissed" and asks again on its next use, when the keyring is open.
- **The pkexec line** in the journal after login is Ubuntu's update notifier checking the package lock
  (`/usr/lib/update-notifier/package-system-locked`); polkit allows it with no prompt, so it never shows a window.
- **Security trade-off.** For one reboot, the password is on disk encrypted to this laptop's TPM chip, readable only by
  root on this same machine. Someone with root here could already read it in other ways; someone who takes the disk
  out cannot decrypt it on another machine. It is deleted at the login, by the reset service, if the reboot fails, or
  when older than 30 minutes. It never goes on a command line, into a log or into a plain file.
- **Undo:** `sudo scripts/linux/reboot-once/install.sh --remove` (or `sudo bash ~/.mcp-gateway/current/scripts/linux/reboot-once/install.sh --remove`). On Main laptop specifically, `/root/mcpgw-backups-20261224/revert.sh` was only the one-off 2026-12-24 backup script for that machine.
- **Howdy:** the stale `pam_howdy.so` lines (the `.so` is missing, so PAM logged "faulty module" on every login and
  sudo) were removed from `/etc/pam.d/common-auth` and `/etc/pam.d/sudo` on 2026-12-24 with the owner's yes; the
  `pam_python.so /lib/security/howdy/pam.py` line was kept. Backups and revert as above.

## Bypass time limit (broker 0.1.1, app 0.4.1; "No limit" in broker 0.1.2, app 0.6.0)

The owner agreed (2026-12-23): bypass must not stay on by accident, so it turns itself off. On 2026-12-24 he asked
for the limit to be a setting that can also be switched off.

- **Length:** `bypass_hours`, default **2**, allowed **0.5 to 24** until broker 0.1.4 (**5 min to 7 days** in minutes
  since 0.1.5, see "Any length" below), or the string **`"none"`** = no limit (0, negative, over the range, booleans and any other string are refused; JSON `null` means "not set"). Set it with
  `POST /v1/settings {"bypass_hours": 4}`; app `0.7.0` offered **Don't ask me for** as Off, 30 min, 1 h, 4 h, 24 h
  and **No limit**, and app `0.7.2+` offers Off, 1 h, 4 h and **No limit** plus Custom (5 min to 7 days, or until a
  time; another length, such as the default 2 h, shows as its own chip while it is running). Turning on
  always goes through the warning, the countdown and the password; No limit adds its own warning there.
- **No limit, the trade-off:** anything running as you gets sudo with no tap until you turn bypass off. The timer
  never ends it and a broker restart keeps it on (the phone re-sends the password, as with a timed bypass). Choose it
  only when you want to leave a machine working and will remember to turn it off.
- **Undo No limit:** tap a length in the app (or `POST /v1/settings {"bypass_hours": 2}`). A running no-limit period
  then ends that long after it was turned on (at once if that is already past). Turning bypass off ends it at once.
  Choosing No limit while a timed bypass runs does not extend it; it applies from the next time you turn bypass on.
- **Older versions:** app 0.4.1 to 0.5.x hides its length chooser while the setting is No limit and says bypass stays
  on until turned off (true). Apps 0.6.0 and older have a switch plus a "Bypass length" chooser; they keep working,
  the API and the keys did not change. App 0.7.0 hides No limit against a broker without `bypass_no_limit`, and against
  broker 0.1.0 offers only Off and No limit. A downgraded broker (0.1.1) reads `"none"` as the default and gives a
  running period a 2 h end.
- **When it ends:** confirming bypass stores `bypass_until` = now + `bypass_hours` (and `bypass_since` = now) in
  `~/.mcp-gateway/sudo-broker.json`. **Turning bypass on again starts a new period** (also when it was still on).
  Turning it off clears both.
- **A restart keeps the same end.** The broker reads `bypass_until` back; it does not reset the clock. If the end
  passed while the broker was down, bypass is off right at start (logged).
- **Checked three ways:** on every sudo request (before any automatic approval), on every `GET /v1/info` and by a
  timer thread that sleeps until the end (so the state file and the log flip even when nothing asks). When it ends:
  bypass off, persisted, the held password drops back to the normal approval window (`cache_minutes`; 0 keeps it
  until turned off), and the log gets `[bypass turned off: time limit]` with `"how": "timer"`.
- **Changing the length while bypass is on:** a shorter length also shortens the running period (end = when it was
  turned on + the new length; if that is already past, it turns off at once). A longer length never extends it: a new
  `confirm` (or off and on again) does, so a bypass is never made longer without the password. App 0.7.0 runs that
  `confirm` when you pick a longer time. While on, `/v1/info` gives the **running** length as `bypass_hours` (broker
  0.1.3), so no screen shows a length other than the one in effect.
- **Expired stays expired (broker 0.1.3):** changing `cache_minutes` only touches a password that is still held. Until
  0.1.3 it could bring back one whose time had run out and, with "until restart", keep it until a restart.
- **State files from before 0.1.1** (`bypass_on: true` and no `bypass_until`): the broker cannot know when bypass was
  turned on, so the end becomes **load time + `bypass_hours`** (2 h by default), persisted, and logged as
  `[bypass time limit added: turns off in 2 h]` (`"how": "timer"`). So after `self-update`, a bypass that was
  already on stays on for at most `bypass_hours` more.
- **Unchanged (at 0.1.1):** reboot-once was never auto-approved (bypass covers it since 2026-12-24), per-chat grants work as before, the password is never stored,
  confirm still needs the 25 s countdown and the password.
- **API:** `GET /v1/info` has `bypass.until` (Unix seconds while on with a limit, `null` while off or with no limit),
  top-level `bypass_hours` (a number or `"none"`) and `bypass_no_limit: true` (this broker accepts `"none"`).
  The confirm answer is `{"ok": true, "until": T}`. `POST /v1/settings` answers also carry `bypass_hours` and
  `bypass_until`. An older app ignores the new fields; the app hides the length chooser and the end time against an
  older broker that lacks them.
- **Tests:** `MCPGW_SUDO_TEST_BYPASS_SECONDS` replaces the length with seconds, honored only together with
  `MCPGW_SUDO_TEST_OWNER_OK=1` (tests/unit_sudo_broker.sh section 8).
- **Same-user limit still applies:** a process running as you can edit `sudo-broker.json` (for example push
  `bypass_until` out) and restart the broker. The limit protects against forgetting bypass, not against code that
  already runs as you.

## Any length, "until a time", and Undo (broker 0.1.5, app 0.7.2)

Harsh, 25 Dec 2026 (design review Q3): "the bypass length being a set number... isn't that restrictive? Should we make
it customisable?" Since broker 0.1.5 every length is any whole number of minutes, and bypass can also run until a
clock time. The broker checks every value itself (the app's check only gives its message); a refused value changes
nothing and answers HTTP 200 `{"ok": false, "error": "<text>"}`.

| Key | Where | Type | Range | Error text |
| --- | --- | --- | --- | --- |
| `bypass_minutes` | `POST /v1/settings` | integer (not a bool, not 1.5) | 5..10080 (7 days), or `"none"` | `bypass_minutes must be 5..10080 or "none"` |
| `bypass_hours` (old) | `POST /v1/settings` | number | 5/60..168, or `"none"` | `bypass_hours must be 0.08333..168 or "none"` |
| `bypass_end` | `POST /v1/bypass` `confirm` only | number, epoch seconds | now + 5 min .. now + 24 h + 60 s | `bypass_end must be 5 min to 24 h from now` |
| `chat_grant_minutes` | `POST /v1/settings` | integer | 0 (off)..10080 | `chat_grant_minutes must be 0..10080` |
| `chat_grant_hours` (old) | `POST /v1/settings` | integer | 0..168 | `chat_grant_hours must be 0..168` |
| `cache_minutes` | `POST /v1/settings` | integer | 0 (until restart)..1440 | `cache_minutes must be 0..1440` |

- Both keys of one setting in one request are refused (`send bypass_minutes or bypass_hours, not both`). NaN,
  infinities, booleans and strings other than `"none"` are refused. One bad value in a request writes nothing.
- The broker writes both keys on each change (minutes, and hours for an older broker after a rollback); the minute
  key wins when both are in the file. Apps before 0.7.2 read `chat_grant_hours`, rounded, never 0 while trust is on.
- `bypass_end` sets only the running period; the length setting is unchanged. A shorter length set later still
  shortens it; a longer one never extends it.
- `/v1/info` has `"custom_lengths": true`, `"undo": true`, `limits` (the ranges above), `bypass_minutes`,
  `chat_grants.minutes`, and in `bypass`: `since`, `by_end` (turned on until a time), `ran` and `recent` (how many
  commands ran without asking in this period and the last five, for the app's one summary notification), and `last`
  (the period that ended: `ended`, `ran`, `recent`). The count is rebuilt from the log after a broker restart.

### Undo and redo (rule 15: undo follows who did what)

A change that can be undone answers with `undo: {"token", "expires", "steps": [{"step", "by", "text"}],
"cannot_undo"?}`. The token is random (128 bits), lives **30 s in memory only** (never on disk, never in the log),
each undo or redo renews it, and only the phone that made the change can use it.

| Action | Steps (in undo order) | Undo | Redo |
| --- | --- | --- | --- |
| Turn off (`/v1/bypass` `off`) | 1 `auto`: the held password went back to its normal window; 2 `you`: bypass off | 1: password held again; 2: bypass on again with its **original** end | 2 then 1 |
| Turn off with nothing held or "until restart" | 1 `you` | bypass on again | bypass off |
| Revoke one or all (`/v1/grants/revoke`) | 1 `you` | each trust back with its own end | revoked again |
| Trust set to Off (`chat_grant_minutes` 0) | 1 `auto`: every trust revoked; 2 `you`: the setting | 1: trusts back, **paused** while trust is off (`/v1/grants` marks them `paused`); 2: the old length | 2 then 1 |
| Approve + trust (`/v1/answer`) | 1 `you`: the trust | trust removed; the text says the command already ran and can't be undone | trusted again |

- `POST /v1/undo {"token", "step"}` undoes the next step (1, then 2); `POST /v1/redo {"token", "step"}` redoes the
  last undone one (2, then 1). Answers: `{"ok": true, "text", "next_undo", "next_redo", "expires"}`, or an error:
  `undo_unknown` (no such token, or another phone's), `undo_expired`, `undo_wrong_step` (with `next`),
  `undo_past` (time that has passed is never put back: "Bypass would have ended at 15:40: can't be undone", "1 had
  already ended and can't be undone"), `needs_password` (bypass is never on without a held password),
  `undo_conflict` (someone changed it since).
- Undo of Turn off turns bypass on again **without the countdown and the password dialog**: it restores a state turned
  on with the full gate moments ago, within 30 s, with the password still held. Otherwise it needs the normal turn-on.
- Every undo and redo is a History line ("[you undid: turned off not asking]").
- Tests: `tests/unit_lengths_undo.py` (40/40 on `v0.7.2` dev branch, broker `0.1.5`; `docs/experiments/2026-12-25_2334_app-fix.md`), plus the flow suite `tests/unit_sudo_broker.sh`.

## Two phones on one computer (phone and tablet, broker 0.1.2)

Every paired device has its own token; the broker has **one** bypass state, password cache and request list.

- Both devices are shown each request. **The first answer wins**; the second is told the request is gone
  (`error: "expired"`), so a late deny cannot undo an approve. The other device's long poll returns at once, so its
  notification goes away.
- Both show the same bypass state and end time; either can turn it off, which also cancels the other's countdown.
  Each device has its own 25 s countdown.
- Both may re-send the password at the same moment; both are accepted and the keyring is unlocked once.
- A wrong password typed on one device drops the held password only when it is that same password (it changed on the
  computer). Another device's old saved password does not cancel it.
- While bypass is on, an answer never creates a per-chat grant (app 0.3.1 answers by itself without saying
  "approve once").
- Known limit: two devices with the **same model name** share one pairing entry; pairing the second unpairs the first.

## Per-chat approval

The owner's rule (2026-12-23): *"if I already approved one time in a chat, then it doesn't ask me again in the same
chat ... no bypass mode is required."*

### How a chat is recognised

Every `tools/call` a gateway sends to a backend carries a **chat tag** in `params._meta`:

| `_meta` key | Value |
| --- | --- |
| `mcpgw/chat` | 32 lowercase hex characters: `HMAC-SHA256(gateway chat key, SHA-256 of the chat's Mcp-Session-Id)`, cut to 128 bits. |
| `mcpgw/chat_label` | A short label for people: the app's name from `initialize` and 6 hex characters of a *separate* hash of the tag, for example `claude-ai #3f9a1c`. It reveals no part of the tag. |

- The hub computes the tag for every chat that talks to it (OAuth or static token) and **removes anything a chat put
  under those two keys**, so a chat cannot claim another chat's tag. The session id is random, issued by the hub and
  bound to the chat's sign-in, and the key never leaves the hub, so a tag can be neither guessed nor computed.
- A laptop's gateway keeps the tag only on calls from its paired hub (caller `client:hub-<hub>`, the token from
  pairing) and only when it is well formed. A chat that talks to the laptop directly (for example Claude Code with
  its own static token) gets the laptop's own tag for its session, never the one it sent.
- The key is `~/.mcp-gateway/chat-tag.key` (32 random bytes, hex, mode 600), created on first use. Deleting it
  (and restarting the gateway) gives every chat a new tag, so every chat is asked again.
- A resumed chat (same Mcp-Session-Id after a hub restart) keeps its tag. A chat that gets a **new** session id is a
  new chat to the broker and is asked again (fail safe).

`sudo_mcp.py` reads the two keys and sends them to the broker as `chat` and `chat_label` in the socket request.
No tag (an older gateway, or the plain CLI) = the request is handled exactly as before.

### What the broker does

- When the phone **approves** a request that carries a tag, the broker records a **grant** for that tag on this
  computer: later requests with the same tag run without asking until the grant ends (a request already waiting when you
  approved is still asked). The approve answer can opt
  out with `"grant": false` (approve once only).
- A grant still needs the password in memory. If none is held (after a restart, after the approval window ran out,
  after `/v1/forget`), the request is shown on the phone as before (`needs_password: true`), and approving it with
  the password renews the grant.
- Order of automatic approval: bypass first (`approved_by: "bypass"`), then a live grant (`approved_by: "chat"`).
- **Never** for `reboot-once`: approving a reboot creates no grant, and no grant ever approves one.
- **Never** for the plain CLI (`mcp-gateway-sudo run`), which sends no tag.
- Lifetime: `chat_grant_hours`, default 12, range 0..168, counted from the approval (not renewed by use).
  0 = off, and setting 0 revokes every grant (turning it on again revives none). Lowering it also shortens grants
  made before.
- Grants end on: expiry, `POST /v1/forget`, `POST /v1/grants/revoke`, `chat_grant_hours: 0`, and any **pairing
  change** (a phone paired or unpaired, from the API or the CLI: each grant remembers a fingerprint of the paired
  phones and dies when it changes).
- Grants are kept in `~/.mcp-gateway/sudo-broker.json` (key `chat_grants`) so they survive a broker restart: only
  the tag's SHA-256, the label, times and the phones' fingerprint. Never the tag, never the password.
- Every automatic run is in the log with `"how": "chat"` and the chat's label; creating a grant logs
  `[chat <label> approved for 12 h]`.

### Phone API fields (for the app)

All endpoints need the bearer token, as before.

| Endpoint | New or changed |
| --- | --- |
| `GET /v1/whoami` (0.1.9) | `{"ok": true, "service": "mcpgw-sudo", "device", "phone" (the paired phone's name), "hub": {"host", "name", "device"} or null}`. Read-only, not logged. The app uses it to find the hub, and the hub's Tailscale key helper uses it to check that a token belongs to a paired phone ([TAILSCALE_HUB_KEY.md](TAILSCALE_HUB_KEY.md)). |
| `GET /v1/pending` | Each request has `chat` (label, or `null` when the request has no tag) and `grant_hours` (hours a yes allows this chat for; 0 when no grant would be made: no tag, `reboot-once`, or per-chat approval off). The raw tag is never sent. |
| `POST /v1/answer` | Body may carry `"grant": false` to approve once only (default: grant when the request has a tag). A successful approval that made a grant answers `{"ok": true, "chat_grant": {"id", "chat", "expires"}}`. |
| `GET /v1/grants` | `{"grants": [{"id", "chat", "created", "expires"}], "hours": 12}`: live grants only. Times are Unix seconds. |
| `POST /v1/grants/revoke` | `{"id": "<grant id>"}` revokes one (`{"ok": false, "error": "not_found"}` if unknown); `{"all": true}` revokes all. Answers `{"ok": true, "revoked": N}`. |
| `POST /v1/settings` | Takes `cache_minutes` and/or `chat_grant_hours` (integers; booleans refused), and since 0.1.1 `bypass_hours` (number 0.5..24, or `"none"` since 0.1.2). Answers `{"ok": true, "cache_minutes": M, "chat_grant_hours": H, "bypass_hours": B, "bypass_until": T or null}`. All missing: `{"ok": false, "error": "nothing to set"}`. |
| `GET /v1/info` | New `chat_grants: {"hours": H, "active": N}`. |
| `GET /v1/log` | Entries have `chat` (label or `null`). `how` can now be `"chat"`, and since 0.1.1 `"timer"` (bypass time limit). |
| `POST /v1/forget` | Also revokes every grant. |
| `GET /v1/pending` (0.1.4) | Every request has `action` (`run`, `reboot-once`, `keyring`, `crash-login`). A `crash-login` request also has `nonce` (64 hex), `crash` (`{"kind": "session"\|"boot", "at", "text"}`), `laptop` (the name to sign), `camera` (bool), `mode` (`relogin`\|`reboot`); `needs_password` is always true and `grant_hours` 0. |
| `POST /v1/answer` (0.1.4) | Refuses a `crash-login` request: `{"ok": false, "error": "needs_signed_answer"}`. |
| `POST /v1/crash-login/answer` (0.1.4) | `{"id", "decision": "approve"\|"deny", "password" (approve only; typed, or the phone's saved one since app 0.7.4), "signature" (base64 DER ECDSA P-256 SHA-256), "key_id"}` over the text `mcpgw-crash-login-v1\nLAPTOP\nID\nNONCE\nDECISION\nEXPIRES` (expires_at as an integer). Errors: `feature_off`, `locked`, `not_found`, `expired`, `already_answered`, `no_key`, `bad_signature`, `password_needed`, `wrong_password`, `already_logged_in`, `helper_not_installed`. Success: `{"ok": true, "exit_code": 0, "mode", "message"}`; a deny: `{"ok": true}`. |
| `POST /v1/crash-login/key` (0.1.4) | `{"public_key": base64 X.509 SPKI (P-256), "password"}` → `{"ok": true, "key_id"}`; again = rotation. Errors `bad_key`, `password_needed`, `wrong_password`, `locked`. |
| `GET /v1/crash-login` (0.1.4) | `{"on", "camera", "mode", "key_id" (this phone's, or null), "laptop", "backend": {"supported", "level", "level_text", "reason", ...}}`. |
| `POST /v1/crash-login/bypass` (0.1.6) | "Log back in without asking". `{"action": "on", "minutes": 5..10080 \| "none" \| null (the length setting), "password"}` or `{"action": "off"}`. On and more time need the password (lockout); less time and off do not. → `{"ok": true, "until", "undo": {token, steps}}`; errors `password_needed`, `wrong_password`, `locked`, `feature_off`, `minutes must be ...`. |
| `POST /v1/crash-login/fill` (0.1.6) | The phone's no-fingerprint answer to an agent's ask while that timer runs: `{"id", "fill_nonce", "password"}`. Errors `feature_off`, `locked`, `timer_off`, `not_found`, `expired`, `already_answered`, `not_asked` (no agent asked), `bad_fill` (wrong or old fill nonce, counted in the lockout), `no_key`, `password_needed`, `wrong_password`, `already_logged_in`. Success as for a signed answer. |
| `GET /v1/crash-login/camera?id=REQ` (0.1.4) | `{"ok": true, "jpeg": base64, "at"}`, or `{"ok": false, "error": "camera_off"\|"not_found"\|"camera_failed"\|"camera_busy"}`. |
| `GET /v1/features` (0.1.4) | `{"features": {"remote_restart", "crash_login", "camera_peek"}, "names": {...}, "reboot": {support level}, "crash_login": {as above}}`. 0.1.7 adds `support: {"remote_restart", "crash_login": {"supported", "level", "level_text", "reason"}}`, `change: {"on": "password", "off": "none"}`, `relogin` (like `reboot`), and in both `keyring`, `keyring_unlock` (`at log-in`, `phone`, `none`), `keyring_level`, `session`, `built`, `os`, `platform`. |
| `POST /v1/features` (0.1.4) | `{"name", "on": true, "password"}` or `{"name", "on": false}`: on needs the password, off never does. |
| `GET /v1/info` (0.1.4) | New `features` and `crash_login: {"available", "mode", "key"}`; 0.1.6 adds `crash_login.bypass: {"on", "since", "until", "minutes" (setting, or "none"), "limits"}` (also in `GET /v1/crash-login`). A `crash-login` request in `/v1/pending` has `asked_by` (the chat's label, or null when the crash watch asked), `fill_nonce` (only while an agent's ask waits for the phone and the timer is on) and `bypass_until`. |

Suggested app wording: on a request with `grant_hours > 0`, show the chat label and "Approving also lets this chat run
sudo for 12 h without asking", with an "Approve once" option that sends `"grant": false`. A screen listing
`/v1/grants` with a revoke button per chat and "Revoke all".

### The limit

The tag stops one chat from riding on another chat's approval. It does **not** stop a process running as the owner's
user on the laptop (a chat's own shell included, see "What it does NOT protect against" above): such a process can
talk to the broker socket directly, read the user's files, and replace the broker or the gateway's files, then wait
for the next approval. It cannot learn a live chat's tag from anything the broker or the gateway stores (only hashes
are kept). Same-user code is out of scope for the broker, as it always was.
