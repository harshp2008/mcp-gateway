# 2026-12-16 17:00-17:10 IST: gortex backend picks no repo (fix prepared, needs a gateway restart)

Run by: Claude Duet thread (chat Claude through the gateway terminal tools), on Main laptop only.
OLD-LAPTOP was powered off, so every test ran by hand on Main laptop, outside the gateway.
Gateway 0.1.2 (versions/0.1.2-20261206T210048Z), mcpproxyd up since 2026-12-14 18:02. gortex v0.64.12+824fbf792,
daemon pid 3600986, 9 tracked repos.

## Symptom
Every gortex tool through the gateway failed:
`repository not tracked: /home/harsh/.mcp-gateway` (gortex_graph_stats, 2026-12-16 17:02).
Daemon log: `mcp session cwd is not covered by any tracked repo`, cwd `/home/harsh/.mcp-gateway`.

## Cause
`gortex mcp --proxy` does not use its own working folder or `$PWD`. It sends the daemon the working folder of
its PARENT process (strings in the binary: proxy_client_cwd.go, liveClientCWD, os.Getppid). The backend command was
`/bin/sh -c 'cd "GITHUB PROJECTS" && exec gortex mcp ...'`. `exec` replaces sh, so gortex's parent becomes
mcpproxyd, whose folder is ~/.mcp-gateway. The `cd` had no effect.

## Checks (all by hand, Main laptop, probe script /tmp/gortex-fix/mcp_probe.py)
| # | Test | Result |
|---|------|--------|
| 1 | parent python in /tmp/gortex-fix, child cwd GITHUB PROJECTS | error, path /tmp/gortex-fix (parent's folder) |
| 2 | `sh -c 'cd G && exec gortex mcp'`, parent in /tmp | error, path /tmp/gortex-fix |
| 3 | `sh -c 'cd G && gortex mcp'` (no exec), parent in /tmp | works (graph_stats) |
| 4 | MCP roots set to ~/.mcp-gateway | no effect (works when parent folder is right) |
| 5 | no-exec, tools list with new preset | 31 tools, rename_symbol present; edit_file/edit_symbol/write_file/batch_edit/save_note/store_memory absent |
| 6 | search_symbols repo=kairos / repo=hotswap | works, scope_applied repo:kairos / repo:hotswap |
| 7 | search_symbols repo=mcp-gateway-repo from GITHUB PROJECTS | refused: active workspace is only the 8 repos under GITHUB PROJECTS |
| 8 | parent folder = /home/harsh (to cover all 9) | refused: repo_loading scope_binding_pending (home dir is never bound) |
| 9 | rename_symbol dry_run hotswap `hotswap/hotswap/cli.py::main` | edits listed (definition + test callers), nothing written |
| 10 | rename_symbol dry_run kairos `kairos/hub/src/lib/time.ts::hasTail` | edits listed, nothing written |
| 11 | git status hash before/after 9-10 (hotswap, kairos) | unchanged (kairos had its own uncommitted changes before; untouched) |
| 12 | edit_file call with new preset | refused: not available in this client's tool set |
| 13 | lifecycle: no-exec wrapper, stdin EOF | gortex exits |
| 14 | lifecycle: TERM to sh while stdin open | gortex exits with sh |
| 15 | `mcpproxyd -check` on the edited config | all ok, 4 backends |
| 16 | `mcpproxyd -probe` on the edited config | gortex ok (56 ms), google-maps, terminal, whatsapp ok |

## Change (applied to files, NOT yet live)
Backup: ~/.mcp-gateway/backups/gortex-fix-20261216-170631/ (settings.json, config.yaml).
In ~/.mcp-gateway/settings.json (the source; config.yaml is rendered from it at every service start) and config.yaml:
- command: removed `exec`; removed `-rename_symbol` from the `--tools` deltas. Now
  `cd "/home/harsh/Documents/GITHUB PROJECTS" && /home/harsh/.local/bin/gortex mcp --proxy --tools core,-batch_edit,-edit_file,-edit_symbol,-write_file,-save_note,-store_memory`
- hint: "search, read, rename_symbol; pass repo to pick one".

mcpproxyd reads config.yaml only at start (cmd/mcpproxyd/main.go: config.Load once, signals SIGINT/SIGTERM only,
no reload). There is no way to restart only the gortex backend. The change goes live at the next gateway restart:
`mcp-gateway restart` on Main laptop, from a plain terminal (it cuts any chat using the gateway for a moment).

## How it picks a repo after the fix
One backend, parent folder GITHUB PROJECTS, covers the 8 repos there as one active workspace. Each call names its
repo with `repo:` (or `repo:"*"` for all). Turning a project off stays `gortex untrack <path>`.

## Bugs / open
- ~/mcp-gateway-repo is outside GITHUB PROJECTS, so this backend can't search it (test 7). Options: a second backend
  started from inside ~/mcp-gateway-repo (adds 31 more tool names to every client), or wait until the repo moves to
  GITHUB PROJECTS (on hold, Harsh's call 2026-12-04). Not done.
- The gortex call savings counter only counts calls; no grep-vs-gortex token comparison was run.

## Revert
```
cp ~/.mcp-gateway/backups/gortex-fix-20261216-170631/settings.json ~/.mcp-gateway/settings.json
cp ~/.mcp-gateway/backups/gortex-fix-20261216-170631/config.yaml ~/.mcp-gateway/config.yaml
mcp-gateway restart   # only if the new config had already gone live
```
No commit, push or release was made. Scratch files: /tmp/gortex-fix/.
