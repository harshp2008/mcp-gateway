#!/usr/bin/env bash
# Flow test of gateway/sudo_broker.py with a FAKE sudo (no real root, no real password).
# Usage: tests/unit_sudo_broker.sh     (prints PASS/FAIL lines, exit 0 when all pass)
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d /tmp/mcpgw-sudo-test.XXXXXX)"
mkdir -p "$T/bin" "$T/home"
cat > "$T/bin/sudo" <<'EOF'
#!/usr/bin/env bash
# fake sudo: accepts -S -k -p X, reads one line, password must be "testpw"
while [ $# -gt 0 ]; do case "$1" in -S|-k) shift;; -p) shift 2;; --) shift; break;; *) break;; esac; done
IFS= read -r pw
want=testpw; [ -f "$FAKE_SUDO_PW" ] && want="$(cat "$FAKE_SUDO_PW")"
if [ "$pw" != "$want" ]; then echo "sudo: 1 incorrect password attempt" >&2; exit 1; fi
exec "$@"
EOF
chmod +x "$T/bin/sudo"
export PATH="$T/bin:$PATH" MCPGW_HOME="$T/home" MCPGW_SUDO_BIND=127.0.0.1 MCPGW_SUDO_PORT=18768 MCPGW_SUDO_TEST_OWNER_OK=1 MCPGW_SUDO_ARM_DELAY=2 FAKE_SUDO_PW="$T/pw"
B(){ python3 -I "$REPO/gateway/sudo_broker.py" "$@"; }
fails=0; ok(){ echo "PASS $1"; }; bad(){ echo "FAIL $1"; fails=$((fails+1)); }
TOK=$(B pair testphone | sed -n 's/.*token=//p')
[ -n "$TOK" ] && ok "pair prints a token" || bad "pair"
grep -q "$TOK" "$T/home/sudo-broker.json" && bad "token stored in plain text" || ok "only the hash is stored"
python3 -I "$REPO/gateway/sudo_broker.py" serve > "$T/serve.log" 2>&1 & SP=$!
trap 'kill $SP 2>/dev/null' EXIT    # never leave a test broker on the port
sleep 1.5
H="Authorization: Bearer $TOK"; U=http://127.0.0.1:18768
api(){ curl -s -H "$H" "$@"; }
[ "$(curl -s -o /dev/null -w %{http_code} $U/v1/info)" = 401 ] && ok "no token -> 401" || bad "no token"
api $U/v1/info | grep -q '"cached": false' && ok "info" || bad "info"

# 1: wrong password, then right one
( cd /tmp && B run -- 'echo hello-$(whoami)' > "$T/out1" 2>"$T/err1"; echo $? > "$T/rc1" ) &
sleep 1
ID=$(api "$U/v1/pending?wait=5" | python3 -c 'import json,sys;r=json.load(sys.stdin)["requests"];print(r[0]["id"] if r else "")')
[ -n "$ID" ] && ok "request shows up as pending" || bad "pending"
api -X POST -d "{\"id\":\"$ID\",\"action\":\"approve\",\"password\":\"nope\"}" $U/v1/answer | grep -q wrong_password && ok "wrong password refused" || bad "wrong password"
api -X POST -d "{\"id\":\"$ID\",\"action\":\"approve\"}" $U/v1/answer | grep -q password_needed && ok "approve without password needs one" || bad "password_needed"
api -X POST -d "{\"id\":\"$ID\",\"action\":\"approve\",\"password\":\"testpw\"}" $U/v1/answer | grep -q '"ok": true' && ok "right password accepted" || bad "right password"
sleep 1.5
grep -q "hello-" "$T/out1" && [ "$(cat $T/rc1)" = 0 ] && ok "command ran, output returned" || bad "run1 ($(cat $T/err1))"
grep -q testpw "$T/home/logs/sudo.jsonl" "$T/serve.log" "$T/out1" "$T/err1" && bad "password leaked to a file" || ok "password in no log or output"

# 2: cached -> approve without password; exit code passes through
( B run -- 'exit 7' >/dev/null 2>&1; echo $? > "$T/rc2" ) &
sleep 1
P=$(api "$U/v1/pending?wait=5"); ID=$(echo "$P" | python3 -c 'import json,sys;print(json.load(sys.stdin)["requests"][0]["id"])')
echo "$P" | grep -q '"needs_password": false' && ok "cached: no password needed" || bad "cached flag"
api -X POST -d "{\"id\":\"$ID\",\"action\":\"approve\"}" $U/v1/answer >/dev/null; sleep 1.5
[ "$(cat $T/rc2)" = 7 ] && ok "exit code passed through" || bad "exit code ($(cat $T/rc2))"

# 3: deny
( B run -- 'touch /tmp/should-not-exist-$$' >/dev/null 2>&1; echo $? > "$T/rc3" ) &
sleep 1
ID=$(api "$U/v1/pending?wait=5" | python3 -c 'import json,sys;print(json.load(sys.stdin)["requests"][0]["id"])')
api -X POST -d "{\"id\":\"$ID\",\"action\":\"deny\"}" $U/v1/answer >/dev/null; sleep 1.5
[ "$(cat $T/rc3)" = 126 ] && ok "deny -> not run (126)" || bad "deny"

# 4: bypass needs arm + wait
api -X POST -d '{"action":"confirm"}' $U/v1/bypass | grep -q not_armed && ok "bypass refused without arm" || bad "bypass no arm"
api -X POST -d '{"action":"arm"}' $U/v1/bypass >/dev/null
api -X POST -d '{"action":"confirm"}' $U/v1/bypass | grep -q not_armed_or_too_early && ok "bypass refused before countdown" || bad "bypass early"
api -X POST -d '{"action":"off"}' $U/v1/bypass >/dev/null
# bypass needs the password at confirm (short arm via MCPGW_SUDO_ARM_DELAY=2)
api -X POST -d '{"action":"arm"}' $U/v1/bypass >/dev/null; sleep 2.2
api -X POST -d '{"action":"confirm"}' $U/v1/bypass | grep -q password_needed && ok "bypass confirm without password refused" || bad "bypass no pw"
api -X POST -d '{"action":"confirm","password":"nope"}' $U/v1/bypass | grep -q wrong_password && ok "bypass confirm with wrong password refused" || bad "bypass wrong pw"
api -X POST -d '{"action":"confirm","password":"testpw"}' $U/v1/bypass | grep -q '"ok": true' && api $U/v1/info | grep -q '"ready": true' && ok "bypass on with password: ready" || bad "bypass right pw"
B run -- 'echo quiet' 2>&1 | grep -q "approved by bypass" && ok "bypass runs with no prompt" || bad "bypass run"
grep -q '"bypass_on": true' "$T/home/sudo-broker.json" && ok "bypass state persisted" || bad "bypass persisted"
api -X POST $U/v1/forget >/dev/null
( B run -- 'echo after-restart' > "$T/outr" 2>&1 ) & sleep 1
api -X POST -d '{"password":"testpw"}' $U/v1/resupply | grep -q '"ok": true' && ok "resupply accepted" || bad "resupply"
sleep 2; grep -q "approved by bypass" "$T/outr" && ok "waiting request runs after resupply" || bad "resupply run ($(cat $T/outr))"
api -X POST -d '{"action":"off"}' $U/v1/bypass >/dev/null
grep -q '"bypass_on": false' "$T/home/sudo-broker.json" && ok "bypass off persisted" || bad "bypass off persisted"
api -X POST $U/v1/forget | grep -q true && api $U/v1/info | grep -q '"cached": false' && ok "forget drops the cache" || bad "forget"
api "$U/v1/log?limit=10" | grep -q '"how": "denied"' && ok "log has entries" || bad "log"
[ "$(stat -c %a $T/home/sudo.sock)" = 600 ] && ok "socket mode 600" || bad "socket mode"

# 6: per-chat approval (chat tag from the gateway's _meta, through sudo_mcp.py like a real chat)
cat > "$T/mc.py" <<'EOF'
import json, subprocess, sys
tag, cmd, tool, mcp = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
meta = {"mcpgw/chat": tag, "mcpgw/chat_label": "test-chat #" + tag[:2]} if tag else {}
req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
       "params": {"name": tool, "arguments": {"command": cmd} if cmd else {}, "_meta": meta}}
out = subprocess.run([sys.executable, "-I", mcp], input=json.dumps(req) + "\n", capture_output=True, text=True)
for line in out.stdout.splitlines():
    r = json.loads(line).get("result") or {}
    print(r.get("content", [{}])[0].get("text", ""))
