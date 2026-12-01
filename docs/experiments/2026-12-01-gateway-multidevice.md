# Experiment: one hub, several computers (CC-gateway-multidevice)

## FINAL REPORT (2026-12-01, 02:20 IST; connector re-check 08:26). Status: COMPLETE. Not pushed.

**1. What was built** (revert point `19a671a`)
| Section | Commit | In plain words |
|---|---|---|
| 3A registry + scope, 3B picker/sticky, 3C session codes, 3E scoped URLs/header, 7 trace (gateway side) | 9bbeb16 | From 2 paired devices on: one name per tool + optional `device`; each chat has its computer; refusals instead of guesses; "Ran on X" footer; popup on every online computer, first Accept wins; sticky computer per sign-in; session codes; a chat keeps its computer across a hub restart. |
| 3D watchdog | cff5389 | Activity hint per computer (sockets to AI hosts, idle time on Wayland). Only a number + signal names leave the computer. |
| CLI, popups, whoami, trace, doctor | c57813b | `devices rename/forget/footer`, `connect devices`, `whoami-server`/`whoami-config`, `debug trace`, `devwatch`, doctor lines; computer name in every popup; popups close when their question is gone. |
| 3F Windows node | dc4578d | `install.ps1` (node only) + Scheduled Tasks + PowerShell popup. Written, NOT tested on Windows. |
| 3G optional proxy | ec5d8e8 | Name-constrained CA, PAC with DIRECT fallback, dedicated Chrome profile. Off by default; tested only against local fakes. |
| Docs | 568dfb5 | README "Using several computers", ARCHITECTURE section, LIMITATIONS.md (L1-L16), MORNING-CHECKLIST.md. |
| Migration test | ffc7b40 | Old vs new CLI: identical output with one computer. |
| Hardening | 6fe14ce | device_whoami code reports limited to 10 per computer per minute. |
| Record + test cleanup | (this commit) | |

**2. Test counts**
- Go `-race`, before: 457 pass / 0 fail top-level, 256 subtests. After (fresh upstream clone + patch): **495 pass / 0 fail / 0 skipped**, 256 subtests, 16 packages.
- Python suites before: resilience 28/28, pairing 27/27, install 18/18, CIMD 36/36, QR 5/5. After: the same, plus **live_multidevice 36/36** (real hub + 2 real nodes), **live_migration 16/16**, **unit_multidevice 22**, **unit_proxy 11**, **unit_windows 14**, all passing, also from a fresh clone of the repo.
- Fresh-clone check: installer into a throwaway home exit 0, doctor ALL GOOD, patch applies to upstream 5566d29. Linters: `python3 -m pyflakes` clean, `go vet` clean on changed packages, gofmt clean. shellcheck not installed (not run).

**3. Verified vs UNVERIFIED** (strict)
- Verified here, with local stand-ins: everything in section 2 (several real gateway processes on one machine, fake approvers clicking popups, a local stdio device_whoami, fake HTTPS servers for the proxy).
- **UNVERIFIED:** any real second computer; claude.ai / Gemini / Claude Desktop session-id behaviour; which apps allow headers or the same server twice; the popup picker with real people on two machines; device_whoami inside the real Claude Desktop; the watchdog choosing correctly on real laptops; the proxy against the real sites; anything on Windows; Tailscale serve forwarding `/device` and `/mcp/d/...` subpaths (expected from how serve mounts paths, not tried). See docs/MORNING-CHECKLIST.md.

**4. Live upgrade** (02:06 IST): backup `~/gw-backup-20261201-0206/` (242 files, mode 700, each checked with cmp, README.txt with roll-back commands). `./install.sh --no-desktop --no-funnel`: 8/8 ok, one restart of both services. Trust list, OAuth clients, signing key and gateway.env byte-identical (sha256). Multi-device stays off (one computer). `mcp-gateway doctor`: **ALL GOOD** (31 ok lines, including the new multi-device, settings, watchdog, trace and proxy lines). Local `echo ok` with the trusted static client: ok. Pending popups after the restart: 0. Public `/mcp` without token: 401; `/mcp/d/x`: 404 (feature off). No error or panic in the logs since. Live source == patch. No roll-back needed.
- **Found during the check (not caused by this upgrade): the OAuth connector of this Claude Code session said "connection invalidated".** Cause: `oauth-refresh.json` did not exist, so no token had been issued since the previous run's upgrade (22:48). The connectors were still on tokens issued by the older binary, which kept refresh tokens in memory only, and those were lost at that 22:48 restart. When a token hits its 12-hour expiry it cannot renew. The previous report's "you do not need to reconnect anything" was therefore wrong for OAuth connectors. After a reconnect (the connector worked again at 08:26: `echo ok` exit 0, `gateway_status` 3 of 3 up since 02:06), `oauth-refresh.json` exists (mode 600, one grant), so future restarts keep sign-ins. **Any other OAuth connector (claude.ai, Gemini) that was connected before 22:48 yesterday will need the same one-time reconnect** when its token expires.

**5. Decisions for you:** D1-D21 below. The ones most worth a look: D4 (the first call waits for the popup; `first_call: "code"` is the brief's order), D5 (`devices_use` picks a chat's FIRST computer without a popup: the ask-in-chat path), D10 (sessions resume after a hub restart), D17 (gateway_status shows multi-device only when it is on).

