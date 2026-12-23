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
- **Bypass approves everything.** With bypass on, every `sudo_run` command runs without the phone, **including
  `/usr/local/sbin/mcpgw-reboot-once` run as a plain command** (only the dedicated reboot action keeps asking), editing
  `/etc/gdm3/custom.conf`, adding users, anything root can do. "Never auto-approved" means "never through the reboot
  action", not "root cannot do it". Keep bypass for short, deliberate windows and turn it off afterwards.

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
| `POST /v1/settings` | Takes `cache_minutes` and/or `chat_grant_hours` (integers; booleans refused). Answers `{"ok": true, "cache_minutes": M, "chat_grant_hours": H}`. Both missing: `{"ok": false, "error": "nothing to set"}`. |
| `GET /v1/info` | New `chat_grants: {"hours": H, "active": N}`. |
| `GET /v1/log` | Entries have `chat` (label or `null`). `how` can now be `"chat"`. |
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
