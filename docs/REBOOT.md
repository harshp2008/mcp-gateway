# Restart and log in once, and log back in after a crash (Linux)

Two features that let a laptop come back to Harsh's desktop without anyone typing the password at it, each only after
his phone says yes:

- **Restart and log in once** (`reboot_and_log_in_once`, since 0.6.0): a chat asks for a restart; the phone approves
  (or bypass, by his rule of 24 Dec); the laptop turns auto-login on for one boot and restarts.
- **Log back in after a crash** (sudo broker 0.1.4, released in v0.7.2): after gnome-shell crashes, the kernel crashes, the
  power goes or a watchdog resets a frozen laptop, the laptop's own broker asks the phone "Main laptop is at the login
  screen. Log it back in?". A signed answer plus the laptop password logs it in once. Since app 0.7.4 the password
  saved on the phone is filled in after a fingerprint (else it is typed). The plan:
  [plans/safe-login.md](plans/safe-login.md).

Files: `scripts/linux/reboot-once/` (root helpers and installer), `gateway/sudo_broker.py` and
`gateway/crash_login.py` (the broker side), `scripts/linux/watchdog/` (prepared, not applied).

## Support levels

"Tested" only for what ran on real hardware (Harsh, 25 Dec 05:55 IST: anything else is marked "Experimental / not
tested", so a failure there is expected up front). The level is in the code (`mcpgw-login-backend detect`), in
`mcp-gateway setup reboot`, in `GET /v1/features` and in the app.

| System | Login screen | Feature | Backend | Level | Last tested | Where |
|---|---|---|---|---|---|---|
| Ubuntu 24.04 + GNOME 46 | GDM 46 | Restart and log in once | `gdm`, reboot mode | **Tested** | 2026-12-24 02:33 IST (gateway version not recorded; before 0.6.0) | Main laptop (harsh): Core Ultra 7 155H, 22 GiB, Ubuntu 24.04.5, kernel 7.0 |
| Ubuntu 24.04 + GNOME 46 | GDM 46 | Log back in after a crash | `gdm`, relogin mode | **Tested** | 2026-12-26 13:43 IST | Main laptop (harsh), gateway 0.7.2 + sudo broker 0.1.5, password typed in the app (manual test below, record 2026-12-26_1652) |
| Ubuntu 26.04 + GNOME | GDM | Restart and log in once | `gdm`, reboot mode | **Tested** | 2026-12-30 13:50 IST | old laptop (harsh-patel-asus-vivobook): i7-10510U, 7.1 GiB, Ubuntu 26.04.1, gateway 0.7.4 + sudo broker 0.1.6, bypass on (record 2026-12-30_1336) |
| Ubuntu 26.04 + GNOME | GDM | Log back in after a crash | `gdm`, relogin mode | **Tested** with the four fixes now in `0.7.5` (0.7.4 misses 26.04's crash) | 2026-12-30 14:06 IST | old laptop (harsh-patel-asus-vivobook): i7-10510U, 7.1 GiB, Ubuntu 26.04.1, fingerprint on the phone (record 2026-12-30_1336; originally tested on branch `fix/crash-watch-any-shell-unit`) |
| Ubuntu 26.04 + GNOME | GDM | Keyring unlock at the one auto-login | gnome-keyring (PAM module + TPM seal) | **Tested** | 2026-12-30 (gateway 0.7.4 / broker 0.1.6, then fix branch now in 0.7.5) | old laptop |
| Ubuntu 24.04 + GNOME 46 | GDM | Keyring unlock at the one auto-login | gnome-keyring (PAM module + TPM seal) | **Tested** | 2026-12-24 (gateway version not recorded; before 0.6.0) | Main laptop |
| Ubuntu 24.04, no TPM | GDM | Keyring: apps wait, the phone sends the password | gnome-keyring fallback | **Tested** (simulated no-TPM) | 2026-12-24 10:01 IST (gateway version not recorded; before 0.6.0) | Main laptop |
| Fedora, Debian, Arch, other GDM systems | GDM (`/etc/gdm3` or `/etc/gdm/custom.conf`) | both | `gdm` | Experimental / not tested | never | |
| KDE Plasma (Kubuntu, Fedora KDE, ...) | SDDM | both | `sddm`: one-time `/etc/sddm.conf.d/zz-mcpgw-autologin.conf` | Experimental / not tested: **built**, container test only | 2026-12-30 (container) | Ubuntu 24.04 container, sddm 0.20.0, on Main laptop |
| Xfce, MATE, Cinnamon, LXQt, ... | LightDM | both | `lightdm`: one-time `/etc/lightdm/lightdm.conf.d/zz-mcpgw-autologin.conf` | Experimental / not tested: **built**, container test only | 2026-12-30 (container) | Ubuntu 24.04 container, lightdm 1.30.0 (its own `--show-config` reads the file) |
| Sway, Hyprland, others | greetd | both | `greetd`: one-time `[initial_session]` in `/etc/greetd/config.toml` | Experimental / not tested: **built**, container test only | 2026-12-30 (container) | Ubuntu 24.04 container, greetd 0.9.0 |
| KDE | SDDM | Keyring unlock | KWallet (`pam_kwallet5`, same PAM module + TPM seal) | Experimental / not tested: **built**, container test only | 2026-12-30 (container) | libpam-kwallet5 5.27.11; PAM stack checked with pamtester |
| greetd systems | greetd | Keyring unlock | none at log-in (initial_session has no PAM auth step); apps wait, the phone sends it | Experimental / not tested | never | |
| Windows | | both | `windows-autoadminlogon`: AutoAdminLogon + LSA secret | design only (a stub in `PLATFORM_STUBS`: detect says why, enable-once refuses) | never | |
| macOS | | both | `macos-kcpassword`: kcpassword | design only (stub); FileVault blocks it | never | |

A container pass is not a hardware test: the container has the login screen's real packages, PAM files, config
parser (LightDM) and the real sudo, but no display, no real restart and no real log-in. Those rows stay
"Experimental / not tested" until someone runs the manual test below on such a laptop.

The old laptop runs Ubuntu 26.04 + GNOME/GDM. The helper was installed there on 26 Dec with `crash_login` on
(building the PAM module needed `libpam0g-dev`) and tested on 30 Dec (record 2026-12-30_1336): the restart passed
with 0.7.4; the crash log-in needed four fixes, now included in `0.7.5` (originally tested on branch
`fix/crash-watch-any-shell-unit`: 26.04 names the shell unit `org.gnome.Shell@ubuntu.service`; the dying session
counted as the owner being back; the keyring unlocked at the login screen; `custom.conf` was left 0600).
Note: `mcpgw-login-backend`'s built-in `TESTED_ON` map and docstring still list only Ubuntu 24.04 reboot mode as
Tested (so `detect` still prints Experimental for relogin mode and Ubuntu 26.04 until that script is updated).

## One interface, a backend per login screen

`/usr/local/sbin/mcpgw-login-backend` (root-owned, stdlib Python, imports nothing from the home folder):

| Command | Root | What it does |
|---|---|---|
| `detect [--mode relogin\|reboot]` | no | supported or not, by which backend, at which level, and why not |
| `status [--mode ...]` | no | detect + installed, armed, user, TPM2 |
| `enable-once --mode relogin\|reboot` | yes, **only from the dedicated actions** | auto-login on for one log-in, password from stdin sealed to the TPM, then restart the login screen (relogin) or the computer (reboot) |
| `reset` | yes | put the login screen's settings back (safe at any time) |
| `uninstall` | yes | the installed copy of `install.sh --remove` |
| `guard` | internal | the block (below) |

A backend is one entry in `BACKENDS` (mcpgw-login-backend), chosen by `detect` from the `display-manager.service`
link (or Debian's `/etc/X11/default-display-manager`): `check` (why it cannot work here, or nothing), `arm`,
`disarm`, and the login screen's PAM services. `enable-once`, `reset` and `status` are the same code for every login
screen, so the interface is the same and only these few functions differ:

| Backend | Arm (one log-in) | Disarm | Says "not supported here" when |
|---|---|---|---|
| `gdm` | `[daemon] AutomaticLoginEnable/AutomaticLogin` in `/etc/gdm3/custom.conf` or `/etc/gdm/custom.conf` (copy kept) | the copy back, only while armed | no custom.conf |
| `sddm` | `/etc/sddm.conf.d/zz-mcpgw-autologin.conf`: `[Autologin] User, Session, Relogin=false` | delete that file | `/etc/sddm.conf` has its own `[Autologin]` (read last, it would win); no session found |
| `lightdm` | `/etc/lightdm/lightdm.conf.d/zz-mcpgw-autologin.conf`: `[Seat:*] autologin-user`, timeout 0, session if known | delete that file | `lightdm.conf` sets `autologin-user` itself; the PAM file wants group `autologin` and the user is not in it (the fix is printed) |
| `greetd` | `[initial_session] command, user` in `/etc/greetd/config.toml` (copy kept); relogin also deletes greetd's runfile, or a restart shows the greeter again | the copy back | no config.toml; no session command |
| `windows-autoadminlogon`, `macos-kcpassword` | stubs: refuse | | always (design only) |

The session (SDDM, LightDM, greetd): `install.sh USER --session NAME` or `setup reboot` asks; otherwise the
backend takes the obvious one (plasma, gnome, ... if installed, or the only one; greetd: the greeter's `--cmd`) and
never guesses between two. Adding another login screen means one more entry with these functions and a container
test like `tests/live_login_screens.sh`.

**Keyring step, per login screen.** `install.sh` puts `pam_mcpgw_autologin.so` right before the keyring's auth line
in the auto-login PAM file (`gdm-autologin`, `sddm-autologin`, `lightdm-autologin`). Ubuntu's `sddm-autologin` and
`lightdm-autologin` have no keyring lines at all, so the installer also copies the password log-in's keyring lines
(`-auth`/`-session optional pam_gnome_keyring.so` or `pam_kwallet5.so`) into the auto-login file, each after a mark
line, so `--remove` takes exactly those out. SDDM means KWallet; other login screens gnome-keyring. greetd's
`initial_session` skips PAM's auth step, so there the keyring always waits for the phone.

Two no-argument wrappers are what the broker runs:
- `/usr/local/sbin/mcpgw-reboot-once`: the Tested reboot path for GDM in `/etc/gdm3`, unchanged except for the guard
  line at the top; every other login screen goes on to `mcpgw-login-backend enable-once --mode reboot`.
- `/usr/local/sbin/mcpgw-relogin-once`: guard, then `mcpgw-login-backend enable-once --mode relogin`.

### Why relogin and not a reboot after a crash
After gnome-shell crashed on 25 Dec the user manager, tmux, the gateway and every background run were still alive.
A reboot would have killed them; restarting only GDM does not. After a kernel crash the laptop has just booted, so a
second reboot adds nothing either. `relogin` is the default; `mcp-gateway-sudo crash-login mode reboot` switches to
the Tested reboot path.

## The block

**What:** the reboot and log-in helpers (`mcpgw-reboot-once`, `mcpgw-relogin-once`, `mcpgw-login-backend`,
`mcpgw-autologin-reset`: a list, `BLOCKED_HELPERS` in gateway/sudo_broker.py) never run through plain `sudo_run`,
bypass on or not. Only `reboot_and_log_in_once` and the crash log-in reach them.

**How, two layers:**
1. The broker refuses a `sudo_run` command that names a helper, also through quotes, backslashes, `$'...'`, globs
   (`mcpgw-reb*`, `/usr/local/sbin/*`) and braces, before anything is asked or run. Logged as `"how": "blocked"`.
2. The helpers themselves (`mcpgw-login-backend guard`) refuse unless their process chain is exactly: the sudo
   broker (`sudo_broker.py serve`, running as the owner) → sudo asked to run **exactly that helper with no
   arguments** (every sudo in the chain, use_pty's second one too; the real setuid sudo, or as a fallback in
   containers, real uid = owner and effective uid = 0) → the helper. Through `sudo_run` there is always a
   `sudo -- /bin/bash -c CMD` in the chain, so this fails for every spelling: full path, relative path, symlink,
   `sh -c`, `env`, `exec`, sudo-in-sudo, a copy, extra arguments, a fake `sudo` program.

**Tests:** `tests/unit_reboot_block.py` (33 spellings refused, 8 normal commands pass, bypass on and password held
still refused, nothing run; 3 spellings the text check honestly cannot see; every root helper `install.sh` puts in
`/usr/local/sbin` must be on the list), `tests/unit_login_backend.py` Guard (25 process chains with a fake sudo and
broker: also variables, base64, python `execv`, `xargs`, a hard link, a detached double fork, an empty argument),
`tests/live_reboot_once_install.sh` and `tests/live_login_screens.sh` (the same with Ubuntu 24.04's real sudo in a
container, for GDM, SDDM, LightDM and greetd). Counts from the reboot-setup run, record
`docs/experiments/2026-12-30_1102_reboot-setup.md`.

**What the block does not stop (honest limits):** root can do anything once a root command runs. A `sudo_run`
command can still edit `/etc/gdm3/custom.conf` itself and run `systemctl reboot`, or write its own copy of the helper
without the guard; the block only stops the helpers from being used as a shortcut. Same-user malware can do what the
owner can (docs/SUDO.md "What it does NOT protect against"). A root process that writes into sudo's memory could fake
the chain. A `sudo_run` command (root) could also start a fake "sudo_broker.py serve" as the owner, give the owner a
password-less sudo rule and have it run the helper: the chain would then look right. That is still "root can do
anything": the same command could edit the login screen's file itself. The block makes the helpers useless as a
shortcut, it is not a sandbox for root. A root command can likewise ask the broker's own socket for
`reboot_and_log_in_once`, which is the dedicated action and asks the phone (or, by Harsh's 24 Dec rule, not while
bypass is on). With bypass on, every sudo_run command still runs without asking, exactly as before.

**Dry run:** `MCPGW_REBOOT_ONCE_DRY=1` (root only, does everything but the restart and puts the files back) skips the
guard, for the installer tests; for every login screen it prints the armed lines.

## Setup

```
mcp-gateway setup reboot                 # terminal: shows the support level, asks, installs, sets the features
mcp-gateway setup reboot --yes --reboot-action status
mcp-gateway setup reboot --yes --reboot-action install --reboot-once sudo --crash-login yes [--experimental-ok yes] \
                         [--reboot-session plasma]
mcp-gateway setup reboot --yes --reboot-action remove --reboot-remove-now yes
scripts/linux/reboot-once/install.sh --detect          # level and reason, no root
sudo scripts/linux/reboot-once/install.sh USER [--session NAME] [--experimental-ok]   # install by hand
sudo scripts/linux/reboot-once/install.sh --remove      # or: sudo mcpgw-login-backend uninstall
```
On a computer that is not supported, setup says so and why, and offers nothing. Before anything Experimental it
warns and needs an explicit yes (`--experimental-ok yes` without a terminal); the installer asks too (type `yes`, or
`--experimental-ok`). What `setup reboot` shows and does, in order:
1. **Status**: the computer, the login screen, each feature's level (with where it was tested), the keyring and
   how it unlocks after the one auto-login, the session, installed or not, armed now or not.
2. **Install** (needs root once): with sudo here, approved on the phone, or the command shown. A login screen that
   cannot tell the session gets a question for it.
3. **Keyring step**: said plainly: unlocks at the auto-login (TPM seal), or no TPM (apps wait, the phone sends the
   password), or greetd (always the phone), or not added yet (the installer command to add it).
4. **Features**: the local on/off of each remote feature (below).
Re-run it any time; `setup laptop` offers the install only where detection says the login screen has a backend.

## Turning features on and off

Per laptop, kept in `~/.mcp-gateway/sudo-broker.json` under `"features"`:

| Name | Default | Off means |
|---|---|---|
| `remote_restart` | on | `reboot_and_log_in_once` refuses: "remote restart is turned off on this laptop" |
| `crash_login` | off | the crash watch never asks; a signed answer gets `feature_off`; a waiting request is withdrawn |
| `camera_peek` | off | the camera endpoint answers `camera_off` |
| `claude_permissions` | off | a Claude Code permission prompt gets no decision (Claude Code's own prompt shows); waiting ones are withdrawn ([PERMISSIONS.md](PERMISSIONS.md)) |

- At the laptop: `mcp-gateway-sudo features` (list), `mcp-gateway-sudo features crash_login on|off`.
- From the phone: `GET /v1/features` (broker 0.1.7 adds `support` per feature with its level and reason,
  `change: {"on": "password", "off": "none"}`, `reboot` and `relogin` backend status with keyring and session);
  `POST /v1/features {"name", "on": true, "password"}`. **On needs the laptop password** (checked with sudo, counted in the lockout; when the app gets these switches it fills a saved password
  after a fingerprint, as everywhere else); **off never needs one**.
- Every change is logged (`[log back in after a crash turned on]`).
- The Gateway app's switch for these comes in a later app run (gateway-reboot-app-toggle); the crash log-in screen
  itself is already in the app. What that run needs: a row per feature from `GET /v1/features` (`features`, `names`,
  `support[name].level_text` shown as Tested or Experimental / not tested, `reason` when not supported, then no
  switch); turning on asks for the password (the saved one after a fingerprint, as everywhere) and posts `on: true`
  with it; turning off posts `on: false` with nothing; an `unknown_feature` or `bad_request` answer from an older
  broker means "update the sudo helper". Undo of a switch follows the undo rule (one step: the user's own change).

## Log back in after a crash: how it works

1. **Detect** (`Broker.crash_tick`, every 10 s): feature on; nobody logged in graphically as the owner (`loginctl`);
   30 s at the login screen; and either a shell/session crash in this boot's user journal
   (`org.gnome.Shell@wayland.service: Main process exited, code=dumped`, `Failed with result 'core-dump'`, KDE and
   gnome-session units too; a plain log-out only *stops* these units and never asks) or an unclean previous boot (the
   boot ledger `~/.mcp-gateway/boots.json` has no clean stop for it; the broker marks one on SIGTERM; the previous
   boot's journal can overrule it when it shows a normal shutdown).
2. **Ask:** one request per incident (`[log back in after a crash]`, 10 min), at most 3 times; withdrawn as soon as he
   logs in by hand, and never asked again for that incident. Nothing outside the broker can create one.
3. **Answer** (`POST /v1/crash-login/answer`): ECDSA P-256 signature from the phone's Android Keystore key (needs his
   fingerprint each time) over `mcpgw-crash-login-v1`, laptop, request id, nonce, decision, expiry; single-use nonce;
   the password sent with the answer: typed, or since app 0.7.4 the one saved on the phone, filled in after a
   fingerprint (the laptop cannot tell the two apart and checks it with sudo either way). The password the broker
   holds, bypass and chat grants still never count. `/v1/answer` refuses crash requests. Forgeries count toward the
   password lockout. See "Saved password on the phone (0.7.4)" below.
4. **Log in:** `mcpgw-relogin-once` (or `mcpgw-reboot-once` in reboot mode) through sudo with the password, sealed to
   the TPM for the one auto-login; the reset service turns auto-login off once the session is up; the broker checks the
   keyring afterwards.
5. **Keys:** `POST /v1/crash-login/key {"public_key", "password"}` (token **and** password); posting again rotates;
   `mcp-gateway-sudo crash-login keys`, `forget-key PHONE`; unpairing a phone drops its key.

The phone API fields are in docs/SUDO.md "Phone API fields".

### Saved password on the phone (app 0.7.4)

**Changed on Harsh's ask.** Until 0.7.3 a crash log-in needed the password typed every time ("a held or cached password
never counts"). Harsh, 26 Dec 13:41 IST: "for log back in after a crash, it doesn't auto type in up with a
fingerprint. So add that to the backlog", and 13:45 IST: "my fingerprint is the pseudo password... fingerprints for
anything pseudo password related". So since app 0.7.4:

- If this phone has the laptop's password saved, the crash screen shows "Your saved password for Main laptop is filled
  in after your fingerprint (or screen lock)" instead of a field. Log back in: the first prompt unlocks the saved
  password, the second (fingerprint or face only) signs the answer, then one call goes to the laptop. Cancel either
  prompt and nothing is sent. "Type the password instead" brings the field back.
- Nothing saved: the field, as before, with "Remember for this computer" (after a yes, one more prompt saves it).
- The laptop refuses the saved password (changed there): the copy is dropped and the field comes back.
- "Set up this phone" (crash screen and the computer page's card) uses the saved password the same way
  ("Set up with fingerprint").

Why it stays safe:
- The saved password is AES-256-GCM encrypted under a Keystore key that never leaves the phone's secure hardware and
  needs the user for **each** decryption (fingerprint, face or screen lock). It exists in memory only between that
  prompt and the call, and it travels over the tailnet (WireGuard) as before.
- A yes still needs a **fresh fingerprint** for the signature (BIOMETRIC_STRONG, the PIN does not count), the
  single-use nonce, the 10-minute expiry and a paired phone's token from inside the tailnet. A saved password without
  the signature is refused (`bad_signature`, counted in the lockout; `test_unsigned_answer_with_the_right_password_is_refused`).
- The **broker's** held password still does not count: the password has to come in the signed answer
  (`test_bypass_and_held_password_do_not_count`). The laptop cannot tell a filled password from a typed one; both are
  checked with sudo.
- What it adds: someone with the unlocked phone **and** his fingerprint no longer has to know the password. They could
  already approve sudo requests that way (the approval screen has filled the saved password since 0.3), so the crash
  log-in is no weaker than an ordinary approval. While bypass is on, the no-prompt bypass copy fills the password
  (no prompt for it); the signing fingerprint is still asked.

### Log back in without asking (broker 0.1.6, app 0.7.4)

Harsh, 26 Dec 13:49 IST: a timer for the crash log-in "in the same way we have timer setup for everything", the last
choice marked dangerous in red; "only when an AI agent asks to be logged into the device does it work... If no AI agent
is asking, then you need to click a button on your phone".

- **Where:** the laptop page in the app, row "Log back in without asking": Off, 1 h, 4 h, **No limit** (red, with
  "No limit: any trusted chat can log this laptop in after a crash until you turn this off."), pencil for Custom.
  On or more time needs the password (saved one after a fingerprint, or typed); less time and Off do not; Undo after
  each change. It turns itself off at its end. At the laptop: `mcp-gateway-sudo crash-login without-asking off`.
- **Off, or no agent asking:** exactly as before. The crash watch asks the phone and waits for his Log back in.
- **On:** an agent asks with the tool `log_back_in_after_crash` (through the gateway: `sudo_log_back_in_after_crash`).
  The laptop logs in without his tap, with the password the broker still holds in memory, or else with the password
  saved on his phone, which the app sends with no fingerprint (only while the timer is on; the app shows a
  notification while it does).
- **Never:** by itself because something crashed; for a crash he logged in after; while someone is logged in; for a
  crash he said Not now to; from an unpaired phone, a replayed or foreign fill, a phone with no crash log-in key, or a
  wrong password. The password is never written to the laptop's disk.
- **The risk, plainly:** while it is on, anyone who controls a trusted chat or device (his phone, his tablet, Duet, the
  hub) can log the laptop in without his tap, and **No limit keeps that open until he turns it off**. Threat model:
  docs/plans/safe-login.md 6.4; protocol and tests: 3.8.

## Camera peek

Off by default. Only while a crash request waits, only when the phone asks: `GET /v1/crash-login/camera?id=REQ`
returns one JPEG (base64 in JSON) grabbed then (`ffmpeg -f v4l2 -i /dev/video0 -frames:v 1`), from the grabber's pipe straight to the
reply: nothing is written on the laptop, and the app saves nothing. The first view per request is logged.
- The camera light comes on for each grab. On most laptops it is wired to the sensor's power and cannot be hidden.
- With the lid closed the picture is black (or the camera is off); the app says so.
- At the login screen the broker is a linger user service with no desktop session; `/dev/video0` is `root:video` 660
  and Harsh is in `video` on Main laptop, so it can open it. A user not in `video` gets `camera_failed`
  (`sudo usermod -aG video USER` would fix it; not done by any installer).
- Setting `camera_device` in sudo-broker.json picks another camera (an IR camera is often `/dev/video2`).

## Watchdog (full freezes)

A frozen kernel cannot run the broker. A watchdog or a panic reboot brings the laptop back to the login screen, and
then the unclean-boot rule asks the phone.

Main laptop on 25 Dec (read-only `scripts/linux/watchdog/install.sh --check`): no `/dev/watchdog`; `iTCO_wdt`,
`wdat_wdt`, `softdog` present but blacklisted for automatic loading by Ubuntu; `RuntimeWatchdogUSec=0`;
`kernel.panic=0` (a panic waits forever), `softlockup_panic=0`, `hardlockup_panic=0`, `nmi_watchdog=1`.

Prepared, **not applied** (needs Harsh's yes, then a reboot for the module):
```
sudo scripts/linux/watchdog/install.sh --apply     # undo: sudo scripts/linux/watchdog/install.sh --remove
```
It sets `kernel.panic=10`, `softlockup_panic=1`, `hardlockup_panic=1` (a lockup becomes a panic, a panic reboots after
10 s), loads `iTCO_wdt` at boot, and sets systemd `RuntimeWatchdogSec=60s`, `RebootWatchdogSec=10min`. If the chipset
has no TCO timer it says so; `softdog` is the software fallback (it misses a dead CPU). Risk: a long legitimate stall
(heavy swapping, like the OOM of 25 Dec) can now end in a reboot instead of recovering.

## Why not every Linux system?

The idea is the same everywhere (turn on auto-login for one log-in, hand the keyring its password, turn it off
again), but each piece is different from one distro and desktop to the next:
- **Login screen (display manager):** GDM, SDDM, LightDM, greetd and others each keep auto-login in a different file
  with a different format (`custom.conf`, `sddm.conf.d`, `lightdm.conf.d`, TOML), restart differently, and some add
  their own rules (Arch's LightDM only auto-logs in the group `autologin`; greetd runs its one-time session only on
  its first start, so a relogin removes its runfile). Each needs its own backend. **Built: GDM, SDDM, LightDM,
  greetd.** Not covered: LXDM, XDM, Ly, a console `getty` log-in, and anything without systemd's
  `display-manager.service` link.
- **Keyring:** gnome-keyring and KWallet are both unlocked by their PAM modules from the log-in password; at an
  auto-login there is no password, so this design hands over the one sealed to the TPM. Some distros' auto-login PAM
  files have no keyring line at all (Ubuntu's SDDM and LightDM), so the installer adds them. greetd's auto-login has
  no PAM password step, so there the phone sends the password after the log-in. Without a TPM nothing safe can keep
  the password over a restart, so the phone sends it then too. Other password stores (KeePassXC, pass) are not
  covered.
- **Distro paths:** `/etc/gdm3/` on Debian/Ubuntu, `/etc/gdm/` on Fedora/Arch; PAM files and module folders differ
  (the installer finds the module folder; it needs `gcc` and the PAM headers to build the module).
- **Immutable systems** (Fedora Silverblue/Kinoite, ostree, NixOS): `/usr/local` and `/etc/pam.d` may be read-only
  or rebuilt from a configuration; detect notes ostree, nothing is tested there. NixOS would need a module instead.
- **Encrypted home** (ecryptfs, systemd-homed, fscrypt): the home needs the password before the session can start;
  auto-login cannot unlock it. Not supported.
- **Wayland and X11:** the backends do not care; the session file decides. The crash detection knows GNOME's and
  KDE's shell units only.
- **Hardware:** without TPM 2.0 the keyring falls back to the phone; secure boot and full-disk encryption at boot
  (LUKS) are not affected (the disk is unlocked before the login screen, by whatever does it today).

So the design is portable (one interface, a backend per login screen, chosen by detection), and adding a system is
one backend entry and a container test. But every combination is "Experimental / not tested" until it has run on
real hardware; today only Ubuntu 24.04 + GNOME/GDM on Main laptop is Tested.

Windows (design only, a stub that refuses in `PLATFORM_STUBS`): `AutoAdminLogon=1` + `DefaultUserName` in
`HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon`, the password as the LSA secret `DefaultPassword`
(never in the registry), `AutoLogonCount=1` so Windows clears it after one log-in; the block would be a service
that only accepts the broker's request. macOS (design only, a stub): `/etc/kcpassword` + `autoLoginUser` in
`/Library/Preferences/com.apple.loginwindow`, but FileVault refuses auto-login, so it could only work with FileVault
off, which this design does not ask anyone to do.

## Manual test of the crash log-in (for Harsh, once, on Main laptop)

**Passed on Main laptop, 26 Dec 2026** (Harsh, 13:45 IST, "after the manual crash test passed"): the test command
crashed gnome-shell (user journal: SIGABRT sent 13:41:45, `Main process exited, code=dumped, status=6/ABRT` 13:42:20),
the phone notification came after about 40 s, he typed the password, `mcpgw-relogin-once` ran through sudo at 13:43:17
and GNOME Shell was running again at 13:43:19. Gateway 0.7.2 with sudo broker 0.1.5 on the laptop; the app was 0.7.2
or the 0.7.3 check build (0.7.3 was published at 14:01 IST). With app 0.7.4 step 4 needs no typing when the password
is saved on the phone (two fingerprint prompts instead); that variant is not tested on a real laptop yet.

It logs the laptop in and restarts the login screen, so no unattended run does it. Needs app 0.7.2 or newer on the
phone.
1. On the laptop: `mcp-gateway-sudo self-update main`, **twice** (a broker older than 0.1.4 does not fetch
   `crash_login.py` on the first run), then `sudo scripts/linux/reboot-once/install.sh harsh` from a checkout of
   v0.7.2 or later (adds the relogin helper and the backend), then `mcp-gateway-sudo features crash_login on`.
2. In the app: the laptop's page → "Log back in after a crash" → Set up this phone: with the password saved on the
   phone (0.7.4), "Set up with fingerprint"; else type the laptop password.
   `mcp-gateway-sudo crash-login keys` lists the key.
3. Save your work, then make the same kind of crash as on 25 Dec (a normal log-out does **not** count):
   `systemctl --user kill --signal=SIGABRT org.gnome.Shell@wayland.service` (Ubuntu 24.04; on 26.04 the unit is
   `org.gnome.Shell@ubuntu.service`, `systemctl --user list-units 'org.gnome.Shell@*'` shows it). This ends the session and
   the journal gets `Main process exited, code=dumped, status=6/ABRT`. Background work (tmux, user services) keeps
   running.
4. Wait about 40 s at the login screen: the phone shows "Main laptop is at the login screen". Tap the camera card if
   camera peek is on. Log back in: with the password saved on the phone (0.7.4), two fingerprint prompts; else type
   the password, Log back in, fingerprint.
5. Expected: GDM restarts and logs you in within about 15 s, no keyring prompt, tmux sessions still there;
   `journalctl -t mcpgw-login-backend -b` shows "auto-login armed for one log-in"; `grep AutomaticLogin
   /etc/gdm3/custom.conf` shows it back off; the app History shows `[log back in after a crash (relogin)]`.
6. Then mark the relogin row in the table above as Tested with the date (done for Main laptop, 26 Dec).

**"Log back in without asking" (broker 0.1.6, app 0.7.4; not tested on a real laptop yet).** First, on the laptop,
`mcp-gateway-sudo self-update main && mcp-gateway backend restart sudo` (broker 0.1.6 and the new tool). Then, after
steps 1 and 2:
1. In the app, the laptop's page → "Log back in without asking" → 1 h (password or fingerprint). The row turns amber.
2. Crash the session as in step 3 above and **don't tap anything on the phone**. After about 40 s the phone shows the
   usual "Main laptop is at the login screen": the crash watch asks you, it does not log in by itself.
3. From a chat that uses the gateway: "log Main laptop back in after the crash" (tool `log_back_in_after_crash`).
   Expected: the phone shows "Logging Main laptop back in" with no prompt (or, if the broker still held the password,
   nothing at all), the laptop logs in within about 15 s, History shows `[log back in after a crash (relogin) for
   <chat>]`, and the chat gets "logged back in after the crash".
4. Turn the row Off. `mcp-gateway-sudo crash-login keys` shows "log back in without asking: off".

Reboot mode and the watchdog path (`echo c > /proc/sysrq-trigger` after the watchdog is on) are separate steps for
later, each with his yes.
