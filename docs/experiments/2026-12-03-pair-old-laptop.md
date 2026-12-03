# Pair the old Ubuntu laptop with the hub (rk3188-box)

## Metadata
- Date: 2026-12-03. Times: code expiry 16:58 UTC (22:28 IST), so created about 16:48 UTC; devices checked 16:53:43 UTC (22:23:44 IST).
- Model / effort: Claude Sonnet 5.5, low
- Workspace: <home>/mcp-gateway-repo, branch `hub-on-headless-arm-box` at `a44c70d`; published `main` at `f74e4b0`
- **Revert commit:** none needed for code (none changed). Repo state before this record: `a44c70d`. This record is not committed.
- Undo of the pairing (not run): on the hub, `mcp-gateway devices forget old-laptop --yes`; on the old laptop, `mcp-gateway role standalone`.

## Run
1. On the hub (`ssh root@100.102.147.28`, CLI run as `mcpgw`): `devices list`, then `pair --help`, which created a code.
2. On the old laptop (run by the owner): `git clone https://github.com/harshp2008/mcp-gateway && cd mcp-gateway && ./install.sh --role node --hub https://rk3188-box.<your-tailnet>.ts.net:8766 --code <code>`

## Counts
- Pairing codes created: 1. Codes used: 1.
- Devices before: 1 (main-laptop, online), multi-device off.
- Devices after: 2, both online, multi-device ON.
  - main-laptop, "Main laptop", last seen 16:52:51 UTC
  - old-laptop, "OLD-LAPTOP", last seen 16:52:51 UTC
- `GET /join`: port 443 -> 404; port 8766 -> 200. `POST /join`: 443 -> 404; 8766 -> 405.
- Tests run: 0.

## Bugs and snags
1. `mcp-gateway pair --help` ignores `--help` and creates a real code (not fixed).
2. The requested hub URL had no `:8766`; `/join` is served only on 8766. The command was corrected.
3. `ssh rk3188-box` failed with "Host key verification failed"; the already-known IP 100.102.147.28 was used.
4. `pair` waits for the device, so the ssh call outlasted the 120 s tool timeout and finished in the background.

## Not checked
- No tool call was run on the old laptop through the hub.
- The old laptop's install log was not read.
