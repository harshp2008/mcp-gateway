# Experiment: gateway resilience, setup, roles, CIMD (CC-gateway-resilience)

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

## Running log

### Done
- [x] 0. Read README, install.sh, CLI, approver, units, gateway/backend/config/auth sources; baseline.
- [x] A. Backend isolation (see "A" below). Commit `3691214`.
- [x] C. Roles: device backends + health + cached catalogs (in A), pairing (in D); here: hub fetches a device's catalog itself when it comes online, remote close ends the node session (DELETE), role in config, tests for hub with local tools + devices.
- [x] D. Setup and pairing: canonical URL, `connect`/`info` (+`--qr`, `--json`), offline QR encoder, `pair`/`join` + hub endpoints, installer rewrite. Tests: `tests/live_pairing.py` 27/27 (hub :18765 + node :18766), `tests/live_install.py` 17/17, `tests/qr_selftest.py` 5/5, Go pairing tests 6.
- [x] B. Power-loss survival: units, atomic state, corrupt-file recovery, refresh tokens persisted, approver heartbeat, `doctor`. Live-style suite `tests/live_resilience.py`: 28/28 passed (sandbox on :18765).

### To do
- [x] H. CIMD + DCR prune (Go, unit-tested against a local TLS metadata server: 8 tests). NOT done: end-to-end against the real binary with a simulated client, and nothing verified against real Claude.ai.
- NOT DONE (usage limit reached at ~16:00 IST): F fresh-clone check from GitHub, E live upgrade (live gateway untouched, still the old binary), G README/ARCHITECTURE rewrite, self-review pass, final report.

### Bugs found (and where they started)
1. **All-or-nothing backends** (the incident). Confirmed in code at all four places named in the brief: `startSession` returned on the first factory/Start error; `fanoutInitialize`/`fanoutToolsList` returned on the first backend error and ran backends one after another (one hung backend blocked all); `pump` called `dropSession` when any backend's stream closed (one crash killed every backend of the session); `notifyAll` returned on the first Send error; `anyBackend` could pick a dead backend. Fixed in A.
2. **Lost last words of a dying stdio child** (upstream `backend/stdio.go` reap): the read ends of stdout/stderr were closed right after `Wait`, so the final message or error line a child printed just before exiting could be dropped. This is why `TestStdioBackendPassesEnv` was intermittent, and it would have eaten figcraft's "headless mcp requires ..." line. Fixed: readers get up to 250 ms to drain before the pipes are forced closed.
3. **Refresh tokens do not survive a restart** (authserver keeps them in memory). Clients must re-authorize (popup) after every gateway restart once their 12 h access token expires. Fixed in B.
4. **OAuth client registry caps at 50** and live already has 30 DCR clients (every Claude/Gemini connect registers a new one). Pruning added in H.
5. `tests/oauth-test.py` calls `trust.py`, which was replaced by `mcp-gateway trust` long ago. Fixed in F.
7. **Installer rollback could not restore a running binary** ("Text file busy" from `cp` onto an executing file). Found by `tests/live_install.py`; fixed by copy-to-temp + rename. This matters for the live upgrade, where the old binary is running.
6. Installer/CLI `funnel` sets up port 10000 and a `:10000` public URL, but the OAuth issuer/public_url the owner uses is the port-443 URL (no port). Protected-resource metadata says `resource = https://harsh.tail0505d6.ts.net/mcp`, so a connector URL with `:10000` does not match it (RFC 9728 / Claude require an exact match). Fixed in D.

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
