# Hub website and seamless devices (CC-hub-website-and-seamless-devices)

## Metadata
- Date: 2026-12-03 evening to 2026-12-04 about 01:10 IST (19:40 UTC). Hub swapped at 19:15:41 UTC.
- Model / effort: Claude Opus 5.5, high.
- Workspace: `<home>/mcp-gateway-repo`, branch `hub-on-headless-arm-box`, start `5877510`.
- Code commits: `250ea8c` (website, default computer, relaxed/strict, devices_probe, CLI) and `991ffcb` (fresh-user fixes). This record: the commit after them.
- **Revert commit:** `git revert 991ffcb 250ea8c` (not run). On the box, roll back with the backup (below).
- Hub (rk3188-box, armv7, Debian): new `mcpproxyd` sha256 `b7e08a1346dad5a2...` (was `b91daa35ae4a27f8...`), CLI `edc5a72cdb1299ee...` (was `9224f1b0e5cfd0e8...`).
  Backup: `/var/lib/mcpgw/.mcp-gateway/backups/hubswap-20261203T191541Z/` (both binaries, config.yaml, gateway.env, settings.json, device-scopes.json, device-sticky.json, SHA256SUMS, state before/after).
- Box settings.json now has `"multidevice": {"default_device": "main-laptop", "mode": "relaxed"}` and `"repo_branch": "hub-on-headless-arm-box"`.
- `tailscale serve`: `/hub` added on `:8766` (tailnet only). The `:443` Funnel handlers, `AllowFunnel` and TCP entries are identical before and after (compared as JSON).

## What the existing /approvals could do from a phone (checked first)
- `/approvals` was a JSON API behind the PC approver's bearer token, for the popup service on the main laptop. No HTML, and a phone browser has no token: **it could not be used from a phone at all.**
- With the PC popup service off, every question was refused at once (heartbeat fails closed). Now an open website Approvals page counts as an approver for 20 s after its last poll; with neither, it is still refused at once.

## Changed
### Website (`/hub` on `https://<hub>.<your-tailnet>.ts.net:8766`, tailnet only)
- Pages: Home (every computer, online/offline, last seen, default), Add a device (one-time code, 10 minutes, single use, both command blocks with Copy buttons, QR of the join link, code shown once; the hub log says who made it and until when, never the code), Connect apps (connector URL + short steps for Claude.ai, Claude Desktop/Code, Gemini), Approvals (big Approve / Approve & trust / Deny for tool calls and new apps, Allow / Not this one for device questions; polls every 3 s), Chats (each chat with Add/Remove per computer), Settings (default computer, Relaxed/Strict).
- Go `html/template` + `go:embed`, one CSS and one JS file, no build step. Mobile-first, buttons at least 44 px.
- Who can open it: only requests that come through `tailscale serve` (from 127.0.0.1), carry `Tailscale-User-Login`, have no `Tailscale-Funnel-Request` header, and name the hub's own host. Optional `"web_allowed_logins"`.
- Forged requests: every POST needs `Origin` = the hub's origin (or, when the browser sends none or `null`, `Sec-Fetch-Site: same-origin`) and a form token bound to the login (HMAC; the key is derived from the hub's approval token, so a page left open survives a hub restart). CSP `default-src 'none'`, no inline script, `frame-ancestors 'none'`, `no-store`, `Referrer-Policy: same-origin`.
- A computer that joins with a website code: the hub exits after 2 s and systemd (`Restart=always`, render at start) brings it back with the computer added.
- Firewall untouched; nothing new on Funnel.

### Hub behaviour
- Default computer (a setting, never "last used"): a chat that does not report its computer gets one instant answer with the session code that says "repeat this call: it will run on Main laptop, the user's default computer"; the repeat runs there. device_whoami still wins. If the default is offline, nothing runs elsewhere.
- Every result starts with `Ran on <computer>` (first content item; `structuredContent.ran_on` when the tool has no output schema).
- The session code and the computers (default marked) are in the hub's instructions at the start of every chat, so an app with device_whoami can call it before its first tool call (one refused round trip less).
- Relaxed (default here): a chat moves between enrolled computers with no popup, including going back; naming a computer switches. Strict: as before, plus the "Use THIS computer?" popups wait 20 s for device_whoami before they show (that was the popup seen on the main laptop). In both: only `mcp-gateway pair` or the website enrols a computer; a computer removed from a chat on the website stays out of it.
- One tool set with a `device` argument; descriptions start `[RUNS ON: this chat's computer, one of: Main laptop (default), OLD-LAPTOP; ...]`.
- `devices_probe`: one call asks every allowed computer one fixed read-only question (`hostname`, `exists`, `stat`, `list`, `head` up to 50 lines) and returns a table. It only ever calls `read_file` / `list_files`; anything else is refused before any call.

