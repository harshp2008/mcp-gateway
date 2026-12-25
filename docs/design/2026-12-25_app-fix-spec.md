# Gateway app fix: design spec (2026-12-25)

The spec the `gateway-app-fix` run builds from. It turns Harsh's answers to the design review's nine questions
(item `01r-gateway-app-fix`, 25 Dec 12:07-12:21 IST) into exact Material 3 Expressive components, type and colour
roles, spacing, broker rules and tests. **No app code is in this document**; API names are given so the fix run
does not have to guess them.

- Baseline: app `0.7.1` (tag `v0.7.1`, `46580bc`), Compose Material 3 `1.5.0` (stable; `1.6.0-alpha03` is the
  newest, not used), `MaterialExpressiveTheme` with `MotionScheme.expressive()`.
- Inputs: [design review](../experiments/2026-12-25_1110_design-review.md) (P1-P10, options 1A/1B, 2A, 3A, 4A, 6A,
  7A, 8A), [M3 audit](../experiments/2026-12-25_0822_m3-audit.md) (gap ids C1, T1, K1, ...).
- Index of specs: [README](README.md). Wireframes: [`img/`](img/), one SVG per change, drawn at 1 unit = 1 dp on a 384 dp phone. They show layout,
  roles and sizes, not final pixels.
- Not in this fix (Harsh, Q7): modes in place of the three timers (review option 5A). Its own change later.

## 0. Ground rules for every screen

### 0.1 Colour roles

The scheme stays the 0.7.1 UScreen Pro green (`Theme.kt` `LightScheme` / `DarkScheme`; `primary` `#047857` light,
`#34D399` dark). Each role has one meaning:

| Role | Means | Used for | Never for |
| --- | --- | --- | --- |
| `primary`, `primaryContainer` (green) | the brand, the main action | Approve buttons, selected choice in a button group, section headers, links | states |
| `secondaryContainer` | a tonal action | "Only this", "Review", tonal buttons | |
| **`caution`, `cautionContainer` (new add-on, amber)** | a state Harsh chose that needs keeping in mind | bypass on (Home row, computer screen state row, selected "Don't ask" choice, summary notification accent, History "Ran without asking") | errors, offline |
| `error`, `errorContainer` | something is broken, or a destructive action | password rejected, broker error, laptop offline (icon only, see 8), Deny, Remove this computer | bypass, a countdown, a chosen setting |
| `onSurface` / `onSurfaceVariant` | text | titles / supporting text, help, grey "offline for a while" line | |
| `surfaceContainer` / `surfaceContainerHigh` | card / row fill | cards / segmented rows inside a card | |

The amber add-on role (review 1B, audit C4). `StatusColors.warn` becomes a proper role with four colours, in
`Theme.kt` beside the scheme (a `GatewayColors` object read through a `CompositionLocal`, like `StatusColors` now):

| Role | Light | Dark |
| --- | --- | --- |
| `caution` | `#7A5900` | `#F2C46D` |
| `onCaution` | `#FFFFFF` | `#402D00` |
| `cautionContainer` | `#FFDEA6` | `#5C4300` |
| `onCautionContainer` | `#261900` | `#FFDEA6` |

Contrast (WCAG, worked out in this run, to be asserted in `ThemeTest`): light `caution`/`onCaution` 6.45,
container pair 13.30, `caution` on `surface` 6.15, on `surfaceContainer` 5.54; dark 8.09, 7.20, 11.39, 10.10. All
pass AA (4.5). `StatusColors.offline` stays `error`; `StatusColors.warn` is removed in favour of `caution`.

### 0.2 Type roles

The 0.7.1 14 sp floor stays (nothing in the app is smaller than 14 sp; all sizes in sp, so the system font scale
applies). What changes is which role goes where (review 3A, audit T1-T3, T6):

