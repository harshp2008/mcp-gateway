#!/bin/bash
# The root-owned broker in a throwaway, unprivileged container with no network: tests/root_broker/run.sh
# Needs docker (rootless is fine). The image is built once from tests/root_broker/Dockerfile.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
image=mcpgw-rootbroker-test
docker build -q -t "$image" - < "$here/Dockerfile" >/dev/null
exec docker run --rm --init --network none -e MCPGW_CONTAINER_TEST=1 -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$repo:/src:ro" "$image" python3 -I /src/tests/root_broker/in_container.py
