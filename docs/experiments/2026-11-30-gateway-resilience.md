# Experiment: gateway resilience, setup, roles, CIMD (CC-gateway-resilience)

## FINAL REPORT (2026-11-30, 22:55 IST). Status: COMPLETE, nothing left to resume. Not pushed.

**1. What was built** (all on `main`, revert point `4ef1d1c`)
| Section | Commit | In plain words |
|---|---|---|
| A. Backend isolation | 3691214 | One crashed MCP server no longer takes the others down. `gateway_status` says what broke. Retries by itself. Desktop notice. |
| B. Power loss / reboot | 71d2a4b | Services restart forever and start at boot. Damaged files repaired or set aside. Sign-ins survive restarts. `mcp-gateway doctor`. |
| D. Setup and pairing | 2cc8650 | One correct URL (port 443). `connect` with one PASTE THIS per app, QR. `pair`/`join`. Installer rewrite with backup + rollback. |
| C. Hub and device roles | c2c7e92 | A hub keeps an off device's tools listed and says "device offline". Ends device sessions properly. |
| H. CIMD | a9e7c69 | "Use Claude's published identity" support next to DCR. Stale DCR clients pruned after 30 days. |
| Resume run | 9bbd2ae, de8b5fa, d5fad7d, 69a46db, b094bba, fa19a80, 7561693 | Test counts; CIMD end-to-end test; per-sign-in CIMD trust; fresh-clone check; README + ARCHITECTURE; self-review; live upgrade + installer fix. |

**2. Test counts**
- Go, before (baseline, no race): 410 pass / 7 fail top-level, 254 pass / 2 fail subtests.
- Go, after, `-race`, fresh clone + patch: **457 pass / 0 fail / 0 skipped** top-level, 256 subtests pass, 16 packages (+10 with no tests). No flaky run (`TestConcurrentPumpsKeepDropOldestOrder` passed first time).
- Live suites (real binary, sandbox homes): resilience 28/28, pairing 27/27, install 18/18, CIMD 36/36, QR 5/5.

**3. CIMD.** End to end with the real binary and a local HTTPS stand-in for claude.ai: discovery, authorize, consent popup, token, MCP call, refresh, and every refusal (wrong redirect, host not allowlisted, private address, >64 KiB, client_id mismatch, redirect). DCR is unchanged in the same run. **Trust decision taken (safe default):** a CIMD sign-in is trusted on its own (`oauth:<url>#<id>`), never the shared Claude.ai id. Not tested against real Claude.ai.

**4. Fresh clone and live upgrade.** The patch applies cleanly to upstream 5566d29, builds, and all tests pass. Live upgraded at 22:48 with one restart. Trust, OAuth clients, signing key and secrets are byte-identical. Public /mcp gives 401 without a token. `echo ok` ran through your real Claude connector. `doctor`: ALL GOOD (20 ok lines, see R7). **You do not need to reconnect anything.**

