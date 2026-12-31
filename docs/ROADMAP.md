# Roadmap

Approved by Harsh on 2026-12-23, in this order. Each item is done on its own branch, with tests run after every step
and an experiment record in `docs/experiments/`. The backlog at the end is not scheduled.

## 1. Install and update design (phone app and gateway)

**Status (2026-12-26): merged (PR 12), released in 0.5.0.** Done: one version
(0.5.0) with a versionCode that only goes up and `app.json`; the new private key with v3 rotation; `mcp-gateway app`
(list / identify / install / update / pair / forget); the plug-in watcher in the updater service with laptop popups;
the in-app updater on app.json with the mobile-data question and the 2027 note; docs. The rotated APK (0.5.0+ key)
has been installed and opened on the tablet (`SM-X616B`, 0.7.3 in `docs/experiments/2026-12-26_1335_release-0.7.3.md`).
Left: updating the phone (`SM-A556E`, still listed as open in `docs/experiments/STATUS.md`); adb on the TV box (`apt install adb`, not done); the hub
website's Phones page (offers wait in `mcp-gateway app list` there for now). Record:
`docs/experiments/2026-12-23_2243_app-install-update.md`.

No Google developer registration. The main way to install the phone app, for everyone, is from a laptop over ADB
(USB, or wireless debugging). The app gets a new private signing key through APK Signature Scheme v3 key rotation, so
nobody has to uninstall; the updater's lineage support ships first (done in audit fix F6, 0.1.4). Gateway and app get
one shared version number, and the app's versionCode only ever goes up. A new `mcp-gateway app` command
(list / identify / install / update / pair / forget) and a plug-in watcher: when a known phone is plugged in, it is
updated silently if the app is installed, asked first before a first install, and "Identify" makes the phone show
itself (like UScreen Pro). The in-app updater stays optional and asks before a ~45 MB download on mobile data. Note:
from 2027 Android needs a one-time "advanced flow" on the phone before an unregistered app can update itself; updates
over ADB from a laptop never need it. Check that adb works on the TV box hub. (The 0.7.4 APK is 46,266,469 bytes, about 44.1 MiB; `docs/experiments/2026-12-26_2339_release-0.7.4.md`.)

## 2. Easy setup for all three roles