EOF
cat > "$T/bin/fake-reboot" <<'EOF'
#!/usr/bin/env bash
echo fake-reboot-ran
EOF
chmod +x "$T/bin/fake-reboot"
TA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; TB=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
MC(){ python3 -I "$T/mc.py" "$1" "$2" "${3:-sudo_run}" "$REPO/gateway/sudo_mcp.py"; }
pend(){ api "$U/v1/pending?wait=5"; }
pid_of(){ python3 -I -c 'import json,sys;r=json.load(sys.stdin)["requests"];print(r[0]["id"] if r else "")'; }
answer(){ api -X POST -d "{\"id\":\"$1\",\"action\":\"$2\"${3:-}}" $U/v1/answer; }
# asks TAG CMD [TOOL]: the request must wait for the phone; it is denied; prints PASS/FAIL with $4
asks(){ ( MC "$1" "$2" "$3" > "$T/ask.out" 2>&1 ) & local bg=$!; local id; id=$(pend | pid_of)
  if [ -n "$id" ]; then answer "$id" deny >/dev/null; wait $bg; grep -q "not run: denied" "$T/ask.out" && ok "$4" || bad "$4 (no denial: $(cat $T/ask.out))"
  else wait $bg; bad "$4 (ran without asking: $(cat $T/ask.out))"; fi; }
restart(){ kill $SP 2>/dev/null; wait $SP 2>/dev/null; env "$@" python3 -I "$REPO/gateway/sudo_broker.py" serve >> "$T/serve.log" 2>&1 & SP=$!; sleep 1.5; }
restart MCPGW_SUDO_TEST_REBOOT_HELPER="$T/bin/fake-reboot"

( MC $TA 'echo first-from-A' > "$T/c1" 2>&1 ) & BG=$!
P=$(pend); ID=$(echo "$P" | pid_of)
echo "$P" | grep -q '"chat": "test-chat #aa"' && echo "$P" | grep -q '"grant_hours": 12' && ok "pending shows the chat label and the grant length" || bad "pending chat ($P)"
echo "$P" | grep -q "$TA" && bad "raw chat tag shown to the phone" || ok "raw tag not in /v1/pending"
R=$(answer "$ID" approve ',"password":"testpw"'); wait $BG
echo "$R" | grep -q '"chat_grant"' && grep -q "first-from-A" "$T/c1" && ok "approval with a tag runs it and creates a grant" || bad "grant on approval ($R / $(cat $T/c1))"
MC $TA 'echo second-from-A' > "$T/c2" 2>&1
grep -q "second-from-A" "$T/c2" && grep -q "approved by chat" "$T/c2" && ok "same chat runs without asking" || bad "same chat auto ($(cat $T/c2))"
asks $TB 'touch /tmp/should-not-exist-b' sudo_run "another chat still asks"
asks "" 'touch /tmp/should-not-exist-c' sudo_run "no tag (plain caller) still asks"
( B run -- 'echo cli' > "$T/cli.out" 2>&1 ) & BG=$!; ID=$(pend | pid_of)
[ -n "$ID" ] && answer "$ID" deny >/dev/null; wait $BG
[ -n "$ID" ] && ok "plain CLI mcp-gateway-sudo run never uses a grant" || bad "CLI ran without asking"
asks $TA "" reboot_and_log_in_once "reboot-once is never auto-approved by a chat grant"
api "$U/v1/log?limit=20" | grep -q '"how": "chat"' && api "$U/v1/log?limit=20" | grep -q '"chat": "test-chat #aa"' && ok "auto-run logged with the chat label" || bad "log chat"
G=$(api $U/v1/grants); GID=$(echo "$G" | python3 -I -c 'import json,sys;g=json.load(sys.stdin)["grants"];print(g[0]["id"] if len(g)==1 else "")')
[ -n "$GID" ] && echo "$G" | grep -q '"chat": "test-chat #aa"' && ok "/v1/grants lists the one grant" || bad "grants list ($G)"
grep -q "$TA" "$T/home/sudo-broker.json" && bad "raw chat tag stored" || ok "state file keeps only the tag's hash"
grep -q testpw "$T/home/sudo-broker.json" "$T/home/logs/sudo.jsonl" && bad "password stored" || ok "no password in the state file or log"
api $U/v1/info | grep -q '"active": 1' && ok "info counts active grants" || bad "info grants"
api -X POST -d '{"id":"nope"}' $U/v1/grants/revoke | grep -q not_found && ok "revoke: unknown id refused" || bad "revoke unknown"
api -X POST -d "{\"id\":\"$GID\"}" $U/v1/grants/revoke | grep -q '"revoked": 1' && ok "revoke one grant" || bad "revoke one"
asks $TA 'touch /tmp/should-not-exist-a' sudo_run "after revoke the chat asks again"

# approve with grant:false = once only
( MC $TA 'echo once' > "$T/c3" 2>&1 ) & BG=$!; ID=$(pend | pid_of); answer "$ID" approve ',"grant":false' >/dev/null; wait $BG
grep -q once "$T/c3" && ok "approve with grant:false runs once" || bad "grant false run"
asks $TA 'touch /tmp/should-not-exist-a2' sudo_run "grant:false leaves no grant"

# settings: chat_grant_hours
api -X POST -d '{"chat_grant_hours":-1}' $U/v1/settings | grep -q '"ok": false' && \
  api -X POST -d '{"chat_grant_hours":999}' $U/v1/settings | grep -q '"ok": false' && \
  api -X POST -d '{"chat_grant_hours":true}' $U/v1/settings | grep -q '"ok": false' && ok "chat_grant_hours: bad values refused" || bad "grant hours bad"
( MC $TA 'echo g' >/dev/null 2>&1 ) & BG=$!; ID=$(pend | pid_of); answer "$ID" approve >/dev/null; wait $BG
api -X POST -d '{"chat_grant_hours":0}' $U/v1/settings | grep -q '"chat_grant_hours": 0' && ok "chat_grant_hours 0 accepted" || bad "grant hours 0"
asks $TA 'touch /tmp/should-not-exist-a3' sudo_run "chat_grant_hours 0 = off: asks"
P=$( ( MC $TA 'echo z' >/dev/null 2>&1 & ); pend ); ID=$(echo "$P" | pid_of)
echo "$P" | grep -q '"grant_hours": 0' && ok "pending says no grant when off" || bad "pending grant 0 ($P)"
answer "$ID" deny >/dev/null; sleep 1
api -X POST -d '{"chat_grant_hours":12}' $U/v1/settings | grep -q '"chat_grant_hours": 12' && ok "chat_grant_hours back to 12" || bad "grant hours 12"
asks $TA 'touch /tmp/should-not-exist-a4' sudo_run "turning it on again revives no old grant"

# forget revokes grants (and the password)
( MC $TA 'echo f' >/dev/null 2>&1 ) & BG=$!; ID=$(pend | pid_of); answer "$ID" approve >/dev/null; wait $BG
api -X POST $U/v1/forget >/dev/null
api $U/v1/grants | grep -q '"grants": \[\]' && ok "forget revokes all grants" || bad "forget grants"

# persisted across a restart, but with no password held it asks as before
( MC $TA 'echo p' >/dev/null 2>&1 ) & BG=$!; ID=$(pend | pid_of); answer "$ID" approve ',"password":"testpw"' >/dev/null; wait $BG
restart
api $U/v1/grants | grep -q '"chat": "test-chat #aa"' && ok "grant survives a broker restart" || bad "grant persisted"
( MC $TA 'echo after-restart-A' > "$T/c4" 2>&1 ) & BG=$!; P=$(pend); ID=$(echo "$P" | pid_of)
echo "$P" | grep -q '"needs_password": true' && ok "no password held: the granted chat is asked again" || bad "no-password ask ($P)"
answer "$ID" approve ',"password":"testpw"' >/dev/null; wait $BG
grep -q after-restart-A "$T/c4" && ok "runs after the phone sends the password" || bad "after restart run"
MC $TA 'echo again-A' 2>&1 | grep -q "approved by chat" && ok "then the grant works again" || bad "grant after restart"

# pairing change (CLI pair writes the file) ends every grant
B pair otherphone > /dev/null
asks $TA 'touch /tmp/should-not-exist-a5' sudo_run "pairing a phone ends the grants"

