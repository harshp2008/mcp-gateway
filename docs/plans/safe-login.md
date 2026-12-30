# Plan: safe log-in after a crash

- **Status (2026-12-26):** built (PR 29), released in v0.7.2: laptop side and app screen. The relogin path is
  **Tested on Main laptop** (manual test passed 26 Dec 13:43 IST, password typed; docs/REBOOT.md); everything else
  (reboot mode, other laptops, the watchdog) stays Experimental / not tested. Records:
  `docs/experiments/2026-12-25_1156_crash-login.md`, `docs/experiments/2026-12-26_1652_crash-login-autofill.md`.
- **Changed 26 Dec on Harsh's ask (app 0.7.4):** the password saved on the phone is filled in after
  a fingerprint instead of being typed (question 2 below, section 6.3).
- **Added 26 Dec on Harsh's ask (broker 0.1.6 + app 0.7.4):** "Log back in without asking", a
  timer like bypass for the crash log-in, used only when an AI agent asks through the gateway (section 3.8; threat
  model 6.4). Record `docs/experiments/2026-12-26_1744_crash-login-bypass.md`.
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
Only the broker on the laptop, from its own crash detection: its crash watch (`Broker.crash_watch`), and since broker
0.1.6 an AI agent's ask through the gateway (3.8), which is turned into a request only for a crash the broker detected
itself. There is no HTTP endpoint that creates a crash log-in request. A phone or anyone on the tailnet can only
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

### 3.8 Log back in without asking (broker 0.1.6, app 0.7.4)
Harsh, 26 Dec 13:49 IST: "have a timer setup in the same way we have timer setup for everything, and have a for last
option as a dangerous option with a red color. For bypass mode... It's not that it auto logs back in after a crash.
That's not how it works. Only when an AI agent asks to be logged into the device does it work... If... no AI agent is
asking, then you need to click a button on your phone to log back in if it has detected a crash."

**The setting.** The laptop page of the app has a fourth duration row, "Log back in without asking", in the same
pattern as the other three: Off, 1 h, 4 h, No limit and the pencil for Custom (5 min to 7 days, or until a time).
No limit is the dangerous choice: drawn in the error red, with the line "No limit: any trusted chat can log this laptop
in after a crash until you turn this off." Turning it on, or giving it more time, needs the password (typed, or the
saved one after a fingerprint; checked with sudo, counted in the lockout); less time and Off never do. It turns itself
off at its end, and when the crash log-in feature is turned off. Its state is persisted like bypass (on, since,
until); the password never is. At the laptop: `mcp-gateway-sudo crash-login without-asking off` (only off).

**The agent's ask.** Tool `log_back_in_after_crash` (gateway name `sudo_log_back_in_after_crash`), socket action
`crash-login` with the chat tag the gateway sets (`Broker.crash_agent_ask`):
1. Refused unless the crash log-in is on, nobody is logged in to a desktop, and the broker detected a crash it is
   waiting on (the same detection as 3.2; a crash after which someone logged in is "closed" in the boot ledger and
   never logs in again). So a plain log-out, or an agent asking while he is at the desktop, never logs in.
2. **Timer off**, or the ask has no gateway chat tag (the plain CLI, a program on the laptop), or he said "Not now" to
   this crash: the request goes on his phone as from the crash watch, with "Asked by claude-code #c12c3e", and the
   agent is told `needs_tap`. It logs in only after his Log back in (fingerprint), as before.
3. **Timer on:** the broker's **held** password (from an approval in the "Remember my password for" time, or bypass)
   logs in at once. Without one (e.g. after an unclean boot the broker restarted and forgot it), the request gets a
   fresh **fill nonce**, and his phone answers it from its saved password **with no fingerprint**:
   `POST /v1/crash-login/fill {"id", "fill_nonce", "password"}`. The agent's ask waits up to 90 s for that.