**Status (2026-12-24): merged (PR 16), released in 0.6.0.** Done:
`mcp-gateway setup hub|laptop|app` (gateway/easysetup.py, gateway/tui.py: arrow-key menus and checklists through
/dev/tty, numbered fallback, `--yes`, flags, answers files, no-terminal defaults, re-runnable), the one-line
bootstrap in install.sh (progress, stall detection, resumed retries, slow-GitHub messages, SHA-256), doctor in
sections per role, docs/SETUP.md, tests/unit_setup.py and tests/unit_bootstrap.py (in CI). A fresh setup of a hub
and a laptop that joins it was timed in two containers on the old laptop (`--yes` and through a pty). Left: a run
on the real TV box over SSH and with a real phone for `setup app` (nothing real was touched); the bootstrap only
reaches `setup` once 0.6.0 is published (before that it runs the latest release's installer). Record:
`docs/experiments/2026-12-24_0150_easy-setup.md`.

One command per role: `mcp-gateway setup hub` (headless, over SSH), `mcp-gateway setup laptop`, and the app. Arrow-key
menus and proper text inputs (a small TUI if that is simpler), a non-interactive flag for headless installs, clear
pairing steps, and a `doctor`/check command that says what is wrong and how to fix it. Slow downloads handled the way
spawn-at's installer does it: retries, resume, a progress bar and plain "this is slow" messages. Test a fresh setup on
the old laptop in a separate user or a container, and time it.

## 3. Encryption review

Every link encrypted and authenticated, and checked: phone app to broker (Tailscale WireGuard), laptop to hub, chats
to hub (TLS), and LAN pairing. No plaintext on the LAN. Keys pinned so an evil-twin Wi-Fi or a man in the middle
cannot pose as the hub, a laptop or the phone.

## 4. Cleanup pass

**Status (2026-12-30): done (PR 42, merged 30 Dec, released in 0.7.7); record
`docs/experiments/2026-12-30_1210_cleanup.md`.**

Remove dead code (find it with gortex `find_usages`), give the repository a clear folder layout, and comment the code
so a person can read it, not only an AI. Run the full tests after every step, revert any step that breaks a test, and
record what was removed and why.

## 5. Full-codebase vulnerability review

A review of everything, including what the 2026-12-23 audit did not read (the 21,850-line mcpproxy patch, dcg guard,
policy, devwatch proxy, hub-to-device calls, backend launch, CIMD fetcher, the CLI, the updater's rollback, the rest of
the app), with fixes and tests for each finding.

## 6. Platform split

One shared helper interface (elevation, services and autostart, reboot-and-log-in, paths, notifications, device
discovery) with one adapter per OS: Linux implemented, Windows and macOS as stubs. Each OS's package contains only its
own adapter, so a Linux install carries no Windows or macOS code. Measure size, CPU and RAM before and after. Known
pitfalls to design around: Windows UAC cannot take a piped password and has no GDM-style one-boot auto-login; macOS
has TCC and SIP, launchd instead of systemd, and the keychain.

## 7. Safe log-in after a crash, and the reboot helper's setup

**Status (2026-12-26): merged (PR 29), released in v0.7.2. The relogin path is Tested on Main laptop (manual test
passed 26 Dec 13:43 IST). Released in v0.7.4: the saved password filled in after a fingerprint (PR 35, record
2026-12-26_1652), and "Log back in without asking" (a timer, off by default: while it runs, a chat asking through the
gateway logs in after a crash without the tap; broker 0.1.6; PR 36, record 2026-12-26_1744).** Plan:
[plans/safe-login.md](plans/safe-login.md); how it works, support table and the manual test: [REBOOT.md](REBOOT.md).
Done: the block (plain `sudo_run` never reaches the reboot/log-in helpers), one login-backend interface with GDM built
(and since the reboot-setup run, 30 Dec, SDDM, LightDM, greetd and KWallet built and container-tested, Experimental /
not tested on hardware; Windows and macOS stubs in code), support levels, `mcp-gateway setup reboot`, local feature switches and
the remote on/off API, crash detection (session crash and unclean boot), the signed phone answer, camera peek, the app
screen, the watchdog plan (not applied). Left: a crash test on the old laptop (tested 2026-12-30, passed after four fixes now in 0.7.5);
the 0.7.4 saved-password variant on a real laptop; Harsh's yes for the watchdog; the
app's feature switches (gateway-reboot-app-toggle); a hardware test of SDDM, LightDM or greetd. Update
(2026-12-30): the old laptop (Ubuntu 26.04) restart passed on 0.7.4 and its crash log-in passed at 14:06 IST with
four fixes now in 0.7.5 (record `docs/experiments/2026-12-30_1336_old-laptop-reboot-crash-login.md`). Records:
`docs/experiments/2026-12-25_1156_crash-login.md`, `docs/experiments/2026-12-30_1102_reboot-setup.md`.

## Backlog (not scheduled)

- **Claude Code permission prompts on the phone** (Harsh, 31 Dec 01:51 IST): released in
  0.7.7 (PR 48, docs/PERMISSIONS.md). Switching it on for his own and the queue's sessions: record
  2026-12-31_0428_permission-hook-on. Later: "Yes, and always allow" from the phone.

- **Secret vault: agents fill passwords without ever seeing them** (Harsh, 29 Dec 2026).
  - Store more than the sudo password: Google and other account passwords, in an existing open-source password
    store if one fits (candidates to check: KeePassXC, Vaultwarden/Bitwarden, pass, the desktop Secret Service).
  - An agent can only ask for a stored password to be typed into the field, approved like sudo today. The value
    is never returned to it.
  - Passwords that show up in screenshots or any other output are detected by a local model and filtered out.
  - Design note (Claude's suggestion, not decided): also blank exact matches of stored secrets before the model
    pass, since a model alone can miss one. Check first what Google allows for reading saved passwords.
- **Opt-in sudo command review.** Stage 1: static rules. Stage 2, only for commands stage 1 flags: a read-only
  investigator that weighs evidence the asking AI cannot fake (the repository's files, Harsh's own messages, past
  approvals) above the AI's stated reason or transcript. Stage 3: remembered approvals per project or command
  pattern. It never auto-allows and never auto-denies: it holds the request and asks the phone, showing the session
  ID, the AI's reason and the reviewer's notes. If the reviewer fails, the human is asked.
- **Camera check around an automatic log-in (OpenCV)**: use the existing camera peek with OpenCV to check whether
  anyone is around before or after a "without asking" log-in (item `gateway-crash-login-bypass`, later backlog).
- **AirDrop-style LAN pairing** with a short code, plus a desktop GUI.
- **App features planned, not built** (ideas that used to be kept as empty packages under `features/` in the app; each
  would be its own screens on top of `core/GatewayClient`):
  - Screen: view a paired computer's screen from the phone over Tailscale (a low-rate frame stream from the broker or a
    sibling service; keep it light for the Android TV box).
  - Files: browse and fetch files on a paired computer, or let a computer reach the phone's storage.
  - Tools: call the gateway's MCP tools from the phone, typing the arguments.
- **Screen share over Tailscale**, peer to peer.
- **Control the phone from the laptop** (Harsh, 30 Dec 2026). The phone already controls the laptop; it should work
  the other way too. In his words: "if we can control our laptop, we should be able to control our phone and run
  certain functions on our phone."
  - Wanted: ring the phone ("ring my phone for me", instead of logging in to the hub website to find it), volume, and
    notifications, so an agent can read a one-time code that just arrived, if he allows it.
  - Every function can be switched off on its own, or all of them; some people will not want notification syncing.
  - Security questions to answer before building (open):
    - A chat obeys text it reads (mail, web pages). Where does each permission live? Claude's suggestion: on the
      phone, every function off until turned on there, so neither a chat nor a computer can turn one on.
    - One-time codes open other accounts. Which notifications may never leave the phone (banks, the gateway's own
      approval and sign-in notices)? Should reading one need a tap each time, and be shown on the phone afterwards?
    - Notification text would reach the AI provider's chat history and possibly logs. What is filtered on the phone,
      and what is never written down?
    - No function may tap the screen or answer an approval, or a chat could approve its own requests.
    - Switching off on the phone must work when the hub or a computer is compromised or offline.
    - Do this after the open security review findings are settled.
- **Keep working when the hub dies, or with no hub** (Harsh, 30 Dec 2026). Another device takes over, using
  [ClipSync Lab](https://github.com/harshp2008/clipsync-lab)'s approach or a slightly modified one. He accepts that it
  will be less elegant than having the hub.
  - Starting point: ClipSync Lab's `meshcore/` elects a new hub and fails back. As of its docs (18 Dec) this was
    measured on loopback only, never across real machines, and the Android side is designed, not built.
  - Open questions: connected apps point at the hub's address, so what address survives a takeover? Sign-in keys,
    trusted chats and computer tokens live on the hub; which paired devices may hold a copy, given each copy is one
    more thing to steal? What stops two hubs acting at once? Where do phone approvals go?
- **Tell the agent when a long job is done** (idea, not decided, not to be built yet).
  - Wanted: a long-running process reports progress and wakes the AI agent when done.
  - Facts checked 30 Dec 2026:
    - MCP Tasks extension, Claude Code 2.1.304+: polls a long tool call and returns the result to the running session; interactive sessions only, not `claude -p`.
    - MCP Events extension (SEP-3415 final, extension in beta, protocol 2026-07-28): lets a server wake a client. In Claude Code it is public beta: 2.1.345+, Pro/Max/Ultra sign-in, local interactive terminal, `CLAUDE_CODE_EXPERIMENTAL_MCP_EVENTS=1`, not through claude.ai connectors.
    - Claude Code Channels: research preview, only allowlisted plugins without a development flag, events arrive only while the session is open.
  - None of these today wakes a claude.ai chat through this gateway.
  - Likely first step if ever built: MCP Tasks on the gateway's own long commands, since it needs no new client setup.
  - Also check whether the pinned mcpproxy base passes protocol 2026-07-28 and the extensions through: not checked.
  - Sources: https://code.claude.com/docs/en/mcp.md , https://code.claude.com/docs/en/channels , https://modelcontextprotocol.io/extensions/events/overview
- **The hub approves new devices, turns key expiry off and removes old copies** (proposal, needs Harsh's yes; record
  `docs/experiments/2026-12-31_0608_onboarding-tailscale-fix.md`, section "Can the hub mint pre-approved keys?").
  - Not built: pre-approved **tagged** auth keys from an OAuth client. A tag "removes any user-based authentication"
    (Tailscale's tags page), and the sudo broker pairs only a device signed in as the same Tailscale user
    (`same_tailnet_owner`), so a tagged phone could not pair without loosening that check; and a phone not yet on the
    tailnet cannot ask the hub for a key.
  - What could be built: an OAuth client with only the `devices:core` scope held by the hub, used when the device
    asks from inside the tailnet (it can, once approved) or the owner asks on the hub website: `POST
    /api/v2/device/{id}/authorized`, `POST /api/v2/device/{id}/key {"keyExpiryDisabled": true}`, `DELETE
    /api/v2/device/{id}` for an old copy. The secret does not expire and can approve and delete any device, so it
    would be kept with the hub's other secrets (a file only the hub's user can read), and the website action would
    need the owner's sign-in.
- **Every device on the newest version**: once tests have settled and a release has a version number, install it on every device (hub, both laptops, sudo helper, root helpers, phone, tablet) and check each one, so none lags.
- **Open decisions from the 2026-12-23 audit** (`docs/experiments/2026-12-23_1833_security-audit.md`):
  - D1: chat shells run as the user, so they can read user-owned secrets and rewrite the broker; move the broker and
    secrets out of the user's reach.
  - D2: bypass is on on both laptops and approves everything; keep it short, maybe an auto-off timer. **Auto-off timer built** in broker 0.1.1 (default 2 h; `"No limit"` optional in 0.1.2; custom lengths in 0.1.5).
  - D3: whatsapp-bridge listens on `*:8080` with no auth; bind it to 127.0.0.1 before using shared Wi-Fi.
  - D4: `ptrace_scope = 0` on Main laptop lets any user process read others' memory; set it back to 1.
  - D5: an OAuth consent over public Funnel can be started by a stranger; add a "connect window". **Built** on branch
    `feat/connect-window` (`docs/experiments/2026-12-23_2020_connect-window.md`), released in 0.1.5.
  - D6: both updaters trust GitHub alone; sign releases with an offline key and pin it.
  - D7: the Android key is a copy of a debug key with the public default password; rotate to a strong new key. **Done** in 0.5.0 (v3 key rotation, cert `ea386e85...`, lineage from `61c2d6f5...`).
  - D8: the approver popup truncates long commands at 1500 characters; show head and tail. **Done, released in 0.7.8** (popup and hub website: start, end and "Show all"; `docs/experiments/2026-12-31_1026_status-tests-d8-d9-d12.md`).
  - D9: `mcp-gateway-sudo self-update` defaults to an old branch; require a branch or follow the release. **Done, released in 0.7.8** (broker 0.1.8 follows the newest release tag, never an older broker).
  - D10: fluidsynth `*:9800` and Quick Share are reachable on the LAN; bind fluidsynth to localhost.
  - D11: hub sshd `X11Forwarding yes`, `kptr_restrict = 0`, old laptop `*:3000`; minor hardening.
  - D12: session codes are unsalted SHA-256 of 6 digits; harmless, HMAC them if it matters. **Done, released in 0.7.8** (HMAC under `session-code.key`).
