# Onboarding: the built-in Tailscale step stays until the device is usable (31 Dec)

- Date: 2026-12-31, start 06:08 IST, end (running)
- Asked for by: Harsh, 31 Dec 05:26 IST: "...You connect your device. The moment you connect your device, it pulls
  you back out before you can do anything further with it... it pulled me back before I could approve it. And then
  after you approve it, then you need to also have a separate setting to disable the key expiry..." and 06:03 IST:
  "...the login process was, I guess, corrupted... because the app wasn't completely clear all the data". Work-queue
  item `gateway-onboarding-tailscale-fix`, attempt 1.
- Laptop: Main laptop (hostname `harsh`, HP Laptop 15-fd1xxx), Intel Core Ultra 7 155H (16 cores, 22 threads),
  22 GiB RAM, Ubuntu 24.04.5 LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic
- Tools: OpenJDK 21.0.13.1 (Gradle, Robolectric), Go 1.27.4 (`~/.mcp-gateway/go`, read only), tailscale.com v1.106.4
  (tsbridge), Compose BOM 2026.12.00 (material3 1.5.0)
- Repo `harshp2008/mcp-gateway`, branch `gateway-onboarding-tailscale-fix` (own worktree
  `~/.cache/mcpgw-wt/onboarding-tailscale-fix`), base `origin/main` 56cd604 (0.7.7)
- App version on the base: 0.7.7 (versionCode 707900)
- Nothing live was touched: no change to the gateway, the hub, his phone or his tailnet.

## Done / To do / Bugs (kept up to date during the run)

Done:
- Read STATUS, the sign-in return record (2026-12-23_2346), the onboarding and pair-list records, the 0.7.7 report,
  the onboarding, sign-in and built-in Tailscale code, and the sudo broker's pairing check.
- Research (agy, then each claim read again on Tailscale's pages): section "Can the hub mint pre-approved keys?".
- tsbridge Go test `TestApprovalThenKeyExpiryOff` against Tailscale's test control server (fadcf9d): the node's
  Status says NeedsMachineAuth after the sign-in, Running after the approval, and keyExpiry 0 after the admin turns
  expiry off. Harness switches `/approval`, `/approve`, `/expiry-on`, `/expiry-off` for device runs (996d918).
- App: `core/TailscaleSetup.kt` (stages, admin-page wait, moving on, old copies) with 22 JVM tests (9c16b0b); the
  onboarding step, SignInReturn and Next (1572eb2).

To do:
- Renders of each stage; emulator run with the harness; full test runs; docs; PR.

Bugs:
1. (cause found by reading, 06:20) `SignInWatch` brings the app back on `NeedsMachineAuth`; the return uses
   CLEAR_TOP, which closes the Custom Tab the user was in, and the step then shows only a line of text with no way
   to the approval page.
