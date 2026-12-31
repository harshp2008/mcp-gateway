# Architecture

## Repository layout

| Path | What is in it |
|---|---|
| `bin/mcp-gateway` | The CLI's entry point: loads `gateway/mcpgw_commands/`, runs `setup`, `app`, help and the command table. |
| `gateway/mcpgw_commands/` | The CLI's commands, one module per area (table below). Installed to `~/.mcp-gateway/mcpgw_commands/`. |
| `gateway/*.py` | Services and helpers installed beside the CLI: `approver`, `updater` + `platform_adapter`, `devwatch` + `devwatch_proxy`, `app_install` + `apksig`, `easysetup` + `tui`, `sudo_broker` + `sudo_mcp` + `crash_login` + `permission_hook` (Claude Code prompts, docs/PERMISSIONS.md), `ts_hubkey` (the hub's optional Tailscale key, a root service, docs/TAILSCALE_HUB_KEY.md), `appversion`, `patch_open_terminal`. |
| `patches/mcpproxy.patch` | The Go gateway, as a patch on upstream `hoophq/mcpproxy`. |
| `templates/` | systemd user units. |
| `scripts/` | `release.sh`, `build_tsbridge.sh`, `android-key.py`; `linux/reboot-once/` (root helpers), `linux/watchdog/`. |
| `android/` | The phone app ([its README](../android/README.md)). |
| `extension/` | The browser extension. |
| `tests/` | `unit_*` (offline), `live_*` (throwaway instances and containers), `fresh_setup/` (two containers, end to end). |
| `install.sh`, `install.ps1` | The installers. |

The CLI modules:

| Module | Commands and helpers |
|---|---|
| `base` | paths, `settings.json`, tokens, small helpers, the error and usage messages |
| `helptext` | every command's help text (`mcp-gateway help ...`, `--help`, `docs/CLI.md`) |
| `render` | settings to `config.yaml` + `gateway.env` |
| `services` | systemd and Windows Scheduled Tasks, restart and health |
| `backends`, `access` | `backend`; `name`, `url`, `client`, `trust`, `ext` |
| `desktop` | `desktop`: Claude Desktop and Claude Code |
| `tailnet`, `connect`, `pairing`, `devices` | `funnel`/tailnet; `connect`; `pair`, `join`, `role`; `devices` |
| `lifecycle`, `versions`, `doctor` | `uninstall`, `status`; `update`, `version`; `doctor` |
| `qr`, `trace`, `whoami`, `activity`, `remote_approver` | QR encoder; `debug trace`; `device_whoami`; `devwatch`; `approver` |

`bin/mcp-gateway` re-exports every name of these modules, so `easysetup.py` and the tests use it as one module. The
modules are not in the updater's list of managed files: an installed release keeps them inside its version folder and
the CLI finds them through its own real path, so rolling back to a release without them still works.

## Pieces

```
Claude.ai / Gemini ──HTTPS──► Tailscale Funnel :443 (only /mcp, /token, /register, /authorize, /.well-known, icons)
                                   │
Claude Desktop / Code ─────────────┼──► mcpproxyd 127.0.0.1:8765  (patched hoophq/mcpproxy)
                                   │       ├─ OAuth server (DCR + CIMD, consent hook) and static tokens
                                   │       ├─ checks: session gate → policy → command guard (dcg) → approvals → label
                                   │       └─ backends: stdio MCP servers (terminal, figcraft, …) and remote devices
                                   │
                      approver.py (user service) polls /approvals/ and shows zenity popups
```

- `install.sh`: builds `mcpproxyd` from upstream at `UPSTREAM_COMMIT` + `patches/mcpproxy.patch` into `~/.mcp-gateway/bin`, version-stamped from `VERSION` (a release archive ships it prebuilt). Installs the updater (`gateway/updater.py`, `gateway/platform_adapter.py`, `templates/mcp-gateway-updater.service`), the CLI, the approver, and **three** systemd user units (`mcp-gateway`, `mcp-gateway-approver`, `mcp-gateway-updater` from `templates/`). Before changing anything it backs up all state, and it restores that backup if any step fails.
- `bin/mcp-gateway` + `gateway/mcpgw_commands/` (Python, no dependencies): owns `settings.json`. `render` turns it into `config.yaml` + `gateway.env`. Every screen (`connect`, `funnel`, `pair`, `join`, `doctor`) lives there, as does the QR encoder.
- `gateway/approver.py`: the popups. "Approve & trust" writes the request's subject to `trusted.json`.
- State in `~/.mcp-gateway`: `settings.json` (+`.bak`), `gateway.env` (+`.bak`, secrets, mode 600), `config.yaml` (generated), `trusted.json`, `oauth-clients.json`, `oauth-refresh.json` (hashes only), `oauth-signing-key.pem`, `backend-status.json`, `catalogs/`, `sessions/`, `pairing/`.

## The patch (`patches/mcpproxy.patch`, 114 files)

| Area | Files | What the patch adds |
|---|---|---|
| Backend isolation | `gateway/gateway.go`, `gateway/conn.go`, `gateway/health.go`, `backend/*.go` | Backends start in parallel, each with a timeout. A failing backend is marked down instead of failing the session. One prober per down local backend (backoff 5 s to 5 min); computers have a heartbeat instead (below). `gateway_status` is answered locally. A dying child's last stderr line is kept. |
| Backend folder | `config/config.go`, `backend/launch*.go`, `backend/stdio.go` | A backend's `cwd` is set on the process by a launcher (this same binary, run as `mcp-gateway-launch`) that starts the server as its child and stays, so the server and its parent are both in that folder. Without `cwd` the server is started as before. |
| Backend restart | `gateway/restart.go`, `cmd/mcpproxyd/admin.go` | `POST /admin/backends/{name}/restart` (loopback only, no proxy headers, approvals token): re-reads the config and replaces that one backend in every session, which gets `tools/list_changed`. Upstream has no reload. |
| Health probe | `gateway/probetool.go`, `gateway/health.go` | A backend's `probe` tool is called by the health check and on an interval; an error marks it DOWN with that text. |
| Owner notices | `cmd/mcpproxyd/health.go`, `cmd/mcpproxyd/heartbeat.go` | `notify-send` on down/recovered. Approver heartbeat: a missing approver fails gated calls at once. |
| Power loss | `internal/atomicfile`, `auth/authserver/{keys,store}.go`, `cmd/mcpproxyd/check.go`, `config/config.go` | Atomic writes. Damaged files set aside as `.corrupt-<time>`. Refresh tokens persisted. `-check` / `-probe` for `doctor`. `-env-file`. |
| OAuth | `auth/authserver/{authorize,cimd,consent,server,token}.go`, `cmd/mcpproxyd/consent.go` | No IdP: every `/authorize` waits for the owner's popup. CIMD (URL client ids, allowlisted hosts, SSRF-safe fetch, cache). `iss` in responses. DCR pruning. CIMD subjects are per sign-in (`oauth:<url>#<id>`). |
| Refresh reuse window | `auth/authserver/{store,token}.go` | A rotated refresh token stays good until a successor is used (at most 7 days and 5 exchanges), for clients that repeat a renewal or lose the answer. A request that does not match the grant changes nothing. Exchanges and refusals are logged without tokens (refusals capped at 20 a minute). |
| Connect window | `auth/authserver/connectwindow.go`, `cmd/mcpproxyd/connectwindow.go`, `cmd/mcpproxyd/hubweb.go`, `config/config.go` | Audit D5 (0.1.5). `/authorize` goes on to the popup only while the owner opened a window (in memory, 1-60 min, default 10; a restart closes it); otherwise a fixed 403 page, before any client lookup or CIMD fetch. The page reloads its own request for 10 minutes, so opening a window carries the sign-in on. On a hub with the website and a `ts.net` issuer, the owner's tailnet device signing in to a known app (callback host list in `connectwindow.go`) skips the window; Funnel requests never do. Refusals counted, logged once per client per hour (20 lines/hour cap), 429 past 30/min. `GET`/`POST /approvals/connect-window` (approvals token; refuses Funnel requests) for `mcp-gateway connect open\|close\|status`; a button on the hub website's Connect page. `/token` (code exchange, refresh), `/register` and authenticated MCP requests are not gated. `auth_server.connect_window: false` turns it off. |
| Checks | `checks/{sessiongate,cmdguard,label,approval,checks}.go` | Session gate (popup per new session unless trusted; never trusts a bare CIMD id). dcg on terminal tools. `[RUNS ON: <machine>]` label. |
| Roles | `cmd/mcpproxyd/pairing.go`, `backend/remote.go`, `gateway/http.go`, `auth/inbound/*.go` | Hub pairing endpoints. Device backends with health URL and cached catalogs. Remote sessions closed with DELETE. |
| Remote approver | `cmd/mcpproxyd/remotetrust.go` | `POST /approvals/{id}/trust`: an approver on another computer (a headless hub approved from the owner's PC) records "Approve & trust" for the subject of ONE pending OAuth-consent or session question, with the local approver's rules (approvals token; session questions only for `client:` subjects; never a bare CIMD id; torn trust file set aside, fail closed). |
| Hub website | `cmd/mcpproxyd/hubweb.go`, `cmd/mcpproxyd/hubweb/*`, `cmd/mcpproxyd/qr.go`, `gateway/devweb.go`, `gateway/devprefs.go` | `/hub` on the tailnet-only port: home, add a device (one-time codes + QR), connect apps, approvals, chats, settings. Answers only requests from `tailscale serve` with a `Tailscale-User-Login`, no Funnel marker, on its own host; POSTs need the same Origin (or `Sec-Fetch-Site: same-origin`) and a login-bound form token. Owner's default computer and mode in `hub-prefs.json`. |
| Probe | `gateway/devprobe.go` | `devices_probe`: one fixed read-only question (hostname / exists / stat / list / head) to every allowed computer, only through `read_file` / `list_files`. |
| Versions | `gateway/version.go`, `cmd/mcpproxyd/version.go`, `gateway/health.go`, `cmd/mcpproxyd/pairing.go` | `gateway.Version` / `Protocol` / `MinProtocol` (set with `-ldflags -X`). `/healthz` carries `X-Mcpgw-Version` / `X-Mcpgw-Protocol`; the hub's device probe records them and keeps a device it cannot serve down with "update needed" (calls get that sentence; pairing answers 426). `GET /version` (loopback: version, protocol, tool calls in flight, devices' versions, pin), `POST /device/version` (hub: a device reports, gets the hub's version and pin, or 426). Website Home shows versions. |
| Misc | `cmd/mcpproxyd/icon.go`, `mcp/mcp.go`, `cmd/mcpproxyd/main.go` | Icon. Wiring. |

### Regenerating the patch

The dev copy of the patched source is `.work/src` (git-ignored, a clone of upstream at `UPSTREAM_COMMIT` with the patch applied):

```bash
cd .work/src
git add -N .                     # include new files in the diff
git diff > /tmp/<scratch>/mcpproxy.patch && cp /tmp/<scratch>/mcpproxy.patch ../../patches/mcpproxy.patch
```

Check it applies to a fresh clone:

```bash
git clone https://github.com/hoophq/mcpproxy src && cd src
git checkout 5566d29d02165158a57164ff8c3c23dd895355cc
git apply --check ../patches/mcpproxy.patch && git apply ../patches/mcpproxy.patch
go build ./cmd/mcpproxyd && go test -race ./...
```

## Versions and updates

```
 GitHub Release vX.Y.Z (archives + SHA256SUMS)  <- source of truth, HTTPS, SHA-256
        ^ check / download (each computer itself)
 updater.py run (user service mcp-gateway-updater, one per computer)
   |- platform_adapter.py   Linux: systemd, /proc/net/route, symlink swap, exec;  Windows/macOS/Android: stubs
   |- GET 127.0.0.1:8765/version      own gateway: version, tool calls in flight (idle wait), devices (hub)
   `- POST <hub>:8766/device/version  device -> hub: my version; answer: hub version, pin, or 426 update needed
 ~/.mcp-gateway/current -> versions/<v>-<time>/   bin/*, *.py, VERSION are links through `current`
```

- `VERSION` is the only place the version is written; `install.sh` / `scripts/release.sh` stamp it in.
- The rule, triggers, safety steps and trust model: [UPDATES.md](UPDATES.md).

## Roles and pairing

One binary for every role; the role is configuration (`settings.json` → `config.yaml`).

- **standalone**: local backends only.
- **node**: standalone plus `tailscale serve` on port 8766 (tailnet only, never Funnel) for `/mcp` and `/healthz`. It trusts `client:hub-<hub>` (the hub's token).
- **hub**: a `pairing:` block, plus one `kind: device` backend per device (streamable HTTP to the node's tailnet URL, bearer token from `gateway.env`, `health_url`). Device tools are prefixed `<device>_…` and keep the device's own `[RUNS ON: …]` label. A device that is down keeps its tools listed (from `catalogs/<device>.json`) and answers "Device X is offline (last seen …)".

A hub also serves `/approvals` on its tailnet port (never Funnel), so a hub without a desktop can be approved from the owner's PC: `mcp-gateway approver export --remote` on the hub prints one line (tailnet URL + approvals token) that `mcp-gateway approver remote add` on the PC reads from stdin; it installs a second approver service there (`MCPGW_REMOTE=1`, `MCPGW_URL=<hub>:8766`). In remote mode `approver.py` takes its token only from the environment, never writes the PC's own trust list, and records trust on the hub (`POST /approvals/<id>/trust`, before approving). When that PC is off or logged out, the hub's heartbeat expires (20 s) and every request that needs a click is refused at once.

Pairing (`mcp-gateway pair` on the hub, `mcp-gateway join URL CODE` on the device):

1. The hub makes an 8-character code (no 0/O/1/I/L), valid 10 minutes, single use. It stores only the code's SHA-256. After 5 wrong codes in 10 minutes, every open code is burned and pairing is locked for 10 minutes.
2. The device creates a static token `hub-<hub>`, trusts `client:hub-<hub>` (running `join` is the owner's consent), and sends the code plus its URL and token to the hub's `/pair`.
3. The hub tests the device back (health URL and an authenticated MCP initialize) before it spends the code. Then it adds the device backend, keeps the token only in `gateway.env`, and restarts. Clients re-initialize by themselves.
4. If anything fails, the device removes the client and the trust again.

## When a computer counts as offline (hub)

- **Only heartbeats decide** (`/healthz` of the computer). A call that fails or times out is an error of that call.
  The one immediate "down" is a wire protocol the hub cannot serve.
- A computer that is offline, or cannot be dialled, is retried by the call for a short time; the error then says it was
  unreachable and whether the call may have run. A call that was already sent is never sent twice (except when the
  computer answers that it does not know the session, so nothing ran).
- Running calls survive missed heartbeats. They are given up when the computer stayed down for `device_lost_after`.
- Before its first use in a hub run (and after it restarted), a computer is asked its protocol.

Optional top-level keys in the hub's `settings.json` (then `mcp-gateway restart`). Durations are written like `5s`,
`1m`, `15m`; a value that cannot be read is ignored with a warning.

| Key | Default | Meaning |
|---|---|---|
| `device_probe_interval` | `5s` | time between heartbeats, online or offline |
| `device_probe_timeout` | `4s` | longest wait for one heartbeat |
| `device_down_after` | `3` | heartbeats missed in a row before "offline" (with the defaults: after 10 to 19 s) |
| `device_retry_for` | `15s` | how long a call keeps trying to reach the computer |
| `device_lost_after` | `1m` | how long a computer must stay offline before calls running on it are given up |
| `call_timeout` | `15m` | longest the hub waits for one call, approval included; under `6m` it is raised to `6m` (tools wait up to 300 s) |

## Trust model in one paragraph

Every caller has a subject: `client:<name>` (static token), `oauth:<client_id>` (DCR: one registration = one app on one account), or `oauth:<url>#<id>` (CIMD: one sign-in; the URL is shared by every account of that app). `/authorize` always needs the owner's consent popup. Each new MCP session then needs the session popup, unless its subject is in `trusted.json`. A bare `oauth:https://…` subject is never trusted. dcg and per-tool approvals apply to everyone, trusted or not.

## Several computers (multi-device)

Off unless 2+ devices are paired to a hub (`multidevice.enabled` overrides). Off = exactly the behaviour above.

```
 claude.ai / Gemini / Desktop (cloud)         Claude Desktop / Code on Laptop 2
        │  (no device info: Anthropic's cloud calls the hub)      │ local stdio
        ▼                                                         ▼
 hub mcpproxyd  /mcp  /mcp/d/<id>  /mcp/all          mcp-gateway whoami-server (device_whoami)
   │ session gate (popup) ── first, always                        │ POST /device/report {kind:whoami, code}
   │ device scope per Mcp-Session-Id ◄────────────────────────────┘ (tailnet, Laptop 2's own pairing token)
   │   ├ URL / X-Device  ├ else: refused at once + session code (sticky = suggestion only; watchdog never chooses)
   │   └ picker: POST /device/ask ──► each online device's /device/ask ──► its approver popup
   │                                   "Use THIS computer?"  (first Accept wins, others close)
   ▼                                              ▲
 device backends (laptop-1, laptop-2) + hub's own │ POST /device/report {kind:hint|proxy, score, signals, os}
   result + "Ran on X. Allowed in this chat: …"   │   devwatch (in each approver service), optional proxy
```

| Piece | Where | What |
|---|---|---|
| Registry | `gateway/devices.go` (`newMultiDevice`) | Paired device backends + the hub itself (when it has its own backends). Id = backend name, label = `devices.<id>.label` (`mcp-gateway devices rename`). Online = device health (`/healthz` probe). |
| One tool list | `conn.fanoutToolsList` → `unifiedTools` | Each device's own tool names, merged; descriptions say "[RUNS ON: the computer chosen for this chat, one of: …]"; every tool gets an optional `device` enum. Stable per registry (the rug-pull check fingerprints it). A device's own `gateway_status` is `device_gateway_status`. |
| Routing | `handleC2S` → `gateOnly` → `md.route` → `dispatch` | Session gate first. Then: explicit `device` (must be allowed), else current, else the only allowed one, else refuse (several, none current) or choose (none yet). The `device` argument is removed before the call reaches the device. |
| Scope store | `gateway/devscope.go` | `device-scopes.json`: key = SHA-256 of the session id, identity hash, allowed, current, cap (URL/header), how it was chosen, initialize params. Atomic writes, `.corrupt-<time>` on damage, idle expiry 336 h / 14 days (12 h before 0.1.4; `MD_DEFAULTS["scope_idle_hours"]` in `bin/mcp-gateway`). `device-sticky.json`: last device per sign-in (hash), 4 h. |
| Resume | `resumeSession` | After a hub restart a known session id with a matching identity is re-created (the client's own initialize, then tools/list through the full pipeline, so the session gate applies again for an untrusted caller). Killed sessions drop their scope first. |
| Picker | `md.pick` / `runPick` | One run per chat; asks every eligible (online, in cap) device in parallel through the daemon's `DeviceAsker`; first accept binds; timeout = nothing runs (fail closed); 15 s cool-down; a `device_whoami` report or `devices_use` ends the wait. |
| Popup transport | `cmd/mcpproxyd/devices.go` | Hub → device `POST /device/ask` with the hub's credential on that device (subject must be `client:hub-*`); the device parks a `device-pick`/`device-add` item in its own approval store (heartbeat-wrapped: no popup service = "unavailable" at once). A cancelled ask (another device won) removes the item; the approver closes that popup. |
| Session code | `md.newCode` / `DeviceReport` | 6 digits, single use, refusal code 900 s / 15 min (`code_seconds`), init code 12 h (`init_code_hours`, kept in `device-codes.json` as HMAC-SHA256 under `session-code.key`, both mode 600; a code stored by an older hub is still accepted until it expires), bound to one chat, refused if the chat already has another device, never logged. |
| Reports | `POST /device/report` | Device identified by constant-time match of its bearer token against the hub's stored device tokens (the token it handed over at join), or the hub's local token for the hub itself. Body has a fixed schema (`DisallowUnknownFields`): kind, code, score, signals, os, device. |
| Watchdog | `gateway/devwatch.py` (run by `approver.py`) | Linux: `ss` sockets of browser/Claude Desktop processes to the AI hosts (TCP byte deltas, connected UDP for QUIC), GNOME Mutter idle time (logind fallback), gateway host seen. Score 0..1. Windows/macOS: `UnsupportedWatch` (reports nothing). |
| Proxy (optional) | `gateway/devwatch_proxy.py` | See its header and README. Off by default. |
| "Ran on" / names in popups | `md.ranOn` + `withRanOn`, `HeldCall.Device`, `approver.py` | Every device result STARTS with "Ran on …" (and `structuredContent.ran_on` when the tool has no output schema); every approval item carries the computer's name, which the approver puts in the title and the text. |
| Default and mode | `md.choose`, `md.route`, `gateway/devprefs.go` | A chat with no computer gets one instant answer with its session code (also in the initialize instructions); its next call runs on the owner's default computer (a setting, never "last used"). Relaxed: moving between enrolled computers needs no popup; strict: a popup, shown only after `popup_delay` (20 s) so device_whoami can answer first. Website removals (`Denied`) hold in both modes. |
| Trace | `gateway/trace.go`, `mcp-gateway debug trace` | Flag file with an expiry (24 h); one JSON line per request; hashed ids, header names, allowlisted values (User-Agent, X-Device). |
| Windows node | `install.ps1`, `WindowsTasks`, `WindowsPopup`, `win-setup` | Written, not tested on Windows. Same binary (cross-compiles), Scheduled Tasks at logon. |

The scope is a seatbelt: it stops honest mistakes (the AI guessing the wrong laptop), not an attacker who can already use the hub.

## Tests

None of these touch the live gateway, its files, or Tailscale:

- Go unit tests: apply `patches/mcpproxy.patch` to upstream `5566d29` and run `go test -race ./...` (above).
- `tests/live_resilience.py`: crashes, restarts, damaged files, popup service down (real binary, port 18765, throwaway home).
- `tests/live_pairing.py`: hub and node side by side (ports 18765/18766).
- `tests/live_install.py`: installer fresh install, upgrade in place (keeps trust/OAuth/signing key), forced failures roll back.
- `tests/live_cimd.py`: CIMD and DCR end to end with a local HTTPS stand-in for claude.ai (port 18775).
- `tests/live_multidevice.py`: a real hub and two real devices side by side (ports 18785–18787), paired with `pair`/`join`, in strict mode.
- `tests/live_hubweb.py`: a headless hub and three devices (ports 18795–18798): default computer, relaxed/strict mode, `devices_probe`, website through a stand-in for `tailscale serve` (`--serve` keeps port 18799 running).
- `tests/unit_multidevice.py`, `tests/unit_proxy.py`, `tests/unit_windows.py`: activity hint scoring, proxy against local fake HTTPS servers, Windows installer text and generated scripts.
- `tests/unit_remote_approver.py`: remote approver mode against a fake hub, 32-bit ARM/prebuilt installer path, hub-only tailnet paths.
- `tests/live_backends.py` and `tests/unit_backends.py`: `cwd`, `backend restart` under open chats, failing `probe` and recovery, gortex preset.
- `tests/unit_versioning.py` and `tests/live_versioning.py`: update rule, HTTPS-only, `SHA256SUMS`, archive checks, switch/rollback, hub+2 devices against a local fake release server (ports 18820–18823).
- `tests/unit_setup.py` and `tests/unit_bootstrap.py`: `mcp-gateway setup` (including fresh-laptop Tailscale checks), pty menu, hub discovery, one-line installer against a local fake GitHub.
- `tests/unit_helper_update.py` and `tests/unit_cli_help.py`: `mcp-gateway update helper`, `update status` helpers section, CLI help/version/suggestions/trailing-flag handling.
- `tests/unit_hardening.py`: the 30 Dec sudo broker hardening (full paths, grants for later requests only, reserved request starts, the counted lockout, the gateway-only chat tag, crash lines from systemd or gnome-shell) and the root-owned mode's import and file checks. `tests/root_broker/run.sh`: the root-owned broker with the real installer and `sudo` in a throwaway container (needs Docker).
- `tests/unit_permission_hook.py`: Claude Code permission prompts through a real scratch broker (allow, deny, timeout, broker down, two at once, laptop answers, refusals).
- `tests/unit_sudo_broker.sh` and `tests/unit_lengths_undo.py`: sudo broker against a fake `sudo`, bypass limits, per-chat grants, two phones, custom lengths, undo/redo, "log back in without asking".
- `android/`: `./gradlew testDebugUnitTest` (unit and Robolectric Compose UI tests) and `./gradlew lintDebug`.
- `tests/unit_reboot_once_login.sh` and `tests/live_reboot_once_install.sh`: login-keyring PAM module, waiter, gate, installer and `--remove` in a throwaway container (needs Docker).
- `tests/live_login_screens.sh`: SDDM, LightDM and greetd with Ubuntu 24.04 real packages, PAM files and sudo in a throwaway container (needs Docker).
- `tests/unit_login_backend.py`, `tests/unit_reboot_block.py`, `tests/unit_crash_login.py`, `tests/unit_setup_reboot.py`: login backends (GDM, SDDM, LightDM, greetd, KWallet; Windows and macOS stubs), helper block, crash log-in flow and "without asking", `mcp-gateway setup reboot`.
- `tests/qr_selftest.py`: built-in QR encoder (needs OpenCV).
- `tests/helpers.py`: the PASS/FAIL line and the sandbox removal the test scripts share.
- `tests/unit_apksig.py`, `tests/unit_app_install.py`, `tests/unit_appversion.py`: who signed an APK and the signer pin; `mcp-gateway app` against a fake adb and release server; the one version number of gateway and app.
- `tests/unit_connect_window.py`: the connect window's CLI side.
- `tests/live_migration.py`: upgrade from an older release with several computers. `tests/live_gortex_real.py`: the gortex preset with the real gortex (needs its daemon). `tests/live_signin.py`: the sign-in popup and token renewal end to end.
- `tests/fresh_setup/`: a fresh hub and a laptop that joins it, in two containers ([its README](../tests/fresh_setup/README.md)).
- `tests/live_oauth.py`: OAuth + consent against an already running *test* gateway (`MCPGW_TEST_URL`, `MCPGW_HOME`); never point it at the live one.
