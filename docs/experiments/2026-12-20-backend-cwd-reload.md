# 2026-12-20: per-backend cwd, one-backend restart, gortex template, health probe

Branch `feat/backend-cwd-reload`, from `458996c` (v0.1.2). Run by: Claude Code session on Main laptop.
Start: 12:25 IST. End: 13:15 IST.

## Result
All four tasks are implemented and pass in a sandbox. Nothing was merged, tagged, released or installed; the live
gateway was not touched. **Not tried with the real gortex** (fake backends only, as the rules require).

## Metadata
- Base: `458996c`. Code commits: `ed0207d` (patch), `bee27cd` (CLI), `2ba8910` (installer, docs), `a523160` (tests),
  then the commits with this record.
- PR: https://github.com/harshp2008/mcp-gateway/pull/9
- Upstream: `hoophq/mcpproxy` `5566d29d02165158a57164ff8c3c23dd895355cc` (unchanged pin).
- Go: 1.27.4 linux/amd64 (below). Wire protocol: 1 (unchanged). `VERSION`: 0.1.2 (unchanged).

## Where mcpproxyd lives, how it is built, how config is loaded
- **Source:** not in this repository. It is upstream `hoophq/mcpproxy` at the commit `UPSTREAM_COMMIT` in `install.sh`,
  plus this repository's `patches/mcpproxy.patch`. `cmd/mcpproxyd/main.go` exists only after patching a checkout.
- **Release build:** `scripts/release.sh` clones upstream, checks out the pin, `git apply`s the patch and runs
  `go build ./cmd/mcpproxyd` (linux amd64 and armv7, version stamped with `-ldflags`). `.github/workflows/release.yml`
  runs it on a `v*` tag with Go 1.26.2. A source install does the same in `~/.mcp-gateway/src` (`install.sh`).
