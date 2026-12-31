# Limitations register

Each entry: what it is, why, what to do meanwhile, and where a fix would go. "Unverified" means it was built and
tested against local stand-ins only, not against the real app or a real second machine.

## Versions and updates (2026-12-04)

**L24. Updates are verified by HTTPS + SHA-256 only, not by a signature.**
Why: `SHA256SUMS` comes from the same GitHub Release, so it catches broken or swapped downloads but not someone who can publish releases on the repository.
Workaround: protect the GitHub account and tags; the release workflow records build provenance, checkable by hand with `gh attestation verify`.
Future fix: a minisign/Ed25519 key pinned at install, or attestation checks on every device (docs/UPDATES.md, trust model).

**L25. Only Linux amd64 and armv7 have release files.**
Why: Windows, macOS and Android are "experimental, not run yet" (the updater has stubs there that say "not implemented"); arm64 builds but is not released.
Workaround: on an arm64 Linux computer the updater logs "release X has no file for this computer" and keeps the installed version; install by hand.

**L26. Updates on a device wait for its hub for at most 24 h, then go ahead.**
Why: a hub that cannot update must not hold its devices back forever. If the new release changed the wire protocol, such a device is refused by the old hub ("update the hub first") until the hub updates.
Workaround: `mcp-gateway update now` on the hub; or pin the old version on the hub.

**L27. A busy computer updates anyway after 15 minutes.**
Why: "wait until no command runs" has a maximum, or a computer that is always busy would never update. Calls running at that moment fail and say so.
Workaround: `"update": {"auto": false}` in settings.json, then `mcp-gateway update now` when it suits you.

**L28. Update (2026-12-31): releases `0.1.0` through `0.7.8` now exist.**
Earlier note (2026-12-04): "no tag or release exists yet; everything ran against a local fake release server, in sandboxes."
Current status: `v0.1.0` through `v0.7.8` are published (`docs/release-notes/`), and the laptops ran released `v0.1.1` (`docs/experiments/STATUS.md`). First-time manual rollout steps are archived in `docs/archive/2026-12-05-release-0.1.0-0.1.1-checklists.md`.

## Backend settings (2026-12-20)

**L29. `backend restart` applies one backend's own entry, and fails the calls running on it.**
Why: adding or removing a backend, and every other setting (policy, approvals, clients, devices), is read once at start.
Workaround: `mcp-gateway restart` for those; the restart command lists other backends whose changes are waiting.

**L30. A probe call skips the approval checks and the command guard.**
Why: it is the gateway's own health call, named by the owner in `settings.json`.
Workaround: probe only tools that read.

**L31. `cwd`: a `precheck` does not run in it, and `$` in the path is read as a variable.**
Why: the precheck runs as before; `config.yaml` expands `${VAR}` and `$VAR` everywhere.
Workaround: none needed for ordinary folder names.

**L32. Real gortex test status is inconsistent across earlier docs (corrected 2026-12-30).**
`docs/experiments/2026-12-20-backend-cwd-reload.md` and `docs/experiments/STATUS.md` say it was not tried with the real gortex (fake backends only), while `docs/release-notes/0.1.3.md` says "checked with the real gortex, `tests/live_gortex_real.py`" (that test script exists in `tests/`, with no gateway or gortex version recorded in the note).
Workaround: after installing a release, run `mcp-gateway backend add gortex --cwd FOLDER` and ask for `gateway_status`.

**L33. The phone app's Tailscale step was tested against Tailscale's test control server only (2026-12-31).**
Why: no fresh device on the real tailnet was free for it; device approval, key expiry and a second setup were acted
out on the control server, and the real Machines page was opened but not used (record 2026-12-31_0608).
The app also cannot approve the device, turn key expiry off or remove an old copy itself: Tailscale offers that only
in the admin page or its API (proposal in docs/ROADMAP.md, backlog).
Workaround: the step's buttons open the Machines page; the app comes back when it is done.

**L34. A long command's middle is only shown on request (desktop popup and hub website).**
Why: a popup has a screen's height, so both show the start and the end of the arguments and say how many characters are
left out; a caller can pad both ends to move something into the middle. The Windows popup (not tested on Windows) has
no full view and may clip even the shown part.
Workaround: press "Show all" ("Show all arguments" on the website) whenever the note appears, or Deny.

**L35. `self-update` counts a pushed release tag as a release (broker 0.1.8).**
Why: it reads your clone's `origin` with git, which has the tag before the GitHub release draft is published.
Workaround: name the version you want (`mcp-gateway-sudo self-update v0.7.7`), or use `mcp-gateway update helper`.

**L36. The session code key sits beside the codes it protects (audit D12).**
Why: both are mode 600 files in one folder, so the HMAC only helps if the code file leaks on its own (a copy, a paste,
a partial backup). Whoever can read the folder can still try all the codes.
Workaround: none needed; a code is bound to one chat and expires (12 h by default).

