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
REPO=$HOME/mcp-gateway-repo; D=$(mktemp -d /tmp/w11c-sandbox.XXXXXX); git clone -q https://github.com/hoophq/mcpproxy "$D/src" && cd "$D/src" && git checkout -q "$(sed -n 's/^UPSTREAM_COMMIT=//p' "$REPO/install.sh")" && git apply --whitespace=nowarn "$REPO/patches/mcpproxy.patch" && go build ./... && go vet ./... && for i in 1 2 3 4 5; do go test -race -count=1 ./... || { echo "GATE FAILED on run $i"; break; }; done
```

```bash
cd ~/mcp-gateway-repo && for t in tests/unit_*.py; do python3 -I "$t" || echo "FAILED: $t"; done
```

3. Merge with a merge commit, then tag the merged `main` commit and push the tag:

```bash
cd ~/mcp-gateway-repo && git checkout main && git pull --ff-only && git tag "v$(tr -d ' \n' < VERSION)" && git push origin "v$(tr -d ' \n' < VERSION)"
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
cd "$HOME/Documents/GITHUB PROJECTS/mcp-gateway" && scripts/release.sh --publish-apk "v$(tr -d ' \n' < VERSION)"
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
[ ] after the hub updated: `mcp-gateway-sudo self-update main` on each laptop (the broker is not in the updater;
from a broker older than 0.1.4 run it twice, the first run does not fetch `crash_login.py`).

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

**The whole system, to an earlier release (hub pin).** On the box (see `mg` below). The hub goes back at once, the
laptops within about 5 minutes. Only releases that exist can be pinned, so there is nothing to pin to until there is a
second release. 0.1.0 is the oldest.