| Text | Role | Size / line | Weight |
| --- | --- | --- | --- |
| Top app bar title | `titleLarge` | 22 / 28 | 400 |
| Card title, list item headline, setting title | `titleMedium` | **16 / 24** | 500 |
| Supporting text under a title, status line, one-line help, snackbar text | `bodyMedium` | **14 / 20** | 400 |
| Section header outside cards ("Computers", "Trusted chats") | `titleSmall`, colour `primary` | 14 / 20 | 500 |
| A command (card, approval screen, History row) | `bodyLarge`, `FontFamily.Monospace` | 16 / 24 | 400 |
| Folder, chat id, address on the approval screen | `bodyMedium`, Monospace | 14 / 20 | 400 |
| Buttons, chips, button-group labels | `labelLarge` | 14 / 20 | 500 |
| Selected choice label, Approve label | `labelLargeEmphasized` | 14 / 20 | 700 (audit T4) |
| Dialog headline / body | `headlineSmall` / `bodyMedium` | 24 / 32, 14 / 20 | |

`GatewayType` keeps the floor on `bodySmall`, `labelMedium`, `labelSmall` (and their emphasized forms). The rule in
the KDoc of `GatewayType` changes from "card subtitles, body and help text use bodyLarge" to the table above. About
65 `bodyLarge` call sites move to `bodyMedium` (mechanical); commands keep `bodyLarge` mono.

### 0.3 Spacing and shape (dp)

| What | Value |
| --- | --- |
| Screen side margin | 16 (compact width), 24 (medium and wider; the 640 dp column stays) |
| Between cards | 8 (was 12; audit L1) |
| Card inner padding | 16; between rows inside a card 12; title to supporting text 0 (the line heights give the step) |
| Segmented rows inside a card | 2 apart; outer corners 16, inner corners 4 (M3 Expressive segmented list) |
| Section header | 16 above, 8 below, text starts at 16 to line up with the card text (audit L2) |
| Buttons in a row | 8 apart; touch target at least 48 × 48 |
| Card shape | `shapes.large` (16) |
| Bottom sheet | `shapes.extraLarge` top corners (28) |
| Dialog | `shapes.extraLarge` (28) |
| Snackbar | `shapes.extraSmall` (4), 8 from the bottom bar or screen edge |
| Button group | `ButtonGroupDefaults.connectedLeadingButtonShapes()` / `connectedMiddleButtonShapes()` / `connectedTrailingButtonShapes()`, 2 between buttons; the selected one morphs to full round |

### 0.4 Motion

