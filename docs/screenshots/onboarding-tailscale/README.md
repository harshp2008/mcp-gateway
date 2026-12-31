# Screenshots: onboarding's built-in Tailscale step (branch `gateway-onboarding-tailscale-fix`, not released)

Record: [2026-12-31_0608](../../experiments/2026-12-31_0608_onboarding-tailscale-fix.md); guide:
[PHONE_APP.md](../../PHONE_APP.md#built-in-tailscale-in-setup). Halved, trimmed and reduced to 256 colours.

## Robolectric renders (`TailscaleStepUiTest`; phone 384 dp at 450 dpi)

| not signed in | waiting for approval | the admin page is open |
|---|---|---|
| ![](signin-light.png) | ![](approval-light.png) | ![](approval-waiting-light.png) |

| key expiry still on, with an old copy of this device (dark) | ready | ready, key expiry kept on |
|---|---|---|
| ![](key-expiry-dark.png) | ![](ready-light.png) | ![](ready-kept-light.png) |

## Emulator run (Android 15 x86_64, against tsbridge's harness: Tailscale's test control server; 31 Dec 06:39-06:49 IST)

The app is the debug build of this branch with an x86_64 tsbridge built for the emulator only (the committed
`tsbridge.aar` stays arm64). The admin page is Tailscale's real console, not signed in on the emulator.

| waiting for approval | the Machines page opened by the button | back after approval: key expiry still on |
|---|---|---|
| ![](emu-approval.png) | ![](emu-admin-page.png) | ![](emu-key-expiry.png) |

| Back from pairing: ready, state kept | set up again after clearing data: the old entry named | key expiry kept on, with the way back |
|---|---|---|
| ![](emu-ready.png) | ![](emu-resetup-old-copy.png) | ![](emu-kept.png) |
