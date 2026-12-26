# Plan: safe log-in after a crash

- **Status (2026-12-26):** built (PR 29), released in v0.7.2: laptop side and app screen. The relogin path is
  **Tested on Main laptop** (manual test passed 26 Dec 13:43 IST, password typed; docs/REBOOT.md); everything else
  (reboot mode, other laptops, the watchdog) stays Experimental / not tested. Records:
  `docs/experiments/2026-12-25_1156_crash-login.md`, `docs/experiments/2026-12-26_1652_crash-login-autofill.md`.
- **Changed 26 Dec on Harsh's ask (app 0.7.4, not released yet):** the password saved on the phone is filled in after
  a fingerprint instead of being typed (question 2 below, section 6.3).
- **Asked for by:** Harsh, 25 Dec 01:19 IST (backlog), and 11:48 IST, after gnome-shell crashed on Main laptop at
  11:45 and dropped him to the login screen ("we need to build that auto login after crash screen also").
- **Built on:** the reboot-once helper (`scripts/linux/reboot-once/`) and its portable interface from the same run
  (`mcpgw-login-backend`, docs/REBOOT.md).

## 1. The problem, with today's example

25 Dec, 11:44 IST: the laptop ran out of memory, gnome-shell hung for two minutes and then crashed
(`org.gnome.Shell@wayland.service: Main process exited, code=dumped, status=5/TRAP`, user journal 11:45:38). GNOME
dropped to the GDM login screen. Everything that runs under the user manager with linger kept running (the gateway,
Tailscale, the sudo broker, tmux work), but every desktop app and the approval popups were gone, and nothing could
bring the desktop back until someone typed the password at the laptop. Harsh was not at the laptop.

Today (before this branch) auto-login only exists for a **planned** restart that was started on the laptop
(`reboot_and_log_in_once`). After a crash, a power cut or a frozen machine the laptop waits at the login screen.

## 2. What Harsh sees

On the phone (Gateway app, its own screen, opened from a high-priority notification):

> **Main laptop is at the login screen**
> GNOME crashed at 11:45 and nobody is logged in.
> [ Show the camera ]   (only if camera peek is on for this laptop)
> Password [__________]
> [ Log back in ]   [ Not now ]
> Asks again in 10 min if you do nothing. Expires 11:57.

"Log back in" asks for his fingerprint (the signing key needs it), then sends the signed answer and the password. The
laptop logs him in once, and the screen says what happened ("Logged in at 11:47" or the reason it could not).

Since app 0.7.4, when the phone has this laptop's password saved, the password field is replaced by "Your saved
password for Main laptop is filled in after your fingerprint (or screen lock)" and "Type the password instead". Log
back in then shows two prompts: the first unlocks the saved password, the second signs the answer.

Nothing on this screen is red: a crash is not his fault and "Not now" is a normal choice (design review finding 1).

## 3. Protocol

### 3.1 Who may start a request
Only the broker on the laptop, from its own crash watch (`Broker.crash_watch`). There is no HTTP endpoint, socket
action or CLI command that creates a crash log-in request. A phone, a chat, the hub or anyone on the tailnet can only
**answer** a request the laptop made.