**L37. The hub's Tailscale key is bound by the hub's rules, not by Tailscale (optional feature, not released).**
Why: Tailscale's `devices:core` scope covers every device in the tailnet; the "only my new Gateway devices" rules are
the hub helper's code. Whoever gets root on the box can use the secret on the whole tailnet until it is revoked, and a
chat that can rewrite a laptop's user-level sudo broker can trigger the three actions within the rules.
Workaround: leave the feature off, or use the root-owned broker; revoke the client in the admin console if the box is
lost (docs/TAILSCALE_HUB_KEY.md).

## Multi-device (several computers behind one hub)

**L1. Device scoping is a seatbelt, not a security boundary.**
Why: anyone the hub trusts (any approved sign-in or token) can name any computer with `device`, `devices_use` or a scoped URL. Its job is to stop honest mistakes (the AI guessing the wrong laptop).
Workaround: the real protection is unchanged: OAuth, the approval popup, dcg. Don't give the hub to anyone you would not give every computer to.
Future fix: per-sign-in device allowlists in `gateway/devices.go` (`effectiveCap`) plus a matching popup option.

**L2. Session-id stability is unverified.**
Why: the scope is keyed by the MCP `Mcp-Session-Id`. Whether claude.ai / Gemini keep one id per chat, per turn, or share one across chats was not observable here.
Workaround: the footer on every result; `mcp-gateway debug trace on` + `show` tells you what your apps do (docs/MULTIDEVICE-CHECKS.md step 1). The sticky device per sign-in is only a suggestion in the refusal now (see L20).
Future fix: if an app shares ids across chats, key scopes by (session, something per chat) once one is found; if it rotates per turn, raise `sticky_hours`.

**L3. Which apps let you set a header or add the same server twice is unverified.**
Why: no real app was used. Static headers (`X-Device`) and scoped URLs (`/mcp/d/<id>`) only help where the connector form allows them.
Workaround: the popup and ask-in-chat work everywhere. The trace shows which headers arrive.
Future fix: none needed in code; record the answers in README.

**L4. Elicitation (the server asking the user a question in the chat) is not used.**
Why: only known to work in Claude Code.
Workaround: popups on the computers, the session-code text, `devices_use`.
Future fix: `gateway/devices.go` `choose()` could try elicitation first for clients that advertise it.

**L5. The activity hint (watchdog) is a guess (updated 2026-12-30).**
Why: it sees connections and idle time, not which window or chat you use. Two laptops with claude.ai open look alike; Gemini shares IP addresses with other Google services.
Current behaviour: since 2026-12-03 the activity hint **never chooses a computer** (`MD_DEFAULTS` in `bin/mcp-gateway`). It is only shown in `gateway_status`; `"watchdog": false` turns it off.
(Earlier text before 2026-12-03 said it decided when one computer was >= 0.7 and every other < 0.3.)
Future fix: better signals in `gateway/devwatch.py` (e.g. per-tab activity from a browser extension).

**L6. Phones and Gemini on the web give no local signal.**
Why: the request comes from Anthropic's / Google's cloud, and there is no software of ours on a phone.
Workaround: answer the question in the chat ("use Laptop 2"), or add one connector per computer.
Future fix: none on the hub side.

**L7. Windows is written but NOT tested on a real Windows machine.**
Why: no Windows machine was available. Only OS-independent parts are tested (`tests/unit_windows.py`), and the gateway cross-compiles for Windows.
Workaround: use Linux computers as devices; if you try Windows, run `mcp-gateway doctor` and read `logs\install-*.log`. Known gaps: starts at logon (not at boot); no activity hint; dcg for Windows may not exist (then no terminal tools, fail closed).
Future fix: `install.ps1`, `WindowsTasks` in `gateway/mcpgw_commands/services.py`, `WindowsPopup` in `gateway/approver.py`, a Windows `Watch` in `gateway/devwatch.py`.

**L8. The optional proxy is untested against the real sites, and the chat format may change.**
Why: tested only against local fake HTTPS servers with a throwaway CA. claude.ai/Gemini traffic formats are undocumented (and may be compressed or use WebSockets / HTTP/2 framing the substring match does not see).
Workaround: it is off by default and only ever a hint; when it stops matching it is silent and the popup decides.
Future fix: `tool_patterns()` / `Proxy.pipe()` in `gateway/devwatch_proxy.py`.

**L9. Claude Desktop (Electron) is not proxied.**
Why: Electron apps take proxy settings differently and pinning/trust would need changes inside the app.
Workaround: the `device_whoami` local tool covers Claude Desktop better anyway.
Future fix: none planned.