### CLI
- Renders `web:` (hub with an https tailnet URL; `"web": false` turns it off), `mode`, `default_device`, `prefs_file`, `popup_delay`, `repo_branch`. `/hub` is in the hub's tailnet serve paths. `mcp-gateway devices default NAME|none`, `devices mode relaxed|strict`; `devices list` shows both and the website URL.

## The two problems from the confirmation message
The pasted prompt had no "step 0"; both were treated as required.
1. **"Use THIS computer?" popup on the main laptop:** in relaxed mode the hub shows no picker popup at all; in strict mode it waits 20 s, and device_whoami (which answered in your Desktop chats) normally wins first.
2. **New chat ~35 s on the old laptop:** the hub's own share is small: on the box, the first call of a new chat is answered in 0.01 s, a call run on the old laptop in 0.11 s, and a probe of both laptops in 0.03 s. Hub-side, the session code now arrives with the chat's instructions, which saves one refused call and one model turn. The rest is Claude Desktop starting the chat and its local servers and the model's own turns on the old laptop; I could not measure that (no tool here can drive Claude Desktop). See the phone checklist / to-do.

## Counts
- Go, fresh clone of upstream `5566d29` + the final patch (73 files): `go vet ./...` ok, `go test ./...` 16/16 packages ok. `gateway` + `cmd/mcpproxyd`: 151 tests passed, 0 failed; `-race` on both ok.
  New Go tests: `hubprefs_test.go` 17, `devprobe_internal_test.go` 2, `hubweb_test.go` 8 (+ cases), `qr_test.go` 1.
- Proof the website tests bite: removing the Funnel check, the Origin check or the form-token check each made a test fail (then restored).
- On the old code: the new Go tests do not build (`undefined: parseProbe, probePlan, withRanOn, hubWeb, newHubWeb, config.Web, hb.web`); the 4 new CLI tests fail against the old CLI.
- Python unit: multidevice 27/27, proxy 11/11, remote_approver 7/7, windows 14/14, whoami_wiring 6/6.
- Live (sandbox, loopback, real binaries): **hubweb 62/62 (new)**, multidevice 42/42 (now run in strict mode), pairing 27/27, cimd 36/36, install 18/18, resilience 28/28 on one run and 27/28 on two (the check "call to dead backend" wants the reason `exit status 2` and sometimes gets `backend closed`; the previous build fails it the same way, so a timing flake, not this change).
- Browser (built-in browser, 375×812): every page at phone size through a proxy that adds what `tailscale serve` adds; made a code (Copy buttons 5, QR 264 px, no sideways scroll); approved a waiting new-app session by tapping Approve (the call went through).
- Fresh-user test: `git clone -b hub-on-headless-arm-box https://github.com/harshp2008/mcp-gateway ... ./install.sh --role node --hub ... --code ...` copied from the page into an empty sandbox, against a local test hub: cloned and built in 73 s, joined with the website code (after starting the sandboxed gateway by hand, see snags), the hub restarted by itself and the computer showed on Home.
- Box spare-port test (new build on 127.0.0.1:18765, own state files, no popups), run again once the old laptop was awake: all OK. Probe table: `Main laptop (default) | harsh`, `OLD-LAPTOP | harsh-patel-asus-vivobook`.
- Swap checks: service active, /healthz ok, main-laptop up (the old laptop was asleep at swap time; it came back by itself at about 19:28 UTC and both are up since), boot id `aa98d0e4...`, kernel `6.18.66-kiui-test21`, tailscaled pid 353, `nft -s list ruleset` sha `ee0e52f2...`, /etc/nftables.conf sha `1c7f454a...`, serve config: unchanged by the swap; after adding `/hub` only `:8766 /hub` differs.
- Over the real tailnet from the main laptop: `:8766/hub/` 200 with the real Tailscale login, both computers, Main laptop default, relaxed; `https://<hub>/hub/` (the Funnel name) 404.
- Approve end to end on the real hub with a temporary app `web-e2e`: (1) and (2) the popup on the main laptop answered first ("Approve & trust", 9.7 s and 5.7 s: the PC popup path works); (3) answered through the website over the tailnet with the page's own form (303 "approved"), the call finished in 1.5 s, hub log `hub website: question answered by=<owner> answer=approve`, not trusted. `web-e2e` removed, its trust revoked, its token gone from gateway.env.

