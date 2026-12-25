# Restart and log in once, and log back in after a crash (Linux)

Two features that let a laptop come back to Harsh's desktop without anyone typing the password at it, each only after
his phone says yes:

- **Restart and log in once** (`reboot_and_log_in_once`, since 0.6.0): a chat asks for a restart; the phone approves
  (or bypass, by his rule of 24 Dec); the laptop turns auto-login on for one boot and restarts.
- **Log back in after a crash** (sudo broker 0.1.4, released in v0.7.2): after gnome-shell crashes, the kernel crashes, the
  power goes or a watchdog resets a frozen laptop, the laptop's own broker asks the phone "Main laptop is at the login
  screen. Log it back in?". A signed answer plus the typed password logs it in once. The plan:
  [plans/safe-login.md](plans/safe-login.md).

Files: `scripts/linux/reboot-once/` (root helpers and installer), `gateway/sudo_broker.py` and
`gateway/crash_login.py` (the broker side), `scripts/linux/watchdog/` (prepared, not applied).

## Support levels

"Tested" only for what ran on real hardware (Harsh, 25 Dec 05:55 IST: anything else is marked "Experimental / not
tested", so a failure there is expected up front). The level is in the code (`mcpgw-login-backend detect`), in
`mcp-gateway setup reboot`, in `GET /v1/features` and in the app.

| System | Login screen | Feature | Backend | Level | Last tested | Where |
|---|---|---|---|---|---|---|
| Ubuntu 24.04 + GNOME 46 | GDM 46 | Restart and log in once | `gdm`, reboot mode | **Tested** | 2026-12-24 02:33 IST | Main laptop (harsh): Core Ultra 7 155H, 22 GiB, Ubuntu 24.04.5, kernel 7.0 |
| Ubuntu 24.04 + GNOME 46 | GDM 46 | Log back in after a crash | `gdm`, relogin mode | Experimental / not tested | container only (2026-12-25) | needs the manual test below |
| Ubuntu 24.04 + GNOME 46 | GDM | Keyring unlock at the one auto-login | gnome-keyring (PAM module + TPM seal) | **Tested** | 2026-12-24 | Main laptop |
| Ubuntu 24.04, no TPM | GDM | Keyring: apps wait, the phone sends the password | gnome-keyring fallback | **Tested** (simulated no-TPM) | 2026-12-24 10:01 IST | Main laptop |
| Fedora, Debian, Arch, other GDM systems | GDM (`/etc/gdm/custom.conf`) | both | `gdm` | Experimental / not tested | never | |
| KDE Plasma | SDDM | both | `sddm` | Experimental / not tested: **stub, not built** | never | |
| Xfce, MATE, Cinnamon, others | LightDM | both | `lightdm` | Experimental / not tested: **stub, not built** | never | |
| Sway, Hyprland, others | greetd | both | `greetd` | Experimental / not tested: **stub, not built** | never | |
| KDE | | Keyring unlock | KWallet | Experimental / not tested: **stub, not built** | never | |
| Windows | | both | AutoAdminLogon + LSA secret | design only | never | |
| macOS | | both | kcpassword | design only; FileVault blocks it | never | |

The old laptop runs the same Ubuntu 24.04 + GNOME/GDM, but no record shows a reboot-once test there, so it is not
listed as Tested.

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

A backend is a small set of functions (`enable_once`, `reset`) chosen by `detect` from the
`display-manager.service` link (or Debian's `/etc/X11/default-display-manager`). GDM is built; SDDM, LightDM and greetd
are detected and refuse with "not built yet (Experimental / not tested stub)". Adding one means writing its two
functions and its auto-login file edit (`[Autologin]` in `/etc/sddm.conf.d/`, `autologin-user=` in
`/etc/lightdm/lightdm.conf`, `[initial_session]` in `/etc/greetd/config.toml`).

Two no-argument wrappers are what the broker runs:
- `/usr/local/sbin/mcpgw-reboot-once`: the Tested reboot path, unchanged except for the guard line at the top.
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

**Tests:** `tests/unit_reboot_block.py` (25 spellings refused, 8 normal commands pass, bypass on and password held
still refused, nothing run), `tests/unit_login_backend.py` Guard (17 process chains with a fake sudo and broker),
`tests/live_reboot_once_install.sh` (the same with Ubuntu 24.04's real sudo in a container).

**What the block does not stop (honest limits):** root can do anything once a root command runs. A `sudo_run`
command can still edit `/etc/gdm3/custom.conf` itself and run `systemctl reboot`, or write its own copy of the helper
without the guard; the block only stops the helpers from being used as a shortcut. Same-user malware can do what the
owner can (docs/SUDO.md "What it does NOT protect against"). A root process that writes into sudo's memory could fake
the chain. With bypass on, every sudo_run command still runs without asking, exactly as before.

**Dry run:** `MCPGW_REBOOT_ONCE_DRY=1` (root only, does everything but the reboot and puts the file back) skips the
guard, for the installer test.

## Setup

```
mcp-gateway setup reboot                 # terminal: shows the support level, asks, installs, sets the features
mcp-gateway setup reboot --yes --reboot-action status
mcp-gateway setup reboot --yes --reboot-action install --reboot-once sudo --crash-login yes [--experimental-ok yes]
mcp-gateway setup reboot --yes --reboot-action remove --reboot-remove-now yes
scripts/linux/reboot-once/install.sh --detect          # level and reason, no root
sudo scripts/linux/reboot-once/install.sh USER          # install by hand
sudo scripts/linux/reboot-once/install.sh --remove      # or: sudo mcpgw-login-backend uninstall
```
On a computer that is not supported, setup says so and why, and offers nothing. Before anything Experimental it
warns and needs an explicit yes (`--experimental-ok yes` without a terminal).

## Turning features on and off

Per laptop, kept in `~/.mcp-gateway/sudo-broker.json` under `"features"`:

| Name | Default | Off means |
|---|---|---|
| `remote_restart` | on | `reboot_and_log_in_once` refuses: "remote restart is turned off on this laptop" |
| `crash_login` | off | the crash watch never asks; a signed answer gets `feature_off`; a waiting request is withdrawn |
| `camera_peek` | off | the camera endpoint answers `camera_off` |

- At the laptop: `mcp-gateway-sudo features` (list), `mcp-gateway-sudo features crash_login on|off`.
- From the phone: `GET /v1/features`; `POST /v1/features {"name", "on": true, "password"}`. **On needs the typed
  password** (checked with sudo, counted in the lockout); **off never needs one**.
- Every change is logged (`[log back in after a crash turned on]`).
- The Gateway app's switch for these comes in a later app run (gateway-reboot-app-toggle); the crash log-in screen
  itself is in this one.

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
   the typed password (a held or cached password, bypass and chat grants never count). `/v1/answer` refuses crash
   requests. Forgeries count toward the password lockout.
4. **Log in:** `mcpgw-relogin-once` (or `mcpgw-reboot-once` in reboot mode) through sudo with the password, sealed to
   the TPM for the one auto-login; the reset service turns auto-login off once the session is up; the broker checks the
   keyring afterwards.
5. **Keys:** `POST /v1/crash-login/key {"public_key", "password"}` (token **and** password); posting again rotates;
   `mcp-gateway-sudo crash-login keys`, `forget-key PHONE`; unpairing a phone drops its key.

The phone API fields are in docs/SUDO.md "Phone API fields".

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
again), but each piece is different:
- **Login screen:** GDM, SDDM, LightDM, greetd and others each keep auto-login in a different file with a different
  format, and restart differently. Each needs its own backend; only GDM is built.
- **Keyring:** gnome-keyring is unlocked by its PAM module from the login password; KWallet has its own PAM module and
  file format. Without a TPM there is nothing safe to keep the password in for the one boot.
- **Distro paths:** `/etc/gdm3/` on Debian/Ubuntu, `/etc/gdm/` on Fedora/Arch; PAM files and module folders differ.
- **Immutable systems** (Fedora Silverblue, ostree): `/etc` is writable but the helpers in `/usr/local` and PAM
  changes are not tested there.
- **Encrypted home** (ecryptfs, systemd-homed): auto-login cannot unlock a home that needs the password; not
  supported.
- **Wayland and X11:** both work with GDM; the crash detection knows GNOME's and KDE's shell units.
So the design is portable (one interface, a backend per system), but each backend has to be written and tried on real
hardware before it is "Tested".

Windows (design only): `AutoAdminLogon=1` + `DefaultUserName` in `HKLM\...\Winlogon`, the password as an LSA secret
(`DefaultPassword`), `AutoLogonCount=1` so Windows clears it after one log-in. macOS (design only):
`/etc/kcpassword` + `autoLoginUser`, but FileVault refuses auto-login, so it only works without FileVault.

## Manual test of the crash log-in (for Harsh, once, on Main laptop)

Not done by any run: it logs the laptop in and restarts the login screen. Needs app 0.7.2 or newer on the phone.
1. On the laptop: `mcp-gateway-sudo self-update main`, **twice** (a broker older than 0.1.4 does not fetch
   `crash_login.py` on the first run), then `sudo scripts/linux/reboot-once/install.sh harsh` from a checkout of
   v0.7.2 or later (adds the relogin helper and the backend), then `mcp-gateway-sudo features crash_login on`.
2. In the app: the laptop's page → "Log back in after a crash" → Set up (fingerprint, then the laptop password).
   `mcp-gateway-sudo crash-login keys` lists the key.
3. Save your work, then make the same kind of crash as on 25 Dec (a normal log-out does **not** count):
   `systemctl --user kill --signal=SIGABRT org.gnome.Shell@wayland.service`. On Wayland this ends the session and
   the journal gets `Main process exited, code=dumped, status=6/ABRT`. Background work (tmux, user services) keeps
   running.
4. Wait about 40 s at the login screen: the phone shows "Main laptop is at the login screen". Tap the camera card if
   camera peek is on. Type the password, Log back in, fingerprint.
5. Expected: GDM restarts and logs you in within about 15 s, no keyring prompt, tmux sessions still there;
   `journalctl -t mcpgw-login-backend -b` shows "auto-login armed for one log-in"; `grep AutomaticLogin
   /etc/gdm3/custom.conf` shows it back off; the app History shows `[log back in after a crash (relogin)]`.
6. Then mark the relogin row in the table above as Tested with the date.

Reboot mode and the watchdog path (`echo c > /proc/sysrq-trigger` after the watchdog is on) are separate steps for
later, each with his yes.
