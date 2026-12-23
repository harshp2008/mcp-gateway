# Security audit: sudo broker, gateway, hub, laptops, Android app (2026-12-23 18:33-19:00 IST)

Branch `fix/security-audit-20261223` (from `origin/feat/app-0.4` @ 5c796bb), worktree `/tmp/mcpgw-audit-wt`.
No deploy, restart, install or change was made on the hub or either laptop outside /tmp. Nothing tagged or released.
No real password, token, key or keystore was read, printed or stored; secrets below are named, never shown.

## Who ran what

| Machine | Specs | What ran there |
|---|---|---|
| Main laptop (hostname `harsh`, 100.78.225.111) | Intel Core Ultra 7 155H (22 threads), 22 GiB, Ubuntu 24.04.5 LTS | all code review, all edits, every test suite, read-only survey of its own state, SSH to the hub |
| Old laptop (`harsh-patel-asus-vivobook`, 100.107.154.125) | Intel Core i7-10510U (8 threads), 7.1 GiB, Ubuntu 26.04.1 LTS | read-only survey only (`/tmp/mcpgw-audit-tools/laptop_survey.sh`), figcraft check |
| Hub `rk3188-box` (100.102.147.28) | RK3188 armv7, Debian 13.8, kernel 6.18.66-kiui-test21 | read-only survey over `ssh root@` (ports, nft, sshd -T, Funnel/serve, perms, journal) |

Go toolchain: `~/.mcp-gateway/go/bin/go` on Main laptop. Patched tree built in `/tmp/mcpgw-audit-src`
(local clone of `~/.mcp-gateway/src`, upstream commit 5566d29, `git apply patches/mcpproxy.patch`).

## Test counts (exact)

| Suite | Before | After |
|---|---|---|
| Go `go test -count=1 -v ./...` (patched mcpproxy) | 614 top-level PASS, 872 incl. subtests, 0 FAIL, 1 SKIP, 17 packages ok | re-run after the commits (patch not modified): 614 top-level PASS, 872 incl. subtests, 0 FAIL, 1 SKIP, 17 packages ok |
| Python `tests/unit_*.py` | 120 tests OK (1 skipped) | 122 OK (1 skipped): unit_remote_approver 7 -> 9 |
| `tests/unit_sudo_broker.sh` | 68 PASS, 0 FAIL | 81 PASS, 0 FAIL |
| Android `testDebugUnitTest` (JAVA_HOME java-21) | 24 tests, 0 failures | 25 tests, 0 failures |

## Commits

1. `40217c2` Sudo broker: non-dumpable process, every password guess in the shared lockout, cached approval bound to the phones paired when the password was supplied, CLI pair/unpair in history, Content-Length check, docstring fix.
2. `726ade2` App updater: accept an APK Signature Scheme v3 key rotation (lineage from the installed key); any other key still refused.
3. `a426c8f` Approval text: invisible / direction-changing characters shown escaped (phone pending + history, PC tool and OAuth popups).
4. this record.