# expiry (grants of 3 s in this run)
restart MCPGW_SUDO_TEST_GRANT_SECONDS=3
api -X POST -d '{"password":"testpw"}' $U/v1/resupply >/dev/null
( MC $TA 'echo e' >/dev/null 2>&1 ) & BG=$!; ID=$(pend | pid_of); answer "$ID" approve >/dev/null; wait $BG
MC $TA 'echo e2' 2>&1 | grep -q "approved by chat" && ok "short grant: runs at once" || bad "short grant"
sleep 3.5
asks $TA 'touch /tmp/should-not-exist-a6' sudo_run "expired grant asks again"
api -X POST $U/v1/forget >/dev/null
restart

# 8: bypass time limit (2026-12-23): bypass turns itself off after bypass_hours
# J EXPR: evaluates EXPR on the JSON read from stdin as d (t = now); prints the result
J(){ python3 -I -c "import json,sys,time;t=time.time();d=json.load(sys.stdin);print($1)"; }
STATEF="$T/home/sudo-broker.json"
bon(){ api -X POST -d '{"action":"arm"}' $U/v1/bypass >/dev/null; sleep 2.2
  api -X POST -d '{"action":"confirm","password":"testpw"}' $U/v1/bypass; }
boff(){ api -X POST -d '{"action":"off"}' $U/v1/bypass >/dev/null; }
stop(){ kill $SP 2>/dev/null; wait $SP 2>/dev/null; }
start(){ env "$@" python3 -I "$REPO/gateway/sudo_broker.py" serve >> "$T/serve.log" 2>&1 & SP=$!; sleep 1.5; }
[ "$(api $U/v1/info | J 'd["bypass_hours"] == 2 and d["bypass"]["until"] is None')" = True ] && ok "bypass_hours defaults to 2; no end while off" || bad "bypass default ($(api $U/v1/info))"
badv=0; for v in 0.08 168.5 0 -1 true '"2"' NaN Infinity null; do
  R=$(api -X POST -d "{\"bypass_hours\":$v,\"cache_minutes\":15}" $U/v1/settings)
  [ "$v" = null ] && { echo "$R" | grep -q '"ok": true' || badv=1; continue; }   # null = not set
  echo "$R" | grep -q '"ok": false' || { badv=1; echo "  accepted bypass_hours=$v: $R"; }; done
[ $badv = 0 ] && ok "bypass_hours: 0.08 (under 5 min), 168.5 (over 7 d), 0, -1, true, \"2\", NaN, Infinity refused (no forever)" || bad "bypass_hours bounds"
api -X POST -d '{"bypass_hours":0.5}' $U/v1/settings | grep -q '"bypass_hours": 0.5' && \
  api -X POST -d '{"bypass_hours":24}' $U/v1/settings | grep -q '"bypass_hours": 24' && \
  api $U/v1/info | grep -q '"bypass_hours": 24' && ok "bypass_hours: 0.5 and 24 accepted, info reports it" || bad "bypass_hours edges"
R=$(bon); [ "$(api $U/v1/info | J 'd["bypass"]["on"] and abs(d["bypass"]["until"] - t - 86400) < 15')" = True ] && \
  echo "$R" | grep -q '"until"' && ok "bypass on: info.bypass.until = now + 24 h" || bad "until after on ($R / $(api $U/v1/info))"
[ "$(J 'd["bypass_until"] is not None and d["bypass_on"]' < "$STATEF")" = True ] && ok "bypass_until persisted in the state file" || bad "until persisted"
api -X POST -d '{"bypass_hours":0.5}' $U/v1/settings >/dev/null
[ "$(api $U/v1/info | J 'abs(d["bypass"]["until"] - t - 1800) < 15')" = True ] && ok "a shorter length also shortens the running period" || bad "shorten ($(api $U/v1/info))"
UB=$(api $U/v1/info | J 'd["bypass"]["until"]'); api -X POST -d '{"bypass_hours":4}' $U/v1/settings >/dev/null
[ "$(api $U/v1/info | J "d['bypass']['until'] == $UB")" = True ] && ok "a longer length never extends the running period" || bad "no extend"
# /v1/info shows the running length while on, so a screen never shows a length other than the one in effect
[ "$(api $U/v1/info | J 'd["bypass_hours"] == 0.5')" = True ] && ok "while on, info shows the running length (30 min), not the longer one just set" || bad "shown length ($(api $U/v1/info))"
api -X POST -d '{"bypass_hours":"none"}' $U/v1/settings >/dev/null
[ "$(api $U/v1/info | J "d['bypass_hours'] == 0.5 and d['bypass']['until'] == $UB")" = True ] && ok "No limit set while on: still shown as 30 min with the same end" || bad "shown length none ($(api $U/v1/info))"
bon >/dev/null
[ "$(api $U/v1/info | J 'd["bypass_hours"] == "none" and d["bypass"]["until"] is None')" = True ] && ok "turning it on again (password) applies No limit to the running bypass" || bad "apply none ($(api $U/v1/info))"
api -X POST -d '{"bypass_hours":4}' $U/v1/settings >/dev/null
[ "$(api $U/v1/info | J 'd["bypass_hours"] == 4 and abs(d["bypass"]["until"] - t - 14400) < 15')" = True ] && ok "a length set on a running no-limit bypass applies at once and is shown" || bad "limit a no-limit ($(api $U/v1/info))"
api -X POST -d '{"bypass_hours":24}' $U/v1/settings >/dev/null; boff
[ "$(api $U/v1/info | J 'd["bypass_hours"] == 24')" = True ] && ok "after off, info shows the length the next turn-on uses (24 h)" || bad "stored after off ($(api $U/v1/info))"
api -X POST -d '{"bypass_hours":0.5}' $U/v1/settings >/dev/null; bon >/dev/null
api "$U/v1/log?limit=10" | grep -q 'bypass length set to 30 min' && api "$U/v1/log?limit=10" | grep -q 'bypass turned on for 24 h' && ok "length change and turn-on logged" || bad "length log"
boff; api -X POST -d '{"bypass_hours":2}' $U/v1/settings >/dev/null
[ "$(api $U/v1/info | J 'd["bypass"]["until"] is None')" = True ] && [ "$(J 'd["bypass_until"] is None' < "$STATEF")" = True ] && ok "bypass off clears the end" || bad "off clears until"

# short periods: MCPGW_SUDO_TEST_BYPASS_SECONDS (honored only with MCPGW_SUDO_TEST_OWNER_OK=1)
restart MCPGW_SUDO_TEST_BYPASS_SECONDS=4
bon >/dev/null
[ "$(api $U/v1/info | J '3 < d["bypass"]["until"] - t <= 4.5')" = True ] && ok "test period: 4 s" || bad "test period ($(api $U/v1/info))"
B run -- 'echo in-bypass' 2>&1 | grep -q "approved by bypass" && ok "inside the period: runs without asking" || bad "bypass run in period"
U1=$(J 'd["bypass_until"]' < "$STATEF"); stop; start MCPGW_SUDO_TEST_BYPASS_SECONDS=4
U2=$(J 'd["bypass_until"]' < "$STATEF")
[ "$U1" = "$U2" ] && [ "$(api $U/v1/info | J "d['bypass']['on'] and d['bypass']['until'] == $U1")" = True ] && ok "restart keeps the same end (no reset)" || bad "restart keeps until ($U1 / $U2)"
api -X POST -d '{"password":"testpw"}' $U/v1/resupply >/dev/null
sleep "$(python3 -I -c "import time;print(max(0, $U1 - time.time() + 1.0))")"
# the timer (no request, no /v1/info) must have turned it off and written it down
[ "$(J 'd["bypass_on"] is False and d["bypass_until"] is None' < "$STATEF")" = True ] && ok "timer turns bypass off with no request" || bad "timer off ($(cat $STATEF))"
L=$(api "$U/v1/log?limit=10")
echo "$L" | grep -q '"cmd": "\[bypass turned off: time limit\]", "how": "timer"' && ok "logged as [bypass turned off: time limit] (how: timer)" || bad "timeout log ($L)"
( B run -- 'touch /tmp/should-not-exist-bt' > "$T/bt.out" 2>&1 ) & BG=$!; P=$(pend); ID=$(echo "$P" | pid_of)
[ -n "$ID" ] && echo "$P" | grep -q '"needs_password": false' && ok "after the time limit sudo asks again (password back to the normal window)" || bad "asks after timeout ($P)"
[ -n "$ID" ] && answer "$ID" deny >/dev/null; wait $BG
bon >/dev/null; U3=$(api $U/v1/info | J 'd["bypass"]["until"]')
[ "$(python3 -I -c "print($U3 > $U1 + 1)")" = True ] && [ "$(api $U/v1/info | J '3 < d["bypass"]["until"] - t <= 4.5')" = True ] && ok "turning it on again starts a new period" || bad "re-enable reset"
# a request after the end of the new period asks again (timer or the per-request check, whichever comes first)
sleep 4.2; B run -- 'echo late' > "$T/late.out" 2>&1 & BG=$!; P=$(pend); ID=$(echo "$P" | pid_of)
[ -n "$ID" ] && ok "a request after the end is not auto-approved" || bad "late request ran ($(cat $T/late.out))"
[ -n "$ID" ] && answer "$ID" deny >/dev/null; wait $BG
# ran out while the broker was down: off at start, logged
bon >/dev/null; stop; sleep 4.5; start MCPGW_SUDO_TEST_BYPASS_SECONDS=4
[ "$(api $U/v1/info | J 'd["bypass"]["on"] is False')" = True ] && [ "$(J 'd["bypass_on"]' < "$STATEF")" = False ] && ok "period that ended while the broker was down: off at start" || bad "down past end"
# old state file (bypass_on true, no bypass_until): the end becomes load time + bypass_hours
stop
python3 -I -c 'import json,sys;p=sys.argv[1];d=json.load(open(p));d["bypass_on"]=True;d.pop("bypass_until",None);d.pop("bypass_since",None);d["bypass_hours"]=2;json.dump(d,open(p,"w"))' "$STATEF"
start
[ "$(api $U/v1/info | J 'd["bypass"]["on"] and abs(d["bypass"]["until"] - t - 7200) < 15')" = True ] && \
  [ "$(J 'd["bypass_until"] is not None' < "$STATEF")" = True ] && ok "old state file: end = load time + bypass_hours (2 h), persisted" || bad "migration ($(api $U/v1/info))"
