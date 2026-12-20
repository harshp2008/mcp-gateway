# gortex behind the gateway (optional)

gortex answers code-search questions about the repositories you have tracked with it.
It is never added by itself. The installer asks when it finds `gortex` on your PATH (the default answer is no), and you
can add it later:

```bash
mcp-gateway backend add gortex --cwd ~/code        # the folder that holds your tracked repositories
```

This writes the backend to `settings.json` and restarts the gateway. The entry it writes:

```json
"gortex": {
  "command": ["/path/to/gortex", "mcp", "--proxy", "--tools",
              "core,-batch_edit,-edit_file,-edit_symbol,-write_file,-save_note,-store_memory"],
  "cwd": "/home/you/code",
  "probe": {"tool": "graph_stats", "arguments": {}},
  "hint": "is the gortex daemon running (`gortex daemon status`), and is the backend's cwd a tracked folder (`gortex repos`)?"
}
```

The `--tools` list allows reading, searching and `rename_symbol`, and leaves out the tools that write files or memories.
Change it in `settings.json` if you want something else.

## The quirk: gortex looks at its parent's folder

`gortex mcp --proxy` does not use its own working folder or `$PWD` to choose repositories. It sends the gortex daemon
the working folder of the process that **started** it.

So a shell line like `cd ~/code && exec gortex mcp --proxy` does not work: `exec` replaces the shell, gortex's parent is
then the gateway, and the daemon answers `repository not tracked: /home/you/.mcp-gateway`.

`cwd` handles this. The gateway does not start a backend with a `cwd` directly: it starts a small launcher (the gateway
binary under the name `mcp-gateway-launch`) in that folder, and the launcher starts the server and stays as its parent.
Both see the folder you set. No shell, no `cd`, nothing that depends on `exec`.

If you wrote such a shell line by hand earlier, replace it with `cwd` by running the `backend add` command above again.

## Limit: one folder per backend

One gortex backend sees the tracked repositories under its `cwd`, and nothing outside it:

- A repository elsewhere on the disk is not searched. Move it under the folder, or add a second backend with its own
  `cwd` (`mcp-gateway backend add gortex-other --cwd DIR -- gortex mcp --proxy --tools ...`). A second backend adds a
  second full set of tool names to every app.
- Your home folder itself does not work as `cwd`: gortex will not bind a whole home directory.
- With several repositories under the folder, pass `repo:` in a call to pick one (`repo:"*"` for all).

## Health: the probe

A gortex process starts even when every call would fail. The `probe` makes the gateway call `graph_stats` after
starting it and then every 5 minutes. If the call fails, `gateway_status` shows gortex as DOWN with gortex's own error
text. `"interval": "1m"` inside `probe` changes how often (10 s at least).

## After changing its settings

```bash
mcp-gateway backend restart gortex
```

Only gortex is restarted; the other servers and your open chats keep working.
