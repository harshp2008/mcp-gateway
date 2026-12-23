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
kill $SP 2>/dev/null; wait $SP 2>/dev/null
[ "$fails" = 0 ] && rm -rf -- "$T" || { echo "kept $T"; cat "$T/serve.log"; }
echo "fails=$fails"; exit $fails