4. The fill is accepted only with a paired phone's token, from a phone set up for the crash log-in (it has a key),
   while the timer runs, with the current fill nonce of that request (single use, new for each ask, cleared when the
   timer ends) and the right password (sudo, lockout). A wrong fill nonce counts in the lockout. There is no fill nonce
   on a request the crash watch made by itself, so the phone never fills one nobody asked for.

**The phone.** Turning the timer on saves a second copy of the password with no prompt (like the bypass copy: a
hardware-backed key that only works while the phone is unlocked); it is dropped when the timer is off. While an agent's
ask waits, the app fills it from that copy and shows a notification: "Logging Main laptop back in: claude-code #c12c3e
asked. Log back in without asking is on until 18:00." A locked phone cannot fill (the key needs it unlocked); the ask
then waits and the request stays on the phone for his tap.

**What it never does.** It never logs in because something crashed: the crash watch only asks the phone, timer on or
off (`test_a_crash_with_no_request_never_logs_in`). It never logs in twice for one crash, never while someone is
logged in, and never for a crash he said Not now to.

| Test (`tests/unit_crash_login.py`, class `WithoutAsking`, 19 tests) | What it shows |
|---|---|
| `test_off_waits_for_a_tap` | off: the agent's ask, even with the password held, only asks the phone; his signed tap logs in |
| `test_on_with_an_agent_ask_logs_in_with_the_held_password`, `..._the_phone_fills_without_a_fingerprint` | on: an authorized ask logs in |
| `test_on_refuses_an_unpaired_caller`, `test_on_refuses_a_replay`, `test_on_refuses_a_wrong_key_or_password` | unpaired tokens (401), a phone with no key, replayed or foreign fill nonces, a forged signature, a wrong password: refused |
| `test_the_timer_running_out_turns_it_off`, `..._stops_a_waiting_fill` | the end turns it off and an ask needs a tap again |
| `test_a_crash_with_no_request_never_logs_in` | timer on (No limit) and the password held: the crash watch still only asks |
| `test_an_ask_not_through_the_gateway_needs_a_tap`, `test_no_crash_or_logged_in_never_logs_in`, `test_he_logged_in_meanwhile_closes_the_crash`, `test_not_now_on_the_phone_needs_his_tap_again` | who may ask and what counts |
| `test_on_needs_the_password_less_time_and_off_do_not`, `test_it_survives_a_restart_and_the_crash_log_in_off_turns_it_off`, `test_the_laptop_cli_turns_it_off`, `test_undo_and_redo`, `test_the_gateway_tool`, `test_the_socket_ask_with_the_gateway_tag` | the timer, undo, the tool |

