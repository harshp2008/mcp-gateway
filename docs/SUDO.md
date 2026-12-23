# Sudo through the gateway (Linux)

Gateway shells run with `NoNewPrivileges=yes`, so `sudo` cannot work in them. Root commands go through a separate
user service, the **sudo broker** (`gateway/sudo_broker.py`, unit `mcp-gateway-sudo`), and the owner approves each
one on the phone (Gateway app). Pieces:

| Piece | What it does |
| --- | --- |
| `gateway/sudo_broker.py serve` | Unix socket `~/.mcp-gateway/sudo.sock` (mode 600, peer uid must be the owner) for callers; HTTP on this computer's Tailscale address, port 8768, for the phone only. Runs `sudo -S -k -- /bin/bash -c CMD` with the password on a pipe. |
| `gateway/sudo_mcp.py` | Stdio MCP backend with `sudo_run(command, cwd, timeout)` and `reboot_and_log_in_once`. Talks to the socket only; it can approve nothing. |
| `mcp-gateway-sudo run -- CMD` | The plain CLI client (same socket). |
| Gateway app | Lists pending requests, approves or denies them, pairs, bypass mode, settings, history. |

Security rules, short form (the module docstring of `sudo_broker.py` has the full list): the password is never
written to disk, a log, a command line, the environment or an answer; it is held in memory for the approval window
(`cache_minutes`) and dropped on a wrong password, on `/v1/forget`, on bypass off and on restart. `sudo -k` on every
run. The phone needs a bearer token (only its SHA-256 is stored) and a tailnet address. The `reboot-once` *action*
always asks, even in bypass mode (but see bypass below: that rule covers the action, not the helper run as a command).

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
- **Bypass approves everything.** With bypass on, every `sudo_run` command runs without the phone, **including the
  reboot-and-log-in-once action** (since 2026-12-24, owner's call), editing `/etc/gdm3/custom.conf`, adding users,
  anything root can do. A per-chat grant never covers the reboot action. Keep bypass for short, deliberate windows and turn it off afterwards. Since
  broker 0.1.1 it also turns itself off after `bypass_hours` (default 2 h), see below.

## Reboot under bypass, and the login keyring (2026-12-24)

- **Bypass covers reboot-once.** With bypass on, `reboot_and_log_in_once` runs with no phone tap and is logged as
  `[reboot and log in once]` with `"how": "bypass"`. A per-chat grant still never covers it.
  Undo: revert commit "bypass covers reboot-once" (one `if` in `Broker._auto`).
- **The login keyring unlocks itself after the one-time auto-login.** GDM's auto-login has no password, so
  `pam_gnome_keyring` cannot unlock the "login" keyring and GNOME shows its unlock prompts (seen on Main laptop,
  2026-12-24 01:42 IST: `gkr-pam: no password is available for user`). Now, whenever the broker receives the
  password (the phone re-sends it after a restart, an approval carries it, or bypass is confirmed) and the login
  keyring reports `Locked=true`, the broker unlocks it through gnome-keyring's own D-Bus method
  `UnlockWithMasterPassword` over a `plain` secret session on your session bus, and logs
  `[login keyring unlocked after auto-login]` (`"how": "keyring"`).
- **Security trade-off.** The password goes only into `gnome-keyring-daemon` (your own process, over the session bus
  that only your user can open), the same thing a normal password login does through PAM. It never goes on a command
  line, into a file or into the log. A process running as you could already ask the keyring for secrets once it is
  unlocked, and the broker's same-user limit above still applies. What changes: the keyring is unlocked a few seconds
  after the phone sends the password, instead of when you type it.
- **Off switch:** `"unlock_keyring": false` in `~/.mcp-gateway/sudo-broker.json`, then restart the broker.
- **Not ours:** the `faulty module: pam_howdy.so` lines in the journal come from the Howdy face-unlock install in
  `/etc/pam.d/common-auth` (line 2) and `/etc/pam.d/sudo`; the `.so` it names is missing, PAM skips it. Left as is
  (editing common-auth risks a lock-out; it is harmless noise).

## Bypass time limit (broker 0.1.1, app 0.4.1)

The owner agreed (2026-12-23): bypass must not stay on by accident. It now turns itself off.

- **Length:** `bypass_hours`, default **2**, allowed **0.5 to 24** (no "forever" value; 0, negative, over 24,
  booleans and strings are refused). Set it with `POST /v1/settings {"bypass_hours": 4}`; the app offers 30 min,
  1 h, 2 h, 4 h, 8 h and 24 h next to the approval window.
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
  turned on + the new length; if that is already past, it turns off at once). A longer length never extends it: turn
  bypass off and on again for that.
