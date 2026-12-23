# Versions and automatic updates

Every computer of the system (the hub and its devices, or one standalone computer) runs the same release and keeps
itself on it. Nobody has to log in to each computer to update it.

## Supported systems

| System | Status | Release file |
|---|---|---|
| Linux, x86-64 | supported | `mcp-gateway-X.Y.Z-linux-amd64.tar.gz` |
| Linux, 32-bit ARM (armv7, e.g. the TV-box hub) | supported | `mcp-gateway-X.Y.Z-linux-armv7.tar.gz` |
| Windows | experimental, not run yet | not built yet |
| macOS | experimental, not run yet | not built yet |
| Android | experimental, not run yet | not built yet |

"Not run yet" is literal: the updater has an adapter stub for these systems that only says "not implemented"; no code
of this project has run on them. Linux arm64 builds (`scripts/release.sh --arch arm64`) but is not in the release yet.

## One version, two numbers

- **The version** (semver, `X.Y.Z`) is in the file `VERSION` at the top of the repository, and only there. Since
  0.5.0 it is also the **phone app's** version (see "Version numbers" below).
  `install.sh` and `scripts/release.sh` stamp it into the gateway binary (`mcpproxyd -version`) and write it to
  `~/.mcp-gateway/VERSION`. A release is the git tag `vX.Y.Z` with a GitHub Release of the same name.
- **The wire protocol** (a small integer) is how a hub and its devices talk. It changes only when two releases could
  no longer understand each other. It lives in the code (`gateway.Protocol` and `gateway.MinProtocol` in the patch):
  a hub serves devices whose protocol is between its `MinProtocol` and its `Protocol`. A device from before
  versioning reports nothing and counts as protocol 1 (the protocol of every release so far).

`mcp-gateway version` shows both. `mcp-gateway status` has a `version:` line and, when computers differ, a
`version mismatch` line. The hub's website Home shows each computer's version and flags the ones that differ.

## Version numbers (gateway and phone app)

Since 0.5.0 the gateway and the app carry **one** version: the `VERSION` file. `gateway/appversion.py` turns it into
the app's `versionName` and `versionCode` when the APK is built, so the code only ever goes up:

```
versionCode = major * 10,000,000 + minor * 100,000 + patch * 1,000 + stage
stage: dev 1..199 (commits since the last release tag) | alpha.N 200+N | beta.N 400+N | rc.N 600+N | release 900
0.4.1 (the last app with its own number) = 9     0.5.0 = 500900     0.5.1-dev.3 = 501003     1.2.3 = 10203900
```

- A **release build** is made from exactly the tag `vX.Y.Z` with no changes: `versionName` = `X.Y.Z`.
- Anything else is a **dev build**: `versionName` = `X.Y.Z-dev.N+<commit>`, plus `.dirty` (and a loud warning in the
  build) when there are uncommitted changes. When `VERSION` is already released (not bumped yet), a dev build counts as
  the next patch, so it is never older than that release. `scripts/release.sh` refuses dev and dirty builds.
- Why the first unified number is **0.5.0** and not 0.2.0: the 0.4.x app's own updater compares versionNames, so the
  first unified app must be above 0.4.1 or phones would never be offered it; for the gateway 0.1.5 -> 0.5.0 is just
  a jump up. Undo: none needed; a later release only has to be higher.
