# First-time setup, helper update, CLI help and docs (30 Dec 2026)

Branch `feat/first-run-and-docs`, from v0.7.5 (`2b6c19f`). Released in **0.7.6** the same day (record 2026-12-30_1722_release-0.7.6.md, which has the release gate and the fresh-container run).

**Ran on:** Main laptop (`harsh`): Intel Core Ultra 7 155H, 22 threads, 22 GB RAM, Ubuntu 24.04.5.
**Written by:** Antigravity (agy 1.6.6, `gemini-helium-xhigh`, headless), briefed and checked by Claude.

## Why
Harsh: "I honestly have no idea how to set up MCP gateway myself if I actually wanted to."

## Found
- `mcp-gateway setup` and gateway auto-update already existed.
- A fresh laptop without Tailscale could not finish `setup laptop`: it looked for the hub before offering Tailscale.
- The sudo helper is not updated by the gateway; `mcp-gateway-sudo self-update` needs a git clone and defaults to
  an old branch. On this laptop `helper_update.status()` showed all 3 helper files and the root helper
  `mcpgw-login-backend` behind v0.7.5. Nothing was updated.

## Changed
- `setup laptop` checks Tailscale before looking for a hub.
- `mcp-gateway update` also shows the sudo helper and root helpers; new `mcp-gateway update helper [--rollback]`.
- Grouped help, help for every command, `--version`, typo hints (usage errors now exit 2).
- README rewritten; new TROUBLESHOOTING, TOOLS, SECURITY, PHONE_APP, MULTIDEVICE and generated CLI docs.
- ROADMAP: progress/wake events (idea only) and "every device on the newest version".

## Counts
- v0.7.5: `unit_app_install` 40/40, `unit_setup` 82/82.
- First agy pass: 18 of 20 Python unit test files passed; 7 test failures (1 app_install, 6 setup).
- After one fix pass: 20 of 20 files passed.
- `scripts/gen_cli_docs.py --check`: passes.

## Not tested
- No fresh machine or container run (the two-container fresh-setup test was not run).
- `update helper` was not run against the real helper, only in unit tests with temp folders.
- Go tests not run (no Go code changed).
- One relative link in `android/README.md` points at a design doc that is not on this branch.

## Undo
Delete the branch, or `git revert` its commits. Nothing on any device changed.

The "Not tested" list above is from before the release. What was run for 0.7.6 (Go suite, the fresh-setup containers)
is in the release record.
