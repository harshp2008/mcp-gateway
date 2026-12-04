# Status (newest record: 2026-12-05-release-rollout-2.md)

## Done
- [x] Website on the hub, default computer, relaxed mode, devices_probe, approvals from the website.
- [x] `hub-on-headless-arm-box` is in `main` (`c6af4cd`).
- [x] Versioning and automatic updates on `feat/versioning` (`522f990..a82681b`), proven in sandboxes against a fake
      release server only. Linux only.
- [x] CPU of every computer confirmed: hub armv7, both laptops x86_64.
- [x] Test race in the two device-refusal tests fixed (`21e6325`, local): each ran 50/50 under `-race`.

## To do
- [ ] Fix the test race in `TestConcurrentPumpsKeepDropOldestOrder` (diff in the 2026-12-05 release-rollout-2 record),
      then 5 green `-race` suite runs in a row.
- [ ] Check the release workflow's build locally: both archives, SHA256SUMS, armv7 binary is 32-bit ARM.
- [ ] Push `feat/versioning`, PR, merge with a merge commit (no squash).
- [ ] Tag `v0.1.0` on the merged `main` commit; the workflow creates the release; check the 2 archives + SHA256SUMS.
- [ ] Rehearse against the real release in a sandbox: version, rollback on an unhealthy binary, tampered asset.
- [ ] Write `docs/RELEASING.md` with the manual first-install steps (see the notes in the first 2026-12-05 record).
- [ ] First install by hand: rk3188-box, then OLD-LAPTOP, then Main laptop last.
- [ ] After the hub's first successful update check: remove `"repo_branch"` from its settings.json, restart.
- [ ] Prove the real loop once with 0.1.1.
- [ ] Later: signature/attestation check on devices (L24); Windows/macOS/Android adapters and builds; arm64 file.
- [ ] Still open from before: the phone checklist; time a new Claude Desktop chat on the old laptop; delete
      `/tmp/w11c-sandbox.eTsyKG` and `/tmp/w11c-sandbox.rI9txV` on the box; `claude auth login` on the old laptop.

## Bugs
- **Blocks the release:** test race in `TestConcurrentPumpsKeepDropOldestOrder` (upstream test; sleeps instead of
  waiting for the pumps to drain).
- **Hub may briefly use an incompatible device** (harmless at 0.1.0: every build speaks protocol 1; fix before the
  protocol number is raised). A session that starts a device before the hub's first health probe marks it up with no
  protocol check, and calls run until a probe refuses it (up to the probe interval). A session started after a refusal
  also marks the state "up" again until the next probe, though calls stay blocked by the update-needed guard. From
  reading the code; no test covers it.
  Suggested fix: (1) before a session first uses a device whose protocol is not yet known, probe its health URL and
  refuse if incompatible; (2) in `markUp`, leave a device with `UpdateNeeded` down (a compatible probe or version
  report clears the flag first); (3) a Go test for each.
- An offline device shows version "unknown" after a hub restart; L24-L28.
- From before: merged `terminal_*` descriptions carry the main laptop's text; L20; `live_resilience.py` "call to dead
  backend" flake; plain `mcp-gateway desktop` still imports other local servers; the Funnel check of `/hub` was made
  from inside the tailnet only.
