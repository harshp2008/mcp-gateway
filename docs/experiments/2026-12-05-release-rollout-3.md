# Release rollout, third attempt (CC-gateway-release-rollout-3): v0.1.0 published

**Outcome: `v0.1.0` is released on GitHub and rehearsed in a sandbox. Nothing is installed on any real computer.**
Manual install steps: [../RELEASING.md](../RELEASING.md).

## Metadata
- Date: 2026-12-05, 01:54 IST to about 02:23 IST. Merge 02:01:37, tag push 02:01:49, release published 02:04:46.
- Model: Claude Sonnet 5.5 (effort asked for: high).
- Workspace: `<home>/mcp-gateway-repo`. `origin/main` was `c6af4cd` after `git fetch`: no rebase needed.
- Commits: `522f990 bec62c4 635db98 52a0cfe a82681b` (versioning), `f716fa2`, `3681bb2` (earlier records), `21e6325`,
  `3e297dd` (test fixes), merged as `365f58b` (merge commit, tree identical to `3e297dd`).
- PR: https://github.com/harshp2008/mcp-gateway/pull/1
- Tag: `v0.1.0` (lightweight) on `365f58b`.
- Release: https://github.com/harshp2008/mcp-gateway/releases/tag/v0.1.0 (not draft, not pre-release, is `latest`).
- Workflow run: https://github.com/harshp2008/mcp-gateway/actions/runs/47419507536 , succeeded first time (2m56s).
  The workflow created the release; `gh release create` was not run. No workflow change was needed (it already
  builds amd64, armv7 and `SHA256SUMS`).
- These docs: a small second PR from branch `docs/release-0.1.0` (after the tag, so not part of the release).
- Not touched: the box, OLD-LAPTOP, this laptop's installed gateway, any `settings.json`, systemd. No branch or tag
  deleted, no force push. No attribution trailers.

## Release assets
| Asset | Size (bytes) | SHA-256, first 12 | Attestation |
|---|---|---|---|
| `mcp-gateway-0.1.0-linux-amd64.tar.gz` | 7128231 | `a0936f452008` | 1 |
| `mcp-gateway-0.1.0-linux-armv7.tar.gz` | 6701542 | `336563586b13` | 1 |
| `SHA256SUMS` | 206 | `5af4ba539d6b` | |

- Downloaded with the updater's own `get_release` / `fetch` (unauthenticated); both archives match `SHA256SUMS`.
- `file`: amd64 is ELF 64-bit x86-64; armv7 is **ELF 32-bit LSB ARM**, `GOARCH=arm GOARM=7`, Go 1.26.2.
- Local run of the workflow's build before the tag (Go 1.27.4): same two names and `SHA256SUMS` (amd64 7408283 bytes
  `c55a550a5575`, armv7 6995604 bytes `ceb6ce949720`). Unpacked, only `bin/mcpproxyd` differed from the release
  (compiler version). `sha256sum -c`, `-version` and `updater.py selftest` ok.
- `gh attestation verify` does not exist in the installed `gh` 2.45.0; the attestations were counted through the API,
  not cryptographically verified.

