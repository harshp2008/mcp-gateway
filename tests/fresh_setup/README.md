# Fresh-setup test in two throwaway containers

Times `mcp-gateway setup` on fresh Ubuntu 24.04 computers: a hub and a laptop that joins it, both installed by the
one-line installer (`curl ... install.sh | bash -s -- ROLE`) from a local stand-in for GitHub (`fakegh.py`; the hub's
download is throttled to 256 KB/s and cut once in `run_yes.sh`). `tcpfwd.py` stands in for the tailnet between the
two containers. `run_yes.sh` answers with flags (`--yes`); `run_tty.sh` answers through a real pseudo-terminal
(`ptydrive.py` with `hub_keys.json` / `lap_keys.json`: arrow keys, Enter, typed text). Needs Docker; the containers
run systemd (`--privileged`, private cgroup namespace) so the user services, linger and the updater are real.
Both scripts exit 1 if a step failed or a container died, and name it in `times.txt`. Nothing outside the containers is installed or changed. Not run in CI (Docker, real GitHub for dcg and PyPI for
open-terminal).

```bash
docker build -t mcpgw-fresh:24.04 tests/fresh_setup
scripts/release.sh --arch amd64 --out /tmp/mcpgw-dist          # the archive the containers install
DIST=/tmp/mcpgw-dist tests/fresh_setup/run_yes.sh               # logs + times.txt in /tmp/mcpgw-fresh-out/yes
DIST=/tmp/mcpgw-dist tests/fresh_setup/run_tty.sh               # logs + timelines in /tmp/mcpgw-fresh-out/tty
docker rm -f mcpgw-fresh-hub mcpgw-fresh-lap; docker network rm mcpgw-fresh-net
```

Results: docs/experiments/2026-12-24_0150_easy-setup.md.