- Every release carries `app.json` (listed in `SHA256SUMS`): `version`, `version_code`, `asset`, `size`, `sha256`,
  `signer_sha256`, `lineage_sha256` (oldest first), `data_schema` (the app's `Migrations.CURRENT`), `min_sdk`,
  `broker_api` (the sudo broker API, `/v1`), `format`. `mcp-gateway app` and the app's updater read it.
- `python3 -I gateway/appversion.py` shows what a build of the checkout would be.

## The phone app

Installed and updated **from a laptop over adb** (USB or Wireless debugging); no Play Store, no Google developer
registration. Details and commands: README, "Install the app".

- `mcp-gateway app` (gateway/app_install.py) takes the APK of the latest release that has `app.json`, checks
  `app.json` against `SHA256SUMS`, the APK against both, and the signer against the pinned project key (every
  signature scheme, read by `gateway/apksig.py`; Android checks the cryptography itself at install). It caches the APK
  in `~/.mcp-gateway/app/apk/`, resumes a cut download and retries. Then `adb install -r`, never `-d`, never an
  uninstall; a signature clash, a downgrade, no space or a declined prompt stops with a plain sentence.
- The **plug-in watcher** runs inside the updater service on computers with adb (the real install only, never from a
  test home). A phone with an older app is updated by itself, never while a sudo approval waits on it; a phone without
  the app gets an offer (laptop popup "Install Gateway on <model>?" Identify / Install / Not now; on a headless
  computer it waits in `mcp-gateway app list`). At most 2 installs at once; a failed one waits 30 min; "Not now" waits
  a day. Switches in `settings.json`: `"app": {"watch": false}` (no watcher), `"auto_update": false` (offer only),
  `"offer": false` (no first-install offers).
- After an install, `REQUEST_INSTALL_PACKAGES` is granted with `appops`, so the optional in-app updater never sends
  anyone to Settings. A first install opens the app.
- **The in-app updater is optional.** It checks the same files, decides by `versionCode` (app.json), asks before a
  download on mobile data ("Update now / On Wi-Fi") and never runs while a sudo request waits. **From 2027** Android
  asks for a one-time "advanced flow" on the phone before an app from an unregistered developer can update itself;
  updates over adb from a laptop never need it.
- The **signing key** was rotated in 0.5.0 (APK Signature Scheme v3, lineage old -> new): no uninstall, phones on
  0.4.x take 0.5.0 as a normal update. Files, recovery note: [RELEASING.md](RELEASING.md), "Signing key".
- The TV-box hub (Debian 13 armhf) has no adb installed; Debian's `adb` package (1:34.0.5) is available for it, so
  `sudo apt install adb` would make the box a place to plug phones into too (not done, not tested there).

## How each computer learns the others' versions

- **Hub → device, on every connect:** the hub's heartbeat of a device (`/healthz`, every 5 s, and before a first
  use) carries the device's version and protocol in two headers. The hub keeps them per device.
- **Device → hub:** the device's updater tells the hub its version (`POST /device/version`, tailnet only, with the
  device's own pairing token) at start and every 5 minutes. The answer carries the hub's version, protocol and
  **pin** (below), or `426 update needed`.

## When a computer checks for an update

The updater (`mcp-gateway-updater` user service, `updater.py run`) checks the release source:

1. at start (so after every boot),
2. again about a minute later,
3. the moment the network comes back: a down→up change of the default route, and, after a failed check (offline,
   release server down), retries with backoff 30 s, 60 s, ... up to 30 min,
4. every 6 hours ± 30 minutes (jitter, so the computers do not all ask at once),
5. when a peer reports another version: on a device, the hub's version or pin differs from its own; on the hub, a
   device's version differs. At most one such check per peer version per 10 minutes. When the hub answers
   "update needed", the device checks at once.

A peer's version **only triggers a check**. A computer never installs anything it got from another computer: it
always downloads from the release source and verifies it there.

## The update rule

- The **target** is the latest GitHub Release, or the version the hub **pinned**.
- Own version older than the target: update.
- Own version newer than the target (a development build): **never downgraded automatically**.
- A pin may be older than the own version: then it goes back to the pin. This is the **rollback path** for the
  whole system.
- **Hub first, devices follow:** a device whose hub runs an older version than the target waits ("hub first") until
  the hub has updated, at most 24 hours (a hub that cannot update must not hold its devices back forever). The hub
  itself never waits.
- A version that failed its health check on this computer is not tried again by itself (until a newer release, or
  `mcp-gateway update now --force`).
- A computer that was off or offline and is behind updates at its next check (boot, network back): nothing to do by
  hand.

## What an update does (and how it stays safe)

Every step is written to `~/.mcp-gateway/logs/updater.log` (`mcp-gateway update log`).

1. Download over **HTTPS only** (plain http only to 127.0.0.1, for tests; a redirect to http is refused): the
   release file for this computer and `SHA256SUMS`. At most 300 MB.
