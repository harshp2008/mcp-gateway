# Connect window, security audit D5 (2026-12-23 20:00-20:30 IST)

Branch `feat/connect-window` (from `origin/main` = `v0.1.4`, 90c6d8b), worktree `/tmp/mcpgw-connect-wt`.
**Not merged, not tagged, not released, nothing deployed.** Nothing was installed, restarted or changed on the hub
(rk3188-box) or either laptop; the live gateway (8765) was not touched. VERSION still says 0.1.4 (the release prep
bumps it).

## Who ran what

| Machine | Specs | What ran there |
|---|---|---|
| Main laptop (hostname `harsh`) | Intel Core Ultra 7 155H, 22 GiB, Ubuntu 24.04.5 LTS | every edit, every build and test, the sandboxed live CIMD test (port 18775, throwaway home) |

Go `~/.mcp-gateway/go/bin/go` (go1.27.4, `GOTOOLCHAIN=local`; CI uses 1.26.2). Dev tree `/tmp/mcpgw-connect-src/src`
(fresh clone of hoophq/mcpproxy at 5566d29d + the v0.1.4 patch, committed locally as the base, then edited). Patch
regenerated with `git add -N` + `git diff 5566d29d`, then checked on a second fresh clone `/tmp/mcpgw-connect-src/fresh`
(`git apply --check` clean, 114 files, was 110). Patch SHA-256 `3f21a0f18f4aa2e69ea46b294504b6e7a4f4eb834dd1fc5cb98f548a4a86028d`.

## The problem (audit D5)

The hub is reachable through Tailscale Funnel, and with no IdP every `/authorize` raises the owner's popup. A stranger
adds the hub's public URL as a connector in their own Claude account; the popup on Harsh's laptops looks exactly like
his own connection. One wrong Approve gives the stranger the hub and both laptops. A stranger can also keep the one
consent slot (and the 10/hour cap) busy.

## Which paths raise a popup (checked: every `HeldStore.Hold` caller)

| Path | Popup | Reachable without a token? | Gated? |
|---|---|---|---|
| `GET /authorize` -> `cmd/mcpproxyd/consent.go` (oauth-consent) | yes, every call (no auto-approve, no trust shortcut) | **yes (Funnel)** | **yes** |
| `/mcp` session gate + tool approvals (`gateway/http.go` Hold) | yes | no: needs a valid bearer | no |
| `POST /device/ask` (device-pick / device-add, `devices.go`) | yes | no: needs the hub's `client:hub-*` token, tailnet only | no |
| `/token` (code exchange, refresh) | no | yes | no (existing sign-ins keep working) |
| `/register` (DCR), `/.well-known/*` | no | yes | no |

So the gate sits at the very top of `handleAuthorize`: before the client lookup, so a closed window also fetches no
CIMD document and takes no consent slot.

## What was built

- `auth/authserver/connectwindow.go`: `ConnectWindow` (in memory; `Open(1..60 min)`, `Close`, `Status`, `IsOpen`),
  `SetConnectWindow`, the fixed 403 page (nothing echoed; `no-store`, CSP `default-src 'none'`, `DENY` framing),
  refusal accounting: counter + last time, one log line per client id per hour, 20 lines per hour in all (then one
  "not logged" line), more than 30 refusals a minute get a bare 429 with `Retry-After: 60`. Client ids are cleaned
  (control characters dropped, 200 chars) before logging.
- `auth/authserver/authorize.go`: the gate (only when a window is installed and there is no upstream IdP).
- `config/config.go`: `auth_server.connect_window` (*bool, nil = on).
- `cmd/mcpproxyd/connectwindow.go`: `GET`/`POST /approvals/connect-window` (`{"action":"open","minutes":N}` /
  `{"action":"close"}`), bearer = approvals API token (constant-time), refuses requests with Tailscale's Funnel marker;
  `connectWindowFor` decides on/off (no auth server, upstream IdP, or the setting off -> no window, with a reason).
- `cmd/mcpproxyd/main.go`: builds the window, logs on/off at start, registers the two routes before `/approvals/`.
- Hub website Connect page: status, **Open a connect window** / **Close** buttons, refused count; POST `/hub/connect`
  behind the existing guard (tailnet login, same origin, form token).
