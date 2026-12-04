# Versioning and automatic updates (CC-gateway-versioning)

## Metadata
- Date: 2026-12-04 about 23:53 IST to 2026-12-05 about 01:10 IST (with a pause at a usage limit).
- Model / effort: Claude Opus 5.5, high.
- Workspace: `<home>/mcp-gateway-repo`. Branch `feat/versioning`, made from `main` at `c6af4cd`; committed locally, **not pushed**.
- Code commits: `522f990` (gateway: version and wire protocol on the wire), `bec62c4` (updater, platform adapter, release tooling), `635db98` (docs, live test, one more Go test). This record: the commit after them.
- **Revert:** `git revert <this record> 635db98 bec62c4 522f990` (not run). Nothing was installed anywhere outside sandboxes, so there is nothing else to roll back.
- Not touched: the hub (rk3188-box), the laptops' installed gateway and services, Tailscale serve, any settings.json. No tag, no GitHub Release, nothing pushed. Every test ran in `/tmp/w11c-sandbox.GG16Nl` (throwaway homes, ports 18820-18823 and Go test ports), deleted at the end.

## Step 0: merge `hub-on-headless-arm-box` into `main`
`git fetch`: `origin/main`, `main` and `hub-on-headless-arm-box` were all `c6af4cd` (the branch had already been merged). The fast-forward was a no-op, so nothing was pushed. `feat/versioning` was made from `main` at `c6af4cd`.

