# The hub's own Tailscale key (optional)

Off until you give the hub a key. With it, the Gateway app can do three things for you with one tap, through the
hub:

- **approve** a new Gateway device of yours that is waiting for approval (if your tailnet asks for new devices to
  be approved);
- **turn key expiry off** for it, so Tailscale does not sign it out after about 180 days;
- **remove an old copy** of the same device: the offline entry left behind when you cleared the app's data or
  reinstalled it. The app asks you first, since this can't be undone.

Without a key, nothing changes: setup's Built-in Tailscale step opens the Machines page for you, as before
([PHONE_APP.md](PHONE_APP.md#built-in-tailscale-in-setup)).

## Where it shows up

- **Home screen of any paired Gateway app**: a card, *New devices on your tailnet*, lists your Gateway devices that
  joined in the last hour with an Approve, Turn off key expiry, or Remove old copy button, and the hub's newest
  actions. It appears only while there is something to do, or after something was done.
- **Setup's Built-in Tailscale step**: when the device can already reach the hub (it was set up before and is still
  paired, or the Tailscale app is on), the step offers *Approve with your hub* and *Turn off key expiry* in place of
  the Machines page.

A brand-new phone that waits for approval cannot reach anything on your tailnet yet, so it cannot ask the hub
itself. Open Gateway on your other phone or tablet: the new device is on its Home screen, with Approve.

## 1. Make the tag (once)

Tailscale asks for at least one tag on a client with this scope. The hub never sets this tag on anything; it is only
there because the form needs one. Give it no owners, so nobody (not even the client) can put it on a device.

1. In the admin console, open **Access controls** (your tailnet policy file).
2. In `tagOwners`, add one line, and save:

   ```json
   "tagOwners": {
     "tag:gateway-hub-key": [],
   },
   ```

   If `tagOwners` is already there, add only the `"tag:gateway-hub-key": [],` line to it.

## 2. Make the OAuth client

1. Open the **Trust credentials** page: https://console.tailscale.com/admin/settings/trust-credentials
2. Select **Credential**, then **OAuth**.
3. Pick what it may do: for the devices core operations (`devices:core`) select **Write**. Select nothing else.
4. Tags: pick `tag:gateway-hub-key`.
5. Select **Generate credential**. On the **Credential created** page, copy the client ID and the client secret (it
   starts with `tskey-client-`). Once you close that page you can't copy the secret again. Select **Done**.

Why this scope and no narrower one: approving a device (`POST /device/{id}/authorized`), turning its key expiry off
(`POST /device/{id}/key`) and removing it (`DELETE /device/{id}`) all need `devices:core`. The only narrower choice,
`devices:core:read`, can list devices but change nothing. The hub asks Tailscale for tokens with only this scope.
It never asks for `auth_keys` (so it cannot make keys that add devices), `policy_file`, `users`, `dns` or anything
else.

## 3. Give it to the hub (one command)

On the hub (the TV box), as your usual user:

```sh
mcp-gateway tailscale-key set
```

It asks for sudo, then for the Client ID and the secret (the secret is not shown as you type). It checks the key with
Tailscale first and stores nothing if Tailscale refuses it. Then:

- the secret goes into `/etc/mcpgw-tskey/client.json`, readable only by root;
- a small root service, `mcpgw-tskey`, starts on the hub's tailnet address, port 8769 (never Funnel or the internet);
- the hub's Linux user, and any chat that runs as that user, cannot read the secret.

Check it: `mcp-gateway tailscale-key status`. See what it did: `mcp-gateway tailscale-key log`. After a gateway
update: `mcp-gateway tailscale-key update`.

The laptops need sudo helper 0.1.9 or newer (`mcp-gateway update helper`): the hub asks it to confirm that a request
really comes from a phone paired with that laptop.

## 4. Take it back (revoke)

Do both:

1. On the hub: `mcp-gateway tailscale-key wipe`. It stops the service, overwrites and deletes the stored secret, and
   removes the service. The list of past actions stays (it has no secrets).
2. In the admin console, **Settings > Trust credentials**
   (https://console.tailscale.com/admin/settings/trust-credentials): the `mcp-gateway hub` client, **Revoke**, then
   **Revoke** again to confirm. This also ends any token the hub still holds. You can also remove the
   `tag:gateway-hub-key` line from Access controls.

If the box is lost or stolen, do step 2 at once: it works even without the box.

## What the hub will and will not do

It acts only on **your own Gateway devices**: signed in with your Tailscale account (the same one the hub uses), not
tagged, not shared in from another tailnet, and with a name starting `gateway-`. Before every action it reads the
device list from Tailscale again and checks:

| Action | Only when |
| --- | --- |
| Approve (and key expiry off in the same tap) | the device waits for approval and joined in the last 30 minutes |
| Turn off key expiry | the device joined in the last 60 minutes and is approved |
| Remove old copy | the old entry has the same name as a device that joined in the last 60 minutes, is older, has been offline for at least a minute, and you said yes in the app |

Only the Gateway app can ask, through its existing pairing: the request must come from your own tailnet address and
carry the app's pairing token for one of your computers, and the hub checks that token with that computer. Every
action, and every refusal, is logged on the hub and the newest ones are shown in the app.

## The risk, in one paragraph

The secret does not expire, and Tailscale's `devices:core` scope covers your whole tailnet, not just these rules:
the rules are the hub's code, not Tailscale's. So someone who gets root on the box, or holds the box and can read its
storage, can use the secret to see every device in your tailnet and approve, remove or re-tag any of them until you
revoke the client. They could, for example, approve a device that someone else signed in with an account in your
tailnet, or remove all your devices. They cannot use it to make new keys, add a device on its own, change your access
rules, or read your traffic. If you think that has happened, revoke the client in the admin console (it works without
the box) and check the Machines page.
