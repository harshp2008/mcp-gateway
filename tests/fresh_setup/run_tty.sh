#!/bin/bash
# Fresh-setup test, INTERACTIVE: the same two fresh containers, but `curl ... | bash -s -- hub` and `... laptop` are
# answered through a real pseudo-terminal by ptydrive.py (arrow keys, Enter, typed text), as a person would.
# The download is not throttled here. Nothing on the old laptop itself is installed or changed.
set -u
IMG=mcpgw-fresh:24.04; NET=mcpgw-fresh-net
H=mcpgw-fresh-hub; L=mcpgw-fresh-lap
D="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$D/../.." && pwd)"
DIST="${DIST:?set DIST to a folder with a release archive + SHA256SUMS: scripts/release.sh --arch amd64 --out DIR}"
INST="${INST:-$REPO/install.sh}"
OUT="${OUT:-/tmp/mcpgw-fresh-out}/tty"; rm -rf "$OUT"; mkdir -p "$OUT"
V=$(tr -d ' \n' < "$REPO/VERSION")   # the archive in DIST is built from this checkout
fail=0      # the exit status: 1 after any step that failed, so a run whose containers died does not pass
step() { [ "$1" = 0 ] || { fail=1; echo "FAILED (rc=$1): $2" | tee -a "$OUT/times.txt"; }; }
start_c() {
  docker rm -f "$1" >/dev/null 2>&1
  docker run -d -t --name "$1" --hostname "$2" --network $NET --privileged --cgroupns=private \
    --tmpfs /run --tmpfs /run/lock $IMG >/dev/null || exit 1
  for _ in $(seq 40); do [ "$(docker exec "$1" systemctl is-system-running 2>/dev/null)" = running ] && break; sleep 1; done
  docker exec "$1" mkdir -p /opt/t
  docker cp -q "$DIST" "$1:/opt/t/dist"; docker cp -q "$INST" "$1:/opt/t/install.sh"
  docker cp -q "$D/fakegh.py" "$1:/opt/t/"; docker cp -q "$D/tcpfwd.py" "$1:/opt/t/"
  docker exec "$1" chmod -R a+rX /opt/t
}
docker network create $NET >/dev/null 2>&1 || true
start_c $H fresh-hub; start_c $L fresh-laptop
HIP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' $H)
LIP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' $L)
for c in $H $L; do docker exec -d $c python3 /opt/t/fakegh.py 8800 /opt/t/dist /opt/t/install.sh "$V"; done
docker exec -d $H python3 /opt/t/tcpfwd.py 0.0.0.0 9000 127.0.0.1 8765
docker exec -d $H python3 /opt/t/tcpfwd.py 127.0.0.1 18766 "$LIP" 9001
docker exec -d $L python3 /opt/t/tcpfwd.py 0.0.0.0 9001 127.0.0.1 8765
docker exec -d $L python3 /opt/t/tcpfwd.py 127.0.0.1 18765 "$HIP" 9000
sleep 1
BOOT="MCPGW_API_BASE=http://127.0.0.1:8800/api MCPGW_WEB_BASE=http://127.0.0.1:8800/web MCPGW_RELEASE_BASE=http://127.0.0.1:8800/dl MCPGW_REPO=o/r"
EX="docker exec -it -u tester -e XDG_RUNTIME_DIR=/run/user/1001 -e HOME=/home/tester -e USER=tester -w /home/tester"

python3 -I "$D/ptydrive.py" "$D/hub_keys.json" "$OUT/1-hub.raw" -- $EX $H bash -lc \
  "curl -fsSL http://127.0.0.1:8800/install.sh | env $BOOT MCPGW_TAILNET_URL=http://127.0.0.1:8765 bash -s -- hub" > "$OUT/1-hub.timeline" 2>&1
rc=$?
echo "hub (interactive): exit $rc | $(tail -1 "$OUT/1-hub.timeline")" | tee -a "$OUT/times.txt"
step $rc "hub setup"
CODE=$(sed 's/\x1b\[[0-9;?]*[A-Za-z]//g' "$OUT/1-hub.raw" | grep -o 'mcp-gateway join http://127.0.0.1:8765 [A-Z0-9-]*' | tail -1 | awk '{print $4}')
echo "code: ${CODE:+(found)}" | tee -a "$OUT/times.txt"
[ -n "$CODE" ]; step $? "the hub printed a join code"

CODE="$CODE" python3 -I "$D/ptydrive.py" "$D/lap_keys.json" "$OUT/2-laptop.raw" -- $EX $L bash -lc \
  "curl -fsSL http://127.0.0.1:8800/install.sh | env $BOOT MCPGW_TAILNET_URL=http://127.0.0.1:18766 bash -s -- laptop" > "$OUT/2-laptop.timeline" 2>&1
rc=$?
echo "laptop (interactive): exit $rc | $(tail -1 "$OUT/2-laptop.timeline")" | tee -a "$OUT/times.txt"
step $rc "laptop setup"

docker exec -u tester -e XDG_RUNTIME_DIR=/run/user/1001 $H bash -lc "~/.local/bin/mcp-gateway restart >/dev/null; ~/.local/bin/mcp-gateway devices list" > "$OUT/3-hub-devices.log" 2>&1
step $? "hub restart and device list"
for f in 1-hub 2-laptop; do sed 's/\x1b\[[0-9;?]*[A-Za-z]//g; s/\r//g' "$OUT/$f.raw" > "$OUT/$f.txt"; done
for c in $H $L; do
  [ "$(docker inspect -f '{{.State.Running}}' "$c" 2>/dev/null)" = true ]; step $? "container $c is still running"
done
echo DONE | tee -a "$OUT/times.txt"
exit $fail