### 3.2 When the laptop asks (detection, `gateway/crashwatch.py`)
All of these must hold:
1. The feature is on for this laptop (local toggle `features.crash_login`, off by default).
2. Nobody is logged in to a graphical session as the owner: `loginctl list-sessions` has no session of this user
   with a seat and type x11/wayland (the greeter's session belongs to `gdm`, not to him).
3. Something went wrong, newest first:
   - **Session crash:** the user journal of this boot has the shell or session unit failing
     (`org.gnome.Shell@wayland.service: Main process exited, code=dumped` or `Failed with result 'core-dump'|'signal'|
     'oom-kill'`, the same for `@x11`, `gnome-session-*`, `plasma-*`), and the user's last graphical session ended
     after it. A plain log-out has no such line, so it never asks.
   - **Unclean boot:** the previous boot did not end cleanly: the broker's own boot ledger
     (`~/.mcp-gateway/boots.json`) has no clean-stop for the previous boot id (systemd stops the user manager with
     SIGTERM on a normal shutdown; a kernel crash, power cut or watchdog reset does not), confirmed by the previous
     boot's journal when readable (no `systemd-shutdown` / "Reached target System Shutdown").
4. The laptop has been at the login screen for 30 s (GDM and the network settle), and the same incident was not asked
   about already (incident id = boot id + crash time).

### 3.3 Messages
Request (`GET /v1/pending`, item with `"action": "crash-login"`):
```json
{"id": "a1b2...", "action": "crash-login", "cmd": "[log back in after a crash]",
 "crash": {"kind": "session", "at": 1766643338.0, "text": "GNOME crashed at 11:45"},
 "nonce": "64 hex chars, fresh per request", "expires_at": 1766643938.0,
 "laptop": "harsh", "camera": true, "mode": "relogin"}
```
Answer (`POST /v1/crash-login/answer`, bearer token of a paired phone):
```json
{"id": "a1b2...", "decision": "approve" | "deny", "password": "...",
 "signature": "base64 DER ECDSA P-256 SHA-256", "key_id": "first 16 hex of SHA-256(SPKI)"}
```
Signed text (UTF-8, `\n` between fields, no trailing newline):
```
mcpgw-crash-login-v1
<laptop name>
<request id>
<nonce>
<decision>
<expires_at as integer seconds>
```

### 3.4 Keys, pairing and rotation
- The app makes an EC P-256 key in Android Keystore (`setUserAuthenticationRequired(true)`, biometric or device
  credential **for each use**, `setInvalidatedByBiometricEnrollment(true)`; StrongBox when the phone has it).
- `POST /v1/crash-login/key {"public_key": base64 SPKI, "password": ...}` registers it for the calling phone. It needs
  the bearer token **and** the laptop password (checked with sudo, counted in the password lockout). A stolen token
  alone cannot add a key. One key per phone; posting a new one replaces it (rotation); the log records
  `[crash log-in key set for <phone>: <key_id>]`. `mcp-gateway-sudo crash-login keys` lists them, `forget-key NAME`
  removes one. Unpairing a phone removes its key.
- The broker verifies with a stdlib-only ECDSA P-256 verifier (`gateway/p256.py`; no secret is involved in a
  verification, so a pure-Python one has no timing risk), tested against `openssl`-made signatures.

### 3.5 What the broker checks, in order
1. Bearer token (existing), Tailscale address and same-tailnet owner (existing).
2. The request exists, is a crash log-in, is not expired, and its nonce was never used. The nonce is burned on the
   first answer whose signature checks, approve or deny: a second answer gets `already_answered`.
3. The phone has a key, `key_id` matches it, the signature verifies over the text above.
4. Approve only: the password **in the answer**, checked with sudo (lockout counted): typed, or (app 0.7.4) the
   phone's saved one, filled in after a fingerprint. The password the broker holds never counts, bypass on or not,
   and a chat grant never covers it.
5. Right before acting: still nobody logged in graphically (else `already_logged_in`, nothing done).

### 3.6 What the laptop does on approval
- **Default `relogin`** (Experimental): `/usr/local/sbin/mcpgw-relogin-once`: turn on the display manager's auto-login
  for one log-in (the same file edit and TPM seal as reboot-once), restart only the display manager, and start the
  reset service, which turns auto-login off again once the session is up. No reboot: tmux, the gateway, background
  builds and the user services keep running. This is the lightest safe way for both a session crash and an unclean
  boot (after a crash the laptop is already freshly booted).
- **`reboot`** (setting `crash_login_mode: "reboot"`): the existing reboot-once path (Tested on Main laptop).
- Both helpers only run through the dedicated actions; plain `sudo_run` cannot reach them (the block, docs/REBOOT.md).

### 3.7 Failure cases
| Case | What happens |
|---|---|
| No answer before `expires_at` (10 min) | logged `expired`; asked again 2 more times, 10 min apart, each with a new nonce; then not again for this incident |
| Wrong password | `wrong_password`, nonce **not** burned (he can retype), counts toward the 5-in-10-min lockout |
| Bad or missing signature, unknown key | `bad_signature`, nothing burned, counted as a password-style guess (lockout) |
| Old answer replayed | `already_answered` or `expired` (nonce single-use, request gone) |
| He logged in at the laptop meanwhile | the request is withdrawn (`withdrawn`), an answer gets `already_logged_in` |
| Helper fails | the phone gets the exit code and the helper's message; auto-login is put back |
| Laptop offline from the tailnet | nothing can be asked; it keeps waiting at the login screen |
| Feature off | no request; the answer endpoint returns `feature_off` |

## 4. Camera peek
- Off by default, per laptop (`features.camera_peek`). Only while a crash log-in request is pending, only on demand:
  `GET /v1/crash-login/camera?id=REQ` returns one JPEG grabbed then (`ffmpeg -f v4l2 -frames:v 1`, or
  `gst-launch-1.0`), straight from a pipe to the reply. Nothing is written on the laptop. The app shows it and
  refreshes once a second while the camera card is open; nothing is saved on the phone either (no "save" button yet).
- At the login screen the broker runs as a linger user service; `/dev/video0` is `root:video 660`, and Harsh's user is
  in `video` on Main laptop, so it works without a desktop session (on a laptop where the user is not in `video`,
  status says so and the peek is unavailable).
- The camera light turns on for each grab (hardware-wired on most laptops: it cannot be hidden, and should not be).
  With the lid closed the picture is black or the camera may be off; the app says "Black picture: the lid may be
  closed".

## 5. Full freezes (watchdog)
A frozen kernel cannot run the broker. A watchdog forces a reboot; then the unclean-boot rule (3.2) applies.
- Main laptop today: no `/dev/watchdog`; Ubuntu blacklists `iTCO_wdt`, `softdog` and `wdat_wdt`
  (`/lib/modprobe.d/blacklist_linux-hwe-7.0_*.conf`); `RuntimeWatchdogUSec=0`; `kernel.panic=0` (a panic does not
  reboot).
- Prepared, **not applied** (needs Harsh's yes): `scripts/linux/watchdog/` and docs/REBOOT.md "Watchdog".
  1. `kernel.panic = 10`, `kernel.softlockup_panic = 1`, `kernel.hung_task_panic = 0` (panic → reboot after 10 s).
  2. Load `iTCO_wdt` (Intel chipset timer) at boot; if the chipset has none, `softdog` (software; catches a hung
     scheduler, not a dead CPU).
  3. systemd `RuntimeWatchdogSec=60s`, `RebootWatchdogSec=10min`.

## 6. Threat model

Harsh, 25 Dec 13:41: "it can't just be like anyone can remotely hack in. It has to be authorized ... So like the TV
box, if it's not hacked, then can call it." The rule: remote log-in and remote commands only for **authorized
callers**, never an open port or an unauthenticated path.

### 6.1 Who is authorized, and for what
| Caller | How it proves who it is | What it can do |
|---|---|---|
| His paired phone (Gateway app) | bearer token (only its SHA-256 is stored) over the tailnet; for a crash log-in also a signature from its Keystore key (his fingerprint each time) **and** the laptop password (typed, or saved on the phone and filled in after a fingerprint, 0.7.4) | answer requests; log the laptop back in after a crash |
| The paired TV-box hub | its pairing keys on the device link (`tailscale serve`, port 8766, tailnet only), then the gateway's sudo backend on the laptop, which talks to the broker's unix socket (owner uid only) | **ask** for a sudo command or a planned reboot, which his phone then approves; it can never start, answer or skip a crash log-in |
| The laptop's own broker | it is the process that watches the journal and the login screen | the only one that can **start** a crash log-in request |
| Anyone else | nothing | nothing (below) |

### 6.2 What an attacker could try, and what refuses it
| Who | What they could try | What stops it | Test |
|---|---|---|---|
| Someone on the internet | reach the broker | it listens on the laptop's Tailscale address only (port 8768), never 0.0.0.0, never Funnel | (bind in `cmd_serve`) |
| Someone on the LAN or another network | call the API | sources outside 100.64.0.0/10 and the tailnet's IPv6 range get 403, even with a good token | `AuthorizedOnly.test_outside_the_tailnet_is_refused_even_with_a_good_token` |
| An unpaired caller on the tailnet (another device, a shared node, the hub itself) | read requests, answer, register a key, turn a feature on | every call except `/v1/hello` (name and version only) and `/v1/pair` (needs the laptop password, 5 tries per 10 min) needs a paired phone's token: no token, a random one, a removed phone's or a near miss all get 401 | `AuthorizedOnly.test_unpaired_caller_is_refused_everywhere` |
| Anyone with a token | **start** a log-in | no endpoint creates a crash request; the socket refuses the action too | `test_no_http_path_starts_a_log_in`, `test_hub_path_cannot_start_or_answer_a_log_in` |
| A stolen token (copied off the phone) | answer a crash request; register its own key | no signing key (it never leaves the Keystore) and no password; registering a key needs the password (lockout shared with sudo) | `test_a_token_alone_cannot_swap_in_its_own_key`, `Protocol.test_key_needs_the_password` |
| The stolen, unlocked phone | approve a pending request | the key needs his fingerprint or face for each signature (no PIN fallback); the laptop password must be typed or unlocked from the phone's store, which needs the fingerprint, face or screen lock again (0.7.4) | (Keystore; device step) |
| A client that has the password (filled or typed) but no signature | answer with the right password only | the signature and key id are checked before the password; an unsigned answer is `bad_signature`, burns nothing and counts in the lockout | `Protocol.test_unsigned_answer_with_the_right_password_is_refused` |
| A wrong key (another phone's, a stranger's, junk) | answer | the signature must verify against the key registered for that phone's token; claiming the right key id does not help; each forgery counts in the password lockout | `test_wrong_key_is_refused`, `Protocol.test_other_phones_key_does_not_work`, `Protocol.test_forgeries_count_toward_the_lockout` |
| A replayed request | resend a captured answer | WireGuard encrypts it in transit; the nonce is single-use; the signed text names the laptop, the request, the nonce, the decision and the expiry, so it fits nowhere else; the request expires in 10 min | `test_replayed_answer_is_refused`, `test_old_answer_does_not_fit_a_new_request`, `test_answer_for_another_laptop_or_time_is_refused`, `test_replay_after_expiry_is_refused` |
| **A hacked or stolen TV-box hub** | run commands, log the laptop in | it can only *ask* through the socket: a sudo command shows on his phone; the reboot/log-in helpers are blocked in `sudo_run`; a crash log-in cannot be started or answered from there. **Limit:** while bypass is on, every sudo command it asks for runs with no tap (that is what bypass means), and by his 24 Dec rule so does a planned "reboot and log in once" (Q3). Keep bypass short (audit D2) | `test_hub_path_cannot_start_or_answer_a_log_in`, `tests/unit_reboot_block.py` |
| A chat with bypass on, or a chat grant | have a crash log-in approved | bypass and chat grants never cover it; the broker's held password does not count (the password must come in the signed answer); `/v1/answer` refuses it | `Protocol.test_bypass_and_held_password_do_not_count`, `Protocol.test_plain_answer_endpoint_refuses` |
| A "Not now" that carries a password | get the password used or kept | a deny never runs a helper and the broker does not keep a password sent with it | `Protocol.test_signed_deny_with_a_password_uses_no_password` |
| A program on the laptop running as him | fake a crash to get a prompt | it can only make the laptop **ask**; he still decides. It could already do anything he can (docs/SUDO.md) | |
| Someone at the laptop | wait at the login screen until he approves | camera peek shows who is there; the notification says what crashed and when; "Not now" | |

Limits: root can do anything once a root command runs; the block on plain sudo stops normal and tricky spellings, not
a root command that rewrites the GDM file itself (docs/REBOOT.md "What the block does not stop"). The hub's own
pairing (device link keys) is the gateway's and is unchanged here (docs/ARCHITECTURE.md). The tests above all run in
`tests/unit_crash_login.py` (class `AuthorizedOnly`, 10 tests) and were checked to fail when the tailnet check or the
signature check is removed.

### 6.3 The saved password (app 0.7.4)
Harsh, 26 Dec 13:41 IST: "for log back in after a crash, it doesn't auto type in up with a fingerprint"; 13:45 IST:
"my fingerprint is the pseudo password". The answer to question 2 is therefore "fill it", and it changes rule 3.5.4
from "typed" to "in the answer". Why it stays safe:
- The saved password never leaves the Keystore unencrypted except between its prompt and the one call; the Keystore
  key needs the user for each decryption and is dropped when fingerprints or the screen lock change.
- A yes still needs a fresh fingerprint for the signature, the nonce, the expiry and an authorized caller; the laptop
  still checks the password with sudo; the broker's own held password still never counts.
- New exposure: the unlocked phone plus his fingerprint no longer needs to know the password. That is already true for
  every ordinary sudo approval (saved passwords since app 0.3), so the crash log-in is now as strong as an approval,
  not stronger. While bypass is on, the bypass copy (no prompt) fills it; the signature prompt remains.
- App tests: `CrashAnswerTest` (saved + fingerprint fills and logs in; either prompt cancelled sends nothing; nothing
  saved falls back to typing; a refused saved password is dropped; Not now never carries one), `CrashLoginUiTest`.

## 7. Test plan
- Unit, no root, no real system: `tests/unit_login_backend.py` (backends in temp roots, fake systemctl/loginctl),
  `tests/unit_crash_login.py` (detection on real journal lines from 25 Dec, protocol, signatures, nonce, expiry,
  replay, lockout, toggles, camera with a fake grabber), `tests/unit_reboot_block.py` (every bypass spelling),
  `tests/unit_sudo_broker.sh` (existing), app unit tests (`CrashLoginTest`), CI.
- Container: GDM file edits and the installer in a throwaway Ubuntu 24.04 container with fake systemctl.
- **Manual, on Main laptop:** docs/REBOOT.md "Manual test of the crash log-in": **passed 26 Dec 13:43 IST** (password
  typed). The 0.7.4 variant (saved password, two fingerprint prompts) is not tested on a real laptop yet.

## 8. Size and order
About 1,500 lines of Python and shell with tests, 600 lines of Kotlin. Built in this order: plan; block; portable
backend with GDM; toggles and support levels; crash detection; signed protocol; camera; watchdog plan; app screen;
docs.

## 9. Questions for Harsh
1. **Lightest log-in after a session crash.** Example: gnome-shell crashed at 11:45; with `relogin` only the login
   screen restarts and logs you in (your tmux runs keep going); with `reboot` the whole laptop restarts.
   *Suggested:* `relogin` (default here), `reboot` as the fallback setting.
2. **Password every time?** Example: you tap "Log back in", touch the fingerprint and type the password. Should the
   app fill the password from its fingerprint-locked store instead? *Suggested:* type it (as built); it is rare.
   **Answered 26 Dec 13:41 IST: fill it** ("my fingerprint is the pseudo password"); built in app 0.7.4 (6.3).
3. **Planned reboot under bypass.** On 24 Dec you said bypass covers `reboot_and_log_in_once`; the reboot-setup plan
   says it always asks. *Kept:* your 24 Dec rule for the planned reboot; the crash log-in always asks. Say if the
   planned reboot should always ask too (one setting, `reboot_once_bypass`).
4. **Watchdog.** Turn on the prepared watchdog and panic-reboot on Main laptop? *Suggested:* yes, after the manual
   crash log-in test passed (command in docs/REBOOT.md).
5. **Camera peek default.** Off until you turn it on per laptop (as built)? *Suggested:* yes.
