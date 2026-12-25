# UX audit: the Gateway app on a tablet (25 Dec 2026)

A fresh, critical pass over what a user sees. No product code was changed.

**What was looked at:** app `0.7.1`, the APK installed on the SM-X616B, copied into a throwaway Android 16 emulator
(2560x1600, density 340) with no internet and fresh data. A small stand-in broker inside the emulator's own network
served made-up sudo requests; it ran nothing. The real tablet, the live gateway and the real computers were not
touched. The built-in Tailscale does not run on x86, so the app used its other route.

The queued `gateway-m3-audit` and `gateway-design-review` items cover components and design. This pass is about
using the app.

## Counts

| Broken | Confusing | Ugly | Polish | Total |
|---|---|---|---|---|
| 1 | 6 | 2 | 3 | 12 |

## Top 3 fixes

1. Never approve from a cut-off command (B1). UI.
2. Do not say "Nothing waiting" with a green tick when no request can arrive (C1). Behaviour.
3. Offer "once only" wherever one tap approves (C3). UI.

## Broken

### B1. The home card cuts the command after three lines and still approves in one tap

The welcome screen promises "You see the exact command". The request card shows three lines and "…", with "Approve"
beside it. When the computer still holds the password, that one tap runs the whole command and trusts the chat for
8 hours. The test command ended in `curl ... | sh`, which the card did not show.

![The card stops before the dangerous part](screenshots/ux-audit-2026-12-24-devices/home-cut-command.png)

`RequestCard` in `ui/HomeScreen.kt` sets `maxLines = 3`. The full screen shows everything (below), and the expanded
notification showed all of this 500-character command.

Fix: when the text does not fit, replace "Approve" with "Review", which opens the full screen. Add a test with a long
command.

![The full screen shows the end of the same command](screenshots/ux-audit-2026-12-24-devices/approval-full-command.png)

## Confusing

- **C1. "Nothing waiting" with a green tick while nothing can arrive.** It showed with the only computer offline, and
  also with notifications off and no computer paired. A user takes it to mean all is well. Fix: "Can't receive
  requests" with the reason, in the warning colour.

  ![Offline, under a green tick](screenshots/ux-audit-2026-12-24-devices/nothing-waiting-offline.png)

- **C2. An offline computer shows a raw error:** "built-in Tailscale: unavailable; Failed to connect to
  /100.100.0.2:8768". Fix: "Offline. Is it on, and signed in to Tailscale?", with the raw text behind "Details".
- **C3. One tap grants 8 hours.** The home card and the notification offer only "Approve" and "Deny". "Approve once"
  is only on the full screen, as a small text button under the large "Approve". The card does say "Approve trusts it
  for 8 h". Fix: offer both wherever approval is offered, with "once" as the easier one.
- **C4. "Look there" gives no answer.** Type a computer name that does not exist, tap it, and when the search ends the
  screen is as before, with a message about Tailscale that does not mention the name. Fix: "No answer from
  nowhere-box", with what to check.

  ![After the search: nothing about the name](screenshots/ux-audit-2026-12-24-devices/lookup-no-answer.png)

- **C5. Every user is walked through a developer step.** "Install builds without a cable" lists `adb pair`,
  `adb connect` and `adb install -r`, numbered from 0. Fix: move it out of setup.
- **C6. A tablet is called a phone** ("Approve sudo from your phone", "No computer paired yet on this phone"). Fix:
  "this device".

## Ugly

- **U1.** The "Gateway" and "History" titles sit at the far left of a tablet while the content is a centred column.
- **U2.** With a long command, "Approve" is half below the screen and "Deny" is off it. Fix: keep the buttons at the
  bottom and scroll the command above them.

## Polish

- **P1.** One setup step has both "Skip" at the top and "Skip / Next" at the bottom.
- **P2.** The pairing step offers a name field, "Look there", "Search again" and "Type a name" together, after two
  sentences that both say to type a name.
- **P3.** At the largest font, card icons sit beside the last lines of text, not the title.

## What works well

Material 3 Expressive with UScreen Pro's green throughout. Light, dark, portrait and the largest font showed no
clipping on the home screen. The notification shows the command, the folder and who asked, and says that approving
trusts the chat.

## Not checked

- The built-in Tailscale (x86 emulator), sign-in, updates, the computer screen and its settings, bypass, reboot-once,
  fingerprint approval, and history with entries.
- On the phone (it is on the old laptop): the card and the approval screen at phone width, the notification on the
  lock screen, and the collapsed notification: does it offer "Approve" while showing one line?