## Bugs and snags
1. Fixed: `Referrer-Policy: no-referrer` made Chrome send `Origin: null` on form posts, so every button was refused (found by the browser test).
2. Fixed: the form-token key was per process, so a page open across a hub restart (every website join) refused its buttons (found by the live test).
3. Fixed: on a phone, half of the menu was off screen; Home showed the default's id instead of its name; the Settings mode labels split into columns; Chats showed Add/Remove by "allowed" also in relaxed mode and hid the current computer.
4. Fixed: a fresh Ubuntu has no pip, uv or pipx, so open-terminal could not be installed and the new computer would have had no shell/file tools: step 1 installs `pipx`.
5. Fixed: the page cloned the default branch (`main`), which lacks this code: `repo_branch`.
6. Fixed: join's SUCCESS text and the installer's failure text only knew `mcp-gateway pair`.
7. Snags: dcg blocked a recursive delete through a variable path, `mv` in a command that also named a `/home` path, a dynamic redirect, an inline script built from a variable and a test string containing a delete command; each was redone the way it suggested. `pkill -f` matched my own shell twice. The box sandbox folder (mode 700) hid the CLI from the `mcpgw` user (opened to 711).
8. A test home (`MCPGW_HOME`) has no service manager, so the installer's own join cannot restart the gateway there; the sandbox test started it by hand. Not a problem on a real computer.
9. Open: the Funnel check was made from inside the tailnet (the Funnel name answers 404 for `/hub`, and the website refuses requests marked as Funnel); not from a phone off the tailnet.
10. Open from before: merged `terminal_*` descriptions carry the main laptop's text; L20; `TestConcurrentPumpsKeepDropOldestOrder` flake.
11. Open, pre-existing: `live_resilience.py` "call to dead backend" flakes (`exit status 2` vs `backend closed`), on the old and the new build.

## Roll back
- Code: `git revert 991ffcb 250ea8c`.
- Website path only (as root on the box): `tailscale serve --https=8766 --set-path=/hub off` (NOT `tailscale serve --https=8766 off`, which removes every :8766 path).
- Box (as root):
  `B=/var/lib/mcpgw/.mcp-gateway/backups/hubswap-20261203T191541Z; H=/var/lib/mcpgw/.mcp-gateway;`
  `install -o mcpgw -g mcpgw -m 755 $B/bin_mcpproxyd $H/bin/mcpproxyd; install -o mcpgw -g mcpgw -m 755 $B/bin_mcp-gateway $H/bin/mcp-gateway; install -o mcpgw -g mcpgw -m 600 $B/settings.json $H/settings.json; rm -f $H/hub-prefs.json;`
  `runuser -u mcpgw -- env XDG_RUNTIME_DIR=/run/user/$(id -u mcpgw) systemctl --user restart mcp-gateway`

## Done / to-do / bugs (running record; carries on from 2026-12-03-hub-no-silent-device-guess.md)
### Done
- [x] Website on the hub (tailnet only): home, add a device, connect apps, approvals, chats, settings; phone-sized; forged and non-tailnet requests refused.
- [x] Default computer (Main laptop) and relaxed mode on the box; every result starts with "Ran on".
- [x] devices_probe, read-only by construction.
- [x] Approve from the website end to end on the real hub; the PC popup keeps working.
- [x] Hub swapped with backup; firewall, kernel, tailscaled unchanged; only `/hub` added to serve on :8766.
- [x] Claude Desktop chats bind with device_whoami on both laptops (confirmed by you before this run).
### To do (by hand)
- [ ] The phone checklist in the final report (website from the phone over Tailscale).
- [ ] A new Claude Desktop chat on the old laptop: time it again (was ~35 s).
- [ ] Delete the leftover sandboxes on the box: `/tmp/w11c-sandbox.eTsyKG` (from the last run) and `/tmp/w11c-sandbox.rI9txV` (this run: build + scripts).
- [ ] Old laptop: `claude auth login` (Claude Code signed out there, from the last record).
- [ ] When this branch is merged to `main`, drop `"repo_branch"` from the hub's settings.json.
### Bugs
- Open: 9, 10 and 11 above; plain `mcp-gateway desktop` still imports other local servers (from the auto-wire record).
