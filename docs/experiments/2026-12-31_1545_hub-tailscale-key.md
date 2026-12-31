# The hub's own Tailscale key: approve a new device, key expiry off, remove an old copy (31 Dec)

- Date: 2026-12-31, start 15:45 IST, end (to follow)
- Asked for by: Harsh, 31 Dec 12:10 IST, answering "should the hub get its own Tailscale key? Say you set up a new
  phone: the hub could approve it and turn off key expiry for you. The catch is that the box would hold a key that
  can manage your devices": "Yes, build it". Work-queue item `gateway-hub-tailscale-key`, attempt 1.
- That is a yes to building the feature, not to creating a key: no OAuth client was created, no real key was used,
  nothing in his tailnet was changed by this run.

## Machine

- Main laptop: hostname `harsh`, HP Laptop 15-fd1xxx, Intel Core Ultra 7 155H (16 cores, 22 threads), 22 GiB RAM,
  Ubuntu 24.04.5 LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic; 48 GB free on / at the start.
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
- Design (section "Design"), hub helper `gateway/ts_hubkey.py` + 27 tests against a fake Tailscale API (c34b670).
- Sudo broker 0.1.9 `GET /v1/whoami` (ace94d0); the broker's own suites still pass (section "Test counts").
- `mcp-gateway tailscale-key set|status|log|update|wipe`, help, docs/CLI.md, installer list (09a67af).
- App: `core/HubKey.kt` (29e31e7), Home card (9ec41c7), the Tailscale step's one tap (dc64df3), HubKeyTest 10 +
  HubKeyUiTest 11 (cd912b4); renders in docs/screenshots/hub-tailscale-key.

To do:
- Emulator run of the Home card against a sandbox broker, helper and fake Tailscale API.
- Full Android suite and lint; Python unit files.
- Docs: docs/TAILSCALE_HUB_KEY.md, README, ROADMAP, STATUS, index; security review; PR; report.

Bugs:
1. **Fixed before commit.** The helper's log named devices that are not the owner's Gateway devices when it refused
   an action on them (a guest's device, his laptop); the app shows that log, so it would have told any paired phone
   the names of other devices. Refused lines about such a device now carry no name or id (test
   `test_card_lists_only_the_new_devices`).
2. **Fixed before commit.** The rate-limit test counted earlier tests' refusals (same minute); it now starts a fresh
   helper.
3. **Build setup, not code.** A new worktree has no `android/local.properties`; `sdk.dir=/home/harsh/Android/Sdk`
   (git-ignored) as in the main checkout.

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
