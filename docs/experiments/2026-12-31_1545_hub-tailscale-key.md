# The hub's own Tailscale key: approve a new device, key expiry off, remove an old copy (31 Dec)

- Date: 2026-12-31, start 15:45 IST, end 16:45 IST
- Asked for by: Harsh, 31 Dec 12:10 IST, answering "should the hub get its own Tailscale key? Say you set up a new
  phone: the hub could approve it and turn off key expiry for you. The catch is that the box would hold a key that
  can manage your devices": "Yes, build it". Work-queue item `gateway-hub-tailscale-key`, attempt 1.
- That is a yes to building the feature, not to creating a key: no OAuth client was created, no real key was used,
  nothing in his tailnet was changed by this run.

## Machine

- Main laptop: hostname `harsh`, HP Laptop 15-fd1xxx, Intel Core Ultra 7 155H (16 cores, 22 threads), 22 GiB RAM,
  Ubuntu 24.04.5 LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic; 48 GB free on / at the start.
- Draft PR: https://github.com/harshp2008/mcp-gateway/pull/54
- Repo `harshp2008/mcp-gateway`, branch `gateway-hub-tailscale-key` (own worktree
  `~/.cache/mcpgw-wt/hub-tailscale-key`), base `origin/main` f0aaf76 (0.7.8).
- Tools: Python 3.12.3, OpenJDK 21 (Gradle, Robolectric), Go 1.27.4 (`~/go-toolchains`).
- Load at the start (15:53): load average 7.25, 14 claude processes, other queue runs `wq-clipsync-easy-setup-merge`,
  `wq-gateway-release-078`, `wq-gateway-security-review`; 5 GB memory available.

## Done / To do / Bugs (kept up to date during the run)

Done:
- Read the onboarding fix report and record (PR 50), the ROADMAP backlog entry, ARCHITECTURE, PHONE_APP, SUDO, the
  app's client and pairing code and the sudo broker's phone API.
- Tailscale's docs read again (section "What Tailscale says").
- Design (section "Design"), hub helper `gateway/ts_hubkey.py` + tests against a fake Tailscale API (c34b670).
- Sudo broker 0.1.9 `GET /v1/whoami` (ace94d0); the broker's own suites still pass (section "Test counts").
- `mcp-gateway tailscale-key set|status|log|update|wipe`, help, docs/CLI.md, installer list (09a67af).
- App: `core/HubKey.kt` (29e31e7), Home card (9ec41c7), the Tailscale step's one tap (dc64df3), HubKeyTest 10 +
  HubKeyUiTest 11 (cd912b4); renders in docs/screenshots/hub-tailscale-key.

- Emulator run (section "Emulator run"): found bug 4, fixed (d398988).
- docs/TAILSCALE_HUB_KEY.md and links (README, docs index, PHONE_APP, SUDO, ARCHITECTURE, android/README, ROADMAP,
  LIMITATIONS L37, STATUS, experiments index); screenshots with a README.
- Security review (section "Security review"): found bug 5, fixed (8135417).
- Full suites (section "Test counts").

To do (waiting for Harsh, see NEEDS_HARSH):
- Release; create the tag and the OAuth client; `mcp-gateway tailscale-key set` on the hub; laptops on broker 0.1.9.
- Then the real test: set up the tablet again, approve from the phone's Home, check the hub's log.

