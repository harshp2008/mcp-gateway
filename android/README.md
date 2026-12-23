# Gateway (Android companion app) v0.1

Phone app for the MCP gateway. v0.1 does one thing: **approve or deny `sudo` on your computers
from your phone.** Each laptop runs a small "sudo broker" HTTP API on its Tailscale address; the
app watches every paired laptop and pops a heads-up notification when one wants sudo.

Package `dev.harshp.mcpgw`, minSdk 26, targetSdk 34. No AndroidX, no Firebase, no third-party
libraries: framework `Activity`/`Service`, `HttpURLConnection`, `org.json`. Debug APK is ~0.9 MB.

## What it does

- **Main screen**: pending requests ("Waiting for you"), paired computers with an online/offline
  dot (from `/v1/info`), bypass state and cached-password state. Buttons: Add computer, Log,
  Refresh, and a shortcut to battery-optimisation settings (so Android doesn't kill the watcher).
- **Approval screen** (from the notification or the pending list): computer, the exact command in
  monospace, cwd, countdown to expiry, password field only when `needs_password`, Approve / Deny.
  `wrong_password` keeps the screen open and asks again.
- **Computer screen** (tap a computer): "Bypass all permissions" switch, "Forget cached
  password", Log, Remove this computer.
  - Turning bypass ON is two steps: the switch calls `arm`, a red warning and a countdown appear
    (server's `confirm_after - now`, ~25 s). Only at 0 does "Turn on bypass" enable; it calls
    `confirm`. If the arm window (`arm_expires`) passes, it resets. Turning OFF is instant.
- **Log screen**: last 50 events per computer (`phone` / `cached` / `bypass` / `denied` /
  `expired`, exit code).
- **Background**: a foreground service (type `dataSync`, low-importance "Watching N computers"
  notification) runs per computer:
  - a long-poll loop on `GET /v1/pending?wait=25` (backoff 1 s doubling to 60 s on errors);
    a new request id posts a HIGH importance notification on channel `sudo_requests`
    ("sudo on <device>: <cmd>"), tap opens the approval screen, plus a "Deny" action that denies
    without opening the app. Requests that disappear (answered elsewhere, expired) have their
    notification removed.
  - `GET /v1/log` every 30 s; each new entry with `how == "bypass"` posts a silent LOW notification
    on channel `sudo_quiet` ("sudo used on <device> (bypass): <cmd>"). The first poll ever only
    sets a baseline so old entries don't flood you.
  - Starts from the main screen and on `BOOT_COMPLETED` / app update.
- `POST_NOTIFICATIONS` is requested at runtime on Android 13+.

## Pair a computer

On the laptop, the broker prints a pairing string:

```
mcpgw-sudo://HOST:8768?device=NAME&token=TOKEN
```

In the app: **Add computer**, paste it, **Add**. `HOST` can be the Tailscale IP (100.x.y.z) or
the MagicDNS name (`host.tailXXXX.ts.net`). Pairing again with the same `device` name replaces
the old entry (e.g. new token). Tapping an `mcpgw-sudo://` link on the phone opens the same dialog
prefilled; nothing is saved until you press Add.

## Build and install

Gradle 8.11.1 can't run on Java 25 (the laptop's default `java`), so point it at Java 21:

```
cd android
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 ./gradlew assembleDebug --offline
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

`local.properties` (`sdk.dir=/home/harsh/Android/Sdk`) is git-ignored. AGP 8.9.3 and Kotlin
2.1.20, same as uscreen-pro, so it builds from the offline Gradle cache.

## API the app expects (sudo broker, port 8768, plain HTTP inside the tailnet)

Every request carries `Authorization: Bearer TOKEN`. Times are Unix seconds. 401/403 means the
token was rejected.

| Call | Reply |
|---|---|
| `GET /v1/info` | `{"device","version","bypass":{"on","confirm_after"\|null,"arm_expires"\|null},"cache":{"minutes","cached","expires_in"}}` |
| `GET /v1/pending?wait=25` (long-poll) | `{"requests":[{"id","cmd","cwd","requested_at","expires_at","needs_password"}]}` |
| `POST /v1/answer {"id","action":"approve"\|"deny","password"?}` | `{"ok", "error"?}`; `error:"wrong_password"` re-prompts |
| `POST /v1/bypass {"action":"arm"}` | `{"confirm_after","arm_expires"}` |
| `POST /v1/bypass {"action":"confirm"}` | `{"ok":true}` (only after `confirm_after`) |
| `POST /v1/bypass {"action":"off"}` | `{"ok":true}` |
| `POST /v1/forget` | `{"ok":true}` (drop cached password) |
| `GET /v1/log?limit=50` | `{"entries":[{"time","cmd","how","exit_code"\|null}]}` |

Notes for the broker side:
- A non-2xx reply with a JSON body that has `"error"` is passed to the app as `{"ok":false,"error":...}`.
- If `/v1/pending` returns at once while something is pending, the app waits 2 s between polls
  (no busy loop).
- `error` values `expired` / `not_found` on `/v1/answer` are shown as "request is gone".
- The `password` field is sent only when `needs_password` is true.

## Security notes

- **The password is never stored.** It lives only in the approval screen's field; the field is
  cleared the moment Approve is pressed (before the network call), when the screen goes to the
  background, and when it closes. The field has `isSaveEnabled=false` (not kept in saved state)
  and autofill off. It is never logged. Best effort only: Kotlin/Java strings can't be wiped
  from memory, so a copy lives briefly in the request body.
- **FLAG_SECURE** on the approval screen: no screenshots, no recents thumbnail.
- **Cleartext only inside the tailnet.** Android's network security config can't express IP
  ranges, so `base-config` allows cleartext (plus an explicit `ts.net` domain-config). The real
  limit is in `GatewayClient`: before every request it resolves the host and refuses unless every
  address is in Tailscale's ranges (100.64.0.0/10 or fd7a:115c:a1e0::/48). WireGuard encrypts
  the traffic.
- **Tokens** are in normal `SharedPreferences` (`MODE_PRIVATE`): `androidx.security`
  (EncryptedSharedPreferences) isn't in the offline Gradle cache. `allowBackup=false` keeps them
  out of cloud backups. Upgrade path: add `androidx.security:security-crypto` and swap
  `DeviceStore.prefs()`.
- Notifications are `VISIBILITY_PRIVATE` with a public version ("sudo request on <device>"), so
  the command isn't shown on the lock screen.

## Code layout (built so later features slot in)

```
app/src/main/java/dev/harshp/mcpgw/
  App.kt                      notification channels
  BootReceiver.kt             restart watcher after boot / update
  core/GatewayClient.kt       THE http client: bearer auth + tailnet-only check
  core/DeviceStore.kt         paired computers (+ Pairing string parser)
  core/Notifications.kt       channel ids
  ui/MainActivity.kt          main screen
  ui/Views.kt                 tiny view helpers (screens are built in code)
  features/sudo/              v0.1: SudoApi, WatchService, ApprovalActivity,
                              ComputerSettingsActivity, LogActivity, DenyReceiver, PendingStore
  features/screen/            PLANNED: view a computer's screen remotely over Tailscale
  features/tools/             PLANNED: call gateway functions from the phone
  features/storage/           PLANNED: file/storage access
```

A new feature gets its own package under `features/`, its own API class on top of
`GatewayClient`, and an entry on the main screen.

## Known limits / untested in v0.1

- Not yet run against a real broker (built before the broker was running).
- Doze can still delay the long-poll when the phone is idle; use the battery-settings button to
  exempt the app.
- targetSdk 34: on Android 15 a `dataSync` service is capped at 6 h/day only for apps targeting
  35+, so it doesn't apply yet. Moving to targetSdk 35 needs a different service type.
- Clock skew between phone and laptop shifts the bypass countdown; the server is the judge
  (an early confirm is rejected and can be pressed again).
