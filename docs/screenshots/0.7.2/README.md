# Screenshots of app 0.7.2 (design-review fix)

Robolectric renders of the real composables (native graphics), not device captures: device steps need
`~/.local/share/work-queue/state/tablet-ok`, which was absent on 26 Dec 2026. Data is shaped like broker 0.1.5's
`/v1/info`; the clock is a fixed "18:40". Made by `Shots072Test.kt` as it was at v0.7.2 (now `ShotsTest.kt`, same directory)
(`./gradlew testDebugUnitTest --tests 'dev.harshp.mcpgw.Shots072*'` at that tag, output in `app/build/outputs/shots/0.7.2/`),
then halved and reduced to 256 colours. Phone: 384 dp wide, 450 dpi (SM-A556E); tablet: 1205 dp, 340 dpi (SM-X616B).
Computer screen and Until are full-page (tall window). "200" = Android's largest font size (2.0, non-linear).

Not shown (popups and system UI cannot be drawn this way): the amber turn-on dialog, the Custom… sheet's scrim, the
notifications (their buttons are checked by `AppFixUiTest.notificationActionsFollowTheRule`), History's new filter.

## Home: Q1 amber "Main laptop: not asking" row with Turn off; Q8 OLD-LAPTOP (seen 10 min ago) at the top

| | light | dark |
|---|---|---|
| phone, default font | ![](phone-default-home-bypass-offline-light.png) | ![](phone-default-home-bypass-offline-dark.png) |
| phone, 200 % font | ![](phone-200-home-bypass-offline-light.png) | ![](phone-200-home-bypass-offline-dark.png) |
| tablet, default font | ![](tablet-default-home-bypass-offline-light.png) | ![](tablet-default-home-bypass-offline-dark.png) |
| tablet, 200 % font | ![](tablet-200-home-bypass-offline-light.png) | ![](tablet-200-home-bypass-offline-dark.png) |

## Home after Turn off: the Undo snackbar (rule 15)

| | light | dark |
|---|---|---|
| phone, default font | ![](phone-default-home-undo-light.png) | ![](phone-default-home-undo-dark.png) |
| phone, 200 % font | ![](phone-200-home-undo-light.png) | ![](phone-200-home-undo-dark.png) |
| tablet, default font | ![](tablet-default-home-undo-light.png) | ![](tablet-default-home-undo-dark.png) |
| tablet, 200 % font | ![](tablet-200-home-undo-light.png) | ![](tablet-200-home-undo-dark.png) |

## Home: a short request, "Approve + trust 12 h" and "Only this" the same size (Q2)

| | light | dark |
|---|---|---|
| phone, default font | ![](phone-default-home-request-light.png) | ![](phone-default-home-request-dark.png) |
| phone, 200 % font | ![](phone-200-home-request-light.png) | ![](phone-200-home-request-dark.png) |
| tablet, default font | ![](tablet-default-home-request-light.png) | ![](tablet-default-home-request-dark.png) |
| tablet, 200 % font | ![](tablet-200-home-request-light.png) | ![](tablet-200-home-request-dark.png) |

## Home: a cut-off command offers Review only, never one tap (Q2 security)

| | light | dark |
|---|---|---|
| phone, default font | ![](phone-default-home-request-cutoff-light.png) | ![](phone-default-home-request-cutoff-dark.png) |
| phone, 200 % font | ![](phone-200-home-request-cutoff-light.png) | ![](phone-200-home-request-cutoff-dark.png) |
| tablet, default font | ![](tablet-default-home-request-cutoff-light.png) | ![](tablet-default-home-request-cutoff-dark.png) |
| tablet, 200 % font | ![](tablet-200-home-request-cutoff-light.png) | ![](tablet-200-home-request-cutoff-dark.png) |

## Approval screen: the full command scrolls, the buttons below never do

| | light | dark |
|---|---|---|
| phone, default font | ![](phone-default-approval-cutoff-light.png) | ![](phone-default-approval-cutoff-dark.png) |
| phone, 200 % font | ![](phone-200-approval-cutoff-light.png) | ![](phone-200-approval-cutoff-dark.png) |
| tablet, default font | ![](tablet-default-approval-cutoff-light.png) | ![](tablet-default-approval-cutoff-dark.png) |
| tablet, 200 % font | ![](tablet-200-approval-cutoff-light.png) | ![](tablet-200-approval-cutoff-dark.png) |

## Computer screen, asking: one help line + (i), connected groups, extra chips (remembered "Until 18:00", "2 d"), Custom… (Q3-Q5)

| | light | dark |
|---|---|---|
| phone, default font | ![](phone-default-computer-asking-light.png) | ![](phone-default-computer-asking-dark.png) |
| phone, 200 % font | ![](phone-200-computer-asking-light.png) | ![](phone-200-computer-asking-dark.png) |
| tablet, default font | ![](tablet-default-computer-asking-light.png) | ![](tablet-default-computer-asking-dark.png) |
| tablet, 200 % font | ![](tablet-200-computer-asking-light.png) | ![](tablet-200-computer-asking-dark.png) |

## Computer screen, not asking: amber row in the card, chosen length in amber

| | light | dark |
|---|---|---|
| phone, default font | ![](phone-default-computer-not-asking-light.png) | ![](phone-default-computer-not-asking-dark.png) |
| phone, 200 % font | ![](phone-200-computer-not-asking-light.png) | ![](phone-200-computer-not-asking-dark.png) |
| tablet, default font | ![](tablet-default-computer-not-asking-light.png) | ![](tablet-default-computer-not-asking-dark.png) |
| tablet, 200 % font | ![](tablet-200-computer-not-asking-light.png) | ![](tablet-200-computer-not-asking-dark.png) |

## Custom… "For": days / hours / min, opened on the remembered 2 h 30 min

| | light | dark |
|---|---|---|
| phone, default font | ![](phone-default-custom-for-light.png) | ![](phone-default-custom-for-dark.png) |
| phone, 200 % font | ![](phone-200-custom-for-light.png) | ![](phone-200-custom-for-dark.png) |
| tablet, default font | ![](tablet-default-custom-for-light.png) | ![](tablet-default-custom-for-dark.png) |
| tablet, 200 % font | ![](tablet-200-custom-for-light.png) | ![](tablet-200-custom-for-dark.png) |

## Custom… "Until": the M3 time picker

| | light | dark |
|---|---|---|
| phone, default font | ![](phone-default-custom-until-light.png) | ![](phone-default-custom-until-dark.png) |
| phone, 200 % font | ![](phone-200-custom-until-light.png) | ![](phone-200-custom-until-dark.png) |
| tablet, default font | ![](tablet-default-custom-until-light.png) | ![](tablet-default-custom-until-dark.png) |
| tablet, 200 % font | ![](tablet-200-custom-until-light.png) | ![](tablet-200-custom-until-dark.png) |

## Custom… when the broker refused the value: what it said, plainly

| | light | dark |
|---|---|---|
| phone, default font | ![](phone-default-custom-error-light.png) | ![](phone-default-custom-error-dark.png) |
| phone, 200 % font | ![](phone-200-custom-error-light.png) | ![](phone-200-custom-error-dark.png) |
| tablet, default font | ![](tablet-default-custom-error-light.png) | ![](tablet-default-custom-error-dark.png) |
| tablet, 200 % font | ![](tablet-200-custom-error-light.png) | ![](tablet-200-custom-error-dark.png) |