Revert everything: `git revert --no-edit a426c8f 726ade2 40217c2` (plus this doc's commit), or simply do not merge the branch.

## Scope covered

- Sudo broker (`gateway/sudo_broker.py`, 917 lines, read fully), `sudo_mcp.py` (full), `gateway/chattag.go` (full).
- Gateway: OAuth authorize/token/refresh/consent (authorize.go, token.go, consent.go), refresh store (hashed at rest),
  HTTP route table, hub website guard, device ask, pairing register, session codes, approver popups (approver.py),
  updater verification path (updater.py, grep-level).
- Hub: listening sockets, nftables, sshd effective config, root/mcpgw account state, Tailscale Funnel/serve map,
  state-dir permissions, unattended-upgrades, the 11:36Z outage in the journal.
- Laptops: non-loopback listeners (and a TCP reachability probe from the hub on LAN + tailnet), ptrace_scope,
  core_pattern, ~/.mcp-gateway perms, broker file perms, reboot-once helpers + GDM reset unit, broker state (keys only).
- Android: manifest (exported components, backup), network security config, GatewayClient tailnet rule,
  self-updater (hosts, redirects, SHA256SUMS, package/version/signer checks, TOCTOU), signing config.

## Not covered (be honest)

- The 21,850-line mcpproxy patch was NOT read line by line: dcg command guard, policy/overrides, devwatch proxy,
  hub<->device call path (devcall.go), backend launch (launch_linux.go), CIMD fetcher (SSRF limits), Windows paths.
- No fuzzing, no dynamic testing against the live hub, no dependency CVE scan (Go modules, Gradle, tsbridge.aar).
- `bin/mcp-gateway` (3,042 lines) only spot-checked; `updater.py` rollback logic not exercised.
- Android: PasswordVault, ApprovalActivity, EmbeddedTailnet and WatchService read only where grep pointed.
- No audit proves there are no vulnerabilities.

## Findings

Severity is for this setup (one owner, tailnet of own devices, hub on public Funnel).

### Fixed in this branch

| # | Sev | Where | Attack in plain words | Fix |
|---|---|---|---|---|
| F1 | High | sudo broker memory (Main laptop has `kernel.yama.ptrace_scope = 0`) | Any chat's shell runs as `harsh`; with ptrace_scope 0 it can attach to the broker (or read /proc/PID/mem) and copy the cached sudo password; a crash/`kill -SEGV` could also put it in an apport report. | `PR_SET_DUMPABLE 0` + core limit 0 at `serve` (and in sudo_mcp.py, which carries chat tags). Test: /proc/PID/environ refused. |
| F2 | Medium | `/v1/answer`, `/v1/bypass` confirm, `/v1/resupply` | Whoever holds (or steals) a phone token could try passwords forever (only pair/check counted). | All password guesses share the 5-in-10-min lockout. |
| F3 | High (bypass off) | cached approvals | A chat's shell runs `mcp-gateway-sudo pair x` (no password needed: it only edits the user-owned file), gets a phone token, then approves its own root command with the cached password (window is 720 min). | A no-password approval is accepted only from a phone paired when the password was last supplied; pending `needs_password` follows the asking phone. CLI pair/unpair now show in the phone history. |
| F4 | Low | `/v1/pair` (no token) | A tailnet peer sends `Content-Length: -1`; the broker reads until EOF (thread/memory held). | Negative/junk length -> 400. |
| F5 | Low | approval text | `echo safe` + U+202E + reversed text looks harmless on the phone/popup but runs something else. | Cf/Cc/Co/Cs/Zl/Zp characters shown as `\uXXXX` (display only). |
| F6 | Medium (blocks the key plan) | app updater | Not an attack: the first APK signed with a rotated key would be refused by the in-app updater, so the rotation plan would strand users on 0.4. | Accept a v3 lineage that starts at the installed key and ends at the APK's key. |
| F7 | Info | broker docstring | Said bypass dies on restart; code persists it (by design since resupply). | Docstring corrected. |

### Decisions for Harsh (not changed)

| # | Sev | Where | Attack example | Recommendation |
|---|---|---|---|---|
| D1 | Critical (structural) | chat shells = user `harsh` | A prompt-injected chat can read every user-owned secret: `~/.mcp-gateway/remote-approvers/rk3188-box.env` holds the HUB's approval token, so the chat can approve held calls on the hub, including an OAuth consent started by a stranger through Funnel. It can also rewrite `~/.local/lib/mcpgw-sudo/sudo_broker.py` (user-writable) and restart the user service, capturing the password at the next phone approval. | Move secrets the chat must not see out of the user's reach: run the broker as a system service with root-owned code and state (or a dedicated uid), keep the hub approval token out of the laptop user's files (or scope it to "trust" only for the local approver). Until then treat "same user" as "can do what the owner can". |
| D2 | High | bypass mode is ON on both laptops (`bypass_on: true`, window 720 min) | With bypass on, any process of the user can run any root command without the phone, including `/usr/local/sbin/mcpgw-reboot-once` as a plain `sudo_run` command (the "reboot-once always asks" rule only covers the dedicated action) or editing `/etc/gdm3/custom.conf`. | Keep bypass for short, deliberate windows; document that "never auto-approved" means "never via the reboot action", not "root cannot do it". Optionally add an auto-off timer for bypass. |
| D3 | High | `whatsapp-bridge` on `*:8080` (Main laptop; main.go line 778 `fmt.Sprintf(":%d", port)`) | Anyone on the same Wi-Fi (home now, Monash/hostel later) can POST `/api/send` (no auth in upstream main.go) and send WhatsApp messages as Harsh, or pull media with `/api/download`. Verified reachable from the hub at 192.168.1.32:8080 and over the tailnet (only a GET / probe was sent). | Bind it to 127.0.0.1 (one line in `~/Documents/whatsapp-mcp/whatsapp-bridge/main.go`) and/or block 8080 in ufw. Do it before using shared Wi-Fi. |
| D4 | Medium | `kernel.yama.ptrace_scope = 0` on Main laptop (old laptop: 1) | Any user process can read any other user process's memory (browser, gateway with its OAuth signing key, etc.). F1 protects only the broker. | Set it back to 1 (`/etc/sysctl.d/10-ptrace.conf`) unless a debugger workflow needs 0. |
| D5 | Medium | OAuth consent over public Funnel | A stranger adds `https://rk3188-box...ts.net/mcp` as a connector in THEIR Claude account; Harsh sees "claude.ai wants access" and clicks Approve thinking it is his chat. The stranger now has the hub and both laptops. The popup warns, but the app name/hosts are identical to the real one. Also: one attacker can keep the single consent slot busy (10/hour cap = connector setup DoS). | Add a "connect window": `/authorize` only raises a popup while the owner opened one (CLI/hub page, 10 min). |
| D6 | Medium | gateway updater + app updater trust GitHub alone | SHA256SUMS comes from the same release, so whoever can publish a release (stolen GitHub session/PAT, a malicious Action) ships code to every computer automatically (gateway) or on one tap (app). A compromised hub can also pin all devices back to an older release. | Sign releases with an offline key (minisign or `ssh-keygen -Y sign`), pin the public key in updater.py and the app. |
| D7 | Medium | Android signing key | The committed password is the public Android debug default, so the commit itself reveals nothing new; the real exposure is that the private key (`~/.config/mcpgw-android/signing.keystore`, a copy of a debug key) is protected only by that well-known password, and any debug build of any project on that laptop can be signed by the same key. Anyone who gets the file can sign "updates" (still needs a GitHub release + the user's tap). | Generate a new key with a strong password kept outside the repo (env or `~/.gradle/gradle.properties`), rotate with `apksigner rotate` + `--lineage` (v3, minSdk 29 is fine), ship F6 first, then remove the password from build.gradle.kts/README. |
| D8 | Low | approver tool popup truncates arguments at 1500 chars | A long command can hide its tail after "(truncated)". | Show head + tail, or refuse to approve truncated text without "show all". |
| D9 | Low | `self-update` default branch `feat/sudo-approval`; no signature | Running it without an argument downgrades the broker to an old branch. | Require an explicit branch or follow the release. |
| D10 | Low | fluidsynth `-is` on `*:9800`, Quick Share 33721 (LAN reachable) | LAN peers can drive fluidsynth's shell (load files, noise). | Bind fluidsynth to localhost if unused remotely. |
| D11 | Low | hub sshd `X11Forwarding yes`, `kernel.kptr_restrict = 0`; old laptop `*:3000` (tailnet-reachable) | Minor hardening only. | `X11Forwarding no`, `kptr_restrict=1`; confirm what serves :3000. |
| D12 | Low | session codes stored as unsalted SHA-256 of 6 digits | Readable only by mcpgw; hash adds nothing (1M guesses). | Harmless; HMAC with a key if it matters. |

### Good things confirmed (no action)

Root SSH key-only, password auth off, root/mcpgw passwords locked; nft default-drop on the hub; Funnel only exposes
/mcp, /token, /register, /authorize, /.well-known, icons; /hub, /pair, /join, /device, /approvals are tailnet-only and
the hub website refuses Funnel requests and non-loopback callers; PKCE S256 required, codes single-use and
client-bound, refresh tokens rotate and are stored hashed; CIMD subjects get a per-sign-in suffix; chat tags are
HMAC'd server-side and stripped from client input; state files 600; broker socket 600 + peer-uid check; reboot-once
helpers and flag dir root-owned 755; Android: allowBackup=false, only launcher + boot receiver exported, updater
https + host allowlist + manual redirects + SHA-256 + package + versionCode + signer checks, re-hash while copying
into the install session.

## Other items asked about

- Hub Tailscale drop ~11:36-11:38Z: tailscaled logged connection resets to the control plane and two DERP servers
  from the hub's uplink, then recovered; the gateway marked both laptops down/recovered. Availability only; the
  gateway failed closed (Bad Gateway). Not security-relevant. (The 0.1.3 auto-update at 11:44-11:46Z is a separate event.)
- Old laptop figcraft backend exits 2: `figcraft-cli 0.21.0 mcp` now refuses to start without
  `--automation-read-root` and `--automation-write-root`; the backend config has `["/usr/bin/figcraft-cli", "mcp"]`.
  It fails closed (good). Fix: add the two root folders to the backend command (choose folders deliberately: they are
  the only places agents may read/write).

## Before releasing 0.1.4

Blockers: merge F1-F5 (broker), D3 (whatsapp bridge bound to localhost, a laptop change), decide D1/D2 wording in
SUDO.md at least (it currently claims same-user code can only ask). After: D4-D12, F6 before any key rotation, D6/D7.
