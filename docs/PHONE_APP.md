# Install and update the phone app (Gateway)

The Android app (**Gateway**, package `dev.harshp.mcpgw`, Android 10+, arm64) approves `sudo`, one-time reboots, and crash log-ins on your computers from the phone. See [android/README.md](../android/README.md) for what every screen does.

It is not on the Play Store and this project is not registered with Google (on purpose). The main way to install and update it is from your laptop over adb.

## Install from a laptop over adb

1. Turn on USB debugging once on the phone:
   - Settings > About phone > tap **Build number** 7 times.
   - Settings > Developer options > **USB debugging**.
   - Plug the phone into the laptop and tap **Allow** on "Allow USB debugging?" (tick "Always allow from this computer").
   - No cable? On Android 11+, run `mcp-gateway app pair` and scan the QR code in Developer options > **Wireless debugging** > Pair device with QR code (or run `mcp-gateway app pair --code` for the 6-digit code).
2. Install `adb` on the laptop if needed: `sudo apt install adb`.
3. Run:

```bash
mcp-gateway app list            # connected phones, app version, update due?
mcp-gateway app identify        # shows "MCP gateway: <model>" and buzzes the phone
mcp-gateway app install         # first install: asks y/N, then installs and opens the app
```

Or run `mcp-gateway setup app` for the guided flow.

From then on, plugging the phone into a laptop running the gateway **updates the app by itself** (the updater service watches adb). It never downgrades, and it waits while a sudo approval is open on the phone. A phone without the app gets a popup on the laptop: "Install Gateway on `<model>`?" with Identify / Install / Not now.

- Update by hand: `mcp-gateway app update` (or `--all`).
- Remove this laptop's Wi-Fi pairing: `mcp-gateway app forget PHONE` (never uninstalls the app).

## Built-in Tailscale in setup

Setup's Built-in Tailscale step (since 0.7.8) stays until this device can really be reached:

1. **Sign in and connect.** Sign in (opens the browser), sign in with the account that owns your tailnet, tap
   Connect. The app comes back by itself.
2. **Approved on your tailnet**, if your tailnet asks for new devices to be approved: tap **Approve this device**.
   The Machines page opens; your device is at the top, marked *Needs approval*: its menu, **Approve**. In the same
   menu, **Disable key expiry** saves the next part. The app comes back by itself.
3. **Key expiry off, or kept on by you.** Without it, Tailscale signs the device out after about 180 days and
   requests stop reaching it. **Turn off key expiry** opens the same page (menu, **Disable key expiry**); **Keep it on**
   is the other choice, and can be changed later on the same step.

Next stays off until the three are done (Skip leaves setup altogether). Going back keeps what is done.

Set up again after clearing the app's data or reinstalling: the device joins as a new machine
(`gateway-<model>-1`), and the step names the old, offline entry with a button to remove it on the Machines page.
Screens: [screenshots/onboarding-tailscale](screenshots/onboarding-tailscale/README.md).

With the hub's own Tailscale key (optional, [TAILSCALE_HUB_KEY.md](TAILSCALE_HUB_KEY.md), not released yet), Home on
any paired Gateway app shows *New devices on your tailnet*: **Approve** (approval and key expiry off in one tap),
**Turn off key expiry**, and **Remove old copy** (after a yes). The step itself offers the same one tap when this
device can already reach the hub. Screens: [screenshots/hub-tailscale-key](screenshots/hub-tailscale-key/README.md).

## Verification and safety rules

Before anything reaches the phone, the laptop checks:
- `SHA256SUMS` and `app.json` from the release;
- the APK's SHA-256 against both;
- the APK signature against this project's pinned key:
  - `61c2d6f57e8da73418ed6f11b1c79591677a83fe93810511b50c96fabc2b63fa` up to 0.4.1;
  - `ea386e85c519346d5b2746bb4a100994a86ecc314a8924ff355457efd37cf5e0` with the rotation lineage from `61c2d6f5...` from 0.5.0 on.

It always runs `adb install -r`, never `-d`, and never uninstalls. Your pairings, saved passwords, and built-in Tailscale node stay.

## Optional: the app's own updater

In the app: Menu > **Check for updates** (and a daily check). It downloads the new APK from GitHub with the same checks and asks before downloading on mobile data (the 0.7.4 APK is 46,266,469 bytes, about 44.1 MiB; per `docs/experiments/2026-12-26_2339_release-0.7.4.md`). Android then asks you to confirm.

Note: from 2027, Android requires a one-time "advanced flow" on the phone before an app from a developer not registered with Google can update itself. Updating from a laptop over adb never needs it.

If updating from 0.7.2 stalls on "Android will ask you to confirm", open Android Settings > Apps > Gateway > **Force stop**, open Gateway again, and retry (fixed in 0.7.3).

## Install by hand (no laptop)

Download `mcp-gateway-android-<version>.apk` from [GitHub Releases](https://github.com/harshp2008/mcp-gateway/releases) on the phone and open it.

To check it first on a computer:
1. Its `sha256sum` must match its line in the release's `SHA256SUMS`.
2. `python3 -I gateway/apksig.py mcp-gateway-android-<version>.apk` (or `apksigner verify --print-certs -v`) must show the v3 signer `ea386e85c519346d5b2746bb4a100994a86ecc314a8924ff355457efd37cf5e0` with the lineage from `61c2d6f57e8da73418ed6f11b1c79591677a83fe93810511b50c96fabc2b63fa`.

Never uninstall to update: that wipes pairings, saved passwords, and the built-in Tailscale node.