api "$U/v1/log?limit=5" | grep -q 'bypass time limit added: turns off in 2 h' && ok "migration logged" || bad "migration log"
U4=$(J 'd["bypass_until"]' < "$STATEF"); restart
[ "$(J 'd["bypass_until"]' < "$STATEF")" = "$U4" ] && ok "migrated end kept across another restart" || bad "migrated end reset"
# the test-only env var is ignored outside test mode (no MCPGW_SUDO_TEST_OWNER_OK)
[ "$(cd /tmp && env -u MCPGW_SUDO_TEST_OWNER_OK MCPGW_SUDO_TEST_BYPASS_SECONDS=4 MCPGW_HOME="$T/home2" python3 -I -c 'import importlib.util,sys;s=importlib.util.spec_from_file_location("b",sys.argv[1]);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);print(m.Broker().bypass_seconds())' "$REPO/gateway/sudo_broker.py")" = 7200.0 ] && ok "MCPGW_SUDO_TEST_BYPASS_SECONDS ignored outside test mode" || bad "test env honored outside tests"
# the per-request check alone (no timer thread in this process): an ended period never auto-approves
cat > "$T/req_check.py" <<'EOF'
import importlib.util, sys, time
s = importlib.util.spec_from_file_location("b", sys.argv[1]); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
b = m.Broker()
b._pw, b._pw_expires = bytearray(b"x"), float("inf")
b.bypass, b.bypass_since, b.bypass_until = True, time.time() - 10, time.time() + 60
with b.lock:
    first = b._auto({"action": "run"})
    b.bypass_until = time.time() - 0.01
    second = b._auto({"action": "run"})
print(first, second, b.bypass, b._pw_expires != float("inf"))
EOF
[ "$(cd /tmp && MCPGW_HOME="$T/home3" python3 -I "$T/req_check.py" "$REPO/gateway/sudo_broker.py")" = "bypass None False True" ] && ok "every request checks the end (no timer needed); password back to the normal window" || bad "per-request check"
boff
grep -q testpw "$STATEF" "$T/home/logs/sudo.jsonl" "$T/serve.log" && bad "password stored (bypass limit)" || ok "bypass limit: no password in any file"
api -X POST $U/v1/forget >/dev/null
restart

# 5: pairing by password (no token)
api -X POST -d '{"cache_minutes":0}' $U/v1/settings | grep -q '"cache_minutes": 0' && api $U/v1/info | grep -q '"minutes": 0' && ok "approval window: until off" || bad "settings"
api -X POST -d '{"cache_minutes":-3}' $U/v1/settings | grep -q '"ok": false' && ok "approval window: bad value refused" || bad "settings bad"
api -X POST -d '{"password":"testpw"}' $U/v1/check | grep -q '"ok": true' && ok "check: right password" || bad "check right"
api -X POST -d '{"password":"bad"}' $U/v1/check | grep -q wrong_password && ok "check: wrong password" || bad "check wrong"
curl -s -X POST -d '{"password":"testpw"}' $U/v1/check | grep -q unauthorized && ok "check needs a token" || bad "check token"
curl -s $U/v1/hello | grep -q mcpgw-sudo && ok "hello answers without a token" || bad "hello"
R=$(curl -s -X POST -d '{"password":"nope","phone":"p2"}' $U/v1/pair)
echo "$R" | grep -q '"tries_left": 3' && ok "pair: wrong password refused, 3 tries left (shared with check)" || bad "pair wrong ($R)"
R=$(curl -s -X POST -d '{"password":"testpw","phone":"p2"}' $U/v1/pair)
T2=$(echo "$R" | python3 -c 'import json,sys;print(json.load(sys.stdin).get("token",""))')
[ -n "$T2" ] && [ "$(curl -s -o /dev/null -w %{http_code} -H "Authorization: Bearer $T2" $U/v1/info)" = 200 ] && ok "pair: right password gives a working token" || bad "pair right ($R)"
for i in 1 2 3 4 5; do curl -s -o /dev/null -X POST -d '{"password":"x"}' $U/v1/pair; done
R=$(curl -s -X POST -d '{"password":"testpw","phone":"p3"}' $U/v1/pair)
echo "$R" | grep -q locked && ok "pair: locked after 5 wrong passwords, even the right one" || bad "pair lockout ($R)"
grep -q testpw "$T/home/logs/sudo.jsonl" "$T/serve.log" "$T/home/sudo-broker.json" && bad "password leaked" || ok "pairing password in no file"

# 7: security audit 2026-12-23
restart                                            # also clears the lockout above
cat /proc/$SP/environ >/dev/null 2>&1 && bad "broker memory readable by the same user (dumpable)" || ok "broker is non-dumpable (/proc/PID/environ refused)"
cat > "$T/rawlen.py" <<'EOF'
import socket, sys
s = socket.create_connection(("127.0.0.1", int(sys.argv[1])), timeout=3)
s.sendall(b"POST /v1/pair HTTP/1.1\r\nHost: x\r\nContent-Length: -1\r\n\r\n{}")   # no EOF sent
try:
    print(s.recv(200).decode(errors="replace").splitlines()[0])
except socket.timeout:
    print("TIMEOUT")