**5. Could NOT do or test:** real Claude.ai with CIMD (only a local stand-in); a real second machine (hub + node ran side by side on loopback); Funnel on 443 with a new client signing in (the existing Funnel was checked, but no new OAuth sign-in, because that needs your click); `gateway_status` via a real client (this session's tool list predates the upgrade); `mcp-gateway desktop` and `funnel` (they change the real Claude Desktop config and Tailscale).

**6. Limits by design:** a standalone laptop that is off cannot answer; a hub cannot run anything on an off device; every new client needs your click; a hub is one more always-on machine; apps may cache tool lists per chat.

**7. Commands.** Standalone: already live; `mcp-gateway connect`, `mcp-gateway doctor`. Hub + device: on the always-on computer `./install.sh --role hub`, then `mcp-gateway pair`; on the device `./install.sh --role node --hub <URL> --code <CODE>`. Roll back the live gateway: the commands in R7 (backup `~/gw-backup-20261130-2246/`). Roll back the repo: `git reset --hard 4ef1d1c`.

**8. Decisions for you**
- *CIMD trust scope.* Example: you connect Claude.ai with "Use Claude's published identity" and click "Approve & trust". Today that trusts only that sign-in. If a stranger's Claude.ai account also gets past a consent popup (say you click Approve by mistake), it still gets the session popup. The alternative, trusting the app id, would let it skip that. Kept per sign-in. Change only if you want one click to cover all your own Claude devices.
- *Which OAuth option `connect` recommends first.* Today it says "Use Claude's published identity" (CIMD), with "Register automatically" as the fallback line. Example: if real Claude.ai's identity document has a field the gateway refuses, your first Connect fails and you have to redo it with the fallback. To recommend DCR first until CIMD is proven, set `"oauth_client_mode": "dcr"` in settings.json.
- *figcraft.* The upgrade re-added it; it has been removed again from your settings. The running process keeps it (optional, silent, no tools) until the next restart. Run `mcp-gateway restart` when convenient, or keep it with `mcp-gateway backend add figcraft`.
- *Old `:10000` Funnel mapping.* Still on (a connector may use it). Example: if your Claude.ai or Gemini connector URL ends in `:10000/mcp`, the OAuth resource check can fail. Move it to the 443 URL that `mcp-gateway connect` shows, then turn off 10000.
- *Pushing.* 13 commits on `main` since 4ef1d1c, unpushed. Your tailnet host name is in the history of commits 3691214 and 2cc8650 (removed from the files since). Squash before pushing if you want it gone.
- *MCP protocol 2026-07-28 refusals.* Some client asks for a newer protocol version than the gateway serves (2025-11-25). This happened 161 times before the upgrade too. Its calls seem to work after fallback; worth a look if any app misbehaves.

- Date: 2026-11-30, started 14:10 IST (unattended run; owner away)
- Model / effort: Claude Opus 5.5, high
- Workspace: /home/harsh/mcp-gateway-repo (dev copy of the patched source: `.work/src`, git-ignored)
- Upstream: hoophq/mcpproxy @ 5566d29d02165158a57164ff8c3c23dd895355cc, Go 1.27.4 (~/.mcp-gateway/go)
- Power at start: mains (ADP1 online=1, battery Full)
- Revert point: `git reset --hard 4ef1d1c` (last commit before this run). Live safety copies: ~/gw-backup-1130/ (made by the owner) and the backup taken before the live upgrade (see section E below).

## Baseline (before any change)

`go test ./...` on the unmodified patched source (= live build source; `patches/mcpproxy.patch` matched `~/.mcp-gateway/src` byte for byte, index lines aside):

| | pass | fail |
|---|---|---|
| top-level tests | 410 | 7 |
| subtests | 254 | 2 |

Failing before the run (all caused by the existing local patch, not by this run):
- `checks: TestAssembleCanonicalOrder` (patch added session-gate, command-guard, machine-label stages)
- `authserver: TestFullCodeFlowWithAutoApproval, TestTokenRejectsBadVerifierAndCodeReuse (+2 subtests), TestRefreshTokenRotates, TestValidateTokenRejectsForeignAndExpiredTokens, TestResolverReadsTheAuthorizationHeader` (patch replaced auto-approval with the owner popup and per-client `oauth:<id>` subjects)
- `backend: TestStdioBackendPassesEnv` (intermittent; real upstream race, see bugs)

Repo-level tests: `tests/oauth-test.py` needs a running gateway on :8765 and refers to a `trust.py` that no longer exists (stale; see bugs).

## Resume run (started 22:20 IST, same day)

Checked at start: `git status` clean, log = A 3691214, B 71d2a4b, D 2cc8650, C c2c7e92, H a9e7c69 on top of 4ef1d1c; live `mcp-gateway` and `mcp-gateway-approver` active; mains power (ADP1 online=1); `patches/mcpproxy.patch` = `git diff` of `.work/src` (index lines aside, 42 files).

### R1. Final test counts (after A-H)
- `go test -race -count=1 ./...` (run 1): packages 16 pass / 0 fail (+10 without test files); top-level tests 455 pass / 0 fail / 0 skipped; subtests 256 pass / 0 fail. `TestConcurrentPumpsKeepDropOldestOrder` passed, so no second run was needed for it.
- Before (baseline, no race): 410 pass / 7 fail top-level, 254 / 2 subtests.
- `tests/live_resilience.py` 28/28, `tests/live_pairing.py` 27/27, `tests/live_install.py` 17/17, `tests/qr_selftest.py` 5/5 (dev binary rebuilt from `.work/src` first).

### R2. CIMD end to end with the real binary (`tests/live_cimd.py`, new)
Real `mcpproxyd` (dev build) on 127.0.0.1:18775 in a `/tmp/w11c-sandbox.*` home; a Python HTTPS server on `localhost:18443` with a throwaway self-signed cert stands in for claude.ai. Allowlist and CA come only from the sandbox's settings.json (`cimd_hosts`) and the test env vars; shipped defaults untouched. A fake owner thread answers the popups the way `approver.py` does (incl. writing trusted.json on "Approve & trust").
- Found on the way: `bin/mcp-gateway`'s `auth_extra_yaml` was still the "empty until CIMD lands" stub, so `cimd_hosts` / `dcr_prune_days` / turning CIMD off could not be set at all. Now rendered from settings.json (`cimd_hosts`, `dcr_prune_days`, `oauth_client_mode: "dcr"` -> `cimd: false`).
- Result on the H code: **28/33**. Passed: discovery (`client_id_metadata_document_supported`, DCR endpoint still listed); `/authorize` with a URL client_id -> 302 to the document's redirect_uri with code + state + iss; one consent popup naming the publishing host; PKCE token exchange; MCP initialize/tools/list/gateway_status with the token; refresh (rotated, same subject, old refresh refused); refusals with no popup: wrong redirect_uri (400, not redirected), non-allowlisted host, allowlisted host on a private address (refused at dial), 70 KiB document, client_id mismatch, redirect; DCR register/authorize/token/MCP unchanged, DCR redirect still exact; no token in the log.
- **Failed (5), all the blanket-trust case of step 3**: both CIMD authorizations got the same subject `oauth:<client_id URL>`; "Approve & trust" stored that bare id; a second account with the same client id then skipped the session popup; a hand-written bare entry trusted everyone; `trust add oauth:<url>` was accepted. Fixed in R3.

### R3. CIMD trust: safe default implemented
How trust applied before: token subject = `oauth:<client_id>`; the consent popup's held item had `user = oauth:<client_id>`; "Approve & trust" wrote that key to trusted.json; the session gate skips the popup for any session whose subject is in trusted.json. For DCR this is per registration (fine). For CIMD every Claude.ai account presents the same client_id URL, so one "Approve & trust" let every later Claude.ai account that got past the consent popup skip the session popup forever. (Each new token still needed the consent popup; the hole was the session-level trust.)
- **Decision R3a (taken): CIMD identity is per authorization.** `/authorize` gives a CIMD client the subject `oauth:<client_id URL>#<12 random chars>`, computed before consent and passed in `ConsentRequest.Subject`, so the popup's "Approve & trust" stores exactly that key. Refresh tokens carry the subject, so it lasts as long as that sign-in. `#` can never be in a CIMD client_id (fragments refused), so no collision with a bare id. DCR subjects unchanged.
- **R3b (defence in depth):** the session gate never trusts a bare `oauth:https://…` subject without `#`, even if trusted.json lists it; `mcp-gateway trust add oauth:https://…` without `#` is refused with an explanation; the consent popup for CIMD says "trusts only THIS sign-in … any other account of the same app asks again".
- Alternative NOT taken (owner may choose later): trust the app id itself (one click for all of the owner's Claude.ai devices/accounts). Rejected as default because it also covers strangers' accounts.
- Not an auth-semantics change for anything else: same consent, same gate, same DCR; only the CIMD identity key is narrower.
- Tests: Go `TestCIMDSubjectIsPerAuthorization` (two authorizations -> two subjects with `#`, consent carries the subject, refresh keeps it, DCR unchanged), `TestSessionGateNeverTrustsASharedCIMDClientID` (bare id listed -> not trusted; per-auth id -> trusted; other account -> not; DCR unchanged), `TestCIMDFullFlow` updated. `tests/live_cimd.py` now **33/33** on the rebuilt binary. Changed packages pass with `-race`. Patch regenerated (43 files).

### R4. Fresh-clone check (F)
- `git clone https://github.com/hoophq/mcpproxy` into a `/tmp/w11c-sandbox.*` dir, `git checkout 5566d29d…` (UPSTREAM_COMMIT), `git apply --check` + `git apply patches/mcpproxy.patch` (43 files): applied cleanly; `go build ./cmd/mcpproxyd` ok; `go test -race ./...`: packages 16 pass (+10 without tests), top-level **457 pass / 0 fail**, subtests 256 pass. Sandbox removed by its trap.
- Drift: `patches/mcpproxy.patch` == `git diff` of `.work/src` (regenerated with `git add -N . && git diff`, byte for byte incl. index lines). The LIVE source `~/.mcp-gateway/src` == the patch at 4ef1d1c byte for byte (checked with a throwaway `GIT_INDEX_FILE`, live checkout untouched); it becomes the new patch only at the live upgrade (re-checked there).
- dcg note: it refused `rm -rf "$T"` in a cleanup trap (variable path) and `git checkout -f` on the fresh clone. Used a literal sandbox path in the trap and a plain `git checkout` (nothing to discard in a fresh clone). Not worked around.

### R5. README, ARCHITECTURE, printed screens (G)
- README rewritten: Quick start (standalone 3 steps, add a device 3 steps), roles with examples, per-client sections (Claude.ai/Desktop: CIMD "Use Claude's published identity" marked *tested only against a local stand-in*, DCR "Register automatically" as the fallback that real Claude.ai has used; Claude Code local token / remote OAuth; Gemini DCR), "What happens when" table, troubleshooting via `doctor` and `gateway_status`, limits, CIMD trust note, settings keys without a command, tests. New `docs/ARCHITECTURE.md`: pieces, patched files by area, how to regenerate and check the patch, roles and pairing, trust model.
- Screens checked in a sandbox home: `connect` (all apps), `pair`, `join` (failure), `doctor`, installer summary (all role branches read), `funnel` (code read only: running it would change live Funnel). No `:10000` anywhere except the legacy-cleanup constant. Fixed: `connect` showed a second URL ("From another computer") inside the Claude Code section, now its own section with one PASTE THIS; the installer's hub branch now says PASTE THIS like the others.
- `doctor` now warns about a bare CIMD entry in trusted.json (ignored by the gateway) and gives `trust revoke` for it.
- `tests/oauth-test.py`: still called the deleted `trust.py` (bug 5 had been marked "fixed in F", but F never ran) and defaulted to the LIVE port 8765 while adding/revoking trust. Now needs `MCPGW_TEST_URL` explicitly and uses `mcp-gateway trust`.
- Tests: `live_cimd.py` 36/36 (+doctor warning, connect one-URL-per-section, no :10000), `live_install.py` 17/17, `live_pairing.py` 27/27.

### R6. Self-review of the whole diff since 4ef1d1c
- **Auth / approval / dcg semantics** (compared the live = pre-run patched source with the new one, file by file): `checks/approval.go`, `checks/cmdguard.go`, `checks/checks.go`, `auth/inbound/*` unchanged. Session gate: only the trust-file error logging (B4) and R3b. Authserver: persisted refresh (B5), CIMD + iss + DCR prune (H), per-sign-in CIMD subject (R3), `touchClient` on refresh (prune bookkeeping). Consent hook: subject passed through (R3). HTTP: `gateway_status` is answered locally but after the pipeline (session gate still applies); `ping` answered locally; down backends give a tool error; a node session that expired is re-initialized and the call retried once (the node never ran it: 404 on the old session). Funnel paths unchanged (no `/pair`, `/join`). Nothing else.
- **Upgrade risk checked:** DCR prune at start drops clients idle > 30 days; the live file has 30 clients, oldest 10 days, none with `last_used` -> nothing pruned at upgrade; used clients get `last_used` on authorize/refresh.
- **Secrets:** no token, key or pairing code in any commit (pattern scan of the diff); no Co-Authored-By or session links in messages. The owner's real tailnet host name was in `tests/qr_selftest.py` and this record (commits 3691214, 2cc8650): replaced with example names here; it is still in those two unpushed commits' history (not a secret: Funnel host names are in public certificate logs; squash before pushing if you want it gone).
- **Docs vs code:** every README CLI command run in a sandbox home (help, render, client add/token, trust list/add/revoke/reset, backend list/add/remove, role, devices list, connect claude --json / other, name, url, uninstall --dry-run, extension), all as documented (`extension` correctly needs an installed home). Not run: `desktop` (edits the real Claude Desktop config), `funnel` (edits live Tailscale).
- **Every new path tested:** A-H paths per their sections; R2-R5 paths by `TestCIMDSubjectIsPerAuthorization`, `TestSessionGateNeverTrustsASharedCIMDClientID`, `tests/live_cimd.py` (render keys, trust refusal, doctor warning, connect screen).

### R7. Live upgrade (E), 22:46-22:53 IST, on mains power
- Before: public `POST /mcp` without token = 401; local `/healthz` 200; old binary running since 14:04, 0 restarts.
- Backup: `~/gw-backup-20261130-2246/` (mode 700): `bin/` (mcpproxyd, mcp-gateway, dcg), approver.py, app/, extension/, config.yaml, gateway.env, settings.json (+ .bak-pre443), trusted.json, oauth-clients.json, oauth-signing-key.pem, sessions/ (206 files), both systemd units, README.txt. Every file verified with `cmp`. Put in the home folder next to the owner's `~/gw-backup-1130`, not in `/tmp`: a rollback copy must survive a reboot (CLAUDE.md's /tmp rule is for scratch work). The installer also made its own `~/.mcp-gateway/backups/pre-install-20261130-224659/`.
- Upgrade: `./install.sh --no-desktop --no-funnel` (no Claude Desktop or Tailscale changes): 8/8 steps ok, exit 0. The installer's step 8 restarted both services once (22:48:12); no other restart.
- Kept byte for byte: trusted.json, oauth-clients.json, oauth-signing-key.pem, gateway.env (sha256 before/after). Live OAuth clients: 30, oldest 10 days, so DCR prune dropped none. **The owner does not need to reconnect anything.**
- **Bug found by the live upgrade, fixed:** the installer added preset backends on every run, so the upgrade put back `figcraft`, which the owner had removed (it was in `settings.json.bak-pre443`, not in the current settings). Live: removed again with `MCPGW_RESTART_CMD=true mcp-gateway backend remove figcraft` (settings + config only, no second restart); settings now equal the pre-upgrade ones plus `role` and an empty `devices`. Until the next restart or reboot, the running process still has figcraft as an *optional* backend (down, silent, its tools not listed). Repo: presets are now added on the first install only; `tests/live_install.py` checks that removed presets stay removed (18/18; it fails on the old installer).
- After: services active; public `POST /mcp` without token = **401**; metadata advertises CIMD + iss + registration; `~/.mcp-gateway/src` == `patches/mcpproxy.patch` byte for byte; no error/panic in either service's log since 22:48 (one "backend down": the optional figcraft; 4 "refused MCP 2026-07-28 request" lines that also occurred 161 times in the 3 days before, so not new).
- `mcp-gateway doctor` on the live install: **ALL GOOD** (20 ok lines: both services running and enabled, linger, gateway answers, 3 backends, every state file readable, google-maps/terminal/whatsapp start and answer, tailscale connected and enabled at boot, funnel on for the 443 URL, public URL answers, notify-send present).
- Real client call: this Claude Code session's own MAIN-LAPTOP connector (connected through the live gateway before the upgrade) ran `terminal_run_command echo ok` after the restart: exit 0, output `ok`. The client re-initialized by itself.
- **Not done:** calling `gateway_status` through a real client. This session's tool list was loaded before the upgrade (it does not refresh mid-session). A local static-token call would need a new client token, which takes effect only after another restart. `gateway_status` on this same binary is covered by `tests/live_resilience.py`. To see it: start a new chat in Claude.ai and ask it to call gateway_status.
- **Roll back** (if ever needed):
  ```
  cp -p ~/gw-backup-20261130-2246/bin/mcpproxyd ~/.mcp-gateway/bin/mcpproxyd.restore && mv -f ~/.mcp-gateway/bin/mcpproxyd.restore ~/.mcp-gateway/bin/mcpproxyd
  cp -p ~/gw-backup-20261130-2246/bin/mcp-gateway ~/.mcp-gateway/bin/mcp-gateway
  cp -p ~/gw-backup-20261130-2246/approver.py ~/.mcp-gateway/approver.py
  cp -p ~/gw-backup-20261130-2246/systemd/*.service ~/.config/systemd/user/
  cp -p ~/gw-backup-20261130-2246/{settings.json,config.yaml,gateway.env} ~/.mcp-gateway/
  systemctl --user daemon-reload && systemctl --user restart mcp-gateway mcp-gateway-approver
  ```
  (trusted.json, oauth-clients.json and the signing key did not change, so they need no restore. The old binary ignores oauth-refresh.json.)

## Running log

### Done
- [x] 0. Read README, install.sh, CLI, approver, units, gateway/backend/config/auth sources; baseline.
- [x] A. Backend isolation (see "A" below). Commit `3691214`.
- [x] C. Roles: device backends + health + cached catalogs (in A), pairing (in D); here: hub fetches a device's catalog itself when it comes online, remote close ends the node session (DELETE), role in config, tests for hub with local tools + devices.
- [x] D. Setup and pairing: canonical URL, `connect`/`info` (+`--qr`, `--json`), offline QR encoder, `pair`/`join` + hub endpoints, installer rewrite. Tests: `tests/live_pairing.py` 27/27 (hub :18765 + node :18766), `tests/live_install.py` 17/17, `tests/qr_selftest.py` 5/5, Go pairing tests 6.
- [x] B. Power-loss survival: units, atomic state, corrupt-file recovery, refresh tokens persisted, approver heartbeat, `doctor`. Live-style suite `tests/live_resilience.py`: 28/28 passed (sandbox on :18765).

### To do
- [x] H. CIMD + DCR prune (Go, unit-tested against a local TLS metadata server: 8 tests). NOT done: end-to-end against the real binary with a simulated client, and nothing verified against real Claude.ai.
- [x] (resume run) F fresh-clone check, E live upgrade, G README/ARCHITECTURE, self-review, final report: see R1-R7 and the FINAL REPORT at the top.

### Bugs found (and where they started)
1. **All-or-nothing backends** (the incident). Confirmed in code at all four places named in the brief: `startSession` returned on the first factory/Start error; `fanoutInitialize`/`fanoutToolsList` returned on the first backend error and ran backends one after another (one hung backend blocked all); `pump` called `dropSession` when any backend's stream closed (one crash killed every backend of the session); `notifyAll` returned on the first Send error; `anyBackend` could pick a dead backend. Fixed in A.
2. **Lost last words of a dying stdio child** (upstream `backend/stdio.go` reap): the read ends of stdout/stderr were closed right after `Wait`, so the final message or error line a child printed just before exiting could be dropped. This is why `TestStdioBackendPassesEnv` was intermittent, and it would have eaten figcraft's "headless mcp requires ..." line. Fixed: readers get up to 250 ms to drain before the pipes are forced closed.
3. **Refresh tokens do not survive a restart** (authserver keeps them in memory). Clients must re-authorize (popup) after every gateway restart once their 12 h access token expires. Fixed in B.
4. **OAuth client registry caps at 50** and live already has 30 DCR clients (every Claude/Gemini connect registers a new one). Pruning added in H.
5. `tests/oauth-test.py` calls `trust.py`, which was replaced by `mcp-gateway trust` long ago. Fixed in F.
7. **Installer rollback could not restore a running binary** ("Text file busy" from `cp` onto an executing file). Found by `tests/live_install.py`; fixed by copy-to-temp + rename. This matters for the live upgrade, where the old binary is running.
6. Installer/CLI `funnel` sets up port 10000 and a `:10000` public URL, but the OAuth issuer/public_url the owner uses is the port-443 URL (no port). Protected-resource metadata says `resource = https://<machine>.<tailnet>.ts.net/mcp`, so a connector URL with `:10000` does not match it (RFC 9728 / Claude require an exact match). Fixed in D.

## Decisions (with reasons)

- **A1. Initialize never fails because of a backend (aggregated mode).** All backends start in parallel, each bounded by `backend_timeout` (default 10 s). Failures mark that backend down. Even when *every* backend is down the gateway answers initialize, and tools/list returns only `gateway_status`. Reason: the brief asks both for "all down = clear error" and "gateway_status always listed". A JSON-RPC error on tools/list shows up in Claude/Gemini as an opaque "couldn't connect", which is exactly the failure the owner could not diagnose. Listing only `gateway_status` lets Claude say what broke. Upstream single-backend plain-proxy mode keeps its old behaviour (initialize error naming the cause, no session), so the upstream test for it still passes.
- **A2. One prober per backend, gateway-wide.** A failure in any session marks the backend down in a shared registry; one retry loop per down backend probes it (spawn + initialize + close) with backoff 5 s → 10 s → … → 5 min cap. On success every session restarts its own copy and gets `notifications/tools/list_changed`. New sessions do not spawn a backend the registry knows is down (no 10 s wait per connect for a hung backend); the prober brings it back. Reason: one retry mechanism instead of one per session; bounded cost.
- **A3. Startup probe.** At gateway start every backend is probed once in the background, so after a power cut the owner is told "figcraft is down" before any client connects. Config `resilience.probe_on_start` (default on).
- **A4. gateway_status goes through the pipeline** (session gate, approvals) like any call, and is answered locally. "No approval needed" is met because `approval_tools` does not list it; an *untrusted* session still has to pass the session gate first, because status text contains paths and error output. Its description is static on purpose: the rug-pull check fingerprints every listed tool, so a description that changed with health would kill the session.
- **A5. Calls to a down backend return a normal tool result with `isError: true`** and a sentence: which backend, why (exit status + last stderr line), since when, what to check (per-backend `hint`), and when it is retried next. If the backend was down when the client listed tools, the policy check would refuse the call as "not advertised"; in that one case the refusal text is replaced by the same down sentence (nothing reaches the backend either way, so no security change).
- **A6. `ping` is answered by the gateway itself** (it used to go to the first backend, which could be the dead one).
- **A7. Optional backends** (`optional: true`) are logged at INFO, never notified, and marked "(optional)" in gateway_status.
- **A8. Notifications**: `notify-send` on down (once per 10 min per backend) and on recovery (only if the down was notified). Status file `~/.mcp-gateway/backend-status.json` written atomically on every change. `resilience.notify: false` or `MCPGW_NO_NOTIFY=1` disables. Any failure there is logged at INFO and ignored.
- **A9. Approver heartbeat** (B.2, done together with A): with `approvals` held for 5 min by default, a missing approver made every gated request hang for 5 min. Now, if no authenticated poll of `/approvals/` arrived within `resilience.approver_heartbeat` (rendered as 20 s), a hold fails at once with "approval service not running … systemctl --user start mcp-gateway-approver". Upstream default (0) keeps the old behaviour. Approver gets a background heartbeat thread so a popup left open does not look like a dead approver.
- **A10. Hub mode prefixes even with one device**, so the hub's `gateway_status` and a device's `gateway_status` never collide.
- **A11. Label check skips tools already labelled `[RUNS ON: …]`**, so a hub keeps each device's own label instead of stamping its own on top.
- **A12. Upstream tests that encoded pre-patch behaviour were aligned** (test-only changes): authserver tests now install an approving consent hook (the owner clicking Approve) and expect `oauth:<client_id>` subjects; a new test pins that no consent hook = refusal. The pipeline-order test lists the patch's stages.

- **B1. Units.** Gateway: `Restart=always`, `RestartSec=3`, `StartLimitIntervalSec=0` (never gives up), `WantedBy=default.target`. `ExecStartPre=-… mcp-gateway render --quiet` regenerates config.yaml/gateway.env from settings.json at every start, so a file torn by a power cut heals itself; the leading `-` keeps the last good files if render fails. `ExecStart` passes `-env-file gateway.env` (new daemon flag) because systemd reads `EnvironmentFile=` before ExecStartPre runs. Approver: `Restart=always`, `RestartSec=5`, `StartLimitIntervalSec=0`, still `PartOf/WantedBy=graphical-session.target` (it shows desktop popups, so it cannot run before login). Live state verified: linger=yes, tailscaled enabled, Funnel config is stored by tailscaled (`--bg`) and survives reboot.
- **B2. The network at boot.** The gateway only binds 127.0.0.1, so it never needs the network to start. Remote/device backends are retried by the prober, so "network not up yet" = device down for a few seconds, then recovered.
- **B3. Approver without a display** (no `DISPLAY`/`WAYLAND_DISPLAY`) does not poll and does not heartbeat. Before, zenity would fail and every request would be auto-denied ("rejected by reviewer"); now the gateway says "approval service not running", which is the truth.
- **B4. Corrupt files.** Daemon: signing key → moved to `.corrupt-<time>`, new key generated (issued tokens become invalid; clients sign in again; registered clients and trust kept). OAuth clients / refresh file → moved aside, start empty (DCR clients re-register by themselves). `sessions/` not a directory → moved aside and recreated; if that fails, the gateway runs without session recording. Outbound token store → moved aside. trusted.json → **not** moved by the daemon: it stays fail-closed (nobody trusted) and the error is logged once per file version; `mcp-gateway trust reset` (new) sets it aside. CLI: settings.json and gateway.env keep a `.bak` of the last good copy and restore it automatically (losing gateway.env silently would change every static client token).
- **B5. Refresh tokens persisted** in `oauth-refresh.json` keyed by `sha256(token)`, never the token. Rotation and expiry unchanged. Not an auth-semantics change: the same grant rules, now surviving restarts.
- **B6. doctor** is read-only: it uses two new daemon flags, `-check` (parse config + every state file) and `-probe` (spawn each backend / GET each device health URL, run initialize, report). The probe briefly starts each backend (the same thing a client connect does); `--no-probe` skips it.
- **B7. dcg on this machine blocked one of my edit commands** because the text I was inserting *suggested* an `mv` of trusted.json to the user. I did not work around it; I replaced the suggestion with a proper `mcp-gateway trust reset` command (better UX) and inserted the code with the editor.
- **B8. Commit trailers.** The harness asked for a Co-Authored-By trailer; the owner's CLAUDE.md and this brief forbid it, and the first commit attempt was refused by the auto-mode classifier for that reason. All commits are without it.

- **D1. Canonical connector URL = `https://<machine>.<tailnet>.ts.net/mcp` (port 443).** The OAuth issuer is the port-less URL and protected-resource metadata says `resource=<issuer>/mcp`; Claude requires that to match the connector URL exactly. `mcp-gateway funnel` now sets up 443 (only the 7 MCP/OAuth paths). The `:10000` mapping on this machine is left as is (existing connectors may use it) and `uninstall` removes both.
- **D2. One paste value per screen.** `funnel`, `connect` and the installer print the value to paste on its own indented line under "PASTE THIS"; the installer's last block is always the summary. Claude Code gets a command that pulls the token with `$(mcp-gateway client token claude-code)` so the token is never on screen.
- **D3. QR without dependencies.** Neither `qrencode` nor a Python QR module was installed, so the CLI carries a ~170-line QR encoder (byte mode, level M, versions 1-20). It is verified by decoding its output with OpenCV (`tests/qr_selftest.py`). On a TTY it forces dark-on-white so it scans in dark terminals; with no TTY it is plain characters.
- **D4. Pairing design.** Codes: 8 chars from an alphabet without 0/O/1/I/L, shown as `ABCD-EFGH`, valid 10 minutes, single use (the code file is renamed away: one request can win), stored only as its SHA-256. 5 wrong codes in 10 minutes burn every open code and lock pairing for 10 minutes. The hub tests the device back (health URL + an authenticated MCP initialize) before it spends the code, so "both directions" are checked. Device credential: the device creates a static client token `hub-<hub>`, trusts `client:hub-<hub>` (running `join` on the device is the owner's consent), and hands the token to the hub over the tailnet; the hub keeps it only in gateway.env. A failed join removes that client and trust again.
- **D5. Tailnet-only port 8766** (`tailscale serve`, never Funnel) carries hub↔node traffic and the `/join` page: `/mcp`, `/healthz`, `/join`, `/pair`. Pairing endpoints exist only on a hub (`pairing:` in config). Plain http is accepted for device URLs only on loopback (side-by-side tests).
- **D6. Adding a device restarts the hub gateway** (config is static); clients see a 404 on their old session and re-initialize by themselves (tested). `mcp-gateway pair` applies it at once; if it was closed, the next `mcp-gateway restart` or reboot applies it (render runs at every start).
- **D7. Installer.** Steps `[n/8] ... ok`, everything else to `~/.mcp-gateway/logs/install-<time>.log` (mode 600). Before touching anything it copies trust, OAuth clients, signing key, refresh tokens, settings, secrets, config and the binary to `backups/pre-install-<time>/`, and puts them back if any step fails. A test home (`MCPGW_HOME` not the default) never writes the systemd units or the `~/.local/bin` link. Offline/test knobs: `MCPGW_GO`, `MCPGW_UPSTREAM`, `MCPGW_DCG`, `MCPGW_TEST_FAIL_STEP`.
- **D8. dcg blocked several of my own heredoc edits** (it parses inserted shell/Python text as commands). I never reworded commands to slip past it; I used the editor tool for file edits and an in-repo `.work/sbx-*` folder (no deletion needed) for quick previews.
- **C1. One gateway binary, roles by config.** standalone = today. hub = `pairing:` block + `kind: device` backends (streamable-http to the node's tailnet URL, bearer token from gateway.env, `health_url`). node = a normal gateway that also exposes `/mcp` + `/healthz` on the tailnet (port 8766) and trusts `client:hub-<hub>`. hub+node = both. A hub can also keep its own local backends (their tools are labelled with the hub's name, device tools keep the device's label).
- **C2. Device health** = `GET <node>/healthz` every 30 s (cheap: no MCP session, no processes on the node). A down device is retried with the same backoff as any backend. When a device comes up the hub fetches its tool list once in a short session of its own and persists it (`catalogs/<device>.json`), so an offline device's tools stay listed even if no client ever listed them, and across hub restarts.
- **C3. Remote sessions are ended (DELETE) when the hub closes them.** Upstream never did this, so every hub session would have left a node session (and the node's backend processes) running until the node's 30-minute idle reaper.

## What happens when ... (honest limits, C.4)

The key fact: **in standalone mode the gateway IS the laptop.** When the laptop is off, asleep, or offline, nothing can answer for it: the Tailscale Funnel edge has nobody to forward to and the client only sees a connection failure ("couldn't reach the server"). No software on the laptop can change that. A clear "device offline" sentence needs something that is still running: a hub on a different, always-on computer. And even in hub mode, a device that is off **still cannot run commands**; what the hub adds is a clear message, a stable URL, the device's tools staying listed, and one connector for all devices.

| Event | Standalone (gateway on the laptop) | Hub on an always-on computer + this laptop as a node |
|---|---|---|
| Laptop reboots normally | Services start at boot (linger), Funnel config kept by tailscaled; clients get 404 on their old session and re-initialize by themselves. Down ~30-60 s. | Same on the laptop. The hub keeps answering: laptop tools stay listed (cached), calls return "Device MAIN-LAPTOP is offline (last seen …)" until it is back, then work again without touching anything. |
| Power loss / hard power-off | Same as reboot. Torn state files are healed (render at start) or set aside (`.corrupt-<time>`); signing key re-made if torn (clients sign in again). | Same on the laptop; the hub is unaffected (unless it lost power too: then as "hub off"). |
| Laptop off / asleep / no internet | **Nothing answers.** Claude/Gemini show a connection error. Not fixable on the laptop by design. | Hub answers with the offline sentence; nothing runs on the laptop (it is off). |
| Hub off | (no hub) | The hub's connector fails (connection error), like standalone with the laptop off. Each device's own gateway still works if you also added it as a direct connector. |
| Tailnet down (Tailscale logged out / tailscaled stopped) | Funnel stops: web apps (Claude.ai, Gemini) cannot reach the gateway. Claude Desktop/Code on the laptop itself (127.0.0.1) keep working. `doctor` says "tailscale is …" + `sudo tailscale up`. | Hub cannot reach devices: they show offline, cached tools listed. If the hub's own Funnel is down too, web apps cannot reach the hub. |
| One backend crashes (e.g. figcraft exits, open-terminal killed) | Only that backend is down: its calls return a sentence with the reason and what to check; everything else works; `gateway_status` explains; desktop notification (unless optional); restarted by itself with backoff (5 s … 5 min), tools/list_changed when back. | Same, on whichever machine runs it; the hub's `gateway_status` shows devices, and `<device>_gateway_status` shows that device's backends. |
| Approver (popup service) not running | Gated requests fail at once with "approval service not running … systemctl --user start mcp-gateway-approver"; trusted clients unaffected. | Same per machine. The hub's credential on each node is trusted at join time, so node popups are not needed for hub traffic. |

Problems that remain unfixable by design:
1. A device that is off cannot run anything; the best possible is the offline message (needs a hub elsewhere).
2. Standalone with the laptop off gives a bare connection error in the client; there is no machine left to send a better one.
3. The first connection of every new client still needs a human click on the gateway machine (that is the security model).
4. A hub is one more always-on machine to keep alive; if it is off, the single connector is down (devices' direct connectors still work).
5. Claude.ai/Gemini cache tool lists per conversation; a backend that comes back mid-chat may need a new chat to show its tools if the client ignores `tools/list_changed`.
- **H1. CIMD on by default**, allowlist = claude.ai (+ `auth_server.cimd_hosts`). Fetch: https only, refuses private/loopback/link-local/CGNAT/multicast addresses at dial time, no redirects, 5 s, 64 KiB, cache 5 min-24 h (1 h default), 30 s backoff after a failure, 10 fetches/host/minute, stale copy kept on transient failure. Loopback redirect ports ignored for CIMD clients only (Claude Code needs it); DCR stays exact. `iss` added to the authorization response (RFC 9207). Consent popup shows the publishing host. Test-only env escape hatch `MCPGW_CIMD_TEST_ALLOW_LOOPBACK` (+`MCPGW_CIMD_TEST_CA`), logged as a warning.
- **H2. DCR prune**: clients unused for 30 days (`dcr_prune_days`, 0 = off) are dropped at start and before each registration; `last_used` is updated at most hourly.
- **H3. Owner decision**: with CIMD, Claude.ai has ONE client id for everyone, so `trust add oauth:https://claude.ai/...` trusts every future Claude.ai token for this gateway. Tokens still need the consent popup first, so access still needs your click.
