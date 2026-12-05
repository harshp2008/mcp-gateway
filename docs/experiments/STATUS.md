# Status (newest record: 2026-12-05-release-0.1.1.md)

## Done
- [x] Website on the hub, default computer, relaxed mode, devices_probe, approvals from the website.
- [x] Versioning and automatic updates merged into `main` (PR 1, `365f58b`).
- [x] Two test races fixed (test code only); gate green: 5 `-race` suite runs in a row.
- [x] **Release `v0.1.0` published** (linux amd64 + armv7 + SHA256SUMS), built by the release workflow.
- [x] Rehearsed against the real release in a sandbox: first install, update, rollback, tampered file, pin.
- [x] `docs/RELEASING.md`: cutting a release, rolling back, first manual install.
- [x] First install by hand on all three computers (done 2026-12-05): hub and both laptops report 0.1.0, updater active.
- [x] `"repo_branch"` removed from the box's settings.json (done; the config check printed 0).
- [x] Fixed on branch `fix/0.1.1` (PR 3): the updater restarts the extra remote-approver units.
- [x] Fixed there: an offline computer keeps its last known version across hub restarts.
- [x] Fixed there: one slow or failed call no longer marks a computer offline; heartbeats decide (hub resilience).
- [x] Fixed there: the hub does not use a computer before it has heard its wire protocol.
- [x] PR 3 merged (`34bfd0e`); **release `v0.1.1` published** and its files verified (2026-12-05).

## To do
- [ ] Merge the docs PR with the 0.1.1 live checklist.
- [ ] Watch all three computers update themselves to 0.1.1 (RELEASING.md, live checklist), with chat Claude.
- [ ] During that rollout, check what could not be checked in a sandbox: the extra approver unit restarts on Main
      laptop; a call longer than 60 s from a real chat app; the armv7 binary on the box.
- [ ] Delete the merged branches when wanted (`feat/versioning`, `docs/release-0.1.0`, `hub-on-headless-arm-box`).
- [ ] Later: signature/attestation check on devices (L24); Windows/macOS/Android adapters and builds (experimental,
      not run yet); arm64 file; Go tests in the release workflow; newer action versions (Node 20 warning).
- [ ] Still open from before: the phone checklist; time a new Claude Desktop chat on the old laptop; delete
      `/tmp/w11c-sandbox.eTsyKG` and `/tmp/w11c-sandbox.rI9txV` on the box; `claude auth login` on the old laptop.

## Bugs
- A computer never reached since pairing has no tool list: a call to it is refused at once with the "offline" sentence,
  without the retry (noticed 2026-12-05, harmless).
- L24-L28.
- From before: merged `terminal_*` descriptions carry the main laptop's text; L20; `live_resilience.py` "call to dead
  backend" flake (did not happen in the 2026-12-05 run); plain `mcp-gateway desktop` still imports other local servers;
  the Funnel check of `/hub` was made from inside the tailnet only.
