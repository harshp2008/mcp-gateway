# Experiment: one hub, several computers (CC-gateway-multidevice)

## FINAL REPORT
(written at the end of the run; see "Running log" below while in progress)

- Date: 2026-12-01, started 01:12 IST (unattended run; owner asleep)
- Model / effort: Claude Opus 5.5, high
- Workspace: /home/harsh/mcp-gateway-repo (dev copy of the patched source: `.work/src`, git-ignored)
- Upstream: hoophq/mcpproxy @ 5566d29d02165158a57164ff8c3c23dd895355cc, Go 1.27.4 (~/.mcp-gateway/go)
- Power at start: mains (ADP1 online=1)
- Start commit: `19a671a` (Record: final report). **Revert point: `git reset --hard 19a671a`.**
- Repo state at start: clean, 13 commits ahead of origin/main, `patches/mcpproxy.patch` == `git diff` of `.work/src` byte for byte.

## Baseline (before any change)

- Go, `go test -race -count=1 ./...` on `.work/src` (= patch at 19a671a): packages 16 pass / 0 fail (+10 without tests); **top-level tests 457 pass / 0 fail / 0 skipped; subtests 256 pass / 0 fail.**
- Live suites with the dev binary rebuilt from `.work/src` (sandbox homes, never the live gateway): `live_resilience.py` 28/28, `live_pairing.py` 27/27, `live_install.py` 18/18, `live_cimd.py` 36/36, `qr_selftest.py` 5/5.
- Nothing was red at the start.
- Tools on this machine: openssl 3.0.13, google-chrome, gdbus (Mutter IdleMonitor answers), ss, zenity, python3 -m pyflakes 3.2.0, python cryptography 41 (not used: the CLI stays stdlib-only). Missing: shellcheck, certutil (NSS tools), pwsh.

## Running log

### Done
- [x] 0. Read README, ARCHITECTURE, previous record, CLI, installer, approver, patch, units, tests; baseline (above).
- [x] 3A/3B/3C/3E/7 gateway core (`9bbeb16`): registry, session scope, unified tool names + `device` argument, footer, devices_* tools, scoped URLs + X-Device, picker, sticky, watchdog hints, session codes, resume after restart, device name in approval items, /device/ask + /device/report, trace. Go tests: 22 multi-device integration tests (`gateway/multidevice_test.go`, several in-process node gateways) + store unit tests + daemon tests.
- [x] CLI + approver + devwatch + live test (next commits): render, devices list/rename/forget/footer, connect devices, debug trace, whoami-server/-config, devwatch, doctor, approver popups.
- Checkpoint 02:05 IST: Go `-race` 494 pass / 0 fail (256 subtests); live_resilience 28/28, live_pairing 27/27, live_install 18/18, live_cimd 36/36, qr 5/5, **live_multidevice 36/36 (new)**, unit_multidevice 22/22 (new).

### To do
- 3F Windows node (written, untested), 3G optional proxy, docs (README, ARCHITECTURE, LIMITATIONS, MORNING-CHECKLIST), fresh-clone check, live upgrade, final report.

### Bugs found
1. (mine, caught by tests) `TestMDStickyReasksWhenAnotherDeviceIsMoreActive`: with a sticky device AND a different watchdog winner, the code used the watchdog's guess. Two signals that disagree must ask (popup). Fixed before commit.
2. (mine, caught by the full run) after narrowing the auto switch to paired devices only, `TestDeviceReportAuthAndSchema` built a hub with one device and expected multi-device on. Test now sets `enabled: true`.
3. (pre-existing, upstream test) `gateway: TestConcurrentPumpsKeepDropOldestOrder` failed once in a full `-race` run ("GET stream holds 1674 events, want 64") and passed 8/8 alone and in the next full run. It sleeps a fixed 300 ms for 4000 messages to drain; under full-suite load that is sometimes too short. Not touched by this run (no code path of it changed); not loosened.

## Decisions made without asking
- **D1. One tool name per tool + optional `device` argument** (when multi-device is on), instead of per-device prefixes. A prefixed name already fixes the device, so a `device` argument and `devices_use` would make no sense with prefixes. Names are the devices' own names (`terminal_run_command`); a tool missing on a device is refused with "X has no tool called ... It exists on: ...". A device's own `gateway_status` is listed as `device_gateway_status`.
- **D2. Auto switch counts only paired devices** (2+ → on). The hub's own tools do not count, so an existing hub with one device keeps today's prefixed names after the upgrade. Once on, the hub's own tools become one more computer (id = the hub's name).
- **D3. The session gate runs before any device logic.** An unapproved chat never sees device names and can never raise "use this computer?" popups.
- **D4. First call: hold while the popups are open (`first_call: "popup"`, default).** The person is at one of the computers and clicks; the held call then runs at once (one step). On a timeout (60 s) or when no popup can be shown, the answer is the plain "No device chosen yet ... Session code ... ask the user" sentence. `first_call: "code"` answers at once and leaves the popups open in the background (the spec's literal order). Both fail closed.
- **D5. `devices_use` binds the FIRST computer of a chat without a popup** (the user named it in the chat: the ask-in-chat fallback that works in every app, phone and Gemini included). Adding a second computer always needs a click on that computer (`devices_add`, or `devices_use` of a not-yet-allowed one).
- **D6. Sticky vs watchdog disagree → popup** (never the watchdog's guess). Watchdog alone decides only when one computer is ≥ 0.7 and every other is < 0.3.
- **D7. Picker cool-down:** after a picker ended without a choice, a retry within 15 s does not pop up again (the AI must ask the user first).
- **D8. Session codes are 6 digits** (the brief said NNNN: 4 digits); single use, 60 s, bound to one chat, refused when the chat already has a device, never logged.
- **D9. The device proves itself to the hub with the token it gave the hub at join time** (constant-time compare with the hub's stored device token). The hub itself uses its local admin token. No new secret, no new auth scheme. `/device/*` is on the tailnet port only, never Funnel.
- **D10. Sessions resume after a hub restart** when the scope file still has them and the caller's identity hash matches; the re-created session runs the client's own initialize again and lists tools through the normal pipeline, so the session gate applies exactly as for a new session. A killed session (rug pull) drops its scope and can never resume. Multi-device only (off = 404 as today).
- **D11. Scope file keys are SHA-256 of the session id**, identities are hashed too; mode 600; `Used` written at most every 5 minutes.
- **D12. `/mcp/all` allows every computer with none current**: the AI must pass `device` on every call (no picker). `/mcp/d/<id>` = that computer only. URL and header both present = intersection (may be empty: then nothing runs).
- **D13. `devices remove` now needs `--yes` too** (it is the same as the new `devices forget`).
