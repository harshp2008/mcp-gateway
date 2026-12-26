# Screenshots of the next app release (0.7.4, not released): the saved password after a fingerprint

Record: [2026-12-26_1652](../../experiments/2026-12-26_1652_crash-login-autofill.md). Halved and reduced to 256
colours. Before: [0.7.2](../0.7.2/) (the crash screen always had a password field).

## Robolectric renders (`CrashLoginUiTest`, `CardsUiTest`; phone 384 dp at 450 dpi)

The crash screen and the set-up dialog have FLAG_SECURE, so a real phone or emulator screenshot of them is black;
these renders are the real composables.

| crash screen, password saved | crash screen, nothing saved | not set up yet, password saved |
|---|---|---|
| ![](crash-answer-saved.png) | ![](crash-answer-typed.png) | ![](crash-setup-saved.png) |

| computer page: "Set up this phone" with the saved password | computer page: Fix (a 0.3.0 save under bypass) | crash screen, older render state |
|---|---|---|
| ![](crash-setup-dialog-saved.png) | ![](phone-computer-fix-light.png) | ![](crash-answer.png) |

The set-up dialog render draws the dialog window over a grey scrim at full width (a Robolectric quirk; on a phone it
has side margins). Its typed variant cannot be rendered under Robolectric (a text field in a dialog window never goes
idle).

## Emulator (Android 15, API 35, 1080x2340 at 450 dpi, against a sandbox broker)

| computer page after "Set up with fingerprint" | Home: a crash request waiting |
|---|---|
| ![](emulator-computer-card-set-up.png) | ![](emulator-home-crash-card.png) |

The screens with FLAG_SECURE (crash screen, dialogs, Android's fingerprint prompt) were checked by their UI text on the
emulator instead (record, "Emulator check").