EOF
python3 -I "$T/rawlen.py" 18768 | grep -q " 400 " && ok "negative Content-Length refused at once (no read-to-EOF)" || bad "negative Content-Length"
api -X POST -d '{"password":"testpw"}' $U/v1/resupply | grep -q '"ok": true' && ok "audit: password supplied by the paired phone" || bad "audit resupply"
TE=$(B pair evil | sed -n 's/.*token=//p'); HE="Authorization: Bearer $TE"
api "$U/v1/log?limit=5" | grep -q 'paired from the command line: evil' && ok "CLI pairing shows in the phone's history" || bad "CLI pair not logged"
( B run -- 'echo forged-should-not-run' > "$T/forge.out" 2>&1 ) & BG=$!
P=$(curl -s -H "$HE" "$U/v1/pending?wait=5"); ID=$(echo "$P" | pid_of)
echo "$P" | grep -q '"needs_password": true' && ok "phone paired after the password was supplied: pending says password needed" || bad "new token needs_password ($P)"
R=$(curl -s -H "$HE" -X POST -d "{\"id\":\"$ID\",\"action\":\"approve\"}" $U/v1/answer)
echo "$R" | grep -q password_needed && ok "a token minted later cannot approve with the cached password" || bad "forged cached approval ($R)"
api "$U/v1/pending?wait=0" | grep -q '"needs_password": false' && ok "the original phone still approves in one tap" || bad "old phone needs_password"
answer "$ID" approve >/dev/null; wait $BG
grep -q forged-should-not-run "$T/forge.out" && ok "original phone's cached approval runs it" || bad "old phone cached approve ($(cat $T/forge.out))"
( B run -- $'echo safe \u202e#txt.olleh' >/dev/null 2>&1 ) & BG=$!
P=$(pend); ID=$(echo "$P" | pid_of)
echo "$P" | grep -q 'u202e' && ! echo "$P" | python3 -I -c 'import sys,json;sys.exit(0 if "\u202e" in json.load(sys.stdin)["requests"][0]["cmd"] else 1)' && ok "phone sees a right-to-left override escaped, not applied" || bad "bidi in pending ($P)"
answer "$ID" deny >/dev/null; wait $BG
# after a one-time auto-login with no password held (no TPM, bypass off): the phone gets a keyring request
rm -f "$T/autologin-used"
restart MCPGW_SUDO_TEST_AUTOLOGIN_MARKER="$T/autologin-used"
api -X POST $U/v1/forget >/dev/null
touch "$T/autologin-used"
P=$(api "$U/v1/pending?wait=8"); ID=$(echo "$P" | pid_of)
echo "$P" | grep -q 'unlock the login keyring after the auto-login' && echo "$P" | grep -q '"needs_password": true' && ok "auto-login with no password: phone asked to send it for the keyring" || bad "keyring request ($P)"
R=$(answer "$ID" approve ',"password":"testpw"')
echo "$R" | grep -q '"ok": true' && api $U/v1/info | grep -q '"cached": true' && ok "approving it hands the broker the password" || bad "keyring approve ($R)"
sleep 1; api "$U/v1/log?limit=5" | grep -q '"cmd": "\[unlock the login keyring after the auto-login\]", "how": "phone"' && ok "keyring request logged as approved by the phone" || bad "keyring log"
api "$U/v1/pending?wait=0" | grep -q unlock && bad "keyring request still pending" || ok "keyring request gone after approval"
# bypass covers reboot-once (Harsh, 2026-12-24); a chat grant still never does (checked above)
restart MCPGW_SUDO_TEST_REBOOT_HELPER="$T/bin/fake-reboot"
api -X POST -d '{"action":"arm"}' $U/v1/bypass >/dev/null; sleep 2.2
api -X POST -d '{"action":"confirm","password":"testpw"}' $U/v1/bypass | grep -q '"ok": true' || bad "bypass on for reboot test"
MC "" "" reboot_and_log_in_once > "$T/rb.out" 2>&1
grep -q fake-reboot-ran "$T/rb.out" && grep -q "approved by bypass" "$T/rb.out" && ok "bypass runs reboot-once with no phone tap" || bad "bypass reboot ($(cat $T/rb.out))"
api "$U/v1/log?limit=5" | grep -q '"cmd": "\[reboot and log in once\]", "how": "bypass"' && ok "bypass reboot is logged" || bad "bypass reboot log"
api -X POST -d '{"action":"off"}' $U/v1/bypass >/dev/null
for i in 1 2 3 4 5; do api -X POST -d '{"password":"guess'$i'"}' $U/v1/resupply >/dev/null; done
R=$(api -X POST -d '{"password":"testpw"}' $U/v1/resupply)
echo "$R" | grep -q '"locked"' && ok "resupply: 5 wrong guesses lock it, even the right one" || bad "resupply lockout ($R)"
api -X POST -d '{"password":"testpw"}' $U/v1/check | grep -q locked && ok "lockout shared with check" || bad "shared lockout"
api -X POST -d '{"action":"arm"}' $U/v1/bypass >/dev/null; sleep 2.2
api -X POST -d '{"action":"confirm","password":"testpw"}' $U/v1/bypass | grep -q locked && ok "bypass confirm refused while locked" || bad "bypass while locked"
grep -q -e testpw -e guess1 "$T/home/logs/sudo.jsonl" "$T/serve.log" "$T/home/sudo-broker.json" && bad "password leaked (audit)" || ok "audit: no password in any file"

# 9: bypass "No limit" (2026-12-24): bypass_hours "none" = the timer never ends bypass
restart
api -X POST -d '{"bypass_hours":2}' $U/v1/settings >/dev/null
badv=0; for v in '"never"' '"None"' '""' '[]' '{}' false; do
  R=$(api -X POST -d "{\"bypass_hours\":$v}" $U/v1/settings)
  echo "$R" | grep -q '"ok": false' || { badv=1; echo "  accepted bypass_hours=$v: $R"; }; done
[ $badv = 0 ] && ok "no limit: other strings, lists, objects and false are refused" || bad "no-limit bad values"
[ "$(api $U/v1/info | J 'd["bypass_no_limit"] is True and d["bypass_hours"] == 2')" = True ] && ok "info says this broker offers no limit; default stays a number" || bad "no-limit capability ($(api $U/v1/info))"
R=$(api -X POST -d '{"bypass_hours":"none"}' $U/v1/settings)
echo "$R" | grep -q '"bypass_hours": "none"' && [ "$(J 'd["bypass_hours"]' < "$STATEF")" = none ] && ok "bypass_hours \"none\" accepted and persisted" || bad "set none ($R)"
api "$U/v1/log?limit=3" | grep -q 'bypass length set to no limit' && ok "no limit: length change logged" || bad "none length log"
restart MCPGW_SUDO_TEST_BYPASS_SECONDS=2
R=$(bon)
echo "$R" | grep -q '"until": null' && [ "$(api $U/v1/info | J 'd["bypass"]["on"] and d["bypass"]["until"] is None and d["bypass_hours"] == "none"')" = True ] && ok "no limit: on with no end" || bad "none on ($R / $(api $U/v1/info))"
api "$U/v1/log?limit=3" | grep -q 'bypass turned on with no limit' && ok "no limit: turn-on logged" || bad "none on log"
sleep 3
[ "$(api $U/v1/info | J 'd["bypass"]["on"]')" = True ] && B run -- 'echo still' 2>&1 | grep -q "approved by bypass" && ok "no limit: the timer never ends bypass" || bad "none timer"
restart MCPGW_SUDO_TEST_BYPASS_SECONDS=2
[ "$(api $U/v1/info | J 'd["bypass"]["on"] and d["bypass"]["until"] is None and not d["bypass"]["ready"]')" = True ] && \
  [ "$(J 'd["bypass_on"] is True and d["bypass_until"] is None' < "$STATEF")" = True ] && ok "no limit: a restart keeps bypass on with no end" || bad "none restart ($(cat $STATEF))"
api -X POST -d '{"password":"testpw"}' $U/v1/resupply >/dev/null
B run -- 'echo back' 2>&1 | grep -q "approved by bypass" && ok "no limit: runs again after the phone re-sends the password" || bad "none resupply run"
restart
api -X POST -d '{"password":"testpw"}' $U/v1/resupply >/dev/null
api -X POST -d '{"bypass_hours":4}' $U/v1/settings >/dev/null
[ "$(api $U/v1/info | J 'd["bypass"]["until"] is not None and abs(d["bypass"]["until"] - t - 14400) < 60')" = True ] && ok "no limit -> 4 h while on: the running period gets an end" || bad "none to 4h ($(api $U/v1/info))"
UN=$(api $U/v1/info | J 'd["bypass"]["until"]'); api -X POST -d '{"bypass_hours":"none"}' $U/v1/settings >/dev/null
[ "$(api $U/v1/info | J "d['bypass']['until'] == $UN")" = True ] && ok "4 h -> no limit while on: the running end is kept (never extends)" || bad "4h to none ($(api $U/v1/info))"
boff
[ "$(J 'd["bypass_until"] is None and d["bypass_since"] is None and d["bypass_hours"] == "none"' < "$STATEF")" = True ] && ok "no limit: off clears the period, keeps the setting" || bad "none off ($(cat $STATEF))"
stop
python3 -I -c 'import json,sys;p=sys.argv[1];d=json.load(open(p));d["bypass_on"]=True;d.pop("bypass_until",None);d.pop("bypass_since",None);json.dump(d,open(p,"w"))' "$STATEF"
start
[ "$(api $U/v1/info | J 'd["bypass"]["until"] is not None and abs(d["bypass"]["until"] - t - 7200) < 60')" = True ] && ok "a state file with no period start still gets the 2 h limit" || bad "none migration ($(api $U/v1/info))"
boff; api -X POST -d '{"bypass_hours":2}' $U/v1/settings >/dev/null