`MotionScheme.expressive()` as now. Rows that appear or go (caution row, offline row, a snackbar's effect) use
`AnimatedVisibility(enter = expandVertically(MaterialTheme.motionScheme.defaultSpatialSpec()) + fadeIn(
MaterialTheme.motionScheme.defaultEffectsSpec()))` and the matching exit. Colour changes (a choice selected) use
`fastEffectsSpec()`. Screen transitions and predictive back (audit M1) are not in this fix.

## 1. Bypass on Home: an amber caution row with Turn off (Q1)

Wireframe: [`img/01-home-bypass.svg`](img/01-home-bypass.svg).

- In the **Approvals** card on Home, under the card title, one row per computer that is not asking. It is a
  segmented row (0.3) filled with `cautionContainer`, text `onCautionContainer`.
  - Leading icon: `Icons.Outlined.NotificationsPaused` 24 dp, tint `onCautionContainer` (not a warning triangle:
    nothing is wrong).
  - Headline (`titleMedium`): "Main laptop: not asking".
  - Supporting (`bodyMedium`): "No limit · since 09:12", or "Ends 15:40 (2 h 10 min left)", or "Until 18:00".
  - Trailing: `TextButton` "Turn off" (label `labelLarge`, colour `onCautionContainer`), min 48 dp tall. It does
    what the `Off` choice does now: no dialog, no password. Then the Undo snackbar (section 9).
  - A tap on the rest of the row opens that computer's screen (`Modifier.clickable(role = Role.Button,
    onClickLabel = "Open Main laptop")`, audit A2).
- When every computer is not asking, the "Nothing waiting" tick line is not shown (it cannot be "waiting" for
  anything); when some are asking, it reads "Nothing waiting from Old laptop".
- No error colour anywhere in this state. The full-width `errorContainer` band, its triangle, and the red outline
  are removed (`HomeScreen.kt:212-243`, `Components.kt` `danger`).
- On the computer screen, the "Don't ask me for" card shows the same caution row at its top (without Turn off; the
  `Off` button of the group is right below), and the selected choice of its button group uses `caution` /
  `onCaution` instead of `primary` (the one place a selected toggle is not green: it is a chosen risk).
- The ongoing watch notification's text gains the state: "Watching 2 computers · Main laptop not asking (no limit)".
- The bypass **dialog** (review 8A, audit C3) keeps the gate: the full warning text, the 25 s countdown that leaving
  cancels, the password. Headline as a question, no alarm: "Stop asking on Main laptop for 4 h?". Icon and the
  confirm button in `caution` (not `error`); the paragraph in `onSurfaceVariant` `bodyMedium`. Confirm is a
  `TextButton` "Stop asking" (audit K8), dismiss `TextButton` "Cancel".

## 2. Approve: trust named on the button, and never one tap on a cut-off command (Q2)

Wireframe: [`img/02-approve-flow.svg`](img/02-approve-flow.svg).

### 2.1 The two approve buttons

Everywhere a request can be approved (Home card, approval screen, notification), there are two approve actions of
equal size and one deny:

| Action | Component | Label | Broker call |
| --- | --- | --- | --- |
| Approve and trust | `Button` (filled, `primary`) | "Approve + trust 12 h" (the chat's trust length, from `chat_grant_hours`/`chat_grant_minutes`: "Approve + trust 45 min", "Approve + trust 2 d") | `/v1/answer` approve, `grant: true` |
| Approve once | `FilledTonalButton` (`secondaryContainer`) | "Only this" | `/v1/answer` approve, `grant: false` |
| Deny | `OutlinedButton`, content `error` | "Deny" | `/v1/answer` deny |

- With trust Off (0) there is one approve button, "Approve", and no "Only this".
- On Home and the approval screen, "Approve + trust" and "Only this" share one row with `Modifier.weight(1f)` each
  (equal size); Deny sits on the row below, full width, or to the left on the approval screen's bottom bar (below).
- The approval screen (`ApprovalActivity`) gets a bottom bar that never scrolls (review 2A): Medium buttons, 56 dp
  tall, 16 dp margins, the command and its details scroll above it.

### 2.2 The cut-off rule (security)

**A command that is not shown whole cannot be approved in one tap.** "Shown whole" is decided where it is shown:

- **Home card:** the command `Text` (mono `bodyLarge`, `maxLines = 3`, `overflow = TextOverflow.Ellipsis`) reports
  `onTextLayout { hasVisualOverflow }`. If it overflows, or the command has more than 3 lines, or more than 240
  characters, the card shows one `FilledTonalButton` **"Review"** in place of both approve buttons. Deny stays.
- **Notification:** the collapsed and expanded text cannot be measured, so the rule is by size: a command over 120
  characters or with a line break never gets Approve actions. The notification shows "Review" (opens the approval
  screen) and "Deny". A short one-line command keeps "Deny", "Only this", "Approve + trust 12 h" (three actions,
  the most Android shows). Approve still needs the phone unlocked (`setAuthenticationRequired(true)`).
- **Approval screen:** the full request: command in mono `bodyLarge`, no `maxLines`, in a `SelectionContainer` that
  scrolls vertically; long lines wrap (no horizontal scroll); then computer (friendly name), folder (mono
  `bodyMedium`), chat (`claude-code #c12c3e`, mono `bodyMedium`, audit T6), time left. The approve buttons are
  enabled only after the command block has been laid out on screen (`onGloballyPositioned`); if the command is
  taller than the space above the bottom bar, they stay enabled (the screen is the full view) but the bar shows
  "Scroll to read all" above the buttons until the end of the command has been on screen.