2. **Verify the SHA-256** against `SHA256SUMS`. A mismatch is refused; nothing changes.
3. Unpack into `~/.mcp-gateway/versions/<version>-<time>/`: only plain files and folders, all under one top folder
   (no links, no absolute paths, no `..`).
4. Check the new files before using them: `VERSION` says the release's version, `mcpproxyd -version` runs here and
   says it too, every Python file compiles, the new updater passes its self-test.
5. Wait until no tool call is running (the gateway's `/version` counts them), at most 15 minutes; after that it
   updates anyway and says so in the log.
6. **Switch atomically:** `~/.mcp-gateway/current` is a link to the version folder, and `bin/mcpproxyd`,
   `bin/mcp-gateway`, `approver.py`, `updater.py` ... are links through it. One `rename()` of `current` switches
   them all at once; `previous` points at the old folder, which stays. (An install made by `install.sh` has plain
   files; the first update copies them into `versions/<old>-local-<time>/` and links them, without a moment without
   a working version.) `config.yaml` and `gateway.env` are backed up next to the old version.
7. Render the config with the new CLI and **restart through the service manager** (systemd user units on Linux).
8. **Health check:** the gateway must answer `/version` with the new version 5 times in a row, one second apart,
   within 90 seconds, and systemd must say it runs.
9. **Not healthy: roll back by itself:** switch back, restore `config.yaml` / `gateway.env`, restart, check the old
   version answers. The failed version is remembered and skipped.
10. Healthy: keep only the current and the previous version folders, then restart the updater itself on the new
    code (same service, `exec`).

Besides the gateway and its popup service, an update (and a rollback) restarts the remote-approver services that
`mcp-gateway approver remote add` made (`mcp-gateway-approver-<hub>.service`), those that are enabled or active. One
that will not restart is logged (`extra-approver unit=... outcome=failed`) and does not fail the update. Updaters
before 0.1.1 do not do this, so a new updater also does it once at its first start after being installed by an older
one. `./install.sh` run by hand does not restart them.

If the computer loses power between steps 6 and 8, the updater finds the unfinished update in
`~/.mcp-gateway/update-state.json` at its next start and finishes it (health check) or rolls it back.

## Pin and roll back

| What | Command |
|---|---|
| Hold every computer on a version (also an older one) | on the hub: `mcp-gateway update pin 0.1.0` |
| Follow the latest release again | on the hub: `mcp-gateway update unpin` |
| Back to the previous version on one computer now | `mcp-gateway update rollback` (that version is then skipped here) |
| Check now | `mcp-gateway update now` (`--force` retries a version that failed here) |
| What is going on | `mcp-gateway update` / `mcp-gateway update log` |

The hub reads its pin from `settings.json` (`"update": {"pin": "0.1.0"}`) and hands it to its devices in the
`/device/version` answer; they follow within about 5 minutes. A pin only names a release: each device fetches and
verifies it from the release source itself. A standalone computer can pin itself the same way.

Other settings (`settings.json`, `"update": {...}`): `"source"` (default
`https://api.github.com/repos/harshp2008/mcp-gateway`), `"auto": false` (only `update now` installs).

## Wire protocol: when a hub refuses a device

If a device's protocol is outside what the hub serves, the hub:

- keeps the device down with the reason `update needed: LAPTOP runs 0.1.0 (protocol 1) and this hub (version 0.4.0)
  needs protocol 2 or newer ...`, and every call to it gets that sentence (nothing runs there),
- refuses to pair it (`mcp-gateway join` then checks for an update at once),
- answers the device's `/device/version` with `426` and the same sentence; the device's updater checks at once,
  updates from the release source, tells the hub, and the hub takes it back immediately.

A device newer than its hub gets "update the hub first".

## Offline

- No network at boot: the start check waits; retries with backoff; the moment the default route comes back it checks.
- Release server down: the same backoff retries.
- Hub unreachable: a device still checks the release source and updates (it remembers the hub's last pin). It does not
  wait for a hub it cannot reach.
- Nothing about updates ever blocks the gateway itself: it keeps running the version it has.

## Trust model

- **The GitHub Release is the source of truth.** Whoever can publish a release on the repository can update every
  computer. Protect the GitHub account (2FA) and the repository (tag protection).
- **What is verified:** HTTPS to GitHub (TLS, system certificate store), and the SHA-256 of each file against
  `SHA256SUMS` of the same release. This catches broken, truncated or swapped downloads; it does **not** protect
  against someone who can publish releases (they can publish a matching `SHA256SUMS` too).
- **Decided for now: no signature check on the devices.** A signature needs a signing key kept off GitHub and a
  verifier on every device (the Python standard library has no Ed25519); GitHub build attestations need `gh` or a
  Sigstore client. The release workflow already records a **build provenance attestation** for every archive
  (`actions/attest-build-provenance`), so a file can be checked by hand:
  `gh attestation verify mcp-gateway-0.1.0-linux-amd64.tar.gz --repo harshp2008/mcp-gateway`. Checking that on
  every device (or a minisign/Ed25519 key pinned at install) is on the to-do list.
- **The phone app's APK is pinned to the project's signing key** before it reaches a phone (`mcp-gateway app`) and
  by Android itself on every update, so publishing a release alone cannot put another app on a phone. The gateway
  archives have no such pin yet (audit D6).
- **Peers are never a source of files.** The hub can only make a device *look* (and name a pin, which is again
  fetched from GitHub and verified). Anyone on the tailnet who fakes a version header can at most cause an extra,
  rate-limited check.
- The updater runs as the same user as the gateway, never as root. It writes only inside `~/.mcp-gateway` (and, for
  the default home, that user's systemd unit files).

## Making a release

1. Change `VERSION` (for example `0.2.0`), write `docs/release-notes/0.2.0.md` (added to the release notes),
   commit, merge to `main`.
2. Tag and push the tag: `git tag v0.2.0 && git push origin v0.2.0`.
3. The workflow `.github/workflows/release.yml` checks that the tag equals `VERSION`, runs the unit tests, builds
   linux amd64 and linux armv7 with `scripts/release.sh`, checks the archives, records build provenance and
   creates the GitHub Release with the two archives and `SHA256SUMS` **as a draft** (no updater sees a draft).
4. On Main laptop, `scripts/release.sh --publish-apk v0.2.0` builds and checks the phone app's APK (CI cannot sign
   it): its versionName must be the tag and its versionCode the scheme's, its signer the pinned key with the lineage.
   It attaches the APK and `app.json`, adds their lines to `SHA256SUMS`, re-checks everything and publishes the
   release ([RELEASING.md](RELEASING.md)). Every release carries the APK.
5. Within 6 hours (or at the next boot, or at once with `mcp-gateway update now` on the hub) the hub updates, then
   its devices follow.

`scripts/release.sh --out /tmp/<scratch>/dist` builds the same files locally (needs Go, git and network for the
upstream source, or `--src` with a patched checkout). It never tags, pushes or publishes. `--check-apk [REF]` builds
and checks the APK only (uploads nothing).

## First rollout (from an install made before versioning)

A computer installed before this change has no updater. Install once by hand (`git pull && ./install.sh` in the
clone, or `./install.sh` from an unpacked release archive, which ships the gateway prebuilt). From then on it
updates itself. Hub first: update the hub, then the laptops.
Copy-paste steps with backup and rollback for the first release: [RELEASING.md](RELEASING.md).

## Tests

- `tests/unit_appversion.py` (version numbers), `tests/unit_apksig.py` (signer and lineage pin, fixture APKs signed
  with throwaway test keys), `tests/unit_app_install.py` (`mcp-gateway app` and the watcher against a fake adb and a
  fake release server), Android `AppJsonTest`, `AdbStatusTest`.
- `tests/unit_versioning.py`: the update rule, HTTPS-only, SHA256SUMS, archive checks, switch + roll back,
  interrupted updates, the per-OS adapter and the honest stubs, the installer and release texts.
- `tests/live_versioning.py`: a real hub and two real devices with their real updaters against a local fake
  "GitHub Releases" server, release files built by `scripts/release.sh`.
- Go: `gateway/version_test.go`, `gateway/version_internal_test.go`, `cmd/mcpproxyd/version_test.go`.