# 10: two paired phones (phone + tablet) on one computer
api -X POST $U/v1/forget >/dev/null
TB_TOK=$(B pair tablet | sed -n 's/.*token=//p'); H2="Authorization: Bearer $TB_TOK"
api2(){ curl -s -H "$H2" "$@"; }
pend2(){ api2 "$U/v1/pending?wait=5"; }
restart
api -X POST -d '{"password":"testpw"}' $U/v1/resupply >/dev/null
: > "$T/ran"
( B run -- "echo once >> $T/ran" >/dev/null 2>&1 ) & BG=$!
ID=$(pend | pid_of); ID2=$(pend2 | pid_of)
[ -n "$ID" ] && [ "$ID" = "$ID2" ] && ok "two phones: both are shown the same request" || bad "both see ($ID / $ID2)"
R=$(answer "$ID" approve); wait $BG
R2=$(api2 -X POST -d "{\"id\":\"$ID\",\"action\":\"deny\"}" $U/v1/answer)
echo "$R" | grep -q '"ok": true' && echo "$R2" | grep -q '"expired"' && [ "$(wc -l < "$T/ran")" = 1 ] && ok "two phones: the second answer is told it is gone; ran once" || bad "second answer ($R / $R2)"
S=$(date +%s%N); P=$(api2 "$U/v1/pending?wait=10"); E=$(( ($(date +%s%N) - S) / 1000000 ))
[ -z "$(echo "$P" | pid_of)" ] && [ "$E" -lt 3000 ] && ok "two phones: the other phone's next poll returns at once (notification cleared)" || bad "early return (${E} ms: $P)"
S=$(date +%s%N); api2 "$U/v1/pending?wait=2" >/dev/null; E=$(( ($(date +%s%N) - S) / 1000000 ))
[ "$E" -ge 1800 ] && ok "two phones: after that the long poll waits again" || bad "long poll spins (${E} ms)"
# both approve with the password at the same moment
api -X POST $U/v1/forget >/dev/null; : > "$T/ran"
( B run -- "echo once >> $T/ran" >/dev/null 2>&1 ) & BG=$!; ID=$(pend | pid_of)
answer "$ID" approve ',"password":"testpw"' > "$T/a1" & A1=$!
api2 -X POST -d "{\"id\":\"$ID\",\"action\":\"approve\",\"password\":\"testpw\"}" $U/v1/answer > "$T/a2" & A2=$!
wait $A1 $A2 $BG
[ "$(cat "$T/a1" "$T/a2" | grep -o '"ok": true' | wc -l)" = 1 ] && grep -q expired "$T/a1" "$T/a2" && [ "$(wc -l < "$T/ran")" = 1 ] && ok "two phones approving at once: one wins, the command runs once" || bad "double approve ($(cat $T/a1 $T/a2))"
# both re-send the password at the same moment
api -X POST $U/v1/forget >/dev/null
api -X POST -d '{"password":"testpw"}' $U/v1/resupply > "$T/a1" & A1=$!
api2 -X POST -d '{"password":"testpw"}' $U/v1/resupply > "$T/a2" & A2=$!
wait $A1 $A2
grep -q '"ok": true' "$T/a1" && grep -q '"ok": true' "$T/a2" && [ "$(api $U/v1/info | J 'd["cache"]["cached"]')" = True ] && ok "two phones re-sending the password at once: both accepted, held once" || bad "double resupply ($(cat $T/a1 $T/a2))"
# one bypass state, seen by both; each phone has its own countdown
api -X POST -d '{"action":"arm"}' $U/v1/bypass >/dev/null; sleep 2.2
api2 -X POST -d '{"action":"arm"}' $U/v1/bypass >/dev/null
[ "$(api2 $U/v1/info | J 'd["bypass"]["confirm_after"] > t')" = True ] && [ "$(api $U/v1/info | J 'd["bypass"]["confirm_after"] <= t')" = True ] && ok "two phones: each sees its own countdown" || bad "arm per phone"
R=$(api -X POST -d '{"action":"confirm","password":"testpw"}' $U/v1/bypass)
echo "$R" | grep -q '"ok": true' && ok "two phones: the second phone's arm does not restart the first's countdown" || bad "arm overwrite ($R)"
[ "$(api2 $U/v1/info | J 'd["bypass"]["on"] and d["bypass"]["ready"]')" = True ] && [ "$(api2 $U/v1/info | J 'd["bypass"]["until"]')" = "$(api $U/v1/info | J 'd["bypass"]["until"]')" ] && ok "two phones: both show bypass on with the same end" || bad "shared bypass state"
api2 -X POST -d '{"action":"off"}' $U/v1/bypass >/dev/null
[ "$(api $U/v1/info | J 'd["bypass"]["on"] is False')" = True ] && ok "two phones: either one turns bypass off for both" || bad "shared off"
api2 -X POST -d '{"action":"arm"}' $U/v1/bypass >/dev/null; boff; sleep 2.2
api2 -X POST -d '{"action":"confirm","password":"testpw"}' $U/v1/bypass | grep -q not_armed && ok "two phones: turning bypass off also cancels the other's countdown" || bad "off keeps arm"
# an old app answering by itself under bypass (password, no grant:false) makes no chat grant
api -X POST -d '{"all":true}' $U/v1/grants/revoke >/dev/null
api -X POST -d '{"cache_minutes":15}' $U/v1/settings >/dev/null
bon >/dev/null; restart
( MC $TA 'echo old-app' > "$T/oa" 2>&1 ) & BG=$!; P=$(pend); ID=$(echo "$P" | pid_of)
echo "$P" | grep -q '"grant_hours": 0' && ok "under bypass the request offers no chat grant" || bad "grant offered under bypass ($P)"
R=$(answer "$ID" approve ',"password":"testpw"'); wait $BG
grep -q old-app "$T/oa" && ! echo "$R" | grep -q chat_grant && api $U/v1/grants | grep -q '"grants": \[\]' && ok "old app's answer under bypass leaves no grant behind" || bad "grant under bypass ($R)"
[ "$(api $U/v1/info | J 'd["cache"]["expires_in"]')" = -1 ] && ok "password from an approval under bypass is held while bypass is on" || bad "expiry under bypass ($(api $U/v1/info))"
api -X POST -d '{"cache_minutes":5}' $U/v1/settings >/dev/null
[ "$(api $U/v1/info | J 'd["cache"]["expires_in"]')" = -1 ] && ok "changing the approval window during bypass keeps the password" || bad "window during bypass"
boff
[ "$(api $U/v1/info | J '0 < d["cache"]["expires_in"] <= 300')" = True ] && ok "after bypass off the normal window applies" || bad "window after off"
# one phone's wrong (old) password must not cancel the other's good one
( B run -- 'true' >/dev/null 2>&1 ) & BG=$!; ID=$(pend | pid_of)
api2 -X POST -d "{\"id\":\"$ID\",\"action\":\"approve\",\"password\":\"stale\"}" $U/v1/answer | grep -q wrong_password && \
  [ "$(api $U/v1/info | J 'd["cache"]["cached"]')" = True ] && ok "a different wrong password keeps the held one" || bad "wrong password dropped the cache"
echo newpw > "$T/pw"                                    # the computer's password changed
api2 -X POST -d "{\"id\":\"$ID\",\"action\":\"approve\",\"password\":\"testpw\"}" $U/v1/answer | grep -q wrong_password && \
  [ "$(api $U/v1/info | J 'd["cache"]["cached"]')" = False ] && ok "the held password, once refused, is dropped" || bad "stale held password kept"
echo testpw > "$T/pw"; answer "$ID" deny >/dev/null; wait $BG
# first answer wins even before the waiting request has picked it up (no threads racing: called directly)
cat > "$T/race.py" <<'EOF'
import importlib.util, sys, time
s = importlib.util.spec_from_file_location("b", sys.argv[1]); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
b = m.Broker()
b._pw, b._pw_expires, b._pw_phones = bytearray(b"x"), float("inf"), frozenset({"p1", "p2"})
b.pending["r"] = {"id": "r", "cmd": "true", "cwd": "/", "action": "run", "answer": None, "chat": None,
                  "chat_label": None, "requested_at": time.time(), "expires_at": time.time() + 60}
a = b.answer("r", "approve", "", phone="p1")
d = b.answer("r", "deny", "", phone="p2")
print(a.get("ok"), d.get("error"), b.pending["r"]["answer"], b.pending_view("p2"))
EOF
R=$(cd /tmp && MCPGW_HOME="$T/home4" python3 -I "$T/race.py" "$REPO/gateway/sudo_broker.py")
[ "$R" = "True expired cached []" ] && ok "a late deny cannot undo an approve (and the other phone no longer sees it)" || bad "race ($R)"
# two phones pairing at the same moment both stay paired
curl -s -X POST -d '{"password":"testpw","phone":"SM-A"}' $U/v1/pair > "$T/a1" & A1=$!
curl -s -X POST -d '{"password":"testpw","phone":"SM-X"}' $U/v1/pair > "$T/a2" & A2=$!
wait $A1 $A2; c=0
for f in a1 a2; do k=$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1])).get("token",""))' "$T/$f")
  [ -n "$k" ] && [ "$(curl -s -o /dev/null -w %{http_code} -H "Authorization: Bearer $k" $U/v1/info)" = 200 ] && c=$((c+1)); done