- The decision is made by one pure function, `ApproveRule.oneTap(command: String, measuredOverflow: Boolean?)`,
  unit-tested; the notification passes `null` (not measured) and gets the size rule.

### 2.3 Tests

`ApproveRuleTest` (pure) and `RequestCardUiTest` / `ApprovalScreenUiTest` (Robolectric):

| Case | Home card | Notification | Approval screen |
| --- | --- | --- | --- |
| Short: `apt install ripgrep` | both approve buttons | Deny, Only this, Approve + trust | whole, buttons enabled |
| Long one line (300 chars) | Review | Review, Deny | whole, wrapped; "Scroll to read all" until seen |
| Multi-line (3 lines, each short) | both buttons (fits) | Review, Deny (line break) | whole |
| Multi-line (4+ lines) | Review | Review, Deny | whole |
| Very long (20 000 chars, the broker's limit) | Review | Review, Deny | whole, scrolls, no ANR (layout under 16 ms on the test device is not measured here) |
| Trust Off | "Approve" only | Deny, Approve | one approve button |

Plus a test that the notification's Approve `PendingIntent` is not built at all for a long command (not just
hidden), and a broker test that `/v1/answer` without `grant` keeps today's behaviour for older apps.

## 3. Lengths: quick choices plus Custom (Q3, Harsh's change)

Wireframe: [`img/03-duration-picker.svg`](img/03-duration-picker.svg).

### 3.1 The setting row

Each of the three settings is a card: title (`titleMedium`), one line of help (`bodyMedium`, section 5), then:

1. A **connected button group** of exactly four `ToggleButton`s on one row (`ButtonGroup` with the connected
   shapes, 0.3); four is what fits at 384 dp with "No limit" written in full (review, `connected-group-fit.png`).
2. Under it, a row of `FilterChip`s: the **remembered custom value** (if there is one and it is not one of the four)
   and **"Custom…"** (leading icon `Icons.Outlined.Tune`). When a custom value is in effect, its chip is selected and
   no button in the group is.
3. The group and the chip row are one `Modifier.selectableGroup()`, so TalkBack reads "2 of 6" (audit A1).

| Setting | Four quick choices | Custom range (broker) | Until a time |
| --- | --- | --- | --- |
| Don't ask me for (bypass) | Off, 1 h, 4 h, No limit | 5 min to 7 d, 1 min steps | yes |
| Trust a chat after one approval for | Off, 1 h, 12 h, 24 h | 1 min to 7 d | no (a trust starts at each approval, so a clock time means nothing) |
| Remember my password for | 15 min, 1 h, 12 h, Until restart | 1 min to 24 h | no (same reason) |

30 min and 24 h leave the bypass group (Harsh, Q3); 4 h and 7 d leave the trust group; anyone who used them gets
them back through Custom, and a value already set on the broker that is not one of the four shows as the custom
chip (as `noAskChoices` does now for a running period). If "Until restart" does not fit at 384 dp in the fix run's
render, its label becomes "Restart" with `contentDescription = "Until restart"` (deviation D3).

### 3.2 The Custom… picker

"Custom…" opens a `ModalBottomSheet` (`skipPartiallyExpanded = true`, drag handle, `shapes.extraLarge` top):

- Title (`titleMedium`): "Don't ask me for", supporting (`bodyMedium`): "5 min to 7 days".
- For bypass only, a two-button connected group at the top: **"For"** | **"Until"**.
- **For:** three number fields in a row, styled like M3 `TimeInput` (`OutlinedTextField`, `KeyboardType.Number`,
  `textStyle = displayMedium` 45 sp digits, labels "days", "hours", "min" in `bodyMedium`). Below them a live
  preview line (`bodyMedium`, `onSurfaceVariant`): "Ends today at 17:25" or "Ends Sun 27 Dec at 09:00".
