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
if [ "$pw" != "testpw" ]; then echo "sudo: 1 incorrect password attempt" >&2; exit 1; fi
exec "$@"
EOF
chmod +x "$T/bin/sudo"
export PATH="$T/bin:$PATH" MCPGW_HOME="$T/home" MCPGW_SUDO_BIND=127.0.0.1 MCPGW_SUDO_PORT=18768 MCPGW_SUDO_TEST_OWNER_OK=1 MCPGW_SUDO_ARM_DELAY=2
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
for i in 1 2 3 4 5; do api -X POST -d '{"password":"guess'$i'"}' $U/v1/resupply >/dev/null; done
R=$(api -X POST -d '{"password":"testpw"}' $U/v1/resupply)
echo "$R" | grep -q '"locked"' && ok "resupply: 5 wrong guesses lock it, even the right one" || bad "resupply lockout ($R)"
api -X POST -d '{"password":"testpw"}' $U/v1/check | grep -q locked && ok "lockout shared with check" || bad "shared lockout"
api -X POST -d '{"action":"arm"}' $U/v1/bypass >/dev/null; sleep 2.2
api -X POST -d '{"action":"confirm","password":"testpw"}' $U/v1/bypass | grep -q locked && ok "bypass confirm refused while locked" || bad "bypass while locked"
grep -q -e testpw -e guess1 "$T/home/logs/sudo.jsonl" "$T/serve.log" "$T/home/sudo-broker.json" && bad "password leaked (audit)" || ok "audit: no password in any file"
kill $SP 2>/dev/null; wait $SP 2>/dev/null
[ "$fails" = 0 ] && rm -rf -- "$T" || { echo "kept $T"; cat "$T/serve.log"; }
echo "fails=$fails"; exit $fails