```bash
mg /var/lib/mcpgw/.mcp-gateway/bin/mcp-gateway update pin 0.1.0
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
pairings and saved passwords, so fix forward with a newer release. The sudo broker (not in the updater): put the
old file back from its tag and restart it, on each laptop (replace `vX.Y.Z`; run it in the clone):

```bash
git fetch --tags origin && git show vX.Y.Z:gateway/sudo_broker.py > ~/.local/lib/mcpgw-sudo/sudo_broker.py.new && chmod 755 ~/.local/lib/mcpgw-sudo/sudo_broker.py.new && mv ~/.local/lib/mcpgw-sudo/sudo_broker.py.new ~/.local/lib/mcpgw-sudo/sudo_broker.py && systemctl --user restart mcp-gateway-sudo
```

**Before 0.1.0** there is no release to pin: use the backup rollback in each install section.

---

# First install of 0.1.0, by hand

Order: **(a) the box, (b) OLD-LAPTOP, (c) Main laptop last** (you talk to the gateway through it). Finish and verify
one before starting the next. Never add `--yes` to `install.sh` (it closes Claude Desktop without asking).

What was rehearsed in a sandbox: this install over a pre-versioning hub and device, the backup rollback, the first
update check. What was not: anything with systemd, Tailscale or the box itself, and **the armv7 binary has never been
executed** (step a2 does that before anything is touched).

## (a) The box, rk3188-box

### a1. Log in and look

From the Main laptop (the name `rk3188-box` itself has no known host key, its address does):

```bash
ssh root@"$(tailscale ip -4 rk3188-box)"
```

Everything below runs on the box as root. Define this first, and again if you reconnect:

```bash
mg() { runuser -u mcpgw -- env HOME=/var/lib/mcpgw USER=mcpgw XDG_RUNTIME_DIR=/run/user/$(id -u mcpgw) "$@"; }
```

```bash
uname -m; getent passwd mcpgw | cut -d: -f6; ls /var/lib/mcpgw/.config/systemd/user/; df -h /var/lib/mcpgw /tmp
```

Expect `armv7l`, `/var/lib/mcpgw`, `mcp-gateway.service` in the list, and a few hundred MB free. **Stop if not.**

### a2. Download, verify, try the new files (nothing is changed yet)

```bash
mg mkdir -p /var/lib/mcpgw/release-0.1.0 && cd /var/lib/mcpgw/release-0.1.0
```

```bash
mg curl -fLO https://github.com/harshp2008/mcp-gateway/releases/download/v0.1.0/mcp-gateway-0.1.0-linux-armv7.tar.gz
```

```bash
echo "336563586b13bfa81f56aa59ccf73b59c3d05c5ef8d40407663f3449cab4156c  mcp-gateway-0.1.0-linux-armv7.tar.gz" | sha256sum -c -
```

```bash
mg tar -xzf mcp-gateway-0.1.0-linux-armv7.tar.gz
```

```bash
mg ./mcp-gateway-0.1.0-linux-armv7/bin/mcpproxyd -version
```

```bash
mg python3 -I ./mcp-gateway-0.1.0-linux-armv7/gateway/updater.py selftest
```

```bash
mg python3 -I -c 'import glob; d="mcp-gateway-0.1.0-linux-armv7/"; [compile(open(f).read(), f, "exec") for f in glob.glob(d+"gateway/*.py")+[d+"bin/mcp-gateway"]]; print("compile OK")'
```

Expect `OK`, `mcpproxyd 0.1.0 protocol 1 (serves devices 1..1)`, `selftest ok 0.1.0`, `compile OK`. **Stop if not.**

### a3. Backup (current binary, CLI, settings.json, secrets, user unit files)

```bash
(umask 077; cd /var/lib/mcpgw && tar -czpf /root/mcpgw-backup-pre-0.1.0.tar.gz --exclude=.mcp-gateway/go --exclude=.mcp-gateway/src --exclude=.mcp-gateway/sessions --exclude=.mcp-gateway/logs --exclude=.mcp-gateway/backups --exclude=.mcp-gateway/debug .mcp-gateway .config/systemd/user)
```

```bash
tar -tzf /root/mcpgw-backup-pre-0.1.0.tar.gz | grep -E '^\.mcp-gateway/(bin/mcpproxyd|bin/mcp-gateway|settings\.json|gateway\.env)$'
```

That must list **4 lines**. Then note what is served now:

```bash
tailscale serve status > /root/serve-before.txt; cat /root/serve-before.txt
```

### a4. Install

```bash
cd /var/lib/mcpgw/release-0.1.0/mcp-gateway-0.1.0-linux-armv7 && mg ./install.sh --no-backends --no-desktop --no-funnel
```

`--no-backends` is required here (there is no command guard for armv7); your backends stay as they are. The first line
must say `Upgrading the existing install in place (role: hub)`. A "Not done yet (needs Tailscale logged in)" line near
the end only means the installer could not re-apply `tailscale serve`; a3's list shows what is there.

### a5. Is it back? (60 seconds)

```bash
for i in $(seq 60); do curl -fsS -m1 http://127.0.0.1:8765/healthz >/dev/null 2>&1 && break; sleep 1; done; curl -fsS -m3 http://127.0.0.1:8765/version; echo
```

You must see `"version":"0.1.0"`. **If you see an error or nothing, roll back now** (this whole block):

```bash
mg() { runuser -u mcpgw -- env HOME=/var/lib/mcpgw USER=mcpgw XDG_RUNTIME_DIR=/run/user/$(id -u mcpgw) "$@"; }
mg systemctl --user disable --now mcp-gateway-updater.service
mg systemctl --user stop mcp-gateway.service
mg rm -f /var/lib/mcpgw/.mcp-gateway/VERSION /var/lib/mcpgw/.mcp-gateway/updater.py /var/lib/mcpgw/.mcp-gateway/platform_adapter.py /var/lib/mcpgw/.config/systemd/user/mcp-gateway-updater.service
tar -C /var/lib/mcpgw -xzpf /root/mcpgw-backup-pre-0.1.0.tar.gz
mg systemctl --user daemon-reload
mg systemctl --user start mcp-gateway.service
sleep 10; curl -fsS -m5 http://127.0.0.1:8765/healthz && echo " <- the old gateway is back"
```

If it does not come back either: `mg journalctl --user -u mcp-gateway -n 50 --no-pager`, and stop here.

### a6. Verify

```bash
mg /var/lib/mcpgw/.mcp-gateway/bin/mcp-gateway status
```

Expect `version: 0.1.0   protocol 1`, `mcp-gateway: active`, `mcp-gateway-updater: active`, and
`last update check: ...: none - up to date (0.1.0)`. `mcp-gateway-approver: inactive` is normal on the box.
A `version mismatch` line naming the two laptops is expected until they are installed. If there is no update check
line yet, wait a minute and run it again.

```bash
tailscale serve status | diff /root/serve-before.txt - && echo "serve unchanged"
```

Website, from a phone or laptop on the tailnet. This prints the address:

```bash
python3 -I -c 'import json; print(json.load(open("/var/lib/mcpgw/.mcp-gateway/settings.json"))["tailnet_url"] + "/hub/")'
```

Home must show the hub at 0.1.0 and both laptops online (flagged as differing for now).

### a7. Remove `repo_branch` (only after a6 shows the update check succeeded)

It makes the Add-a-device page clone an old branch. The gateway reads it at start, so a restart is needed (the second
command renders and restarts).

```bash
mg cp -p /var/lib/mcpgw/.mcp-gateway/settings.json /var/lib/mcpgw/.mcp-gateway/settings.json.pre-repo-branch && mg python3 -I -c 'import json,sys; p=sys.argv[1]; s=json.load(open(p)); s.pop("repo_branch", None); open(p,"w").write(json.dumps(s, indent=2)+"\n")' /var/lib/mcpgw/.mcp-gateway/settings.json
```

```bash
mg /var/lib/mcpgw/.mcp-gateway/bin/mcp-gateway restart
```

```bash
grep -c repo_branch /var/lib/mcpgw/.mcp-gateway/config.yaml
```

It must print `0`.

## (b) OLD-LAPTOP

In a terminal **on OLD-LAPTOP**, as your normal user (no sudo).

```bash
mkdir -p ~/mcp-gateway-0.1.0 && cd ~/mcp-gateway-0.1.0 && curl -fLO https://github.com/harshp2008/mcp-gateway/releases/download/v0.1.0/mcp-gateway-0.1.0-linux-amd64.tar.gz
```

```bash
cd ~/mcp-gateway-0.1.0 && echo "a0936f4520084c69551cead8b7ec8326285502a4a3633399adbd5ee8f8725202  mcp-gateway-0.1.0-linux-amd64.tar.gz" | sha256sum -c - && tar -xzf mcp-gateway-0.1.0-linux-amd64.tar.gz && ./mcp-gateway-0.1.0-linux-amd64/bin/mcpproxyd -version
```

Backup:

```bash
(umask 077; cd ~ && tar -czpf ~/mcpgw-backup-pre-0.1.0.tar.gz --exclude=.mcp-gateway/go --exclude=.mcp-gateway/src --exclude=.mcp-gateway/sessions --exclude=.mcp-gateway/logs --exclude=.mcp-gateway/backups --exclude=.mcp-gateway/debug .mcp-gateway .config/systemd/user); tar -tzf ~/mcpgw-backup-pre-0.1.0.tar.gz | grep -E '^\.mcp-gateway/(bin/mcpproxyd|settings\.json)$'
```

Two lines must be listed. Install:

```bash
cd ~/mcp-gateway-0.1.0/mcp-gateway-0.1.0-linux-amd64 && ./install.sh --no-backends --no-desktop --no-funnel
```

The first line must say `Upgrading the existing install in place (role: node)`; your backends stay. Check:

```bash
for i in $(seq 60); do curl -fsS -m1 http://127.0.0.1:8765/healthz >/dev/null 2>&1 && break; sleep 1; done; curl -fsS -m3 http://127.0.0.1:8765/version; echo; ~/.local/bin/mcp-gateway status
```

Expect `"version":"0.1.0"`, `mcp-gateway-updater: active`, `up to date (0.1.0)`. The box website shows OLD-LAPTOP at
0.1.0. **If it does not come back within 60 seconds**, roll back (whole block):

```bash
systemctl --user disable --now mcp-gateway-updater.service
systemctl --user stop mcp-gateway.service
rm -f ~/.mcp-gateway/VERSION ~/.mcp-gateway/updater.py ~/.mcp-gateway/platform_adapter.py ~/.config/systemd/user/mcp-gateway-updater.service
tar -C ~ -xzpf ~/mcpgw-backup-pre-0.1.0.tar.gz
systemctl --user daemon-reload
systemctl --user start mcp-gateway.service
systemctl --user restart mcp-gateway-approver.service
sleep 10; curl -fsS -m5 http://127.0.0.1:8765/healthz && echo " <- the old gateway is back"
```

## (c) Main laptop (last)

Run these in a **plain terminal window**, not from a Claude chat: the restart cuts the connection for a few seconds.
Do exactly the commands of (b), then also restart the popup service for the hub (`install.sh` does not; the updater
does it by itself from 0.1.1 on):

```bash
systemctl --user restart mcp-gateway-approver-rk3188-box.service && systemctl --user is-active mcp-gateway-approver-rk3188-box.service
```

If you roll back here, run that line again afterwards. Restart Claude Desktop if its tools do not come back by
themselves. Last check: the box website says all computers run the same version.

## After all three

From now on a release reaches every computer by itself, hub first. The three computers were installed by hand on
2026-12-05; 0.1.1 is the first release that has to arrive by itself.

---

# Watching the 0.1.1 rollout (live checklist)

`v0.1.1` was published on 2026-12-05 at 12:44 IST. **Nothing is installed by hand.** Every updater also checks by
itself every 6 hours (± 30 min), so **the box may already be on 0.1.1 when you look**. That is a pass too: read its log
(step B) to see it did it alone. The laptops wait for the box ("hub first").

Run these in plain terminal windows, not through a chat: the restarts cut gateway connections for a few seconds.
Do **not** run `mcp-gateway update now` on any computer.

## A. Before

**Box** (from Main laptop). Define `mg` again after every reconnect:

```bash
ssh root@"$(tailscale ip -4 rk3188-box)"
```

```bash
mg() { runuser -u mcpgw -- env HOME=/var/lib/mcpgw USER=mcpgw XDG_RUNTIME_DIR=/run/user/$(id -u mcpgw) "$@"; }
```

```bash
mg /var/lib/mcpgw/.mcp-gateway/bin/mcp-gateway status
```

**OLD-LAPTOP** and **Main laptop** (each, as your normal user):

```bash
~/.local/bin/mcp-gateway status
```

Expect `version: 0.1.0`, `mcp-gateway-updater: active`. On Main laptop also note the approver's start time, to compare
later:

```bash
systemctl --user show mcp-gateway-approver-rk3188-box.service -p ActiveState -p ActiveEnterTimestamp
```

**Open the logs** (leave them running; Ctrl-C stops watching, nothing else).

Box:

```bash
mg tail -n 20 -F /var/lib/mcpgw/.mcp-gateway/logs/updater.log
```

OLD-LAPTOP and Main laptop:

```bash
tail -n 20 -F ~/.mcp-gateway/logs/updater.log
```

## B. Make ONLY THE BOX check now

In a second box terminal (define `mg` there too). Restarting the updater service makes it check at once, and the
service itself does the update. Skip this if the box already says 0.1.1.

```bash
mg systemctl --user restart mcp-gateway-updater.service
```

The box log should show, in this order (it waits first if a tool call is running, up to 15 min):

| Line | Meaning |
|---|---|
| `start version=0.1.0` | updater restarted |
| `check trigger=startup own=0.1.0 target=0.1.1 ... action=update` | found the release |
| `download version=0.1.1 file=mcp-gateway-0.1.1-linux-armv7.tar.gz` | downloading |
| `verified ... sha256=ebdf7d61731c...` | checksum ok |
| `staged ... protocol=1`, `idle` | the armv7 binary ran |
| `switched frm=0.1.0 to=0.1.1` | swap (a `layout` line may come just before) |
| `restart service=gateway ok=True`, `healthy version=0.1.1` | health ok |
| `restart service=approver ... left alone` | normal: no desktop on the box |
| `updated frm=0.1.0 to=0.1.1`, `restart-updater` | success |
| `start version=0.1.1`, `extra-approvers found=0` | new updater; the box has no extra approver units |

`rolled-back`, `install-failed` or `checksum-mismatch` means it failed: go to F.

## C. The laptops, by themselves

Do nothing. Each laptop asks the box every 5 minutes, so within about **5 minutes** of the box showing 0.1.1 (plus a
minute or so to update) its log shows:

`peer-version peer=hub version=0.1.1 ... own=0.1.0` → `check trigger=peer ... action=update` → `download` (amd64) →
`verified ... sha256=16cf7a375535...` → `staged` → `switched` → `healthy` → `updated` → `restart-updater` →
`start version=0.1.1` → the extra-approver line (step E).

`action=defer reason="hub first: ..."` before the box is done is normal.

**Only if a laptop has not moved 10 minutes after the box finished** (this weakens the proof: it no longer updated by
itself; write down that you did it), on that laptop:

```bash
systemctl --user restart mcp-gateway-updater.service
```

## D. After

Box:

```bash
mg /var/lib/mcpgw/.mcp-gateway/bin/mcp-gateway status
```

Each laptop:

```bash
~/.local/bin/mcp-gateway status
```

Expect `version: 0.1.1`, `mcp-gateway: active`, `mcp-gateway-updater: active`,
`last update check: ... up to date (0.1.1)`, and no `version mismatch` (allow 5 minutes).

Website Home must show 0.1.1 for all three. This prints its address (box):

```bash
python3 -I -c 'import json; print(json.load(open("/var/lib/mcpgw/.mcp-gateway/settings.json"))["tailnet_url"] + "/hub/")'
```

## E. The extra approver unit (Main laptop)

```bash
grep extra-approver ~/.mcp-gateway/logs/updater.log
```

```bash
systemctl --user show mcp-gateway-approver-rk3188-box.service -p ActiveState -p ActiveEnterTimestamp
```

Expect `extra-approver unit=mcp-gateway-approver-rk3188-box.service outcome=restarted`, `ActiveState=active`, and a
start time **later** than the one noted in A (at the update). On OLD-LAPTOP `extra-approvers found=0` is normal.

## Then try the fixes (from a chat, through the hub)

1. Run a command that waits 90 s on Main laptop: it must answer, and Main laptop must stay online.
2. Switch OLD-LAPTOP off: offline within about 20 s, Home shows "0.1.1 (last seen ..., offline)", also after
   `mg /var/lib/mcpgw/.mcp-gateway/bin/mcp-gateway restart` on the box.
3. Switch it on: online within seconds.

---

## F. Rollback: ONLY IF IT FAILED

Do not run anything below if A to E passed. A failed health check already rolls back by itself.

### F1. ONLY IF IT FAILED: whole system back to 0.1.0 (preferred, rehearsed in a sandbox)

On the box. The laptops follow within about 5 minutes.

```bash
mg /var/lib/mcpgw/.mcp-gateway/bin/mcp-gateway update pin 0.1.0
```

```bash
mg systemctl --user restart mcp-gateway-updater.service
```

Later, to follow releases again: `mg /var/lib/mcpgw/.mcp-gateway/bin/mcp-gateway update unpin`.

### F2. ONLY IF IT FAILED: one computer back to its previous version

On that laptop (on the box use the `mg /var/lib/mcpgw/.mcp-gateway/bin/mcp-gateway` form). 0.1.1 is then skipped there.

```bash
~/.local/bin/mcp-gateway update rollback
```

### F3. ONLY IF IT FAILED and F1/F2 did not bring it back: the backup tarballs

These restore the state from **before 0.1.0** (no updater, old settings.json; on the box that includes the old
`repo_branch`), not 0.1.0. Restoring them over an auto-updated layout was **not rehearsed**.

**Box**, as root:

```bash
mg() { runuser -u mcpgw -- env HOME=/var/lib/mcpgw USER=mcpgw XDG_RUNTIME_DIR=/run/user/$(id -u mcpgw) "$@"; }
mg systemctl --user disable --now mcp-gateway-updater.service
mg systemctl --user stop mcp-gateway.service
mg rm -f /var/lib/mcpgw/.mcp-gateway/VERSION /var/lib/mcpgw/.mcp-gateway/updater.py /var/lib/mcpgw/.mcp-gateway/platform_adapter.py /var/lib/mcpgw/.config/systemd/user/mcp-gateway-updater.service
tar -C /var/lib/mcpgw -xzpf /root/mcpgw-backup-pre-0.1.0.tar.gz
mg systemctl --user daemon-reload
mg systemctl --user start mcp-gateway.service
sleep 10; curl -fsS -m5 http://127.0.0.1:8765/healthz && echo " <- the old gateway is back"
```

**OLD-LAPTOP**:

```bash
systemctl --user disable --now mcp-gateway-updater.service
systemctl --user stop mcp-gateway.service
rm -f ~/.mcp-gateway/VERSION ~/.mcp-gateway/updater.py ~/.mcp-gateway/platform_adapter.py ~/.config/systemd/user/mcp-gateway-updater.service
tar -C ~ -xzpf ~/mcpgw-backup-pre-0.1.0.tar.gz
systemctl --user daemon-reload
systemctl --user start mcp-gateway.service
systemctl --user restart mcp-gateway-approver.service
sleep 10; curl -fsS -m5 http://127.0.0.1:8765/healthz && echo " <- the old gateway is back"
```

**Main laptop** (plain terminal):

```bash
systemctl --user disable --now mcp-gateway-updater.service
systemctl --user stop mcp-gateway.service
rm -f ~/.mcp-gateway/VERSION ~/.mcp-gateway/updater.py ~/.mcp-gateway/platform_adapter.py ~/.config/systemd/user/mcp-gateway-updater.service
tar -C ~ -xzpf ~/mcpgw-backup-pre-0.1.0.tar.gz
systemctl --user daemon-reload
systemctl --user start mcp-gateway.service
systemctl --user restart mcp-gateway-approver.service
systemctl --user restart mcp-gateway-approver-rk3188-box.service
sleep 10; curl -fsS -m5 http://127.0.0.1:8765/healthz && echo " <- the old gateway is back"
```

The hub's offline and retry settings are in
[ARCHITECTURE.md](ARCHITECTURE.md#when-a-computer-counts-as-offline-hub); the defaults need no change.