## Test fixes (test code only, both inside `patches/mcpproxy.patch`)
| Commit | Test | Cause | Proof (throwaway copy, code under test slowed) |
|---|---|---|---|
| `21e6325` | `TestHubRefusesIncompatibleDeviceThenTakesItBack`, `TestOfflineClearsUpdateNeeded` | waited for the flag only, set before the device is marked down | 100 ms sleep after `setVersion`: old wait failed 20/20, wait for both 0/20 (attempt 1 record) |
| `3e297dd` | `TestConcurrentPumpsKeepDropOldestOrder` (upstream's) | slept 300 ms instead of waiting for the queues to drain | `enqueueS2C` slowed 300 us: old test failed 20/20, committed test 0/20 (re-run today) |

The flake rule (up to 3 more tests) was **not needed**: nothing else failed.

## Gate (on `3e297dd`'s tree; Go 1.27.4 linux/amd64, fresh clone of upstream `5566d29` + the patch)
| Batch | Result |
|---|---|
| `go build ./...`, `go vet ./...` | ok |
| Whole suite `-race -count=1`, run 1 | 538 passed, 0 failed, 1 skipped; 258 subtests; 16 packages ok, 10 without tests |
| run 2 | the same |
| run 3 | the same |
| run 4 | the same |
| run 5 | the same |
| `TestHubRefusesIncompatibleDeviceThenTakesItBack` `-race -count=50` | 50 passed, 0 failed |
| `TestOfflineClearsUpdateNeeded` `-race -count=50` | 50 passed, 0 failed |
| `TestConcurrentPumpsKeepDropOldestOrder` `-race -count=50` | 50 passed, 0 failed |
| Python unit | 87/87 (versioning 22, multidevice 27, proxy 11, remote_approver 7, whoami_wiring 6, windows 14) |
| The two suites the workflow runs, with an empty HOME | 22/22, 27/27 |

The live suites were not rerun (last: all pass on the versioning build, before these test-only changes).

## Rehearsal against the real release (sandbox: throwaway homes, ports 18840-18844)
Services were replaced by a small script (`MCPGW_RESTART_CMD`); `systemctl`, `loginctl`, `tailscale` and `sudo` were
trapped on PATH and **called 0 times**. The live gateway on 8765 answered before and after.

**Final run: 33/33.** The first run was 29/33: the harness read the updater's result word from the wrong stream; the
logs already showed the rollback and the rejection. Fixed in the harness, whole rehearsal rerun from empty homes.

- **A. First install over a pre-versioning hub** (`c6af4cd` build): release `install.sh --no-backends --no-desktop
  --no-funnel` succeeded (role kept); 0.1.0 runs; `mcp-gateway version` says 0.1.0; `settings.json` and `gateway.env`
  unchanged; first update check against GitHub "up to date (0.1.0)"; `repo_branch` removal worked; the backup rollback
  brought the old binary, CLI and gateway back.
- **B. `updater.py run` on 0.0.9 against GitHub:** downloaded, verified `a0936f452008...`, switched, healthy,
  restarted itself, said "up to date (0.1.0)" (about 11 s). `update rollback` to 0.0.9, skip, `now --force` back: ok.
- **B2. Pin:** `update pin 0.0.9` went back, `unpin` returned to 0.1.0. 0.0.9 came from a loopback fake server.
- **C. Unhealthy binary** (real 0.1.0 tree, gateway replaced by a script that passes `-version` then exits): rolled
  back after the 25 s test health limit (default 90 s); 0.0.9 answered; 0.1.0 then skipped.
- **D. One byte flipped** (offset 3564115), real `SHA256SUMS`: "checksum mismatch ... nothing installed"; version,
  binary and process unchanged. Control: the untouched file from the same server installed. armv7 flipped copy fails
  `sha256sum -c`.
- **Extra: first install over a pre-versioning device (role node): 6/6.**

## Not verified
- The armv7 binary has never been executed (RELEASING.md step a2 does it before anything changes).
- Nothing with real systemd units, Tailscale, the box, or hub plus devices following this real release.
- Windows, macOS, Android: experimental, not run yet.

## Bugs and snags
- Open: a hub may briefly use an incompatible device (STATUS.md); harmless at 0.1.0.
- Open, found while writing RELEASING.md (from the code): the updater restarts `mcp-gateway-approver` only, not extra
  remote-approver units such as `mcp-gateway-approver-rk3188-box.service`, which keep old code until restarted.
- Seen once: one rehearsal download from GitHub took about 2.5 minutes (the others about 1 s). It succeeded.
- The workflow prints a Node.js 20 deprecation warning for its actions.
- The command guard (dcg) blocked a wait loop and a `tar` with a glob; both were replaced by literal commands, and the
  backup command in RELEASING.md names the folder instead of a glob.
- The only sandbox, `/tmp/release-rollout-sandbox.tjPClE`, was deleted at the end. `/tmp/w11c-sandbox.yhLvNh` (older)
  was left alone.

## Revert
Nothing was installed, so there is nothing to roll back on any computer. To withdraw the release (computers that
already installed it keep it):
```bash
gh release delete v0.1.0 -R harshp2008/mcp-gateway --yes
```
```bash
git push origin :refs/tags/v0.1.0
```
```bash
git tag -d v0.1.0
```
To take the code back out of `main` (a new commit on a branch, then a PR; nothing is rewritten):
```bash
git revert -m 1 365f58b
```