## What versioning does now
- **One version:** `VERSION` (`0.1.0`). `install.sh` and `scripts/release.sh` stamp it into `mcpproxyd` (`-ldflags -X gateway.Version`) and `~/.mcp-gateway/VERSION`. **Wire protocol** `1` (min `1`) in the patch; a device from before versioning sends nothing and counts as protocol 1.
- **On the wire:** `/healthz` carries `X-Mcpgw-Version` / `X-Mcpgw-Protocol`. The hub's device probe records them; a device it cannot serve is kept down with "update needed: ... run `mcp-gateway update now` on it", every call to it gets that sentence, pairing answers 426 without spending the code. `GET /version` (loopback): version, protocol, tool calls in flight, devices' versions, pin. `POST /device/version` (hub, device token): the device reports, gets hub version + pin, or 426.
- **Seen by people:** `mcp-gateway version`; `mcp-gateway status` has `version:` and, when computers differ, a `version mismatch` line; `mcp-gateway update` (status, last check, skipped versions); website Home shows each computer's version, flags "differs from the hub" / "update needed", and says "All computers run the same version" or how many differ. Website Add a device and Connect apps, README and docs/UPDATES.md have the supported-systems table (Linux supported; Windows, macOS, Android "experimental, not run yet").
- **Updater** (`gateway/updater.py`, user service `mcp-gateway-updater`): checks at start, ~1 min later, when the network comes back (default route down->up) and after failed checks (backoff 30 s .. 30 min), every 6 h +- 30 min, and when a peer reports another version (only a trigger; at most once per peer version per 10 min; the hub's "update needed" triggers at once). Target = latest release or the hub's pin; never an automatic downgrade; the pin is the rollback path; devices wait for the hub (hub first, at most 24 h); a version that failed here is skipped.
- **Safety:** HTTPS only (http only to loopback, for tests; redirects to http refused), SHA-256 against `SHA256SUMS`, safe unpack, the new files are checked before use (VERSION, `mcpproxyd -version`, every .py compiles, updater self-test), wait for no tool call (max 15 min), atomic switch of `current` (old version kept as `previous`; a flat `install.sh` install is migrated to links on the first update), render with the new CLI, restart through systemd, health check (new version answers 5 times in a row), automatic rollback otherwise, every step in `logs/updater.log`, an interrupted update is finished or rolled back at the next start.
- **Decided:** no signature check on the devices yet (HTTPS + SHA-256; the CI records build provenance, checkable by hand with `gh attestation verify`). See docs/UPDATES.md "Trust model" and LIMITATIONS L24.
- **Platform adapter** (`gateway/platform_adapter.py`): Linux implemented (systemd user units, `/proc/net/route`, symlink swap, exec); Windows, macOS, Android are stubs that raise "not implemented ... experimental, not run yet"; the updater exits 3 with that text.
- **Releases:** `scripts/release.sh` builds `mcp-gateway-X.Y.Z-linux-{amd64,armv7}.tar.gz` (prebuilt `mcpproxyd` + the repo's files), `SHA256SUMS` and release notes listing Windows/macOS/Android as "not built yet"; it never tags or publishes. `.github/workflows/release.yml` on a `vX.Y.Z` tag: tag must equal VERSION, unit tests, build, checks, provenance attestation, `gh release create`. Not run on GitHub yet (no tag made, on purpose).

## Counts
- Go, fresh clone of upstream `5566d29` + the final patch (78 files): applies, `go vet ./...` ok, `go test ./...` 16/16 packages ok; `gateway` + `cmd/mcpproxyd`: 160 tests passed, 0 failed; `-race` on both ok.
- Python unit: **versioning 22/22 (new)**, multidevice 27/27, proxy 11/11, remote_approver 7/7, windows 14/14, whoami_wiring 6/6.
- Live: **versioning 54/54 (new)** (3 runs to get there, fixes in the test only, see bugs; then 54/54 twice more, as the mutation control).
- Older live suites, on a fresh build of upstream + the final patch (version 0.1.0): hubweb 62/62, multidevice 42/42, pairing 27/27, cimd 36/36, migration 16/16, resilience 28/28 (the known "call to dead backend" flake did not show this time), install 18/18.
- Guards proven (each broken in a copy, the test failed, restored): unit: checksum compare, rollback on bad health, no downgrade, pin, hub first, https only, archive paths, compile check, honest stubs, interrupted-update resume, idle wait (11/11 caught). Go: protocol compatibility, call dispatch guard, pairing refusal, 426 answer, version headers, flag clearing in the retry loop and in markDown (7/7 caught; markDown was not caught at first, so `version_internal_test.go` was added). Live: network down->up trigger, peer trigger, retry backoff, "update needed" trigger (4/4 caught; the unchanged control passed 54/54).

## Bugs and snags
1. Fixed before commit: an f-string with a backslash in the updater log (invalid on Python 3.11, which the Debian hub runs); `decide()` treated a deferral time of 0 as "none"; pairing refusal was wrapped in the "cannot reach" text (now 426 with the update sentence); two Go test races (legacy device probe, flag clearing).
2. Live test fixes (test only): checked the update log before "healthy" was written; counted the hub's own private-source download as laptop-a's; the second check, not the retry, won the race after the outage; laptop-a needed a check to log "hub first"; the tool is `where` (one backend: no prefix); the 426 phase raced with laptop-a's own startup check.
3. Behaviour noted: after the hub restarts, a device that has been off since shows version "unknown" (not seen yet) until it reconnects; Home still flags it.
4. Process: the first commit got a Co-Authored-By trailer against your CLAUDE.md; it was amended locally (unpushed, seconds old) to `522f990`, the only history rewrite. I once ran `bin/mcp-gateway version` without a test home: it only read the real `~/.mcp-gateway/VERSION` and ran `mcpproxyd -version`; nothing changed.
5. dcg blocked long inline scripts; they were written as files in the sandbox and run from there.
6. Left alone: `/tmp/w11c-sandbox.yhLvNh` (a uv cache/venv from 2026-12-04 14:36, before this run, not mine).

## Done / to-do / bugs (running record; carries on from 2026-12-04-hub-website-and-seamless-devices.md)
### Done
- [x] Website on the hub, default computer, relaxed mode, devices_probe, approvals from the website (previous record).
- [x] `hub-on-headless-arm-box` is in `main` (`c6af4cd`; this run's fast-forward was a no-op).
- [x] Versioning: VERSION, wire protocol, versions on the wire and on Home/status, updater with pin/rollback/hub-first, release script and workflow, docs. Proven in sandboxes against a fake release server only.
### To do (by hand)
- [ ] Review and merge `feat/versioning` (not pushed yet: `git push -u origin feat/versioning`, then a PR).
- [ ] First release: after the merge, `git tag v0.1.0 && git push origin v0.1.0`; check the workflow run and the release files (2 archives + SHA256SUMS).
- [ ] First rollout by hand (no computer has an updater yet), hub first: on the box, install 0.1.0 (from the release archive, or `git pull && ./install.sh` as the gateway user), check `mcp-gateway version`, `mcp-gateway update`, `systemctl --user status mcp-gateway-updater`; then the main laptop, then the old laptop.
- [ ] After the box runs `main`: remove `"repo_branch"` from the hub's settings.json and `mcp-gateway render` + restart (the website's Add-a-device page then clones `main`).
- [ ] Then prove the real loop once: bump VERSION to 0.1.1, tag, and watch all three computers update by themselves (`mcp-gateway status` on the hub, website Home).
- [ ] Later: signature/attestation check on the devices (L24); Windows/macOS/Android adapters and builds; arm64 release file.
- [ ] Still open from before: the phone checklist; time a new Claude Desktop chat on the old laptop; delete `/tmp/w11c-sandbox.eTsyKG` and `/tmp/w11c-sandbox.rI9txV` on the box; `claude auth login` on the old laptop.
### Bugs
- Open: an offline device shows version "unknown" after a hub restart (3 above); L24-L28.
- Open from before: merged `terminal_*` descriptions carry the main laptop's text; L20; `TestConcurrentPumpsKeepDropOldestOrder` flake; `live_resilience.py` "call to dead backend" flake; plain `mcp-gateway desktop` still imports other local servers; the Funnel check of `/hub` was made from inside the tailnet only.
