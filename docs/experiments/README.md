# Experiment records

One file per run or release: what was done, on which machine, the exact numbers, every choice with its undo, and the
revert steps. Current state and open items: [STATUS.md](STATUS.md).

**Naming** (since 2026-12-23): `YYYY-MM-DD_HHMM_name.md`, the time the run started in IST. Older records have no time
in the name and keep it, so links to them stay valid.

**Each record starts with a machine block**, read with commands rather than from memory:

```
## Machine
- Hostname / CPU (cores, threads) / RAM / OS / desktop version / kernel
- Branch, base and head commits, tool versions
```

## Index (newest first)

| Date | Record |
|---|---|
| 2026-12-31 | [The hub's own Tailscale key: one-tap approval, key expiry, old copies (31 Dec)](2026-12-31_1545_hub-tailscale-key.md) |
| 2026-12-31 | [STATUS refresh, test fixes, audit decisions D8, D9, D12 (31 Dec 2026)](2026-12-31_1026_status-tests-d8-d9-d12.md) |
| 2026-12-31 | [Onboarding: the built-in Tailscale step stays until the device is usable (31 Dec)](2026-12-31_0608_onboarding-tailscale-fix.md) |
| 2026-12-31 | [Release 0.7.7 and switch the Claude Code permission hook on (31 Dec 2026)](2026-12-31_0428_permission-hook-on.md) |
| 2026-12-31 | [Claude Code permission prompts on the phone (31 Dec 2026)](2026-12-31_0235_permission-hook.md) |
| 2026-12-30 | [Merges in Harsh's order: PR 40, the sudo broker hardening, then PR 42 (30 Dec 2026)](2026-12-30_1934_merge-40-redteam-42.md) |
| 2026-12-30 | [Release 0.7.6 and device updates (30 Dec 2026)](2026-12-30_1722_release-0.7.6.md) |
| 2026-12-30 | [First-time setup, helper update, CLI help and docs (30 Dec 2026)](2026-12-30_1550_first-run-and-docs.md) |
| 2026-12-30 | [Root-owned sudo broker installed on the old laptop](2026-12-30_1456_root-broker-old-laptop.md) |
| 2026-12-30 | [Root-owned sudo broker](2026-12-30_1430_root-broker.md) |
| 2026-12-30 | [Sudo broker hardening (30 Dec)](2026-12-30_1415_sudo-broker-hardening.md) |
| 2026-12-30 | [Google (Gemini) sign-in: cancels the first time, signs out every couple of days](2026-12-30_1340_google-signin.md) |
| 2026-12-30 | [2026-12-30 13:36 IST: auto restart and crash log-in on the old laptop](2026-12-30_1336_old-laptop-reboot-crash-login.md) |
| 2026-12-30 | [Codebase cleanup (dead code, layout, comments)](2026-12-30_1210_cleanup.md) |
| 2026-12-30 | [Reboot setup: every login screen's backend, KWallet, platform stubs, the keyring step in setup](2026-12-30_1102_reboot-setup.md) |
| 2026-12-26 | [Release v0.7.4](2026-12-26_2339_release-0.7.4.md) |
| 2026-12-26 | ["Log back in without asking": a bypass timer for the crash log-in, used only when an agent asks](2026-12-26_1744_crash-login-bypass.md) |
| 2026-12-26 | [Fingerprint fills the saved password everywhere the app asks for it](2026-12-26_1652_crash-login-autofill.md) |
| 2026-12-26 | [Release v0.7.3](2026-12-26_1335_release-0.7.3.md) |
| 2026-12-26 | [App: release notes as Markdown, pinned update button, stuck-install fix, new duration rows](2026-12-26_1149_update-notes-markdown.md) |
| 2026-12-26 | [Release v0.7.2](2026-12-26_0445_release-0.7.2.md) |
| 2026-12-25 | [Gateway app fix from the design review](2026-12-25_2334_app-fix.md) |
| 2026-12-25 | [Safe log-in after a crash, and the reboot helper's block and portable backend](2026-12-25_1156_crash-login.md) |
| 2026-12-25 | [Readable text, empty states and Material 3 Expressive in the Gateway app, 0.7.1](2026-12-25_0255_text-size.md) |
| 2026-12-24 | [Clear sudo settings in the Gateway app, then release](2026-12-24_2222_sudo-settings.md) |
| 2026-12-24 | [Bypass "No limit", two paired devices, reboot-once installer, release 0.6.0](2026-12-24_1117_bypass-setting-release.md) |
| 2026-12-24 | [Bypass covers reboot-once; keyring unlocks after auto-login](2026-12-24_0215_reboot-bypass-keyring.md) |
| 2026-12-24 | [Easy setup for all three roles (roadmap item 2)](2026-12-24_0150_easy-setup.md) |
| 2026-12-24 | ["Pair your computers" lists the computers by itself (app 0.5.2)](2026-12-24_0040_pair-list.md) |
| 2026-12-23 | [App comes back after the Tailscale sign-in, 0.5.2](2026-12-23_2346_signin-return.md) |
| 2026-12-23 | [App onboarding fix, 0.5.1](2026-12-23_2303_app-onboarding-fix.md) |
| 2026-12-23 | [Install and update design, roadmap item 1](2026-12-23_2243_app-install-update.md) |
| 2026-12-23 | [Connect window, security audit D5](2026-12-23_2020_connect-window.md) |
| 2026-12-23 | [Bypass turns itself off after 2 hours](2026-12-23_2000_bypass-auto-off.md) |
| 2026-12-23 | [Release 0.1.4 prep](2026-12-23_1855_release-0.1.4-prep.md) |
| 2026-12-23 | [Security audit: sudo broker, gateway, hub, laptops, Android app](2026-12-23_1833_security-audit.md) |
| 2026-12-23 | [Android app 0.4.0 (versionCode 8)](2026-12-23_1830_android-app-0.4.0.md) |
| 2026-12-23 | [Per-chat sudo approval](2026-12-23_1723_per-chat-sudo.md) |
| 2026-12-20 | [Per-backend cwd, one-backend restart, gortex template, health probe](2026-12-20-backend-cwd-reload.md) |
| 2026-12-16 | [Gortex backend picks no repo (fix prepared, needs a gateway restart)](2026-12-16-gortex-backend-cwd.md) |
| 2026-12-07 | [Tool catalog race (live_hubweb flake: "LAPTOP-2 has no tool called probe_where")](2026-12-07-tool-catalog-race.md) |
| 2026-12-07 | [Release 0.1.2 preparation (not published, nothing installed)](2026-12-07-release-0.1.2-prep.md) |
| 2026-12-07 | [Merge PR 5 and PR 6](2026-12-07-merge-prs-5-6.md) |
| 2026-12-06 | [Session code follow-up (versioning run, hubweb flake, PR)](2026-12-06-session-code-followup.md) |
| 2026-12-06 | [Session code expiry (device_whoami stale code)](2026-12-06-session-code-expiry.md) |
| 2026-12-05 | [First release rollout (CC-gateway-release-rollout): stopped at the quality gate](2026-12-05-release-rollout.md) |
| 2026-12-05 | [Release rollout, third attempt (CC-gateway-release-rollout-3): v0.1.0 published](2026-12-05-release-rollout-3.md) |
| 2026-12-05 | [Release rollout, second attempt (CC-gateway-release-rollout-2): stopped at the gate again](2026-12-05-release-rollout-2.md) |
| 2026-12-05 | [Release v0.1.1 (prompt CC-gateway-release-0.1.1)](2026-12-05-release-0.1.1.md) |
| 2026-12-05 | [0.1.1 fixes (prompt CC-gateway-0.1.1-fixes)](2026-12-05-0.1.1-fixes.md) |
| 2026-12-04 | [Versioning and automatic updates (CC-gateway-versioning)](2026-12-04-versioning.md) |
| 2026-12-04 | [Hub website and seamless devices (CC-hub-website-and-seamless-devices)](2026-12-04-hub-website-and-seamless-devices.md) |
| 2026-12-03 | [Pair the old Ubuntu laptop with the hub (rk3188-box)](2026-12-03-pair-old-laptop.md) |
| 2026-12-03 | [Hub: no silent device guess (CC-hub-no-silent-device-guess)](2026-12-03-hub-no-silent-device-guess.md) |
| 2026-12-03 | [Wire device_whoami into the Claude apps automatically](2026-12-03-auto-wire-device-whoami.md) |
| 2026-12-01 | [Experiment: one hub, several computers (CC-gateway-multidevice)](2026-12-01-gateway-multidevice.md) |
| 2026-11-30 | [Experiment: gateway resilience, setup, roles, CIMD (CC-gateway-resilience)](2026-11-30-gateway-resilience.md) |
