# Status (newest record: 2026-12-05-release-rollout.md)

## Done
- [x] Website on the hub, default computer, relaxed mode, devices_probe, approvals from the website.
- [x] `hub-on-headless-arm-box` is in `main` (`c6af4cd`).
- [x] Versioning and automatic updates on `feat/versioning` (`522f990..a82681b`), proven in sandboxes against a fake
      release server only. Linux only.
- [x] CPU of every computer confirmed: hub armv7, both laptops x86_64.

## To do
- [ ] Fix the test race in `TestHubRefusesIncompatibleDeviceThenTakesItBack` (diff in the 2026-12-05 record), rerun
      all gates.
- [ ] Push `feat/versioning`, PR, merge with a merge commit (no squash).
- [ ] Tag `v0.1.0` on the merged `main` commit; the workflow creates the release; check the 2 archives + SHA256SUMS.
- [ ] Rehearse against the real release in a sandbox: version, rollback on an unhealthy binary, tampered asset.
- [ ] Write `docs/RELEASING.md` with the manual first-install steps (see the notes in the 2026-12-05 record).
- [ ] First install by hand: rk3188-box, then OLD-LAPTOP, then Main laptop last.
- [ ] After the hub's first successful update check: remove `"repo_branch"` from its settings.json, restart.
- [ ] Prove the real loop once with 0.1.1.
- [ ] Later: signature/attestation check on devices (L24); Windows/macOS/Android adapters and builds; arm64 file.
- [ ] Still open from before: the phone checklist; time a new Claude Desktop chat on the old laptop; delete
      `/tmp/w11c-sandbox.eTsyKG` and `/tmp/w11c-sandbox.rI9txV` on the box; `claude auth login` on the old laptop.

## Bugs
- **Blocks the release:** test race in `TestHubRefusesIncompatibleDeviceThenTakesItBack`.
- A device started by a session before the first health probe is not protocol-checked until a probe (no effect while
  every build speaks protocol 1).
- An offline device shows version "unknown" after a hub restart; L24-L28.
- From before: merged `terminal_*` descriptions carry the main laptop's text; L20;
  `TestConcurrentPumpsKeepDropOldestOrder` flake; `live_resilience.py` "call to dead backend" flake; plain
  `mcp-gateway desktop` still imports other local servers; the Funnel check of `/hub` was made from inside the
  tailnet only.