Bugs:
1. **Fixed before commit.** The helper's log named devices that are not the owner's Gateway devices when it refused
   an action on them (a guest's device, his laptop); the app shows that log, so it would have told any paired phone
   the names of other devices. Refused lines about such a device now carry no name or id (test
   `test_card_lists_only_the_new_devices`).
2. **Fixed before commit.** The rate-limit test counted earlier tests' refusals (same minute); it now starts a fresh
   helper.
3. **Build setup, not code.** A new worktree has no `android/local.properties`; `sdk.dir=/home/harsh/Android/Sdk`
   (git-ignored) as in the main checkout.
4. **Fixed (emulator).** The card said "Your hub 100 holds a Tailscale key" when the computer knew the hub by its IP
   address: the name was the address's first label. It now uses the hub's name from the computer's `/v1/whoami`, else
   the whole address (HubKeyTest `hubOf`).
5. **Fixed (security review).** The hub's `settings.json` belongs to the hub's own user, so a chat on the hub could
   point a "computer" at the hub and answer `/v1/whoami` for any token itself: the helper would then act (within the
   rules) for anyone on the hub. A computer whose broker address is one of the hub's own is now refused
   (`computer_is_hub`); tokens never follow a redirect or an environment proxy (2 new tests; the first one shows the
   hole first, then the refusal).
6. **Lint, fixed.** A test helper composable named `theCard` (ComposableNaming): renamed `TheCard`. The other lint
   warnings are older than this branch (49 warnings, 0 errors).

## Design

The constraint that shapes everything: a device that is waiting for approval cannot talk to anything on the tailnet,
and a brand-new phone has no pairing yet. So the device being set up cannot itself ask the hub to approve it. What
can ask is a Gateway app that is already paired (Harsh's phone while he sets up the tablet, or the reverse), through
the pairing it already has.

```
 Gateway app (paired with a computer)          hub (RK3188-BOX)                        Tailscale
   GET  broker:8768/v1/whoami  ──────────► laptop's sudo broker 0.1.9: phone name, the hub it is joined to
   GET  hub:8769/v1/devices    ──────────► mcpgw-tskey (root)  ── checks the token: broker /v1/whoami
   POST hub:8769/v1/approve    ──────────►   rules on a fresh list ──────────────────► api.tailscale.com
        {id, key_expiry_off}                 log line                                   (scope devices:core)
```

- **Where the key lives**: `/etc/mcpgw-tskey/client.json`, root, 0600, folder 0700; the service runs as root from a
  root-owned copy of its code (`/usr/local/lib/mcpgw-tskey/`), so the hub's gateway user, and any chat on the hub
  running as that user, can neither read the key nor change the code that holds it.
- **Who may ask**: a tailnet address of the owner's Tailscale user (`tailscale whois`), carrying the app's pairing
  token for one of the hub's paired computers and that computer's name. The hub sends the token only to that
  computer's broker (its address from the hub's own settings.json, a tailnet address of the owner), and acts only if
  the broker says it is a paired phone. No new secret on the phone, no new pairing step.
- **What it acts on**: only the owner's own Gateway devices (Tailscale user = owner, no tags, not shared in, host name
  `gateway-...`). Approve: waiting for approval and added in the last 30 minutes. Key expiry: added in the last 60
  minutes and approved. Remove: an offline (60 s+), older device with the same host name as such a device. Every
  action reads the device list fresh and checks these rules first.
- **One tap**: Approve on Home approves and turns key expiry off. In the onboarding step the same one tap appears when
  the device itself can reach the hub (a set-up-again device that still has a pairing, or one whose Tailscale app is
  connected); a brand-new device shows the manual path from PR 50 and a line saying another phone's Home can approve
  it. Remove is never one tap: a dialog says it cannot be undone.
- **Shown in the app**: the hub's newest three actions on the card (who asked: phone and computer), every refusal
  logged on the hub (`mcp-gateway tailscale-key log`).

## What Tailscale says (read 31 Dec 15:50-16:00 IST)

Read on the pages themselves (a fetch agent quoted them; the API answers below were checked in Tailscale's own
OpenAPI file, `https://api.tailscale.com/api/v2?outputOpenapiSchema=true`, 251,742 bytes, downloaded 15:58).

