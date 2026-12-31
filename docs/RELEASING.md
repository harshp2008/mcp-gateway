# Releasing, rolling back, and the first manual install

How the updater works: [UPDATES.md](UPDATES.md). **Only Linux has been run.** Windows, macOS and Android are
**experimental, not run yet**: no release files are built for them and their updater only says "not implemented".

## Cut a release

Every installed computer updates itself within about 6 hours of a release, so run the gate first.

1. On a branch: change `VERSION` (for example `0.5.1`; it is the gateway's AND the phone app's version since 0.5.0),
   write `docs/release-notes/0.5.1.md` (the workflow puts it in the release notes), open a PR, run the gate on it.
   If the app changed, also run `cd android && ./gradlew testDebugUnitTest` and install a dev build on a test phone
   with `mcp-gateway app install` (Main laptop; the build needs the signing key, "Signing key" below).
2. The gate (the release workflow runs **no Go tests**, so this is by hand):

```bash
REPO=<path-to-your-clone>; D=$(mktemp -d /tmp/w11c-sandbox.XXXXXX); git clone -q https://github.com/hoophq/mcpproxy "$D/src" && cd "$D/src" && git checkout -q "$(sed -n 's/^UPSTREAM_COMMIT=//p' "$REPO/install.sh")" && git apply --whitespace=nowarn "$REPO/patches/mcpproxy.patch" && go build ./... && go vet ./... && for i in 1 2 3 4 5; do go test -race -count=1 ./... || { echo "GATE FAILED on run $i"; break; }; done
```

```bash
cd <path-to-your-clone> && for t in tests/unit_*.py; do python3 -I "$t" || echo "FAILED: $t"; done
```

3. Merge with a merge commit, then tag the merged `main` commit and push the tag:

```bash
cd <path-to-your-clone> && git checkout main && git pull --ff-only && git tag "v$(tr -d ' \n' < VERSION)" && git push origin "v$(tr -d ' \n' < VERSION)"
```

4. `.github/workflows/release.yml` builds and creates the GitHub Release itself (two archives + `SHA256SUMS`) **as a
   draft**. Do not also run `gh release create`. A draft is invisible to every updater (gateway and phone app), so
   nothing updates yet. Watch it:

```bash
gh run list -R harshp2008/mcp-gateway --workflow release.yml --limit 1
```