- **Until:** the M3 `TimePicker(state = rememberTimePickerState(is24Hour = DateFormat.is24HourFormat(context)))` dial,
  with the standard keyboard toggle to `TimeInput`. A time earlier than now means tomorrow; the preview line says
  "Until 07:00 tomorrow (17 h 50 min)". Until is limited to the next 24 h; longer ends use For.
- Errors from the app's own check (empty, zero, over the range) show as the field's `supportingText` with
  `isError = true`: "Pick 5 min to 7 days". The confirm button stays disabled while the value is invalid.
- Actions at the bottom: `TextButton` "Cancel", `Button` "Set" (for bypass "Next", because turning it on or
  lengthening it still goes through the warning dialog with the countdown and the password, section 1).
- A value the broker refuses (section 3.4) keeps the sheet open and shows the broker's error text in the
  `supportingText` (error colour), word for word after "Main laptop said: ". A network failure says "Couldn't reach
  Main laptop. Nothing changed." Nothing is saved as remembered until the broker says `ok`.

### 3.3 The remembered value

- One remembered custom value per setting per computer, in the app's preferences
  (`custom.<deviceId>.<noask|trust|remember>`), written only after the broker accepted it.
- It shows as the extra chip, labelled with `BypassLimit.label` style ("2 h 30 min", "3 d", "Until 18:00").
- "Until 18:00" is remembered as a clock time; tapping its chip again means the next 18:00.
- Picking one of the four quick choices does not forget it; a new custom value replaces it.

### 3.4 Broker: what it accepts (server-side validation)

The broker is the authority: the app's range check is only for the message. New keys, with the old ones kept for
older apps. All answers stay HTTP 200 with `{"ok": false, "error": "<text>"}`, as `/v1/settings` does now.

| Key (endpoint) | Type | Range | Error text |
| --- | --- | --- | --- |
| `bypass_minutes` (`/v1/settings`) | int, not bool | 5..10080, or the string `"none"` | `bypass_minutes must be 5..10080 or "none"` |
| `bypass_hours` (old) | number | widened to 5/60..168, or `"none"` | as now, new numbers |
| `bypass_end` (`/v1/bypass`, action `confirm` only) | number, epoch seconds | now + 5 min .. now + 24 h + 60 s (the 60 s covers the countdown) | `bypass_end must be 5 min to 24 h from now` |
| `chat_grant_minutes` (`/v1/settings`) | int | 0..10080 (0 = off) | `chat_grant_minutes must be 0..10080` |
| `chat_grant_hours` (old) | int | 0..168, as now | as now |
| `cache_minutes` | int | 0..1440 (0 = until restart), as now | as now |

- Both keys for one setting in one request: `{"ok": false, "error": "send bypass_minutes or bypass_hours, not both"}`.
- `NaN`, infinities, floats for an int key, strings other than `"none"`, `true`/`false`, negative numbers and
  `null`-only bodies are refused with the error text above.
- `bypass_end` sets only the running period; the remembered length (`bypass_minutes`) is unchanged. A bypass with
  an end keeps the rule that a shorter length shortens the running period and a longer one never extends it.
- `/v1/info` gains `"custom_lengths": true`; an app talking to an older broker hides "Custom…" and shows only the
  quick choices that broker accepts.
- `grant_seconds`, `_expiry` and the History texts work in minutes internally (`chat_grant_minutes`), so
  `chat_grant_hours` is read as `hours × 60` when only it is set.
- Tests: `tests/unit_sudo_broker.sh` gets a case per row and per refused type (int keys refuse 1.5, `"5"`, `true`;
  `bypass_end` refuses past times, now + 4 min, now + 25 h); the app's `SudoSettingsTest` covers the range check,
  the label for each value, the remembered chip and "Until" across midnight.

## 4. Text sizes (Q4)

