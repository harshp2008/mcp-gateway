# First release rollout (CC-gateway-release-rollout): stopped at the quality gate

**Outcome: nothing was published.** One Go test failed under `-race`. The run's rule was "if anything fails, stop and
report; do not publish", so there is no push, PR, merge, tag or GitHub Release.

## Metadata
- Date: 2026-12-05, 01:22 IST to about 01:30 IST.
- Model: Claude Sonnet 5.5 (effort asked for: high).
- Workspace: `<home>/mcp-gateway-repo`, branch `feat/versioning` at `a82681b` (the 5 commits `522f990..a82681b`).
- `origin/main` = local `main` = merge base = `c6af4cd` after `git fetch`: no rebase needed.
- Commits made by this run: this record and `STATUS.md` only, local on `feat/versioning`, **not pushed**.
- PR: none. Tag: none. Release: none. Release assets, sizes, SHA-256: none built.
- `gh auth status` ok. The repository is public.
- Not touched: the hub (rk3188-box), both laptops' installed gateway, services and settings files, systemd.

## Gates
| Gate | Result |
|---|---|
| `go build ./...` (fresh clone of upstream `5566d29` + the patch; Go 1.27.4 linux/amd64) | ok |
| `go vet ./...` | ok |
| `go test -race -count=1 ./...`, first run | **FAIL**: package `gateway`, `TestHubRefusesIncompatibleDeviceThenTakesItBack` |
| Python unit suites | 87/87 ok (versioning 22, multidevice 27, proxy 11, remote_approver 7, whoami_wiring 6, windows 14) |

Only the last 30 lines of the first Go run were kept, so its pass count and any earlier lines are not known. The
packages listed after `gateway` were ok.

Done afterwards to diagnose (these do **not** turn the gate green):
- The same test alone, `-race -count=300`: 0 failures.
- The whole suite again, `-race -count=1`: 538 top-level tests passed, 0 failed, 1 skipped; 258 subtests passed;
  16 packages ok, 10 with no test files. `gateway` 129 passed; `cmd/mcpproxyd` 31 passed, 1 skipped.

## The failure
```
version_test.go:90: state: {Name:main-laptop ... State:up ... Reason: ... Version:0.1.0 Protocol:1 UpdateNeeded:true}
```
Cause, a race in the test: `probe()` (health.go) sets `UpdateNeeded` through `setVersion`, and only then does its
caller run `markDown`. The test waits for `UpdateNeeded` alone, then expects the state to be down at once. In
between, the device still shows `up` (the test's session had started it before the first probe).

Proof, on a throwaway copy: with a 100 ms sleep added after `setVersion` the test as written failed 20/20 with the
same message; with the change below (sleep still in) it failed 0/20.

Candidate fix (**not applied**; the test lives inside `patches/mcpproxy.patch`, `gateway/version_test.go`):
```diff
-	waitFor(t, "device refused", func() bool { return deviceState(hub, "main-laptop").UpdateNeeded })
-	st := deviceState(hub, "main-laptop")
+	var st gateway.BackendStatus
+	waitFor(t, "device refused", func() bool {
+		st = deviceState(hub, "main-laptop")
+		return st.UpdateNeeded && st.State == gateway.StateDown
+	})
```

## Architectures (checked, not built)
| Computer | CPU | Release file needed | Source of the fact |
|---|---|---|---|
| rk3188-box (hub) | armv7 | `linux-armv7` | records 2026-12-03 and 2026-12-04 |
| Main laptop | x86_64 | `linux-amd64` | `uname -m` here, and the probe below |
| OLD-LAPTOP | x86_64 | `linux-amd64` | not in any record; `devices_probe head /proc/sys/kernel/arch` |

The probe is read-only; it went through the hub and asked both laptops. `device_whoami` was tried first with the
hub's session code, which had expired. `scripts/release.sh` builds exactly these two architectures by default.

## Found while reading the code, for the next run (not tested)
1. Pushing a `vX.Y.Z` tag runs `.github/workflows/release.yml`, which creates the GitHub Release itself (built with
   Go 1.26.2, with attestation). Do not also run `gh release create`: push the tag, watch the run, check the assets.
2. That workflow runs two Python unit suites and no Go tests, so the Go gate has to be run by hand before tagging.
3. On the armv7 hub, `./install.sh` needs `--no-backends` (there is no dcg build for armv7; without the flag the
   installer stops unless `bin/dcg` exists).
4. `install.sh`'s own restore on failure puts back state files and `mcpproxyd` only, not the CLI, `approver.py` or
   the unit files. A manual pre-install backup must cover those.
5. Rolling back a first install must also stop and disable `mcp-gateway-updater`, or it updates the computer again.
   `update pin` cannot go back to a pre-versioning build: no release of it exists.
6. Do not pass `--yes` to `install.sh` on a laptop (it closes and reopens Claude Desktop without asking).
7. Main laptop has a second approver unit, `mcp-gateway-approver-rk3188-box.service` (popups for the hub);
   `install.sh` does not restart it.

## Bugs
- Open (blocks the release): the test race above.
- Open, product, from reading the code: a session that starts a device before the hub's first health probe uses it
  with no protocol check until a probe refuses it (up to the probe interval). No effect at 0.1.0, where every build
  speaks protocol 1; fix before the protocol number is ever raised.
- Process: none of the sandboxed work touched anything outside `/tmp/release-rollout-sandbox.4TvAdX`, which was
  deleted at the end. The unit suites clean up their own sandboxes. `/tmp/w11c-sandbox.yhLvNh` (from before the
  versioning run) was left alone.

- Process: the commit of this record first got a Co-Authored-By trailer, against your CLAUDE.md; it was amended at
  once, while local and unpushed.

## Skipped because of the stop
Release artifacts and checksums, push/PR/merge/tag/release, the real-release rehearsal (version, rollback, tampered
asset), `docs/RELEASING.md` with the manual install steps, and the acceptance suites.

## Revert
Nothing outside this repository changed. To drop this record before it is pushed: `git reset --hard a82681b`.

For a later run that has published and needs to withdraw 0.1.0 (computers that already installed it keep it):
```bash
gh release delete v0.1.0 -R harshp2008/mcp-gateway --yes
```
```bash
git push origin :refs/tags/v0.1.0
```
```bash
git tag -d v0.1.0
```