- **Config:** `settings.json` → `mcp-gateway render` (the unit's `ExecStartPre`, so at every start) → `config.yaml` +
  `gateway.env` → `mcpproxyd -config … -env-file …`, which loads the env file and then `config.Load` once:
  `${VAR}` is expanded over the whole YAML, then decoded. Only SIGINT and SIGTERM are handled.
- **Reload upstream:** none, neither at the pin nor at upstream `1f2c39b` (2026-12-07): no SIGHUP, file watcher or
  admin restart. So option (a) was not available. Option (b) was used: the change is in the existing patch file, and
  **how releases are built does not change**.

## What changed, per task
### 1. `cwd`
A backend with `cwd` is started through a launcher: the gateway binary re-run as `mcp-gateway-launch`, with that
folder as its working directory. It starts the server as its child and stays, so the server's own folder and its
parent's folder are both `cwd`. It forwards TERM/INT/HUP, passes the exit status on, and on Linux the server gets
SIGTERM if the launcher dies. The folder is checked by `mcpproxyd -check`, at every start of the backend and before a
restart; the message names the backend and the path. Without `cwd` a backend is started exactly as before.

### 2. Restart one backend
`mcp-gateway backend restart NAME` renders the config and calls `POST /admin/backends/NAME/restart`. The gateway
re-reads config and env file, swaps that one backend, stops its process in every session, health-checks the new one,
reopens it in each session and sends `tools/list_changed`. Other backends and sessions are not touched.
`gateway_status` shows `Restarted HH:MM` and, for a backend that is down, the command.

### 3. gortex template
`mcp-gateway backend add gortex --cwd DIR`, with the `--tools` list from the 2026-12-16 investigation and a
`graph_stats` probe. The installer offers it when `gortex` is on PATH; default no. Never enabled by itself.
Page: [../GORTEX.md](../GORTEX.md).

What that investigation found (its record is not committed, see "Choices"): `gortex mcp --proxy` sends the daemon its
**parent's** working folder, so `sh -c 'cd … && exec gortex …'` made the gateway's folder the one that counted.

### 4. Probe
Optional `"probe": {"tool", "arguments", "interval"}`. The health check calls it after `initialize` and then every
`interval` (default 5 min, at least 10 s). An error marks the backend DOWN with that text; a later success brings it
back. Backends without `probe` behave as before.

## Sandbox end-to-end (`tests/live_backends.py`, port 18811, throwaway home)
Three fake backends: `alpha` (cwd), `beta` (cwd + probe), `gamma` (neither).
- Own cwd and parent's cwd both equal the configured `cwd` for alpha and beta; parent is `mcp-gateway-launch`.
  gamma: the gateway's folder, the gateway as parent, as before.
- `backend restart alpha` with two sessions open: the other session made calls to beta and gamma throughout (none
  failed, same processes), a call running on beta finished, a call running on alpha answered "was restarted while
  running it", both event streams stayed open and got `tools/list_changed`.
- A missing `cwd` folder: restart refused naming backend and path; the old process kept serving.
- Probe: beta DOWN with `health probe check failed: repository not tracked: /some/repo` while its process ran; back
  up by itself after the fix.
- Stopping the gateway left no backend process.

## Tests
### Go (release gate: fresh upstream clone at the pin + this patch, repo at `a523160`, Go 1.27.4)
`go build ./...` and `go vet ./...` ok. `go test -race -count=1 ./...`, 5 runs in a row:

| run | pass | fail | skip | packages |
|---|---|---|---|---|
| baseline, before any change | 834 | 0 | 1 | 16 pass, 10 without tests |
| 1, 2, 3, 4, 5 (each) | 862 | 0 | 1 | 17 pass, 9 without tests |

28 new test functions (config 3, backend 8, gateway 13, mcpproxyd 4). `gofmt` clean; `cmd/mcpproxyd` cross-compiles
for linux amd64, armv7, arm64, windows amd64 and darwin arm64.

### Python unit suites (`python3 -I`, shell variables of the live gateway removed, stand-in `HOME`)
| suite | tests | result |
|---|---|---|
| unit_backends (new) | 17 | ok |
| unit_multidevice | 27 | ok |
| unit_proxy | 11 | ok |
| unit_remote_approver | 7 | ok |
| unit_versioning | 38 | ok |
| unit_whoami_wiring | 6 | ok |
| unit_windows | 14 | ok, 1 skipped (needs a dev source tree) |

120 tests, 0 failed, 1 skipped. `unit_backends` includes: `config.yaml` and `gateway.env` rendered from a 0.1.2
`settings.json` are byte for byte what the 0.1.2 CLI writes.

### Live suites (real `mcpproxyd`, throwaway homes)
| suite | result |
|---|---|
| live_backends (new) | 35/35 |
| live_resilience | 27/27 |
| live_cimd | 36/36 |
| live_pairing | **25/27**, the same two failures on an unmodified v0.1.2 build |
| live_multidevice | 42/42 |
| live_hubweb | 62/62 |
| live_migration | 16/16 |
| live_install | 18/18 |
| live_versioning | 54/54 |

The older suites copy backends and tools from `~/.mcp-gateway`; here they got a stand-in (fake terminal server,
allow-all `dcg`, links to the sandbox Go and upstream clone), so no real shell or real backend ran.

The two `live_pairing` failures ("node off" expects `Device OLD-LAPTOP is offline` at once, and `OFFLINE` in
`gateway_status`): the hub still says UP right after the node stops. Heartbeats alone decide this since 0.1.1, and the
test was not updated. Not changed here.

Also: the whole `install.sh` on a pseudo-terminal with a fake `gortex` (throwaway home): "y" plus a folder added the
backend, Enter did not, a re-run did not ask.

Mutation checks (each change deliberately broken in a copy, then the targeted test run): no fingerprint rebaseline,
probe skipped, no launcher. All five targeted tests failed, as they should.

## Choices made, and how to undo
| Choice | Why | Undo |
|---|---|---|
| The launcher is the gateway binary itself, not a separate wrapper script | nothing extra to ship or update | revert `ed0207d` |
| Launcher only when `cwd` is set | existing configs unchanged | same |
| A missing `cwd` folder does not stop the gateway: that backend is down, `-check` and `backend restart` refuse, `render` warns and keeps it | one bad entry must not take all tools away | `config.Load` |
| Restart endpoint: loopback only, no proxy headers, approvals token; served on no tailnet or Funnel path | it starts processes | `cmd/mcpproxyd/admin.go` |
| Restart applies only that backend's entry; other changes are listed as waiting | predictable | same |
| After a restart, that backend's new tool definitions are accepted by open sessions (no rug-pull kill) | the owner asked for the change; a full restart does the same | `conn.rebaseline` in `gateway/restart.go` |
| Calls running on the restarted backend fail and say so; they are not retried | a retry could run something twice | `gateway/http.go` |
| A probe-DOWN backend is shown DOWN, but calls are still passed to it | the caller gets the backend's own error; routing stays as it was | `gateway/health.go` |
| The probe call skips approvals and the command guard | it is the gateway's own health call, set by the owner (L30) | `gateway/probetool.go` |
| A bad `probe` or `cwd` type in `settings.json` is ignored by `render` with a warning | a typo must not stop the gateway from starting | `bin/mcp-gateway` |
| `backend restart` ignores `http_proxy` | the token must not reach a proxy | `restart_backend` |
| Installer asks only with a terminal, gortex on PATH and no gortex backend; never with `--yes` or `--no-backends`. `install.ps1` not changed | default no, never silent | `offer_gortex` in `install.sh` |
| New live suite uses port 18811 | 18799 is used by `live_hubweb.py` | `tests/live_backends.py` |
| The 2026-12-16 record stays untracked | the repository is public and the record names other projects | `git add` it |
| `cmd/mcpproxyd/outbound_none_test.go` is a six-line test helper in its own file | left as written | fold into `admin_test.go` |

## Bugs
- Fixed (old): a backend process could be left running if its session ended while it was still starting
  (`gateway/conn.go`, `startSlot`). Found by reading the code; no separate test.
- Addressed (old, task 4): a backend showed "up" while every call failed.
- Caught in this run's own work before commit: fingerprints were first re-accepted only after a successful restart,
  which would have ended sessions when the retry loop recovered it; a probe backend showed UP before its first probe.
- Open (old, test only): two checks in `tests/live_pairing.py` fail (above).
- Open (old, test only): `tests/unit_multidevice.py` fails one test if the shell has `MCP_LABEL` set, as a terminal
  opened through the gateway does. It passes with the variable unset.

## Not verified / limits
- The real gortex with `--proxy` behind the launcher, including its probe. To check after installing a release:
  `mcp-gateway backend add gortex --cwd "<your projects folder>"`, then ask a chat for `gateway_status`.
- armv7, arm64, Windows and macOS: cross-compiled only, not run. `cwd` sets the parent folder on all of them in code;
  stopping the server when the launcher is killed is Linux only.
- The release compiler (Go 1.26.2) was not used for the test counts.
- The installer's offer was run in sandbox installs, not on a real upgrade.
- A new `cwd` whose folder is later deleted makes `-check` fail, so an install or update on that computer would
  stop and restore the previous version. Only configs that use `cwd` are affected.
- L29-L32 in `docs/LIMITATIONS.md`.

## Go toolchain
**Why Go was missing:** there is no system Go. The only copy on this computer was the live gateway's own,
`~/.mcp-gateway/go`, which `install.sh` downloads for itself and which this run must not use.

**Used:** `~/go-toolchains/go1.27.4` (Go 1.27.4 linux/amd64), a copy the owner made of the live gateway's toolchain.
Nothing was installed by this run for it, so there was no download to checksum.

**Needed version:** this repository has no `go.mod`. The upstream checkout it patches says `go 1.26.2` and has no
`toolchain` line, so 1.27.4 satisfies it. Releases are still built with **1.26.2** (`release.yml`, `install.sh`).

**Session only:** no shell profile edited. A sandbox file sets `PATH`, `GOTOOLCHAIN=local`, and `GOPATH`, `GOCACHE`,
`GOMODCACHE` and `HOME` under the sandbox folder, and is sourced by each command.

```
$ which go
/home/harsh/go-toolchains/go1.27.4/bin/go
$ go version
go version go1.27.4 linux/amd64
$ go env GOROOT GOTOOLCHAIN GOPATH GOCACHE
/home/harsh/go-toolchains/go1.27.4
local
/tmp/w11c-sandbox.8lBX1W/gopath
/tmp/w11c-sandbox.8lBX1W/gocache
```

**Before this was set up** (12:26-12:35), the run had downloaded Go 1.26.2 from go.dev into its sandbox, without
verifying the tarball's checksum, and used it for a baseline test run and early builds. That copy was deleted and
the baseline and every later build and test were run again on 1.27.4.

**Undo:** `rm -rf ~/go-toolchains/go1.27.4` (the owner's copy; nothing else refers to it).

## Live gateway
Read only, at the start (12:26 IST) and at the end.

| | start | end |
|---|---|---|
| `mcpproxyd` | pid 3176, started Fri Dec 18 15:27:30 | pid 3176, same start time, the only `mcpproxyd`; no service restarts |
| `sha256(~/.mcp-gateway/settings.json)` | `9d72f2d0…4062` | identical |
| `sha256(~/.mcp-gateway/config.yaml)` | `27fe96df…e187` | identical |

The session's shell had the live gateway's variables set (`MCPGW_HOME` among them). Every CLI call in the tests sets
or removes them, and the older live suites ran with `HOME` pointed at a stand-in folder, so they never read the real
`~/.mcp-gateway`.

## Revert
Nothing is deployed, so closing the PR is enough. After a merge: `git revert -m 1 <merge commit>`. A computer that had
installed a release with this: `mcp-gateway update rollback`; an older gateway ignores `cwd` and `probe`, so a
backend that depends on `cwd` would need its old command back.
