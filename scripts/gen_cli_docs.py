#!/usr/bin/env python3
"""Generate docs/CLI.md from the overview and COMMAND_HELP in bin/mcp-gateway.

Usage:
    python3 -I scripts/gen_cli_docs.py          # write docs/CLI.md
    python3 -I scripts/gen_cli_docs.py --check  # exit 1 if docs/CLI.md is missing or stale

Stdlib only. Imports bin/mcp-gateway safely without running main().
"""
import importlib.machinery
import importlib.util
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI_PATH = os.path.join(REPO_ROOT, "bin", "mcp-gateway")
OUT_PATH = os.path.join(REPO_ROOT, "docs", "CLI.md")

EXTRA_NOTES = {
    "setup": "See `mcp-gateway setup --help` and [SETUP.md](SETUP.md) for every setup flag, answer key and example.",
    "app": "See `mcp-gateway app --help` and [PHONE_APP.md](PHONE_APP.md) for the full phone app overview.",
}


def load_cli():
    """Import bin/mcp-gateway (no .py suffix) without executing main()."""
    prev_dont_write = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        loader = importlib.machinery.SourceFileLoader("mcp_gateway_cli", CLI_PATH)
        spec = importlib.util.spec_from_loader(loader.name, loader)
        if spec is None:
            raise RuntimeError(f"could not create import spec for {CLI_PATH}")
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        return mod
    finally:
        sys.dont_write_bytecode = prev_dont_write


def _fence(text):
    runs = re.findall(r"`+", text)
    longest = max((len(r) for r in runs), default=0)
    return "`" * max(3, longest + 1)


def _code_block(text):
    body = text.strip("\n")
    f = _fence(body)
    return f"{f}text\n{body}\n{f}"


def render(mod):
    overview = (mod.__doc__ or "").strip()
    aliases = dict(getattr(mod, "COMMAND_ALIASES", {}))
    all_commands = list(getattr(mod, "ALL_COMMANDS", ()))
    known_subs = dict(getattr(mod, "KNOWN_SUBCOMMANDS", {}))
    cmd_help = dict(getattr(mod, "COMMAND_HELP", {}))

    alias_of = {}
    for alias, target in sorted(aliases.items()):
        alias_of.setdefault(target, []).append(alias)

    ordered = []
    seen = set()
    for cmd in all_commands:
        if cmd == "help" or cmd in aliases or cmd in seen:
            continue
        ordered.append(cmd)
        seen.add(cmd)
    for key in sorted(cmd_help):
        if key and key[0] not in seen and key[0] not in aliases and key[0] != "help":
            ordered.append(key[0])
            seen.add(key[0])

    lines = [
        "# CLI reference",
        "",
        "Generated from `bin/mcp-gateway` by `python3 -I scripts/gen_cli_docs.py`. Do not edit by hand.",
        "Check for drift with `python3 -I scripts/gen_cli_docs.py --check`.",
        "",
        "For `mcp-gateway-sudo`, see [SUDO.md](SUDO.md) and [REBOOT.md](REBOOT.md).",
        "",
        "## Overview",
        "",
        _code_block(overview),
        "",
        "## Commands",
    ]

    for cmd in ordered:
        extra_aliases = alias_of.get(cmd, [])
        if len(extra_aliases) == 1:
            heading = f"## `{cmd}` (alias: `{extra_aliases[0]}`)"
        elif len(extra_aliases) > 1:
            joined = ", ".join(f"`{a}`" for a in extra_aliases)
            heading = f"## `{cmd}` (aliases: {joined})"
        else:
            heading = f"## `{cmd}`"

        lines.extend(["", heading])

        keys = [k for k in cmd_help if k and k[0] == cmd]
        if (cmd,) in keys:
            lines.extend(["", _code_block(cmd_help[(cmd,)])])
            keys.remove((cmd,))
        elif cmd in EXTRA_NOTES:
            lines.extend(["", EXTRA_NOTES[cmd]])

        sub_order = known_subs.get(cmd, ())

        def sort_key(k):
            first = k[1]
            idx = sub_order.index(first) if first in sub_order else len(sub_order)
            return (idx, len(k), k)

        for k in sorted(keys, key=sort_key):
            sub_cmd = " ".join(k)
            lines.extend(["", f"### `mcp-gateway {sub_cmd}`", "", _code_block(cmd_help[k])])

    return "\n".join(lines).rstrip("\n") + "\n"


def write_atomic(path, text):
    parent = os.path.dirname(path) or "."
    os.makedirs(parent, exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}"
    data = text.encode("utf-8")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print((__doc__ or "").strip())
        return 0
    if args not in ([], ["--check"]):
        print(f"error: unknown arguments: {' '.join(args)}", file=sys.stderr)
        print("usage: python3 -I scripts/gen_cli_docs.py [--check]", file=sys.stderr)
        return 2

    try:
        mod = load_cli()
        content = render(mod)
    except Exception as exc:  # noqa: BLE001
        print(f"error: failed to generate docs/CLI.md: {exc}", file=sys.stderr)
        return 1

    if args == ["--check"]:
        try:
            with open(OUT_PATH, "r", encoding="utf-8") as f:
                current = f.read()
        except FileNotFoundError:
            print("docs/CLI.md is missing; run: python3 -I scripts/gen_cli_docs.py", file=sys.stderr)
            return 1
        except OSError as exc:
            print(f"error: could not read docs/CLI.md: {exc}", file=sys.stderr)
            return 1
        if current != content:
            print("docs/CLI.md is out of date; run: python3 -I scripts/gen_cli_docs.py", file=sys.stderr)
            return 1
        return 0

    write_atomic(OUT_PATH, content)
    print("Wrote docs/CLI.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