Section 0.2. Concretely: every card title 16 sp `titleMedium`, every line under it 14 sp `bodyMedium`, commands 16 sp
mono, nothing under 14 sp, sizes in sp. Tests: `CardsUiTest` and `SudoSettingsUiTest` assert the title is 16 sp and
its supporting text 14 sp (replacing today's "all 16 sp" assertions), and a theme test asserts no style in
`GatewayType` is under 14 sp.

## 5. Help: one line, the rest behind (i) (Q5)

- Under each setting title, one line (`bodyMedium`, `onSurfaceVariant`, `maxLines = 2` at 200 % font):
  - Don't ask me for: "Every chat's sudo runs at once until the time is up."
  - Trust a chat after one approval for: "Later commands from a chat you approved run without asking."
  - Remember my password for: "So approving is one tap. Never saved to disk."
- The (i) `IconButton` (48 dp target, `Icons.Outlined.Info`) beside the title opens a `TooltipBox` with a
  `RichTooltip` (title = the setting, text = today's full help; for Don't ask also the "Full bypass / Partial"
  example), `isPersistent = true`, dismissed by a tap outside. The full text is no longer on the screen itself.
- Turning bypass on still shows the whole warning in the dialog (section 1).

## 6. Notifications during bypass: one summary per laptop (Q6)

Wireframe: [`img/04-summary-notification.svg`](img/04-summary-notification.svg).

- New channel `ran_without_asking`, "Ran without asking", `IMPORTANCE_LOW` (no sound, no heads-up).
- One notification per computer, id = a stable hash of the computer id, updated in place with
  `setOnlyAlertOnce(true)`; the count starts at 0 each time bypass is turned on.
- Title: "Main laptop: 40 ran without asking" (friendly name, never `device.name`, bug B4). Text: the last command.
  `InboxStyle` with the last five commands (mono is not available in notifications; plain text, cut at 60 chars),
  summary text "Not asking · no limit" or "Not asking · ends 15:40".
- `setColor(caution)` and small icon `ic_notification_paused`; `setCategory(CATEGORY_STATUS)`.
- Tap: opens History filtered to that computer and "Ran without asking" (a new filter chip in History, review 6A).
- Action: "Turn off" (needs the phone unlocked), which turns bypass off for that computer and then posts nothing
  else; Undo for it is in the app's snackbar only (a notification has no undo).
- When bypass ends (turned off, or time up) the notification stays with text "Bypass ended at 15:40 · 40 ran" until
  dismissed; the next period starts a fresh one.
- The request notification uses the friendly name too: "sudo on Main laptop: apt install ripgrep".
- Tests: a unit test of the text builder (count, last five, ends text, friendly name), and a Robolectric test that
  40 bypass events post one notification with one id.

## 7. Modes in place of three timers (Q7)

Not in this fix, by Harsh's answer. The fix run notes it in its record as the next design change.

## 8. Offline laptop (Q8)

Wireframe: in [`img/01-home-bypass.svg`](img/01-home-bypass.svg) (right phone).

- The watcher keeps, per computer, the last time it was seen online (`lastOnlineAt`, persisted, so a phone restart
  does not lose it).
- **Offline and seen online in the last 60 min:** a segmented row at the top of the Approvals card, above any
  caution row: leading `Icons.Outlined.CloudOff` in `error` (icon only), headline (`titleMedium`, `onSurface`) "Old
  laptop can't reach you", supporting (`bodyMedium`) "Offline since 10:58. Its requests wait there." Fill
  `surfaceContainerHigh` (not `errorContainer`: the colour is on the icon). Tap opens that computer.
- **Offline for longer, or never seen online since install:** no row at the top. Its computer card shows one grey
  line (`bodyMedium`, `onSurfaceVariant`, leading dot in `outline`): "Offline since yesterday 21:10".
- In both cases the raw exception (`Failed to connect to /127.0.0.1:18779`) moves behind a "Details" `TextButton`
  in the computer screen (review 4A); the card shows the short cause ("No answer at 100.100.0.2").
- The rule is one pure function, `OfflineRule.atTop(now, lastOnlineAt): Boolean`, with tests at 0, 59, 60, 61 min,
  `null`, and a clock set backwards.
- "Nothing waiting" with a tick shows only when every computer is online and asking (bug B5).

## 9. Undo snackbars (rule 15)

Wireframe: [`img/05-undo-snackbars.svg`](img/05-undo-snackbars.svg).

Component: one `SnackbarHost` in the `Scaffold` of Home and of the computer screen; `showSnackbar(message,
actionLabel = "Undo", withDismissAction = true, duration = SnackbarDuration.Long)` (about 10 s). Text `bodyMedium`.
Feedback that was a status line at the top of the computer screen or a Toast becomes a snackbar (audit K5).

### 9.1 The cases, by who did what

| User action | Its consequences | Steps | First Undo | Second Undo |
| --- | --- | --- | --- | --- |
| Turn off (Home row, `Off` choice, notification action) | bypass off; the password drops back to its normal window (automatic follow-up of the broker) | **2** | restores the password window to "held while bypass is on" | turns bypass back on with its **original end** (or no limit) |
| Revoke one chat | that chat's trust removed | 1 | restores it with its original expiry | |
| Revoke all | every trust removed | 1 | restores all of them with their original expiries | |
| Trust → Off | setting 0, then the broker revokes every trust (automatic follow-up) | **2** | restores the revoked chats (shown as "paused" while trust is Off) | restores the old trust length; the chats work again |
| Approve + trust (Home card, approval screen) | command ran; chat trusted | 1 | removes the trust; the snackbar says "The command already ran and can't be undone. Trust for this chat removed." | |
| Approve once, Deny | command ran / was refused | no Undo | (a command that ran is in the past) | |
| Bypass ends because its time is up | not a user action | no Undo | | |

**The snackbar walks the steps.** A snackbar has one action, so each one offers the next step:

1. After the action (Turn off): "Main laptop asks again. [Undo]" (in a two-step case the first Undo reverts the
   follow-up).
2. After an Undo, if a step is left: "Password held again. [Undo]" (the user's own action next).
3. After the last Undo: "Main laptop not asking again until 15:40. [Redo]".
4. **Redo mirrors the steps in reverse**: the first Redo re-does the user's own action, the second Redo the follow-up
   ("Asking back on. [Redo]" then "Password back to 15 min. [Redo]"), each with its own snackbar, then nothing.

Any new action on that screen clears the stack. The walk is held by one pure `UndoSteps` object (a list of steps and
a position), so every case is a unit test without a UI.

### 9.2 Time that has passed is not put back

- Undo of Turn off restores the original end. If that end has passed while bypass was off, the snackbar's action
  result says "Bypass would have ended at 15:40: can't be undone" and nothing is turned on. Commands that asked while
  it was off stay asked (they are not re-run without asking).
- Undo of a revoke restores each trust with its original expiry; a trust whose expiry has passed is not restored,
  and the result says so: "2 chats restored. 1 had already ended and can't be undone."
- Undo never restarts a time from now: a restored trust ends when it would have ended anyway.

### 9.3 Broker side (so Undo is safe)

- `/v1/bypass` action `off`, `/v1/grants/revoke` and `/v1/settings` (trust 0) answer with `undo: {"token": "<random
  128-bit hex>", "expires": now + 30}` and keep what they removed (the bypass end, the trust records with their
  hashes, the old setting) in memory only, never on disk, for 30 s.
- `POST /v1/undo {"token": ..., "step": 1|2}` restores one step, and `POST /v1/redo {"token": ..., "step": 2|1}`
  re-applies it (in the reverse order), each renewing the 30 s. A Redo of the user's own step does only that step
  (for Turn off: bypass off with the password still held), and the Redo of the follow-up does the rest, so the two
  steps stay two in both directions. Refused with `undo_expired`, `undo_unknown`, `undo_wrong_step`, and with
  `undo_past` (plus the text above) when the time has passed. Only the phone that made
  the change can use its token (checked against the caller's phone fingerprint, as grants are).
- Undo of Turn off turns bypass on again **without the countdown and the password dialog** only while the broker
  still holds the password and within the 30 s; otherwise the result is "Needs your password" and the app opens the
  normal turn-on dialog. This is the one place bypass turns on without the countdown (deviation D4).
- Every undo is a History line ("You undid turning off asking on Main laptop").
- Tests: per row of 9.1 on the broker (both steps, each refusal, the 30 s limit with the test clock, past ends),
  and on the app (`UndoTest` for the step order and texts, a UI test per snackbar).

## 10. Font scale check (Q9)

Every changed screen is rendered at default font and display size and at **200 % font scale**, phone (384 dp) and
tablet, light and dark, from the demo build with the fake broker. At 200 %: the button group may wrap its labels to
two lines but must not cut them; the caution row's Turn off moves under the text (a `FlowRow`); the chat id on the
computer screen is truncated in the middle (`claude-…#c12c3e`) with Revoke under it (audit L5). Harsh then reviews
on his phone.

## Deviations from M3 Expressive, with reasons

| # | Deviation | Reason |
| --- | --- | --- |
| D1 | An amber add-on colour role (`caution`) that the M3 scheme does not have | M3 has no warning role; tertiary is green in this scheme and would read as "all good" (review, Q1). M3 allows custom add-on colours; contrast is tested. |
| D2 | One setting uses two controls (a connected button group and a chip row) | A connected group fits only four choices at 384 dp; the custom value and Custom… need a place. They form one selectable group for TalkBack. |
| D3 | Possibly "Restart" in place of "Until restart" | Only if the full label does not fit in the group at 384 dp. |
| D4 | Undo of Turn off skips the 25 s countdown | It restores a state Harsh turned on with the full gate minutes earlier, within 30 s, with the password still held. |
| D5 | The minimum text size is 14 sp (M3's `bodySmall` and `labelSmall` are 12 and 11) | Harsh found 11-12 sp too small (0.7.1). |
| D6 | No duration picker component in M3: the For tab uses `TimeInput`-style number fields | Closest M3 pattern; `TimePicker` is used as is for Until. |
| D7 | The selected "Don't ask" choice is amber, not the group's usual primary | It is a chosen risk, the same signal as the caution row. |

## Changes per file (for the fix run's plan)

| File (0.7.1) | Change | Sections |
| --- | --- | --- |
| `ui/Theme.kt` | `caution` roles, type rule KDoc | 0.1, 0.2 |
| `ui/Components.kt` | 8 dp gaps, header alignment, segmented row, snackbar host, remove `danger` | 0.3, 1, 9 |
| `features/sudo/HomeScreen.kt` | caution rows with Turn off, offline row, Review rule, two approve buttons | 1, 2, 8 |
| `features/sudo/ApprovalActivity.kt` | bottom bar, full request, buttons | 2 |
| `features/sudo/SudoSettings.kt` | quick choices, custom labels, help lines, `ApproveRule`, `OfflineRule` | 2, 3, 5, 8 |
| `features/sudo/SudoSettingsSection.kt` | button group + chip row, (i) rich tooltips, bottom sheet | 3, 5 |
| `features/sudo/ComputerScreen.kt` | dialog colours and text, snackbars, Details | 1, 8, 9 |
| `features/sudo/WatchService.kt` | summary notification, ongoing text, friendly names, notification actions | 1, 2, 6 |
| `features/sudo/HistoryScreen.kt` | "Ran without asking" filter, wording of own changes (bug B2) | 6 |
| `gateway/sudo_broker.py` | new keys and limits, `bypass_end`, undo tokens, `/v1/undo`, `custom_lengths` | 3.4, 9.3 |
| `tests/unit_sudo_broker.sh`, app tests | as listed per section | all |