**6. Push** (after review; not run): `git -C /home/harsh/mcp-gateway-repo push origin main`

- Date: 2026-12-01, started 01:12 IST (unattended run; owner asleep)
- Model / effort: Claude Opus 5.5, high
- Workspace: /home/harsh/mcp-gateway-repo (dev copy of the patched source: `.work/src`, git-ignored)
- Upstream: hoophq/mcpproxy @ 5566d29d02165158a57164ff8c3c23dd895355cc, Go 1.27.4 (~/.mcp-gateway/go)
- Power at start: mains (ADP1 online=1)
- Start commit: `19a671a` (Record: final report). **Revert point: `git reset --hard 19a671a`.** End commit: the commit that adds this report (see `git log -1`).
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

- [x] 3F Windows node `dc4578d`, 3G proxy `ec5d8e8`, docs `568dfb5`, migration test `ffc7b40`, whoami rate limit `6fe14ce`.
- [x] Fresh-clone check (02:02): all green (section 2 of the report).
- [x] Live upgrade (02:06): ALL GOOD (section 4 of the report).
- [x] Test hygiene: unit_windows and unit_proxy now remove their temp dirs even when a test fails; this run's leftover empty dirs in /tmp were removed (one unrelated large dir of another tool was left alone).

### To do
- Nothing left for this run. Your part: docs/MORNING-CHECKLIST.md, and reconnecting OAuth connectors older than 2026-11-30 22:48 when they ask.

### Bugs found
1. (mine, caught by tests) `TestMDStickyReasksWhenAnotherDeviceIsMoreActive`: with a sticky device AND a different watchdog winner, the code used the watchdog's guess. Two signals that disagree must ask (popup). Fixed before commit.
2. (mine, caught by the full run) after narrowing the auto switch to paired devices only, `TestDeviceReportAuthAndSchema` built a hub with one device and expected multi-device on. Test now sets `enabled: true`.
4. (mine, test) `unit_multidevice.py`: the test class `CLI` shadowed the `CLI` path constant; a fake `ss` counter was off by one; a trace expectation counted the initialize line. All test bugs; product code was right.
5. (mine, test) `unit_proxy.py` / devwatch_proxy: OpenSSL rejects `excluded;IP:::/0` for IPv6; the right spelling is `IP:::/::`. Found by the first test run (the CA could not be made at all), fixed before commit.
6. (mine, test) `live_multidevice.py` "laptop-1 got the same question" raced once: the simulated person on laptop-2 clicked within 0.2 s, so laptop-1's question was withdrawn before its simulated person saw it. That is the intended behaviour (first Accept wins, the others close); the simulated click now takes ~1 s. 36/36 twice after the fix.
7. (mine, test) `live_migration.py` first used the shared admin token, which needs the session popup; it now uses the trusted `claude-desktop` client like a real app.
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
- **D14. The watchdog runs inside the approver service** (`approver.py` keeps `mcp-gateway devwatch run` alive): it needs the desktop session for the GNOME idle monitor, and the approver is already the per-computer user service. It exits by itself when the computer is not part of a multi-device hub (retried every 10 minutes), so a standalone computer pays one short process start every 10 minutes and sends nothing.
- **D15. Watchdog score** (pure function, unit-tested): AI connection 0.35, QUIC-only 0.35, busy (≥ 2 KiB moved in the window) +0.3, input in the last 90 s +0.2, idle ≥ 10 min −0.4, gateway host seen in 10 min +0.1; without any AI connection the score is capped at 0.2. Reports every 20 s with the best score of the window.
- **D16. Popups that lost their question close by themselves** (all popup kinds, not only the device ones): the approver checks every second while a popup is open. A click on a question that is gone changes nothing and says "Too late". The approver now writes trust only after the gateway accepted the approval (before: also when the approve call failed). Stricter, same gate.
- **D17. gateway_status shows multi-device fields only when multi-device is on.** Off must be exactly as before (migration test asserts it), so on the live standalone install the new fields show in `doctor` (multi-device off, every setting, trace, watchdog signals, proxy), not in gateway_status.
- **D18. Windows:** node role only, Scheduled Tasks at logon (not at boot: a boot task needs the user's password stored). Without a Windows dcg build, the terminal backend is not added (fail closed). No activity hint on Windows (interface stub).
- **D19. Proxy trust in the dedicated profile only:** Chrome on Linux reads `$HOME/.pki/nssdb` for every profile, so a `--user-data-dir` alone is not a separate trust store. With `certutil`, the launcher gives Chrome a separate HOME whose NSS db holds the CA; without it (this machine), the per-launch `--ignore-certificate-errors-spki-list` flag (Chrome shows a warning bar). PAC is passed as a `data:` URL so it works even when the proxy is down (DIRECT fallback). Teardown deletes the dedicated profile too (its logins).
- **D20. The proxy's CA also excludes IP addresses** (name constraints `excluded;IP:0.0.0.0/0.0.0.0` and `::/::`), so it can never vouch for a bare address either.
- **D21. device_whoami code reports are rate-limited** to 10 per computer per minute.