- **State files from before 0.1.1** (`bypass_on: true` and no `bypass_until`): the broker cannot know when bypass was
  turned on, so the end becomes **load time + `bypass_hours`** (2 h by default), persisted, and logged as
  `[bypass time limit added: turns off in 2 h]` (`"how": "timer"`). So after `self-update`, a bypass that was
  already on stays on for at most `bypass_hours` more.
- **Unchanged (at 0.1.1):** reboot-once was never auto-approved (bypass covers it since 2026-12-24), per-chat grants work as before, the password is never stored,
  confirm still needs the 25 s countdown and the password.
- **API:** `GET /v1/info` has `bypass.until` (Unix seconds while on, `null` while off) and top-level `bypass_hours`.
  The confirm answer is `{"ok": true, "until": T}`. `POST /v1/settings` answers also carry `bypass_hours` and
  `bypass_until`. An older app ignores the new fields; the app hides the length chooser and the end time against an
  older broker that lacks them.
- **Tests:** `MCPGW_SUDO_TEST_BYPASS_SECONDS` replaces the length with seconds, honored only together with
  `MCPGW_SUDO_TEST_OWNER_OK=1` (tests/unit_sudo_broker.sh section 8).
- **Same-user limit still applies:** a process running as you can edit `sudo-broker.json` (for example push
  `bypass_until` out) and restart the broker. The limit protects against forgetting bypass, not against code that
  already runs as you.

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
  computer: later requests with the same tag run without asking until the grant ends. The approve answer can opt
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
| `GET /v1/pending` | Each request has `chat` (label, or `null` when the request has no tag) and `grant_hours` (hours a yes allows this chat for; 0 when no grant would be made: no tag, `reboot-once`, or per-chat approval off). The raw tag is never sent. |
| `POST /v1/answer` | Body may carry `"grant": false` to approve once only (default: grant when the request has a tag). A successful approval that made a grant answers `{"ok": true, "chat_grant": {"id", "chat", "expires"}}`. |
| `GET /v1/grants` | `{"grants": [{"id", "chat", "created", "expires"}], "hours": 12}`: live grants only. Times are Unix seconds. |
| `POST /v1/grants/revoke` | `{"id": "<grant id>"}` revokes one (`{"ok": false, "error": "not_found"}` if unknown); `{"all": true}` revokes all. Answers `{"ok": true, "revoked": N}`. |
| `POST /v1/settings` | Takes `cache_minutes` and/or `chat_grant_hours` (integers; booleans refused), and since 0.1.1 `bypass_hours` (number 0.5..24). Answers `{"ok": true, "cache_minutes": M, "chat_grant_hours": H, "bypass_hours": B, "bypass_until": T or null}`. All missing: `{"ok": false, "error": "nothing to set"}`. |
| `GET /v1/info` | New `chat_grants: {"hours": H, "active": N}`. |
| `GET /v1/log` | Entries have `chat` (label or `null`). `how` can now be `"chat"`, and since 0.1.1 `"timer"` (bypass time limit). |
| `POST /v1/forget` | Also revokes every grant. |

Suggested app wording: on a request with `grant_hours > 0`, show the chat label and "Approving also lets this chat run
sudo for 12 h without asking", with an "Approve once" option that sends `"grant": false`. A screen listing
`/v1/grants` with a revoke button per chat and "Revoke all".

### The limit

The tag stops one chat from riding on another chat's approval. It does **not** stop a process running as the owner's
user on the laptop (a chat's own shell included, see "What it does NOT protect against" above): such a process can
talk to the broker socket directly, read the user's files, and replace the broker or the gateway's files, then wait
for the next approval. It cannot learn a live chat's tag from anything the broker or the gateway stores (only hashes
are kept). Same-user code is out of scope for the broker, as it always was.