[ $c = 2 ] && ok "two phones pairing at once: both stay paired" || bad "pair race ($c of 2)"
grep -q -e testpw -e newpw "$STATEF" "$T/home/logs/sudo.jsonl" "$T/serve.log" && bad "password leaked (two phones)" || ok "two phones: no password in any file"
# ---- self-update brings both files (the fake systemctl keeps it away from the real service)
printf '#!/bin/sh\necho "$@" >> "%s"\n' "$T/systemctl.log" > "$T/bin/systemctl"; chmod 755 "$T/bin/systemctl"
git init -q --bare -b main "$T/origin.git"; git clone -q "$T/origin.git" "$T/clone" 2>/dev/null
mkdir -p "$T/clone/gateway" "$T/lib"; cp "$REPO/gateway/sudo_broker.py" "$REPO/gateway/sudo_mcp.py" "$T/clone/gateway/"
git -C "$T/clone" add gateway; git -C "$T/clone" -c user.name=t -c user.email=t@t commit -q -m t; git -C "$T/clone" push -q origin HEAD:main
cp "$REPO/gateway/sudo_broker.py" "$T/lib/"; echo '# old' >> "$T/lib/sudo_broker.py"; echo '# old' > "$T/lib/sudo_mcp.py"
su_(){ MCPGW_SUDO_REPO="$T/clone" python3 -I "$T/lib/sudo_broker.py" self-update main; }
R=$(su_ 2>&1)
cmp -s "$T/lib/sudo_broker.py" "$REPO/gateway/sudo_broker.py" && cmp -s "$T/lib/sudo_mcp.py" "$REPO/gateway/sudo_mcp.py" && grep -q 'restart mcp-gateway-sudo' "$T/systemctl.log" && ok "self-update replaces the broker and the sudo tool, then restarts" || bad "self-update ($R)"
R=$(su_ 2>&1)
[ "$R" = "already up to date" ] && [ "$(wc -l < "$T/systemctl.log")" = 1 ] && ok "self-update again: nothing to do, no restart" || bad "self-update twice ($R)"
cp "$REPO/gateway/crash_login.py" "$T/clone/gateway/"; git -C "$T/clone" add gateway
git -C "$T/clone" -c user.name=t -c user.email=t@t commit -q -m crash; git -C "$T/clone" push -q origin HEAD:main
R=$(su_ 2>&1)
cmp -s "$T/lib/crash_login.py" "$REPO/gateway/crash_login.py" && ok "self-update brings crash_login.py once the branch has it (a branch without it is fine)" || bad "self-update crash_login.py ($R)"
echo 'def (' > "$T/clone/gateway/sudo_mcp.py"; echo '# newer' >> "$T/clone/gateway/sudo_broker.py"
git -C "$T/clone" -c user.name=t -c user.email=t@t commit -q -am broken; git -C "$T/clone" push -q origin HEAD:main
su_ >/dev/null 2>&1; rc=$?
[ $rc != 0 ] && cmp -s "$T/lib/sudo_broker.py" "$REPO/gateway/sudo_broker.py" && ok "self-update with a broken file on the branch changes neither" || bad "broken self-update (rc=$rc)"
# with no name, self-update follows the newest release tag, never a branch (audit D9). main is broken at this point.
G(){ git -C "$T/clone" -c user.name=t -c user.email=t@t "$@"; }
su0(){ MCPGW_SUDO_REPO="$T/clone" python3 -I "$T/lib/sudo_broker.py" self-update "$@"; }
R=$(su0 2>&1); rc=$?
[ $rc != 0 ] && echo "$R" | grep -q 'no release tag' && ok "self-update with no release tag: nothing changed, says to name a branch" || bad "no release tag (rc=$rc $R)"
G checkout -q HEAD~1
release(){ cp "$REPO/gateway/sudo_broker.py" "$REPO/gateway/sudo_mcp.py" "$T/clone/gateway/"; echo "# release $1" >> "$T/clone/gateway/sudo_broker.py"
  G commit -q -am "$1"; G tag $2 "$1"; G push -q origin "refs/tags/$1"; }
release v0.9.0 ""; release v0.10.0 "-a -m v0.10.0"; release v0.11.0-rc1 ""
R=$(su0 2>&1)
grep -qx '# release v0.10.0' "$T/lib/sudo_broker.py" && echo "$R" | grep -q 'v0.10.0' && ok "self-update takes the newest release tag (0.10 after 0.9, annotated, no pre-release)" || bad "newest release ($R)"
R=$(su0 2>&1)
echo "$R" | grep -qx 'already up to date' && ok "self-update on the newest release: nothing to do" || bad "release twice ($R)"
sed -i 's/^VERSION = "[0-9.]*"/VERSION = "9.0.0"/' "$T/lib/sudo_broker.py"; cp "$T/lib/sudo_broker.py" "$T/newer"
R=$(su0 2>&1); rc=$?
[ $rc != 0 ] && cmp -s "$T/lib/sudo_broker.py" "$T/newer" && echo "$R" | grep -q 'self-update v0.10.0' && ok "self-update never goes back to an older broker unless it is named" || bad "older release (rc=$rc $R)"
su0 v0.9.0 >/dev/null 2>&1
grep -qx '# release v0.9.0' "$T/lib/sudo_broker.py" && ok "self-update v0.9.0 installs the release it names, older or not" || bad "named release"
# ---- 9: the three settings together, on a fake clock through the real HTTP handler (in one process): the password is
# held for a whole bypass even when "remember my password" is shorter, and an expired password stays expired
cat > "$T/hold.py" <<'EOF'
import hashlib, importlib.util, json, sys, threading, urllib.request
from http.server import ThreadingHTTPServer
s = importlib.util.spec_from_file_location("b", sys.argv[1]); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
clock = [1_800_000_000.0]
m.now = lambda: clock[0]
def later(seconds): clock[0] += seconds
MIN, H = 60, 3600
m.save_conf({"phones": [{"name": "t", "token_sha256": hashlib.sha256(b"tok").hexdigest()}]})
m.BROKER = m.Broker()
srv = ThreadingHTTPServer(("127.0.0.1", 0), m.PhoneHandler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
def call(path, body=None):
    r = urllib.request.Request("http://127.0.0.1:%d%s" % (srv.server_port, path),
                               None if body is None else json.dumps(body).encode(), {"Authorization": "Bearer tok"})
    with urllib.request.urlopen(r, timeout=20) as f:
        return json.load(f)
def settings(**kw): return call("/v1/settings", kw)
def cache(): return call("/v1/info")["cache"]
def on(): return call("/v1/info")["bypass"]["on"]
def auto():
    with m.BROKER.lock:
        return m.BROKER._auto({"action": "run"})
def bypass_on():
    call("/v1/bypass", {"action": "arm"}); later(m.ARM_DELAY + 1)
    return call("/v1/bypass", {"action": "confirm", "password": "testpw"}).get("ok")
def say(good, name, got=""):
    print(("PASS " if good else "FAIL ") + name + ("" if good else " (%s)" % (got,)), flush=True)

# partial bypass with a SHORTER remember time than the bypass: it must not break halfway
settings(cache_minutes=15, bypass_hours=4)
say(bypass_on(), "hold: bypass 4 h on with remember 15 min")
later(16 * MIN)
say(auto() == "bypass" and cache()["expires_in"] == -1, "hold: after 16 min (past the 15 min) still runs without asking", cache())
settings(cache_minutes=15); settings(chat_grant_hours=0); later(3 * H)
say(auto() == "bypass" and cache()["cached"], "hold: after 3 h 16 min, settings saved again meanwhile: still held", cache())
later(43 * MIN)
say(auto() == "bypass", "hold: at 3 h 59 min still runs without asking", cache())
later(2 * MIN)
say(auto() is None and not on(), "hold: past 4 h: bypass is off and it asks again", on())
say(cache()["cached"] and 14 * MIN < cache()["expires_in"] <= 15 * MIN, "hold: then the password is held for one remember time (tap to approve)", cache())
later(16 * MIN)
say(not cache()["cached"], "hold: and after that it is forgotten", cache())

# remember until restart + 4 h: after the 4 h a tap approves, no password typing
settings(cache_minutes=0, bypass_hours=4); bypass_on(); later(4 * H + MIN)
say(auto() is None and cache()["cached"] and cache()["expires_in"] == -1,
    "partial (until restart + 4 h): asks again, password still held", cache())
later(30 * 24 * H)
say(cache()["cached"], "partial: still held 30 days later", cache())

# full bypass = until restart + no limit
settings(cache_minutes=0, bypass_hours="none"); bypass_on(); later(30 * 24 * H)
say(auto() == "bypass" and on(), "full (until restart + no limit): still runs without asking after 30 days", cache())
call("/v1/bypass", {"action": "off"})

# app 0.7.0 picking a longer time while bypass is on: store the length, then confirm -> a new period of that length
settings(bypass_hours=1); bypass_on(); later(30 * MIN); settings(bypass_hours=24); bypass_on()
say(call("/v1/info")["bypass"]["until"] == clock[0] + 24 * H, "a longer time picked while on starts a new period of that length",
    call("/v1/info")["bypass"])
call("/v1/bypass", {"action": "off"})

# a restart under bypass: the phone re-sends the password and it is held again for the rest of the period
settings(cache_minutes=15, bypass_hours=4); bypass_on()
m.BROKER = m.Broker()
say(on() and not cache()["cached"] and auto() is None, "restart under bypass: on, password gone", cache())
call("/v1/resupply", {"password": "testpw"}); later(2 * H)
say(auto() == "bypass" and cache()["expires_in"] == -1, "restart under bypass: re-sent password held past the 15 min", cache())
call("/v1/bypass", {"action": "off"}); call("/v1/forget", {})

# an expired password must not come back to life when the remember time is changed
settings(cache_minutes=15)
for minutes, label in ((60, "a longer time"), (0, "until restart")):
    call("/v1/resupply", {"password": "testpw"}); later(16 * MIN)   # nothing has asked the broker since
    settings(cache_minutes=minutes)
    say(not cache()["cached"], "expired password stays forgotten when the remember time changes to %s" % label, cache())
    call("/v1/forget", {}); settings(cache_minutes=15)
srv.shutdown()
EOF
while IFS= read -r line; do case "$line" in "PASS "*) ok "${line#PASS }";; *) bad "${line#FAIL }";; esac; done \
  < <(cd /tmp && MCPGW_HOME="$T/home5" python3 -I "$T/hold.py" "$REPO/gateway/sudo_broker.py" 2>&1)
