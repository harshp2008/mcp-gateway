# Release rollout, second attempt (CC-gateway-release-rollout-2): stopped at the gate again

**Outcome: nothing was published.** The approved test fix works. Then run 3 of the 5 required `-race` suite runs failed
on a different test. The rule was "any failure: stop, diagnose, report, publish nothing", so there is no push, PR,
merge, tag or GitHub Release.

## Metadata
- Date: 2026-12-05, 01:37 IST to about 01:52 IST.
- Model: Claude Sonnet 5.5 (effort asked for: high).
- Workspace: `<home>/mcp-gateway-repo`, branch `feat/versioning`, based on current `origin/main` `c6af4cd` (fetched).
- `gh auth status` ok.
- Commits, all local, **not pushed**: `522f990 bec62c4 635db98 52a0cfe a82681b` (versioning), `f716fa2` (first
  attempt's record), `21e6325` (the test fix), then this record's commit.
- PR: none. Tag: none. Release: none. Release URL, assets, sizes, SHA-256: none.
- Docs were committed directly on `feat/versioning`; no docs PR.
- Not touched: the hub (rk3188-box), both laptops' installed gateway, services and settings files, systemd.

## Test fix applied (`21e6325`, test code only)
`gateway/version_test.go`, inside `patches/mcpproxy.patch`. The patch was regenerated from a patched checkout; the
same command first reproduced the old patch byte for byte, and only this file's section changed.
- New helper `waitRefused`: waits (5 s at most, 25 ms steps) until `UpdateNeeded` **and** state down; on timeout it
  fails with what it wanted and the last state.
- Used in `TestHubRefusesIncompatibleDeviceThenTakesItBack` (the one that failed) and in
  `TestOfflineClearsUpdateNeeded` (same flag-only wait).
- Not changed: `TestHubRecordsDeviceVersionAndLegacyIsCompatible` (waits for "up" before it asserts "up");
  `cmd/mcpproxyd/version_test.go` (already waits for both).

## Counts
Go 1.27.4 linux/amd64 (the release workflow pins 1.26.2), fresh clone of upstream `5566d29` + the committed patch.
`go build ./...` ok, `go vet ./...` ok.

Whole suite, `-race -count=1` (top-level tests; each run also had 258 subtests passed and 10 packages with no tests):

| Run | Passed | Failed | Skipped | Packages ok / failed |
|---|---|---|---|---|
| 1 | 538 | 0 | 1 | 16 / 0 |
| 2 | 538 | 0 | 1 | 16 / 0 |
| **3** | 537 | **1** | 1 | 15 / 1 |
| 4 | 538 | 0 | 1 | 16 / 0 |
| 5 | 538 | 0 | 1 | 16 / 0 |

- `TestHubRefusesIncompatibleDeviceThenTakesItBack`, `-race -count=50`: 50 passed, 0 failed.
- `TestOfflineClearsUpdateNeeded`, `-race -count=50`: 50 passed, 0 failed.
- Python unit: 87/87 (versioning 22, multidevice 27, proxy 11, remote_approver 7, whoami_wiring 6, windows 14).
- Diagnosis only (a throwaway copy **with the candidate fix below**; this is not the committed code): 12 more whole
  suite `-race` runs, 12/12 green, each 538 passed, 0 failed, 1 skipped.

## The new failure
`gateway.TestConcurrentPumpsKeepDropOldestOrder`:
```
s2c_drop_test.go:356: GET stream holds 722 events, want 64
```
- Upstream's own test (`s2c_drop_test.go` is not in our patch). Earlier records already list it as a flake. Our patch
  does change the code it exercises (`conn.go`); whether that makes it more frequent was not measured.
- Cause, a test race: the fake backend's channel buffers 8192 messages, so both senders (2000 each) finish whether or
  not the gateway has processed anything. The test then sleeps 300 ms and attaches the GET stream. If the gateway is
  still draining, later messages reach the stream live, on top of the 64 queued.
- Proof, on a throwaway copy: with `enqueueS2C` slowed by 300 µs per message the test as written failed 20/20
  (about 920 events); with the change below (slowdown still in) it failed 0/20.

Candidate fix (**not applied**):
```diff
 	wg.Wait()
+	// The sends only fill the backends' buffered channels: wait until both pumps
+	// have taken everything, or late messages reach the stream live.
+	for name, be := range bes {
+		waitFor(t, name+" drained by its pump", func() bool { return len(be.recv) == 0 })
+	}
 	time.Sleep(300 * time.Millisecond)
```
`waitFor` is bounded at 5 s and already used by the other tests. The 300 ms sleep stays: it covers the last message
each pump has taken but not yet queued.

## Not done because of the stop
Release workflow check and local release build (step 4), push/PR/merge/tag (5), release verification (6), rehearsal
(7), `docs/RELEASING.md` (8). No release binary was built, so the armv7 `file` check was not made. Step 9 (the product
bug in `STATUS.md`) is done. The notes for `RELEASING.md` are in the first attempt's record.

## Bugs and snags
- Open (blocks the release): the test race above.
- Fixed: the first attempt's test race (`21e6325`).
- The product bug (device used before its protocol is checked) is in `STATUS.md` with a suggested fix.
- The command guard (dcg) blocked a loop that redirected to a file name built from a variable; the five runs were
  written out with literal paths, as it suggested.
- The only sandbox, `/tmp/release-rollout-sandbox.Y3Y8RY`, was deleted at the end. `/tmp/w11c-sandbox.yhLvNh` (older,
  not from this run) was left alone.

## Revert
Nothing outside this repository changed. To undo the test fix (a new commit, nothing rewritten):
```bash
git revert --no-edit 21e6325
```
There is no release or tag to delete. If a later run publishes 0.1.0 and it has to be withdrawn (computers that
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
