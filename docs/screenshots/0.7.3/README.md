# Screenshots after app 0.7.2 (next release)

## App updates (emulator)

Captured on an Android 15 (API 35) emulator at the SM-A556E's size (1080x2340, 450 dpi), with the real release notes
of v0.7.2 and Android's own installer. Halved and reduced to 256 colours.

| before: raw Markdown, button off screen | before: stuck after quitting mid-download |
|---|---|
| ![](update-before-raw-markdown.png) | ![](update-before-stuck.png) |

| | default font | 200 % font |
|---|---|---|
| top | ![](update-phone-default.png) | ![](update-phone-200.png) |
| a table | ![](update-phone-default-table.png) | ![](update-phone-200-table.png) |
| table scrolled sideways | | ![](update-phone-200-table-scrolled.png) |
| the end: nothing behind the bar | ![](update-phone-default-end.png) | ![](update-phone-200-end.png) |

| install permission off | dialog cancelled | after quitting mid-download |
|---|---|---|
| ![](update-phone-permission-denied.png) | ![](update-phone-cancelled.png) | ![](update-phone-after-quit.png) |

## Duration rows and Custom time (Robolectric renders)

Real composables drawn by `ShotsTest.kt` (not a device; the sheet's scrim and drag handle are not drawn). Phone 384 dp
at 450 dpi, tablet 1205 dp at 340 dpi. Before: [0.7.2](../0.7.2/) (`*-computer-asking-*`, `*-custom-for-*`).

### Values of one's own: the pencil is chosen (amber for "Don't ask me for")

| default font | 200 % font |
|---|---|
| ![](rows-phone-default-computer-own-values-light.png) | ![](rows-phone-200-computer-own-values-light.png) |

### Presets chosen: the pencil is the green tonal button

| default font | 200 % font |
|---|---|
| ![](rows-phone-default-computer-asking-light.png) | ![](rows-phone-200-computer-asking-light.png) |

### Sudo helper 0.1.3: no pencil, and each row says how to update

| default font | 200 % font |
|---|---|
| ![](rows-phone-default-computer-old-helper-light.png) | ![](rows-phone-200-computer-old-helper-light.png) |

### Custom time: For

| default font | 200 % font |
|---|---|
| ![](rows-phone-default-custom-for-light.png) | ![](rows-phone-200-custom-for-light.png) |

### Custom time: Until

| default font | 200 % font |
|---|---|
| ![](rows-phone-default-custom-until-light.png) | ![](rows-phone-200-custom-until-light.png) |

### Custom time: no days card up to 24 hours

| default font | 200 % font |
|---|---|
| ![](rows-phone-default-custom-remember-light.png) | ![](rows-phone-200-custom-remember-light.png) |

### Dark, and the tablet

| dark, values | dark, Custom time |
|---|---|
| ![](rows-phone-default-computer-own-values-dark.png) | ![](rows-phone-default-custom-for-dark.png) |

| | default font | 200 % font |
|---|---|---|
| tablet, values | ![](rows-tablet-default-computer-own-values-light.png) | ![](rows-tablet-200-computer-own-values-light.png) |
| tablet, Custom time | ![](rows-tablet-default-custom-for-light.png) | ![](rows-tablet-200-custom-for-light.png) |