| Question | Tailscale says | Source |
|---|---|---|
| What `devices:core` allows | "The credential has access to read the list of all devices in the tailnet, authorize or remove machines, and manipulate tags on devices." | kb/1623/trust-credentials, Scopes |
| What `devices:core:read` allows | "The credential has access to read devices in the tailnet." | kb/1623 |
| Tags when creating the client | "You must select one or more tags when you create a credential with the devices:core scope." | kb/1623 |
| What those tags limit | "Auth keys created with this credential must have those exact tags, or tags owned by the credential's tags." | kb/1623 |
| Approve | `POST /device/{deviceId}/authorized`, body `authorized`: "If `true`, authorize a new device or re-authorize a previously deauthorized device." "OAuth Scope: `devices:core`." | OpenAPI `authorizeDevice` |
| Key expiry | `POST /device/{deviceId}/key`, `keyExpiryDisabled`: "If `true`, disable the device's key expiry. The original key expiry time is still maintained." "OAuth Scope: `devices:core`." | OpenAPI `updateDeviceKey` |
| Remove | `DELETE /device/{deviceId}`: "Deletes the device from its tailnet." "OAuth Scope: `devices:core`." | OpenAPI `deleteDevice` |
| List | `GET /tailnet/{tailnet}/devices`: "OAuth Scope: `devices:core:read`." | OpenAPI `listTailnetDevices` |
| Device fields used | `user`: "The user who registered the node. For untagged nodes, this user is the device owner."; `created`: "The date on which the device was added to the tailnet"; `authorized`; `connectedToControl`: "Indicates if the device recently maintained a TCP connection to the Tailscale control server."; `lastSeen`; `tags`: "Once a device is tagged, the tag is the owner of that device."; `isExternal` (shared in) | OpenAPI `Device` schema |
| Token | "The Tailscale OAuth token endpoint is `https://api.tailscale.com/api/v2/oauth/token`." "An API access token expires after one hour." | kb/1215/oauth-clients |
| Narrower token | "Requests to the OAuth token endpoint can include `scope` and `tags` request parameters" | kb/1215 |
| Secret lifetime | "it can be used to generate access tokens indefinitely until it is revoked." | kb/1623 |
| Revoke | Trust credentials page (https://console.tailscale.com/admin/settings/trust-credentials), the client, **Revoke**, **Revoke** again; "When you revoke a trust credential, any active API access tokens that the credential created are also revoked." | kb/1623 |
| Approval by hand | "To approve devices, open the Machines page of the admin console." ... "select the menu and select **Approve**" | kb/1099/device-approval |

Not found on the pages: whether the tags of a `devices:core` client limit which devices it can approve or remove.
The pages tie them only to auth keys and to tags the client may set; this feature never creates keys or sets tags,
so his devices stay user-owned.

### The scope, and why nothing narrower works

`devices:core`. Approve, key expiry and remove are all marked "OAuth Scope: `devices:core`" in the API file, and
the only narrower device scope, `devices:core:read`, only reads. `devices:routes` and `devices:posture_attributes`
cover routes and posture, not these three. So `devices:core` is the narrowest scope that does all three; the hub
asks for a token with `scope=devices:core` only, so even a client created with more scopes gets a token that can do
no more. Tailscale requires at least one tag on such a client; the guide makes a tag that is used for nothing
(`tag:gateway-hub-key` with an empty owner list, so nobody can apply it: kb/1068 "A tag can also have an empty list of
owners"; kb oauth-clients "Owners and Admins can create an OAuth client with any scope and any tag that is in the
tailnet") and the helper never sends a tag.

## Emulator run (31 Dec 16:12-16:22 IST)

Sandbox `/tmp/w11c-sandbox.*` on the Main laptop: a fake Tailscale API (port 18770; five devices: a new
`gateway-pixel-9` waiting for approval, this emulator's `gateway-sdk-gphone64-x86-64-1` just joined, its old offline
copy, a guest's waiting `gateway-guest`, the laptop), a scratch sudo broker 0.1.9 (loopback 18768, fake sudo, joined to
a hub "tvbox") and the hub helper (loopback 18769, test seams, `set` from stdin with a made-up client). Emulator: AVD
Android 15 google_apis x86_64 in the sandbox, headless, private adb server (`-P 5038`, ports 5600/5601), `iptables`
DNAT on the emulator of fake tailnet addresses 100.64.77.77:8768 and 100.64.77.78:8769 to the host. Debug APK of this
branch. Nothing else on the laptop or the tailnet was touched; everything was stopped after.

| Step | Seen in the app | Seen at the fake API |
|---|---|---|
| Add a computer by address 100.64.77.77, Pair with the sudo password | "Paired" | - |
| Home, about 10 s later | card *New devices on your tailnet*: gateway-pixel-9 "Waiting for approval · signed in 5 min ago" with **Approve**; this device "Joined 7 min ago · key expiry is on" with **Turn off key expiry** and **Remove old copy**; log "Key stored on the hub". The guest's device and the laptop are not on the card | token asked with `scope=devices:core` |
| Approve | "Approved gateway-pixel-9; key expiry off."; the device leaves the card; log has both lines "sdk_gphone64_x86_64 via laptop" | `POST /device/nPIXEL/authorized {authorized: true}`, `POST /device/nPIXEL/key {keyExpiryDisabled: true}` |
| Turn off key expiry | the button goes | `POST /device/nEMU/key` |
| Remove old copy, **Cancel** | dialog "Remove gateway-sdk-gphone64-x86-64 from your tailnet? ... last online 2 days ago. This can't be undone ..." | nothing |
| Remove old copy, **Remove** | "Removed gateway-sdk-gphone64-x86-64." | `DELETE /device/nEMUOLD` |
| Helper stopped | the card is gone within 25 s | - |
| Fixed build, fresh fake tailnet | "Your hub tvbox ..." (bug 4), Approve again works | the same two POSTs |

Not on the emulator: the setup step's one tap. It needs the built-in Tailscale node in its approval or key-expiry
stage, and the committed `tsbridge.aar` is arm64 only; the step's three states are covered by the Robolectric
renders (`HubKeyUiTest`), and the step itself is the one from PR 50.

## Security review

What each attacker can do with this feature on (and what they could already do without it).

**An attacker on the tailnet** (a device of another user in his tailnet, a shared-in device, a tagged server):
- Reaches only port 8769 on the hub's tailnet address (never Funnel or the internet). `GET /v1/hello` says the
  service, version and on/off, nothing more.
- Everything else needs the caller's address to belong to the owner's Tailscale user (`tailscale whois`; a tagged
  node has no user): otherwise `not_your_device`, no token is forwarded, nothing reaches Tailscale. 20 refusals a
  minute and the helper answers 429 for the rest of the minute.
- A device they sign in with their own account, even named `gateway-...`, is never on the card and is refused
  (`not_yours`; tested with `gateway-guest`).
- One of **his own** devices taken over: passes the whois check but still needs a phone's pairing token, which only
  the phone holds (the broker keeps its SHA-256). With a stolen token: only the three actions within the rules.
- The token is only ever sent to the broker of a computer in the hub's own list, at a tailnet address of the owner,
  never at the hub itself (`computer_is_hub`), never through a redirect or a proxy (tests
  `test_a_computer_on_the_hub_itself_is_refused`, `test_a_redirect_from_a_broker_is_not_followed`).
- Residual: someone who has **his** Tailscale login could sign in a device named `gateway-...` and wait for him to
  tap Approve on Home. The card says "Only approve a device you are setting up now" and the device must be under
  30 minutes old. Without the feature the Machines page shows the same device with the same Approve. A match code
  (next steps) would close this.

**A chat on a laptop** (runs as Harsh's user, can use that laptop's terminal):
- Cannot read the secret: it is on the hub, root only. Cannot read a phone's pairing token (only hashes on the laptop).
- Can (audit D1) rewrite the user-level sudo broker so that `/v1/whoami` says yes to any token, then call the hub
  from that laptop. It then gets exactly the three actions within the rules: approve one of his own `gateway-...`
  devices that has waited under 30 minutes, turn key expiry off for one that joined in the last hour, remove an
  offline older copy of such a device (`confirmed` is just a field it can send). Everything is logged on the hub and
  shown on the card ("... via laptop"). It cannot act on any other device, approve something older, or make keys.
  The root-owned broker (docs/ROOT-BROKER.md) closes this for a laptop that uses it.
- A chat on **the hub** (if the hub serves its own terminal): cannot read `/etc/mcpgw-tskey` (root, 0700), cannot
  change the code the service runs (a root-owned copy in `/usr/local/lib/mcpgw-tskey`), cannot stop it. It can edit
  the hub's `settings.json`, which is why a computer pointing at the hub is refused (found and fixed in this review:
  bug 5). If the hub's user can use sudo without a password, it could read the secret: see NEEDS_HARSH.
- No answer of the service or of `mcp-gateway tailscale-key status|log` contains the secret or a token (tests
  `test_stored_root_only_and_never_shown`, `test_secret_in_no_log_or_answer`,
  `test_tailscale_error_is_reported_without_the_secret`).

**Someone with the box** (it is in his home; an RK3188 TV box with no disk encryption, so root through its storage
is easy):
- Already, without this feature: they hold the hub's Tailscale node (a device on his tailnet as him) and the gateway's
  own secrets.
- With it: the OAuth secret, which works from anywhere until revoked and is not bound by the hub's rules: list every
  device, approve, remove, and (Tailscale's words) "manipulate tags on devices". Not: make auth keys (no `auth_keys`
  scope, the helper never asks for one), change the policy file, users or DNS, or read traffic. Since they cannot
  make keys, approving only helps them for a device signed in with an account of his tailnet.
- What to do: revoke the client in the admin console, which works without the box (docs/TAILSCALE_HUB_KEY.md).

## Choices (each with its undo)

| # | Choice | Why | Undo |
|---|---|---|---|
| 1 | A separate root service on the hub (`mcpgw-tskey`, port 8769), not part of `mcpproxyd` | keeps the secret out of the gateway user's processes and files | `mcp-gateway tailscale-key wipe`; revert c34b670 |
| 2 | The app proves itself with its existing pairing token, which the hub checks with the issuing broker (`GET /v1/whoami`, broker 0.1.9) | no new secret on the phone, no new pairing step; the token goes only to the broker that issued it | revert ace94d0 (the endpoint is read-only) and the Gate |
| 3 | Only the owner's untagged, not shared-in devices named `gateway-...`, 30 min to approve, 60 min for key expiry and old copies | the narrowest set that covers a Gateway setup | `HOST_PREFIX`, `APPROVE_WINDOW`, `RECENT_WINDOW` in `gateway/ts_hubkey.py` |
| 4 | Approve also turns key expiry off (one tap) | the item asks for one tap for both | the app sends `key_expiry_off: false` (`HubKeyApi.approve(keyOff = false)`) |
| 5 | Approval from another paired app's Home; the step offers the tap only when the device can reach the hub | a waiting device cannot reach the tailnet, a new one has no pairing | remove `HubKeySection` from Home / the offer in `TailscaleStep` |
| 6 | Remove needs the user's yes (dialog) and `confirmed: true`; no undo | Tailscale deletes the entry; the dialog says it can't be undone | - |
| 7 | Tokens asked with `scope=devices:core` only, never tags | no more power than needed even if the client has more scopes | `SCOPE` |
| 8 | The tag in the guide has no owners | nobody can put it on a device | the guide's step 1 |
| 9 | Off by default: no unit until `set`; `serve` exits 0 without a secret | the item: optional, off | - |
| 10 | Refused actions log no name of devices that are not his Gateway devices | the app shows the log (bug 1) | `Service._log` |
| 11 | The service runs a root-owned copy of its code; `mcp-gateway tailscale-key update` after a gateway update | the gateway's own copy belongs to the hub's user | `ExecStart` in the unit |
| 12 | A computer whose broker is the hub itself is refused; no redirects, no env proxies | bug 5 | `Gate.check`, `OPENER` |
| 13 | The app looks for the hub once a minute while none answers, every 5 min when one does; Home reads the card every 10 s | little traffic when the feature is off | `HubKeyLive` |
| 14 | The card shows only with something to do, or an action in the last 24 h | Home stays as it was when nothing happens | `HubKeySection` |
| 15 | The hub's name comes from the computer's `/v1/whoami` | bug 4 | `HubKey.hubOf` |

**Undo and redo.** None added. The three actions change Tailscale, not the app; approval and key expiry can be
reversed only on the Machines page (deauthorize, enable key expiry), and removal not at all, as the dialog says.
Offering an "undo" for approval would mean removing the device, which signs it out: not a mirror of the action.

## Material 3 Expressive

Kept: `SectionCard` as elsewhere on Home; filled **Approve** at `MediumContainerHeight` with the expressive shapes;
outlined secondary actions; text buttons with `ButtonDefaults.shapes()`; `LoadingIndicator` while working; an
`AlertDialog` with a warning icon in the error colour and the destructive confirm in the error colour (as Home's other
destructive dialog); UScreen Pro green from the theme; light and dark rendered.
Deviation: **Remove old copy** is one line and ends with "…" for long names (the full name is in the dialog), to keep
the card short.

## Revert

- Before release: close the draft PR and delete the branch; nothing else changed.
- After release: on the hub `mcp-gateway tailscale-key wipe`, then revoke the client in the admin console and remove
  the tag line; `git revert` the commits of this branch (broker 0.1.9's `/v1/whoami` is read-only and may stay); the
  app without the card is the previous release.

## Test counts

| Suite | Result | Time |
|---|---|---|
| `tests/unit_ts_hubkey.py` (fake Tailscale API, real scratch broker) | 31 tests, OK (Rules 6, Helper 23, Cli 2) | 3 s |
| Every `tests/unit_*.py` (23 files, one at a time) | 522 unittest tests OK (2 skipped, as before), plus `unit_bootstrap` 19 passed / 0 failed and `unit_setup` 89 passed / 0 failed | about 4 min |
| `tests/unit_sudo_broker.sh` after broker 0.1.9 (the broker did not change after) | rc 0, 185 PASS, 0 failed | 118 s |
| `scripts/gen_cli_docs.py --check` | OK | - |
| Android `testDebugUnitTest` (all) | 352 tests, 0 failures, 0 errors, 0 skipped (331 before this branch, +10 HubKeyTest, +11 HubKeyUiTest) | 166 s |
| Android `lintDebug` | 0 errors, 49 warnings (the one new warning fixed: bug 6) | 110 s |
| Emulator run | 8 of 8 steps as expected (table above) | 10 min |

No real key was created or used: every Tailscale answer came from a fake API on loopback.

## NEEDS_HARSH

1. **Release it**: merge this branch's PR, tag a release, update the hub and both laptops (the laptops need sudo
   helper 0.1.9: `mcp-gateway update helper`) and the phone and tablet apps.
2. **Turn it on** (his steps, in docs/TAILSCALE_HUB_KEY.md): the tag line in the policy file, the OAuth client with
   `devices:core` Write and that tag, then `mcp-gateway tailscale-key set` on the hub.
3. **Accept the risk, or not** (section "Security review", LIMITATIONS L37): whoever gets root on the box can use the
   secret on his whole tailnet until he revokes it; a chat on a laptop with the user-level broker can trigger the
   three actions within the rules.
4. **Check the hub's sudo**: if the hub's gateway user can use sudo without a password, a chat on the hub could read
   the secret. This run did not look at the hub (no live installs touched).

## Next steps

- After the release and his key: set up the tablet again and approve it from the phone's Home; check the log.
- A match code: the new device shows a short code from its node key and the card shows the same, so the phone that
  approves can tell it is the right device (needs `Node.nodeKey()` in `tsbridge.aar`, a rebuild).