grep -q testpw "$T/home5/sudo-broker.json" "$T/home5/logs/sudo.jsonl" && bad "password leaked (hold test)" || ok "hold test: no password in any file"

# 10: "log back in without asking" (broker 0.1.6), end to end: the real serve, the gateway tool over stdio, the phone's
# HTTP calls (docs/plans/safe-login.md 3.8). Fake loginctl/journal/helper; a real P-256 key made with openssl.
if command -v openssl >/dev/null; then
  printf '[{"Name":"gdm","Type":"wayland","Class":"greeter","State":"active","Seat":"seat0"}]' > "$T/sessions.json"
  NOW=$(date +%s)
  printf '{"MESSAGE":"org.gnome.Shell@wayland.service: Main process exited, code=dumped, status=5/TRAP","SYSLOG_IDENTIFIER":"systemd","_EXE":"/usr/lib/systemd/systemd","__REALTIME_TIMESTAMP":"%s000000"}\n' $((NOW-60)) > "$T/journal.json"
  printf '#!/usr/bin/env bash\nIFS= read -r pw\necho "relogin pwlen=${#pw}" >> "%s/relogin.log"\n' "$T" > "$T/bin/fake-relogin"
  chmod +x "$T/bin/fake-relogin"
  restart MCPGW_SUDO_TEST_SESSIONS="$T/sessions.json" MCPGW_SUDO_TEST_JOURNAL="$T/journal.json" \
    MCPGW_SUDO_TEST_RELOGIN_HELPER="$T/bin/fake-relogin" MCPGW_SUDO_TEST_CRASH_SETTLE=0 MCPGW_SUDO_TEST_CRASH_POLL=0.3 \
    MCPGW_SUDO_TEST_BOOT_ID=boot-e2e-1 MCPGW_SUDO_TEST_BOOT_TIME=$((NOW-3600)) MCPGW_SUDO_TEST_CRASH_AGENT_WAIT=20 \
    MCPGW_SUDO_TEST_LOGIN_BACKEND="$T/no-backend"
  B features crash_login on >/dev/null
  openssl ecparam -genkey -name prime256v1 -noout -out "$T/k.pem" 2>/dev/null
  PUB=$(openssl pkey -in "$T/k.pem" -pubout -outform DER 2>/dev/null | base64 -w0)
  api -X POST -d "{\"public_key\":\"$PUB\",\"password\":\"testpw\"}" $U/v1/crash-login/key | grep -q '"ok": true' && ok "e2e: phone key registered" || bad "e2e key"
  for i in $(seq 1 30); do api "$U/v1/pending?wait=0" | grep -q crash-login && break; sleep 0.3; done
  api "$U/v1/pending?wait=0" | grep -q '"asked_by": null' && ok "e2e: the crash watch asks the phone by itself (no agent)" || bad "e2e crash watch"
  MC $TA "" log_back_in_after_crash > "$T/lb1" 2>&1
  grep -q "needs_tap" "$T/lb1" && [ ! -f "$T/relogin.log" ] && ok "e2e: timer off, the agent's ask needs his tap" || bad "e2e off ($(cat $T/lb1))"
  api "$U/v1/pending?wait=0" | grep -q '"asked_by": "test-chat #aa"' && ok "e2e: the phone sees who asked" || bad "e2e asked_by"
  R=$(api -X POST -d '{"action":"on","minutes":60,"password":"testpw"}' $U/v1/crash-login/bypass)
  echo "$R" | grep -q '"ok": true' && ok "e2e: timer on with the password" || bad "e2e on ($R)"
  ( MC $TA "" log_back_in_after_crash > "$T/lb2" 2>&1 ) & BG=$!
  FN=""
  for i in $(seq 1 40); do
    FN=$(api "$U/v1/pending?wait=0" | python3 -I -c 'import json,sys;r=[x for x in json.load(sys.stdin)["requests"] if x.get("fill_nonce")];print(r[0]["id"]+" "+r[0]["fill_nonce"] if r else "")')
    [ -n "$FN" ] && break; sleep 0.3
  done
  RID=${FN%% *}; FNC=${FN#* }
  R=$(api -X POST -d "{\"id\":\"$RID\",\"fill_nonce\":\"$FNC\",\"password\":\"testpw\"}" $U/v1/crash-login/fill); wait $BG
  echo "$R" | grep -q '"ok": true' && grep -q "logged back in" "$T/lb2" && grep -q "relogin pwlen=6" "$T/relogin.log" && ok "e2e: timer on, the agent's ask logs in after the phone's no-fingerprint fill" || bad "e2e fill ($R / $(cat $T/lb2))"
  R=$(api -X POST -d "{\"id\":\"$RID\",\"fill_nonce\":\"$FNC\",\"password\":\"testpw\"}" $U/v1/crash-login/fill)
  echo "$R" | grep -qE 'not_found|already_answered' && [ "$(wc -l < "$T/relogin.log")" = 1 ] && ok "e2e: a replayed fill is refused" || bad "e2e replay ($R)"
  MC $TA "" log_back_in_after_crash > "$T/lb3" 2>&1
  grep -q "no_crash" "$T/lb3" && [ "$(wc -l < "$T/relogin.log")" = 1 ] && ok "e2e: the same crash never logs in twice" || bad "e2e twice ($(cat $T/lb3))"
  api "$U/v1/log?limit=10" | grep -q '"how": "phone-fill"' && ok "e2e: logged as phone-fill" || bad "e2e log"
  grep -q testpw "$T/home/sudo-broker.json" "$T/home/logs/sudo.jsonl" "$T/serve.log" "$T/lb1" "$T/lb2" "$T/lb3" && bad "e2e: password leaked" || ok "e2e: no password in any file"
else
  bad "openssl missing: e2e of log back in without asking not run"
fi
kill $SP 2>/dev/null; wait $SP 2>/dev/null
[ "$fails" = 0 ] && rm -rf -- "$T" || { echo "kept $T"; cat "$T/serve.log"; }
echo "fails=$fails"; exit $fails
