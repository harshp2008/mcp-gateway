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

## Running log

### Done
- [x] 0. Read README, install.sh, CLI, approver, units, gateway/backend/config/auth sources; baseline.
- [x] A. Backend isolation (see "A" below).

### To do
- B, D, C, H, F, E, G, self-review, final report.

### Bugs found (and where they started)
1. **All-or-nothing backends** (the incident). Confirmed in code at all four places named in the brief: `startSession` returned on the first factory/Start error; `fanoutInitialize`/`fanoutToolsList` returned on the first backend error and ran backends one after another (one hung backend blocked all); `pump` called `dropSession` when any backend's stream closed (one crash killed every backend of the session); `notifyAll` returned on the first Send error; `anyBackend` could pick a dead backend. Fixed in A.
2. **Lost last words of a dying stdio child** (upstream `backend/stdio.go` reap): the read ends of stdout/stderr were closed right after `Wait`, so the final message or error line a child printed just before exiting could be dropped. This is why `TestStdioBackendPassesEnv` was intermittent, and it would have eaten figcraft's "headless mcp requires ..." line. Fixed: readers get up to 250 ms to drain before the pipes are forced closed.
3. **Refresh tokens do not survive a restart** (authserver keeps them in memory). Clients must re-authorize (popup) after every gateway restart once their 12 h access token expires. Fixed in B.
4. **OAuth client registry caps at 50** and live already has 30 DCR clients (every Claude/Gemini connect registers a new one). Pruning added in H.
5. `tests/oauth-test.py` calls `trust.py`, which was replaced by `mcp-gateway trust` long ago. Fixed in F.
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