- CLI `bin/mcp-gateway`: `connect open [--minutes N] | close | status [--json] [--hub NAME | --local]`; target choice:
  the one hub this computer answers popups for (`remote-approvers/<hub>.env` + the unit's `MCPGW_URL`, https only)
  when it is a node or has no public URL, else this computer (the hub over SSH); several hubs need `--hub`. Old
  gateway (404) is named. `doctor` line (ok / warn when off). `connect` steps say "0. First open a connect window".
  Render: `"oauth": {"connect_window": false}` -> `  connect_window: false`; default writes nothing new (the 0.1.2
  byte-for-byte render test still passes unchanged).

## Commits

| Commit | What |
|---|---|
| `2651f00` | the feature: patch, CLI, tests, README / ARCHITECTURE / ROADMAP / MORNING-CHECKLIST, `docs/release-notes/0.1.5.md` (draft) |
| (this) | this record + STATUS.md |

## Test counts (exact)

| Suite | Result |
|---|---|
| Go `go test -race -count=1 -json ./...` (dev tree) | 628 top-level PASS (614 before, +14 new), 886 incl. subtests (872 before), 0 FAIL, 1 SKIP |
| Go gate on the fresh patched clone: `go build`, `go vet`, `go test -race -count=1 ./...` x5 | 5 of 5 runs exit 0, 17 packages ok each, 0 FAIL, 0 DATA RACE |
| New Go tests | authserver 9 (`TestConnectWindow*`: closed refuses with no popup / unknown + CIMD ids too / headers; open allows then expires on the second; close + re-open; length 1..60; refresh x3 and code exchange while closed; re-consent of an approved client needs a window; no window = popup as before; log + rate limits; log cleaning). mcpproxyd 5 (real consent hook: 15 closed attempts hold 0 questions and leave the cap free, then open -> popup -> approve -> code; setting off / on / no auth server / upstream + YAML key; API auth, Funnel refusal, 1..60, close, off = 409; mux routing next to `/approvals/`; hub website button incl. forged and cross-site posts) |
| Cross-builds | `GOOS=linux GOARCH=amd64` and `GOARCH=arm GOARM=7` (`CGO_ENABLED=0`) of `./cmd/mcpproxyd`: both build (ELF x86-64 / ELF 32-bit ARM EABI5) |
| `scripts/release.sh --out ... --src <fresh>` (as CI) | both archives + SHA256SUMS, `sha256sum -c` OK, amd64 `mcpproxyd -version` 0.1.4, `updater.py selftest` ok |
| Python `tests/unit_*.py` | 133 tests, all OK: backends 17, connect_window 11 (new), multidevice 27, proxy 11, remote_approver 9, versioning 38, whoami_wiring 6, windows 14 (1 skipped) |
| `tests/unit_sudo_broker.sh` | 81 PASS, 0 FAIL |
| `tests/live_cimd.py` (real new amd64 binary, sandbox port 18775) | 40/40 PASS, incl. 4 new: closed -> 403 page, no popup, no document fetch, `connect status --json` shows 1 refused, `connect open --minutes 30` through the CLI |

Not run: the Android tests (nothing in the app changed), the other live tests, anything on the box itself (the armv7
binary was built, not executed).

## Bugs met on the way

- The new Python test first read the real `~/.config/systemd/user` (the CLI resolves `~` at call time; the test had
  already restored HOME). Read-only, nothing printed but a hub URL; fixed in the test (HOME stays set until cleanup).
  No CLI change needed.

## Choices made (each with its undo)

1. **Every `/authorize` is gated, also for a client that was approved before.** There is no popup-free `/authorize`
   (no trust shortcut), and a known DCR client id is not a secret, so letting "known" clients through would bring the
   look-alike popup back. Effect: an app that must sign in again (refresh token lost, signing key renewed) needs a
   window. Undo: allow re-consent for DCR client ids that completed a token exchange before (check in
   `handleAuthorize` after the client lookup).
2. **`/register` is not gated.** It raises no popup, and refusing it would make clients fail with a JSON error and no
   hint, while `/authorize` shows the human the page. Undo: call the same gate in `handleRegister`.
3. **The window is in memory only**; a restart closes it (fail closed). Undo: persist `until` to a file.
4. **Window stays open for its full time** (several apps can connect in one window; a stranger who connects inside
   it still needs Approve). Option not taken: close after the first approved sign-in. Undo/option: call `Close` in the
   consent hook after an approval.
5. **The control endpoint lives under `/approvals/`** with the approvals token: it is the path laptops already reach
   the hub on (tailscale serve routes `/approvals`), and whoever holds that token can already approve sign-ins. No new
   port, no new secret. Undo: move the routes in `main.go`.
6. **Gate off when there is no auth server or an upstream IdP** (no owner popup to protect). The setting off logs a
   WARN at start and `doctor` warns.
7. **CLI target rule** (hub over SSH -> itself; laptop -> the hub it answers for). `--local` / `--hub NAME` override.
8. **Closed-page status 403** (not a redirect: the redirect URI is not validated yet, and the human must see the page).

## Deploy notes (needs a release; nothing was done)

- Release as 0.1.5 (VERSION, release notes from the draft, the usual gate, APK attached by `--publish-apk`).
- After the hub updates, the window starts **closed**: before connecting a new app, or reconnecting one that asks to
  sign in again, run `mcp-gateway connect open` (on a laptop that has `approver remote add` for the hub, or on the
  hub over SSH) or press the button on the hub website. Connected chats are not affected.
- A laptop still on 0.1.4 talking to a 0.1.5 hub: `connect open` comes from the laptop's CLI, so the laptop's CLI must
  be 0.1.5 too (the updater does that); until then use the hub website button or SSH.

## Revert

`git revert 2651f00` (and this record's commit) on the branch, or simply do not merge it. After a release: set
`"oauth": {"connect_window": false}` in the hub's `settings.json` and `mcp-gateway restart` (behaves as 0.1.4), or
pin the hub back (`mcp-gateway update pin 0.1.4`).
