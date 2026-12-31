# Security notes

## How access is protected

- **Nothing gets in without a click.** Every new client triggers a popup on your computer (or on the PC answering a headless hub's popups, or on the hub website over Tailscale). No click, no access.
- **Connect window (since 0.1.5, audit D5).** A hub's `/authorize` endpoint is on public Funnel, so a stranger could add your URL in their own Claude account and raise a look-alike popup. Outside a connect window you opened (`mcp-gateway connect open`, 10 min default, 1–60 min), `/authorize` returns a fixed "Waiting for you to allow new apps" page before looking at the client or fetching any identity document.
  - One exception (since 0.7.5): on a hub with the website and a `ts.net` address, a request marked by `tailscale serve` as your own tailnet login (never a Funnel request) whose callback is claude.ai, claude.com, chatgpt.com, Google's OAuth redirect hosts or your own computer goes straight to the popup. A web page open in your browser on one of those devices could trigger that popup, so approve only sign-ins you started.
  - Refused attempts are counted (`mcp-gateway connect status`) and logged at most once per client per hour (20 lines/hour cap); over 30/min get a bare 429.
  - Opening a window needs the approvals token (this computer, a remote approver laptop, or the hub website behind Tailscale login), never anything reachable from Funnel.
  - Inside the window, the popup is still the gate.
- **Claude's published identity (CIMD) is shared by every Claude.ai account.** The gateway never trusts a bare `oauth:https://...` identity. "Approve & trust" trusts only that one sign-in (`oauth:https://claude.ai/...#<id>`, kept across token refreshes). `mcp-gateway trust add` without `#<id>` is refused, and bare entries in `trusted.json` are ignored (`doctor` warns).
- **CIMD SSRF protection.** Identity documents are fetched only from allowlisted hosts (default `claude.ai`), over HTTPS, never from private/loopback/Tailscale addresses, with no redirects, at most 64 KiB.
- **Refresh token reuse window (since 0.7.5).** A rotated refresh token stays usable until its successor is used (at most 7 days and 5 renewals), so a repeated or lost renewal does not sign an app out. A stolen copy of a replaced token is accepted during that same window. Refused renewals are logged without tokens.
- **The approval shows what runs (audit D8, on the source tree, not released yet).** The desktop popup and the hub website show the start and the end of long arguments, say how much is left out and offer it all ("Show all"; that view can only go back or deny). Invisible and direction-changing characters are written as `\uXXXX`. See [LIMITATIONS.md](LIMITATIONS.md) L34.
- **Dangerous terminal commands are blocked.** Terminal commands go through [dcg](https://github.com/Dicklesworthstone/destructive_command_guard) (pinned `v0.17.0` in `install.sh`). WhatsApp sends are not filtered by dcg.
- **Device links stay private.** Hub-to-node traffic, `/device/ask`, `/device/report`, `/approvals` and the hub website `/hub` run on the Tailscale-only port (`8766`), never on Funnel. Devices authenticate reports with their join token.
- **Device scoping is a seatbelt, not a security boundary.** Anyone the hub trusts can name any enrolled computer. The real gates are OAuth, the popup, and dcg.
- **A trusted client has full access to every server**, including the terminal. Only approve what you just started.
- **Secrets** live in `~/.mcp-gateway/gateway.env` (mode 600). Never commit it.

## Optional: sudo, reboot once and crash log-in

- Full details and the same-user threat limit: [SUDO.md](SUDO.md) ("What it does NOT protect against"). Any process running as your Linux user can rewrite the user-owned broker files and read user-owned secrets.
- The three sudo duration settings and Custom times (broker 0.1.5, app 0.7.2/0.7.3) are validated by the broker itself; commands cut off on the phone cannot be approved in one tap.
- **The reboot and crash log-in helpers never run through plain `sudo_run`** (broker 0.1.4+): `mcpgw-reboot-once`, `mcpgw-relogin-once`, `mcpgw-login-backend` and `mcpgw-autologin-reset` are blocked by the broker and by the helpers' own process-chain guard ([REBOOT.md](REBOOT.md) "The block"). Root can still do anything else.
- **Log back in after a crash** asks the phone even with bypass or a trusted chat (fingerprint-locked P-256 signature, single-use nonce, 10-minute expiry, password typed or filled from the phone's saved password after a fingerprint since app 0.7.4).
- **Exception: "Log back in without asking"** (broker 0.1.6, app 0.7.4, off by default). While its timer runs, any trusted chat or paired device that asks through the gateway (`log_back_in_after_crash`) can log the laptop back in after a detected crash without your tap; **No limit** keeps that open until you turn it off. Run `mcp-gateway-sudo crash-login without-asking off` on the laptop to turn it off at once.

## Optional: Claude Code permission prompts on the phone (off by default)

- A Claude Code hook on the laptop sends "Do you want to proceed?" to the phone through the sudo broker; Allow or Deny there answers it ([PERMISSIONS.md](PERMISSIONS.md)). Released in 0.7.7; off unless you turn `claude_permissions` on (on Main laptop since 2026-12-31).
- It never allows on its own: a timeout, the broker down, the switch off or any error gives no decision, and Claude Code's own prompt stays. Bypass and chat grants never answer it.
- Only programs running as you on that laptop can send one (owner-only socket); a chat through the hub cannot. Turn it off at once with `mcp-gateway-sudo features claude_permissions off`.

## Limits by design

- A standalone laptop that is off, asleep or offline cannot answer anything.
- A hub cannot run commands on a device that is off; it can only report that clearly.
- Every new client needs a human click.
- A hub is one more always-on computer to keep running.
- Claude.ai/Gemini may cache the tool list per chat; a recovered server's tools may reappear only in a new chat.
- Full limitations register: [LIMITATIONS.md](LIMITATIONS.md).

## Revoke access

```bash
mcp-gateway trust list
mcp-gateway trust revoke client:<name>                       # static-token client
mcp-gateway trust revoke oauth:<client_id>                   # app that registered itself (DCR)
mcp-gateway trust revoke 'oauth:https://claude.ai/...#<id>'  # one Claude sign-in (CIMD)
```

## Updates and release trust

Release archives are checked over HTTPS with SHA-256 against `SHA256SUMS` from the same GitHub Release. There is no offline signature check on gateway archives yet (audit D6; [LIMITATIONS.md](LIMITATIONS.md) L24). Phone APKs are pinned to the project's signing key ([PHONE_APP.md](PHONE_APP.md)). Details: [UPDATES.md](UPDATES.md).
