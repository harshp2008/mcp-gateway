# Architecture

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

- `install.sh`: builds `mcpproxyd` from upstream at `UPSTREAM_COMMIT` + `patches/mcpproxy.patch` into `~/.mcp-gateway/bin`. Installs the CLI, the approver and two systemd user units (`templates/`). Before changing anything it backs up all state, and it restores that backup if any step fails.
- `bin/mcp-gateway` (Python, no dependencies): owns `settings.json`. `render` turns it into `config.yaml` + `gateway.env`. Every screen (`connect`, `funnel`, `pair`, `join`, `doctor`) lives here, as does the QR encoder.
- `gateway/approver.py`: the popups. "Approve & trust" writes the request's subject to `trusted.json`.
- State in `~/.mcp-gateway`: `settings.json` (+`.bak`), `gateway.env` (+`.bak`, secrets, mode 600), `config.yaml` (generated), `trusted.json`, `oauth-clients.json`, `oauth-refresh.json` (hashes only), `oauth-signing-key.pem`, `backend-status.json`, `catalogs/`, `sessions/`, `pairing/`.

## The patch (`patches/mcpproxy.patch`, 43 files)

| Area | Files | What the patch adds |
|---|---|---|
| Backend isolation | `gateway/gateway.go`, `gateway/conn.go`, `gateway/health.go`, `backend/*.go` | Backends start in parallel, each with a timeout. A failing backend is marked down instead of failing the session. One prober per down backend (backoff 5 s to 5 min). `gateway_status` is answered locally. A dying child's last stderr line is kept. |
| Owner notices | `cmd/mcpproxyd/health.go`, `cmd/mcpproxyd/heartbeat.go` | `notify-send` on down/recovered. Approver heartbeat: a missing approver fails gated calls at once. |
| Power loss | `internal/atomicfile`, `auth/authserver/{keys,store}.go`, `cmd/mcpproxyd/check.go`, `config/config.go` | Atomic writes. Damaged files set aside as `.corrupt-<time>`. Refresh tokens persisted. `-check` / `-probe` for `doctor`. `-env-file`. |
| OAuth | `auth/authserver/{authorize,cimd,consent,server,token}.go`, `cmd/mcpproxyd/consent.go` | No IdP: every `/authorize` waits for the owner's popup. CIMD (URL client ids, allowlisted hosts, SSRF-safe fetch, cache). `iss` in responses. DCR pruning. CIMD subjects are per sign-in (`oauth:<url>#<id>`). |
| Checks | `checks/{sessiongate,cmdguard,label,approval,checks}.go` | Session gate (popup per new session unless trusted; never trusts a bare CIMD id). dcg on terminal tools. `[RUNS ON: <machine>]` label. |
| Roles | `cmd/mcpproxyd/pairing.go`, `backend/remote.go`, `gateway/http.go`, `auth/inbound/*.go` | Hub pairing endpoints. Device backends with health URL and cached catalogs. Remote sessions closed with DELETE. |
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

## Roles and pairing

One binary for every role; the role is configuration (`settings.json` → `config.yaml`).

- **standalone**: local backends only.
- **node**: standalone plus `tailscale serve` on port 8766 (tailnet only, never Funnel) for `/mcp` and `/healthz`. It trusts `client:hub-<hub>` (the hub's token).
- **hub**: a `pairing:` block, plus one `kind: device` backend per device (streamable HTTP to the node's tailnet URL, bearer token from `gateway.env`, `health_url`). Device tools are prefixed `<device>_…` and keep the device's own `[RUNS ON: …]` label. A device that is down keeps its tools listed (from `catalogs/<device>.json`) and answers "Device X is offline (last seen …)".

Pairing (`mcp-gateway pair` on the hub, `mcp-gateway join URL CODE` on the device):

1. The hub makes an 8-character code (no 0/O/1/I/L), valid 10 minutes, single use. It stores only the code's SHA-256. After 5 wrong codes in 10 minutes, every open code is burned and pairing is locked for 10 minutes.
2. The device creates a static token `hub-<hub>`, trusts `client:hub-<hub>` (running `join` is the owner's consent), and sends the code plus its URL and token to the hub's `/pair`.
3. The hub tests the device back (health URL and an authenticated MCP initialize) before it spends the code. Then it adds the device backend, keeps the token only in `gateway.env`, and restarts. Clients re-initialize by themselves.
4. If anything fails, the device removes the client and the trust again.

## Trust model in one paragraph

Every caller has a subject: `client:<name>` (static token), `oauth:<client_id>` (DCR: one registration = one app on one account), or `oauth:<url>#<id>` (CIMD: one sign-in; the URL is shared by every account of that app). `/authorize` always needs the owner's consent popup. Each new MCP session then needs the session popup, unless its subject is in `trusted.json`. A bare `oauth:https://…` subject is never trusted. dcg and per-tool approvals apply to everyone, trusted or not.
