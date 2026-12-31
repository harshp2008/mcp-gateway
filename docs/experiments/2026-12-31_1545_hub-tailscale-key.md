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

To do:
- Hub helper `gateway/ts_hubkey.py` and its tests with a fake Tailscale API.
- Broker: tell the paired app where its hub is.
- App: the hub's card, the onboarding step's one tap, tests, emulator run.
- Docs: docs/TAILSCALE_HUB_KEY.md, README, ROADMAP, STATUS, index; security review; PR; report.

Bugs:
- (none yet)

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
(`tag:gateway-hub-key`, owned by admins) and the helper never sends a tag.