**L10. The hub cannot run anything on a computer that is off.**
Why: physics. A chat whose computer is off gets "Device X is offline (last seen …)" and nothing runs elsewhere.
Workaround: start that computer, or tell the AI to use another one (`devices_use`).

**L11. A standalone laptop that is off answers nothing.**
Why: there is no other machine to answer. Apps show a connection error.
Workaround: a hub on an always-on computer.

**L12. Foreground-window detection is not used.**
Why: unreliable on Wayland (by design, apps cannot see other apps' windows).
Workaround: input idle time from GNOME's idle monitor, which works on Wayland.

**L13. Tool lists are cached per chat by some apps.**
Why: after a device is added/renamed, an open chat may keep the old list (and old names in descriptions).
Workaround: start a new chat.

**L14. Tools named differently on different computers.**
Why: one name per tool uses each computer's own names; a computer with only one MCP server exposes bare names (`run_command`) while one with several uses `terminal_run_command`.
Workaround: give every computer the same set of servers; a call to a missing tool says where it exists.
Future fix: normalise names per backend in `unifiedTools()`.

**L15. Picker popups block the popup service for up to 60 s on each computer.**
Why: the approver shows one popup at a time.
Workaround: answer or ignore; it closes by itself when another computer answers.

**L17. An outage is noticed after 10 to 19 seconds, and a call caught in it can take a minute to give up.**
Why: since 0.1.1 only heartbeats decide whether a computer is offline (3 missed, 5 s apart), so one slow call no longer marks a healthy one down. A computer that stops or hangs still looks online until then. A call already running on it is given up a minute after it was declared offline (`device_lost_after`); a computer that answers heartbeats but never finishes a call is waited for up to `call_timeout` (15 min). The hub stays responsive meanwhile.
Workaround: none needed for safety (nothing runs on the wrong computer).
Future fix: none planned.

**L18. A headless hub's approvals depend on the PC that answers them.**
Why: the hub has no screen, so its OAuth-consent and session questions are answered by the remote approver on the owner's PC (`mcp-gateway approver remote add`). With that PC off or logged out, new sign-ins and new sessions of untrusted clients are refused at once (fail closed); already-trusted clients still reach online devices.
Workaround: add the remote approver on a second computer too; the first answer wins. Since 2026-12-04 the hub's website (Approvals page, e.g. on your phone over Tailscale) also answers, and while it is open the hub waits for it instead of refusing.

**L16. Session resume re-runs the client's initialize after a hub restart.**
Why: needed so a chat keeps its computer. For an untrusted caller the session popup appears again (same as a new session).
Workaround: none needed; `"resume": false` turns it off (then the client re-initializes as before).

**L19. FIXED 2026-12-03: `devices_remove` then `devices_use` moved a chat to another computer without a popup.**
Fix: a chat remembers every computer it had (`bound` in the scope). After `devices_remove`, `devices_use` of one of those needs no popup; any other computer needs the popup there, and `device_whoami` from another computer is refused. Tests: `TestMDRemoveThenUseAnotherComputerNeedsThePopup`, live_multidevice.

**L20. A chat whose app changes its MCP session id is asked again.**
Why: since 2026-12-03 nothing is guessed from the sign-in's last computer, so a new session id means a new chat: one more `device_whoami` call (Desktop, Code) or one more question (browser, phone).
Workaround: none needed where device_whoami is wired. `mcp-gateway debug trace on` shows whether an app keeps one id per chat.
Future fix: if an app turns out to rotate ids per turn, key scopes by something per chat.

**L21. The hub website trusts what `tailscale serve` says about the visitor.**
Why: it answers only requests that `tailscale serve` forwards from 127.0.0.1 with a `Tailscale-User-Login` and without the Funnel marker. Any process on the hub itself that can reach 127.0.0.1:8765 could add that header.
Workaround: the hub runs nothing else for other people; set `"web_allowed_logins"` to your login if several people share the tailnet.
Future fix: check the identity with the local tailscaled API (`whois` on the peer address) in `cmd/mcpproxyd/hubweb.go`.

**L22. Relaxed mode lets a chat move between your computers with no popup.**
Why: that is what relaxed means (you chose it for seamless use). Only computers enrolled with `pair` or the website exist for a chat; one removed from a chat on the website stays out.
Workaround: Settings → Strict on the website (or `mcp-gateway devices mode strict`) brings the popup back.

**L23. Not measured: how long Claude Desktop takes to start a chat.**
Why: no tool here can drive Claude Desktop. The hub's own part was measured on 2026-12-04 (pre-versioning, before `0.1.0`; `docs/experiments/2026-12-04-hub-website-and-seamless-devices.md`): 0.01 s first call, 0.11 s call on the old laptop, 0.03 s probe of both laptops.
Workaround: time a new chat by hand (the to-do in docs/experiments/2026-12-04-hub-website-and-seamless-devices.md).
