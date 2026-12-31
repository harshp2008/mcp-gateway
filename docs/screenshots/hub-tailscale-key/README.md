# Screenshots: the hub's own Tailscale key in the app (branch `gateway-hub-tailscale-key`, not released)

Record: [2026-12-31_1545](../../experiments/2026-12-31_1545_hub-tailscale-key.md); guide:
[TAILSCALE_HUB_KEY.md](../../TAILSCALE_HUB_KEY.md). Halved, trimmed and reduced to 256 colours.

## Robolectric renders (`HubKeyUiTest`; phone 384 dp at 450 dpi)

| Home card | Home card, while it works (dark) |
|---|---|
| ![](phone-hubkey-card-light.png) | ![](phone-hubkey-card-busy-dark.png) |

| Setup step: approve with the hub (dark) | Setup step: key expiry with the hub | Setup step: no key (manual path, with the hint) |
|---|---|---|
| ![](phone-hubkey-step-approval-dark.png) | ![](phone-hubkey-step-key-expiry-light.png) | ![](phone-hubkey-step-approval-nokey-light.png) |

Each render also exists in the other theme (`-light` / `-dark`).

## Emulator run (Android 15 x86_64, 31 Dec 16:12-16:22 IST)

The debug build of this branch, paired with a scratch sudo broker, against the hub helper and a fake Tailscale API, all
on the laptop in a sandbox (no real key, no real tailnet). The emulator reached them through fake tailnet addresses.

| Home card | Remove asks first | After Remove (log on the card) |
|---|---|---|
| ![](emu-home-card.png) | ![](emu-remove-dialog.png) | ![](emu-after-remove.png) |

`emu-after-approve.png`: after Approve (one tap: approved and key expiry off). `emu-bug-hub-name-before.png`: the bug
found on this run ("Your hub 100" when the hub's address was an IP address), fixed in `d398988`. After this run the
remove dialog's icon became a warning sign in the error colour (as Home's other destructive dialog).
