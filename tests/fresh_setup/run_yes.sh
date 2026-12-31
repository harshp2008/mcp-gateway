#!/bin/bash
# Fresh-setup test, non-interactive (--yes), in two throwaway containers on the old laptop:
#   mcpgw-fresh-hub  (hub, popups answered from a laptop, tailnet only)
#   mcpgw-fresh-lap  (laptop joining that hub)
# Both get mcp-gateway from the ONE-LINE INSTALLER (curl ... install.sh | bash -s -- ROLE ...) against a stand-in for
# GitHub inside the container (the hub's is slow and cuts the download once, to show the messages and the resume).
# A TCP forwarder stands in for the tailnet. Nothing on the old laptop itself is installed or changed.
set -u
IMG=mcpgw-fresh:24.04; NET=mcpgw-fresh-net
H=mcpgw-fresh-hub; L=mcpgw-fresh-lap
D="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$D/../.." && pwd)"
DIST="${DIST:?set DIST to a folder with a release archive + SHA256SUMS: scripts/release.sh --arch amd64 --out DIR}"
INST="${INST:-$REPO/install.sh}"
OUT="${OUT:-/tmp/mcpgw-fresh-out}/yes"; rm -rf "$OUT"; mkdir -p "$OUT"
V=$(tr -d ' \n' < "$REPO/VERSION")   # the archive in DIST is built from this checkout
fail=0      # the exit status: 1 after any step that failed, so a run whose containers died does not pass
step() { [ "$1" = 0 ] || { fail=1; echo "FAILED (rc=$1): $2" | tee -a "$OUT/times.txt"; }; }
now() { date +%s.%N; }
dt() { awk -v a="$1" -v b="$2" 'BEGIN { printf "%.1f", b - a }'; }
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
ux() { local c=$1; shift; docker exec -u tester -e XDG_RUNTIME_DIR=/run/user/1001 -e HOME=/home/tester -e USER=tester -w /home/tester "$c" bash -lc "$*"; }
docker network create $NET >/dev/null 2>&1 || true
start_c $H fresh-hub; start_c $L fresh-laptop
HIP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' $H)
LIP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' $L)
docker exec -d $H python3 /opt/t/fakegh.py 8800 /opt/t/dist /opt/t/install.sh "$V" --rate 262144 --cut-at 3000000 --cut-times 1
docker exec -d $L python3 /opt/t/fakegh.py 8800 /opt/t/dist /opt/t/install.sh "$V"
docker exec -d $H python3 /opt/t/tcpfwd.py 0.0.0.0 9000 127.0.0.1 8765
docker exec -d $H python3 /opt/t/tcpfwd.py 127.0.0.1 18766 "$LIP" 9001
docker exec -d $L python3 /opt/t/tcpfwd.py 0.0.0.0 9001 127.0.0.1 8765
docker exec -d $L python3 /opt/t/tcpfwd.py 127.0.0.1 18765 "$HIP" 9000
sleep 1
BOOT="MCPGW_API_BASE=http://127.0.0.1:8800/api MCPGW_WEB_BASE=http://127.0.0.1:8800/web MCPGW_RELEASE_BASE=http://127.0.0.1:8800/dl MCPGW_REPO=o/r"

t0=$(now)
ux $H "curl -fsSL http://127.0.0.1:8800/install.sh | env $BOOT MCPGW_TAILNET_URL=http://127.0.0.1:8765 bash -s -- hub --yes --name fresh-hub --access tailnet --approvals laptop --add-laptop print" > "$OUT/1-hub.log" 2>&1
rc=$?; t1=$(now)
echo "hub setup (bootstrap, slow+cut download, --yes): rc=$rc $(dt "$t0" "$t1") s" | tee -a "$OUT/times.txt"
step $rc "hub setup"
CODE=$(grep -o 'mcp-gateway join http://127.0.0.1:8765 [A-Z0-9-]*' "$OUT/1-hub.log" | tail -1 | awk '{print $4}')
echo "code from the hub's output: ${CODE:+(found)}" | tee -a "$OUT/times.txt"
[ -n "$CODE" ]; step $? "the hub printed a join code"

t0=$(now)
ux $L "curl -fsSL http://127.0.0.1:8800/install.sh | env $BOOT MCPGW_TAILNET_URL=http://127.0.0.1:18766 bash -s -- laptop --yes --hub http://127.0.0.1:18765 --code $CODE --label 'Fresh laptop'" > "$OUT/2-laptop.log" 2>&1
rc=$?; t1=$(now)
echo "laptop setup (bootstrap, --yes, joins the hub): rc=$rc $(dt "$t0" "$t1") s" | tee -a "$OUT/times.txt"
step $rc "laptop setup"

# The hub's website is off with an http tailnet address (tests), so the hub applies the join at its next restart.
ux $H "~/.local/bin/mcp-gateway restart && ~/.local/bin/mcp-gateway devices list" > "$OUT/3-hub-devices.log" 2>&1
step $? "hub restart and device list"
ux $H 'M=~/.local/bin/mcp-gateway; $M client add e2e >/dev/null 2>&1; $M trust add client:e2e >/dev/null 2>&1; T=$($M client token e2e);
  python3 -I ~/.mcp-gateway/app/tests/mcpclient.py http://127.0.0.1:8765 "$T" list;
  python3 -I ~/.mcp-gateway/app/tests/mcpclient.py http://127.0.0.1:8765 "$T" call fresh-laptop_run_command "{\"command\": \"hostname; whoami\", \"wait\": 20}"' > "$OUT/4-e2e.log" 2>&1
step $? "tool call from the hub to the laptop"

t0=$(now)
ux $H "~/.local/bin/mcp-gateway setup hub --yes --add-laptop skip" > "$OUT/5-hub-again.log" 2>&1
rc=$?; t1=$(now)
echo "hub setup again (--yes, nothing given): rc=$rc $(dt "$t0" "$t1") s" | tee -a "$OUT/times.txt"
step $rc "hub setup again"
t0=$(now)
ux $L "~/.local/bin/mcp-gateway setup laptop --yes" > "$OUT/6-laptop-again.log" 2>&1
rc=$?; t1=$(now)
echo "laptop setup again (--yes, nothing given): rc=$rc $(dt "$t0" "$t1") s" | tee -a "$OUT/times.txt"
step $rc "laptop setup again"
ux $H "~/.local/bin/mcp-gateway doctor" > "$OUT/7-hub-doctor.log" 2>&1
ux $L "~/.local/bin/mcp-gateway doctor" > "$OUT/8-laptop-doctor.log" 2>&1
ux $H "cat ~/.mcp-gateway/settings.json" > "$OUT/9-hub-settings.json" 2>&1
ux $L "cat ~/.mcp-gateway/settings.json" > "$OUT/9-laptop-settings.json" 2>&1
docker exec $H cat /tmp/fakegh.log > "$OUT/fakegh-hub.log" 2>&1
for c in $H $L; do
  [ "$(docker inspect -f '{{.State.Running}}' "$c" 2>/dev/null)" = true ]; step $? "container $c is still running"
done
echo DONE | tee -a "$OUT/times.txt"
exit $fail