5. **Every release carries the phone app's APK** (owner's rule). CI cannot sign it (the key never leaves Main
   laptop), so finish the release **on Main laptop** from the repository clone. This builds the release APK from the
   tagged commit (`JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64`), checks the package, that its versionName is the
   tag and its versionCode the scheme's (docs/UPDATES.md, "Version numbers"), and that it is signed by the pinned key:
   v3 signer `ea386e85c519346d5b2746bb4a100994a86ecc314a8924ff355457efd37cf5e0` with the lineage from
   `61c2d6f57e8da73418ed6f11b1c79591677a83fe93810511b50c96fabc2b63fa` (`gateway/apksig.py` and `apksigner`, "Signing
   key" below). It waits for the workflow's draft, uploads `mcp-gateway-android-<version>.apk` and `app.json`, appends
   their lines to `SHA256SUMS` and re-uploads it (`--clobber`), re-downloads everything and runs `sha256sum -c`, then
   publishes the draft as the latest release. It stops with "RELEASE NOT FINISHED" if any piece is missing or a
   version disagrees; running it again is safe.

```bash
cd <path-to-your-clone> && scripts/release.sh --publish-apk "v$(tr -d ' \n' < VERSION)"
```

   Before tagging you can build and check the APK alone (uploads nothing): `scripts/release.sh --check-apk HEAD --out /tmp/apk-check`.
   Since 0.5.0 the app's version IS the release's version (`VERSION`), so every release carries a new app build,
   even when the app did not change (phones then update to an identical app; that is fine).

6. Check the result:

```bash
gh release view -R harshp2008/mcp-gateway --json tagName,isDraft,isPrerelease,assets --jq '{tagName,isDraft,isPrerelease,assets:[.assets[].name]}'
```

Expect `isDraft: false`, `isPrerelease: false` and five assets (two archives, the APK, `app.json`, `SHA256SUMS`).
Never mark it pre-release: computers follow `releases/latest`.

7. Phones: plug a phone into a laptop (or wait: laptops update plugged-in phones by themselves) and check
   `mcp-gateway app list` shows the new version. **The first release after a key change (0.5.0)**: update ONE phone
   first with `mcp-gateway app update` and check it reports "updated" and that its pairings and saved passwords are
   still there, before the others.

Checklist: [ ] VERSION + release notes  [ ] gate (Go 5x, Python, broker, Android unit tests)  [ ] PR merged (merge
commit)  [ ] tag pushed  [ ] workflow green (draft made)  [ ] `--publish-apk` finished  [ ] five assets, not draft
[ ] after the hub updated: `mcp-gateway update helper` on each laptop (or `mcp-gateway-sudo self-update && mcp-gateway backend restart sudo` from a clone; a broker older than 0.1.8 needs `self-update main`, and one older than 0.1.4 needs it twice so it fetches `crash_login.py`). Note: current `VERSION` is `0.7.7`, which released broker `VERSION` `0.1.7` (PR 40, 47, 48); the source tree has `0.1.8` (`self-update` default, not released); the
`0.7.5` changed `crash_login.py` without bumping the broker's version string.

## Signing key (phone app)

Since 0.5.0 the app is signed with a **private 2026 key** through **APK Signature Scheme v3 key rotation**, so
phones that have 0.2 .. 0.4.1 (signed with the old, publicly-known-password key) take 0.5.0 as a normal update: no
uninstall, pairings and saved passwords stay. What every release APK carries:

| Block | Signed by | Read by |
|---|---|---|
| v2 | OLD key, cert `61c2d6f57e8da73418ed6f11b1c79591677a83fe93810511b50c96fabc2b63fa` | (nothing on Android 9+; kept for tools) |
| v3 (Android 9+, `--rotation-min-sdk-version 28`) | NEW key, cert `ea386e85c519346d5b2746bb4a100994a86ecc314a8924ff355457efd37cf5e0`, with the lineage OLD -> NEW | every supported phone (minSdk 29) |

Android accepts it as an update because the lineage proves that the old key handed over to the new one. After the
first update a phone's app is signed by the new key; every later APK must be too.

**The files (Main laptop only, all `chmod 600`, never in the repo):**

| File | What |
|---|---|
| `~/.config/mcpgw-android/release-2026.keystore` | the NEW key (PKCS12, RSA 4096, valid 100 years, alias `mcpgw-release-2026`) |
| `~/.config/mcpgw-android/release-2026.properties` | its random password and the paths below. The only file the build reads |
| `~/.config/mcpgw-android/release-2026.lineage` | the proof of rotation OLD -> NEW |
| `~/.config/mcpgw-android/signing.keystore` | the OLD key (still needed: it signs the v2 block) |
| `~/mcp-gateway-backups/mcpgw-android-release-2026.{keystore,properties,lineage}`, `~/mcp-gateway-backups/mcpgw-android-signing.keystore` | backups |

The build finds the properties file through the environment variable `MCPGW_SIGNING_PROPERTIES`, or the line
`mcpgwSigningProperties=/home/harsh/.config/mcpgw-android/release-2026.properties` in `~/.gradle/gradle.properties`
(a path, no secret; already set on Main laptop). Without it `assembleDebug` / `assembleRelease` stop with a plain
message; `testDebugUnitTest` needs no key. Gradle builds the APK unsigned and the task `mcpgwSign<Variant>Apk`
signs it with `apksigner` (passwords only through apksigner's environment). APKs are built on Main laptop only.

Checks: `python3 -I scripts/android-key.py check` (files present and private, passwords open the keystores, lineage
is OLD -> NEW, backups identical). `scripts/release.sh` pins the two certs (`OLD_APK_CERT`, `NEW_APK_CERT`) and
accepts exactly "old alone" or "new with lineage old -> new", reading the signing block itself (`gateway/apksig.py`)
and comparing with `apksigner verify --print-certs -v` and `apksigner lineage`. `mcp-gateway app install` applies the
same pin before anything reaches a phone.

### Recovery note (read this if a laptop dies)

* **Losing the NEW key (keystore or properties) means no phone can be updated any more.** Android accepts an update
  only from the key that signed the installed app. The only way out would be for every user to uninstall the app (which
  wipes its pairings, saved passwords and the built-in Tailscale node) and install an app signed with yet another key.
  So keep the backups, and keep one more copy somewhere that is not this laptop's disk (for example an encrypted USB
  stick). Never send the properties file over chat, mail or a cloud folder in clear text.
* Restore: copy the three `mcpgw-android-release-2026.*` backups back to `~/.config/mcpgw-android/` under the names
  above (and `mcpgw-android-signing.keystore` to `signing.keystore`), `chmod 600` each, then run
  `python3 -I scripts/android-key.py check`.
* Never run `scripts/android-key.py create` again while these files exist anywhere: it refuses by itself, because a
  second new key would lock out every phone already on the first one.
* Losing only the OLD key is not fatal for phones already on 0.5.0+, but the build signs v2 with it, so restore it
  from the backup too (or change the build to sign with the new key alone; then 0.4.x phones can no longer update).

## Roll back

**The whole system, to an earlier release (hub pin).** On the box (see `docs/archive/` for the `mg` helper). The hub goes back at once, the
laptops within about 5 minutes. Replace `X.Y.Z` with any published release tag (`0.1.0` is the oldest; current is `0.7.7`).

```bash
mg /var/lib/mcpgw/.mcp-gateway/bin/mcp-gateway update pin X.Y.Z
```

```bash
mg /var/lib/mcpgw/.mcp-gateway/bin/mcp-gateway update unpin
```

**One computer, to the version it had before the last update:** `mcp-gateway update rollback`. That version is then
skipped there; `mcp-gateway update now --force` tries it again.

**Withdraw a bad release** (computers that already installed it keep it; pin them back first). Replace `X.Y.Z`:

```bash
gh release delete vX.Y.Z -R harshp2008/mcp-gateway --yes
```

```bash
git push origin :refs/tags/vX.Y.Z && git tag -d vX.Y.Z
```

**What a pin does not roll back.** The phone app: Android refuses an older version, and uninstalling would lose the
pairings and saved passwords, so fix forward with a newer release. The sudo helper (not in the updater): if updated
with `mcp-gateway update helper`, revert it with `mcp-gateway update helper --rollback`. Otherwise, restore all three
files (`sudo_broker.py`, `sudo_mcp.py`, `crash_login.py`) from the tag in your clone and restart both the broker and
the `sudo` backend (replace `vX.Y.Z`):

```bash
git fetch --tags origin && for f in sudo_broker.py sudo_mcp.py crash_login.py; do git show "vX.Y.Z:gateway/$f" > ~/.local/lib/mcpgw-sudo/"$f.new" && chmod 755 ~/.local/lib/mcpgw-sudo/"$f.new" && mv ~/.local/lib/mcpgw-sudo/"$f.new" ~/.local/lib/mcpgw-sudo/"$f"; done && systemctl --user restart mcp-gateway-sudo && mcp-gateway backend restart sudo
```

**Archived checklists:** the original 2026-12-05 manual `0.1.0` install and `0.1.1` rollout checklists were moved to
[archive/2026-12-05-release-0.1.0-0.1.1-checklists.md](archive/2026-12-05-release-0.1.0-0.1.1-checklists.md).
