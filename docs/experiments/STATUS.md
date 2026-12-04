# Status (newest record: 2026-12-05-release-rollout-3.md)

## Done
- [x] Website on the hub, default computer, relaxed mode, devices_probe, approvals from the website.
- [x] Versioning and automatic updates merged into `main` (PR 1, `365f58b`).
- [x] Two test races fixed (test code only); gate green: 5 `-race` suite runs in a row.
- [x] **Release `v0.1.0` published** (linux amd64 + armv7 + SHA256SUMS), built by the release workflow.
- [x] Rehearsed against the real release in a sandbox: first install, update, rollback, tampered file, pin.
- [x] `docs/RELEASING.md`: cutting a release, rolling back, first manual install.

## To do
- [ ] First install by hand (docs/RELEASING.md): rk3188-box, then OLD-LAPTOP, then Main laptop last.
- [ ] After the box's first successful update check: remove `"repo_branch"` from its settings.json, restart (step a7).
- [ ] Prove the real loop once with 0.1.1 (all three computers update by themselves).
- [ ] Delete the merged branches when wanted (`feat/versioning`, `docs/release-0.1.0`, `hub-on-headless-arm-box`; the
      last one only after step a7).
- [ ] Later: signature/attestation check on devices (L24); Windows/macOS/Android adapters and builds (experimental,
      not run yet); arm64 file; Go tests in the release workflow; newer action versions (Node 20 warning).
- [ ] Still open from before: the phone checklist; time a new Claude Desktop chat on the old laptop; delete
      `/tmp/w11c-sandbox.eTsyKG` and `/tmp/w11c-sandbox.rI9txV` on the box; `claude auth login` on the old laptop.

## Bugs
- **Hub may briefly use an incompatible device** (harmless at 0.1.0: every build speaks protocol 1; fix before the
  protocol number is raised). A session that starts a device before the hub's first health probe marks it up with no
  protocol check, and calls run until a probe refuses it (up to the probe interval). A session started after a refusal
  also marks the state "up" again until the next probe, though calls stay blocked by the update-needed guard. From
  reading the code; no test covers it.
  Suggested fix: (1) before a session first uses a device whose protocol is not yet known, probe its health URL and
  refuse if incompatible; (2) in `markUp`, leave a device with `UpdateNeeded` down (a compatible probe or version
  report clears the flag first); (3) a Go test for each.
- The updater does not restart extra remote-approver units (`mcp-gateway-approver-<hub>.service`): after an update
  they run old code until restarted or rebooted. From reading the code.
- An offline device shows version "unknown" after a hub restart; L24-L28.
- From before: merged `terminal_*` descriptions carry the main laptop's text; L20; `live_resilience.py` "call to dead
  backend" flake; plain `mcp-gateway desktop` still imports other local servers; the Funnel check of `/hub` was made
  from inside the tailnet only.