Seven of the guards were checked by mutation (each removed in turn; the tests above failed each time).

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
| The paired TV-box hub, and chats through it (Claude on the phone, the tablet, Duet) | its pairing keys on the device link (`tailscale serve`, port 8766, tailnet only), then the gateway's sudo backend on the laptop, which talks to the broker's unix socket (owner uid only); the gateway tags each chat's calls | **ask** for a sudo command or a planned reboot, which his phone then approves; since 0.1.6 **ask** to log back in after a detected crash: his phone decides, unless "Log back in without asking" is on (6.4). It can never answer a crash log-in |
| The laptop's own broker | it is the process that watches the journal and the login screen | the only one that can **start** a crash log-in request |
| A Claude Code session on the laptop (31 Dec, branch `gateway-permission-hook`, off by default) | its hook runs as the owner and talks to the broker's unix socket (owner uid only), like the plain CLI | **ask** his phone whether Claude Code may use a tool: Allow or Deny for that one call; it runs nothing, needs no password, and bypass or a chat grant never answers it (docs/PERMISSIONS.md) |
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
| A chat with bypass on, or a chat grant | have a crash log-in approved | bypass and chat grants never cover it; the broker's held password does not count for a phone's answer (the password must come in the signed answer); `/v1/answer` refuses it. **Exception since 0.1.6:** while "Log back in without asking" runs, an agent's ask uses the held password (6.4) | `Protocol.test_bypass_and_held_password_do_not_count`, `Protocol.test_plain_answer_endpoint_refuses` |
| An agent or program asking to log in (0.1.6) | log the laptop in without his tap | only for a crash the broker detected and nobody logged in after; timer off, no gateway chat tag, or a "Not now": his phone is asked; the phone's no-fingerprint fill needs the fill nonce of that ask, a key, the token and the password | `WithoutAsking` (3.8) |
| A "Not now" that carries a password | get the password used or kept | a deny never runs a helper and the broker does not keep a password sent with it | `Protocol.test_signed_deny_with_a_password_uses_no_password` |
| A program on the laptop running as him | fake a crash to get a prompt | it can only make the laptop **ask**; he still decides. It could already do anything he can (docs/SUDO.md) | |
| A program running as him, with the Claude Code switch on (docs/PERMISSIONS.md) | put a fake "Claude Code asks" prompt on his phone | it gains nothing: an Allow only goes back to that program, which could already do anything he can; no root, no password. It cannot answer one (a phone's token is needed), cannot make a sudo command look like one (a command starting `[Claude Code` is refused; the phone picks the screen by the request's kind) and can only take prompts off the phone. At most six wait at once | `tests/unit_permission_hook.py` (`test_a_sudo_command_cannot_dress_up_as_a_permission_prompt`, `test_too_many_at_once_are_refused_not_allowed`) |
| A chat through the hub, or the hub itself | send a Claude Code prompt | refused when it comes from the gateway's `sudo_mcp.py`; the gateway has no tool for it | `GatewayChatsCannotAsk` |
| Bypass, a chat grant, the held password | allow a Claude Code prompt with no tap | never: only a phone's Allow for that request counts; anything else (timeout, broker down, switch off, error) gives Claude Code no decision, so its own prompt shows | `test_bypass_and_a_held_password_do_not_allow`, `test_no_answer_in_time_gives_no_decision`, `test_broker_down_gives_no_decision_at_once` |
| Someone at the laptop | wait at the login screen until he approves | camera peek shows who is there; the notification says what crashed and when; "Not now" | |

Limits: root can do anything once a root command runs; the block on plain sudo stops normal and tricky spellings, not
a root command that rewrites the GDM file itself (docs/REBOOT.md "What the block does not stop"). The hub's own
pairing (device link keys) is the gateway's and is unchanged here (docs/ARCHITECTURE.md). The tests above all run in
`tests/unit_crash_login.py` (class `AuthorizedOnly`, 10 tests) and were checked to fail when the tailnet check or the
signature check is removed.

### 6.4 While "Log back in without asking" is on (broker 0.1.6, app 0.7.4)
Plainly: **while this timer is on, anyone who controls a trusted chat or device can log the laptop in after a crash
without his tap.** That is a chat through the gateway (Claude on his phone or tablet, Duet, any chat connected to the
hub), the hub itself, or any program running as him on the laptop (the broker checks that a chat tag has the
gateway's form, not where it came from, so such a program can send one; it could already do anything he can,
docs/SUDO.md "What it does NOT protect against"). **The red No limit choice keeps that open
until he turns it off** (or turns the crash log-in off at the laptop). It needs a crash the laptop detected, the laptop
at the login screen, and either the password still held by the broker or his phone online and unlocked; but it needs
no fingerprint and no tap. Whoever is at the laptop then gets his logged-in desktop. That is the reason for the later
camera check (backlog: OpenCV on the camera peek, to see whether anyone is around before or after an automatic
log-in). Keep the timer short; Off, Undo and the time limit work as for bypass.

What still holds while it is on: no open port (tailnet only, paired tokens), no log-in without a detected crash, never
while someone is logged in, never twice for one crash, never after his "Not now", the password checked with sudo every
time (lockout), never written to the laptop's disk (memory only, as before), the phone's copy usable only while the
phone is unlocked, and the plain CLI (no chat tag) still needs his tap.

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
