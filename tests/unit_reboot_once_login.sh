#!/usr/bin/env bash
# Tests for the one-time auto-login keyring path, with no root and no reboot:
#  1. pam_mcpgw_autologin.so through libpam (pam_start_confdir, a private PAM config dir)
#  2. mcpgw-wait-keyring (no-TPM fallback) with a fake keyring state
#  3. mcpgw-keyring-gate wrap / unwrap of autostart entries
#  4. mcpgw-reboot-once seals nothing without a TPM (dry run needs root: skipped unless root)
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
D="$REPO/scripts/linux/reboot-once"
T="$(mktemp -d /tmp/mcpgw-login-test.XXXXXX)"
fails=0
ok(){ echo "PASS $1"; }
bad(){ echo "FAIL $1"; fails=$((fails+1)); }

# ---- 1. PAM module --------------------------------------------------------------------------
gcc -O2 -Wall -Wextra -Werror -fPIC -shared -o "$T/pam_mcpgw_autologin.so" "$D/pam_mcpgw_autologin.c" -lpam \
  && ok "module builds with -Werror" || bad "module build"
cat > "$T/harness.c" <<'EOF'
#define _GNU_SOURCE
#include <security/pam_appl.h>
#include <stdio.h>
#include <string.h>
static int conv(int n, const struct pam_message **m, struct pam_response **r, void *d) { (void)n;(void)m;(void)r;(void)d; return PAM_CONV_ERR; }
int main(int argc, char **argv) {
    pam_handle_t *h; struct pam_conv c = { conv, NULL }; const void *tok = NULL;
    if (pam_start_confdir("mcpgwtest", argv[1], &c, argv[2], &h) != PAM_SUCCESS) { puts("START_FAIL"); return 2; }
    int rc = pam_authenticate(h, 0);
    pam_get_item(h, PAM_AUTHTOK, &tok);
    printf("rc=%s tok=%s\n", rc == PAM_SUCCESS ? "ok" : pam_strerror(h, rc), tok ? (const char *)tok : "(none)");
    pam_end(h, rc); (void)argc; return 0;
}
EOF
gcc -o "$T/harness" "$T/harness.c" -lpam || bad "harness build"
ME="$(id -un)"; UID_="$(id -u)"
mkdir -p "$T/conf"; echo "$ME" > "$T/user"
printf '#!/bin/sh\ncat "$1"\n' > "$T/dec"; chmod +x "$T/dec"
cat > "$T/conf/mcpgwtest" <<EOF
auth optional $T/pam_mcpgw_autologin.so flag=$T/flag cred=$T/cred user_file=$T/user owner_uid=$UID_ decrypt_cmd=$T/dec
auth optional pam_exec.so expose_authtok quiet $T/catpw
auth required pam_permit.so
EOF
# libpam hides PAM_AUTHTOK from applications, so a second module (like pam_gnome_keyring would) reads it
printf '#!/bin/sh\ntr -d "\\000" > "%s/got"\n' "$T" > "$T/catpw"; chmod +x "$T/catpw"
run(){ rm -f "$T/got";  "$T/harness" "$ME" "$T/conf"; }
mkcred(){ umask 077; printf 'sekrit-%s\n' "$1" > "$T/cred"; chmod 600 "$T/cred"; }

rm -f "$T/flag"; mkcred a
run | grep -q "rc=ok tok=(none)" && [ -f "$T/cred" ] && ok "no flag file: does nothing, login ok, credential kept" || bad "no flag ($(run))"
touch "$T/flag"
R=$(run); echo "$R" | grep -q "rc=ok" && [ "$(cat $T/got 2>/dev/null)" = sekrit-a ] && ok "flag + credential: password handed to the next module" || bad "authtok ($R)"
[ ! -e "$T/cred" ] && ok "credential deleted after one use" || bad "cred not deleted"
run | grep -q "rc=ok tok=(none)" && ok "second login: nothing left to give" || bad "second use"
mkcred b; chmod 640 "$T/cred"
run | grep -q "rc=ok tok=(none)" && [ ! -e "$T/cred" ] && ok "group-readable credential refused and deleted" || bad "mode check"
mkcred c; touch -d '-31 minutes' "$T/cred"
run | grep -q "rc=ok tok=(none)" && [ ! -e "$T/cred" ] && ok "credential older than 30 min refused and deleted" || bad "age check"
mkcred d; echo someone-else > "$T/user"
run | grep -q "rc=ok tok=(none)" && [ -f "$T/cred" ] && ok "other user: ignored" || bad "user check"
echo "$ME" > "$T/user"
printf '#!/bin/sh\nexit 3\n' > "$T/dec"
R=$(run); echo "$R" | grep -q "rc=ok tok=(none)" && [ ! -e "$T/cred" ] && ok "decrypt fails (no TPM / wrong chip): login still ok, credential deleted" || bad "decrypt fail ($R)"
rm -f "$T/cred"; ln -s /etc/hostname "$T/cred"
run | grep -q "rc=ok tok=(none)" && ok "symlink credential refused" || bad "symlink"
rm -f "$T/cred"

# ---- 2. mcpgw-wait-keyring --------------------------------------------------------------------
W="$D/mcpgw-wait-keyring"
echo 30 > "$T/up"
S=$(date +%s); MCPGW_WAIT_KEYRING_PROC_UPTIME="$T/up" MCPGW_KEYRING_LOCKED_CMD="echo false" "$W" echo started > "$T/w1"
[ "$(cat $T/w1)" = started ] && [ $(( $(date +%s) - S )) -le 1 ] && ok "unlocked keyring: app starts at once" || bad "wait unlocked"
echo 0 > "$T/n"
LC='n=$(cat '"$T"'/n); echo $((n+1)) > '"$T"'/n; [ $n -lt 3 ] && echo true || echo false'
S=$(date +%s); MCPGW_WAIT_KEYRING_PROC_UPTIME="$T/up" MCPGW_KEYRING_LOCKED_CMD="$LC" "$W" echo started > "$T/w2"
E=$(( $(date +%s) - S )); [ "$(cat $T/w2)" = started ] && [ "$E" -ge 2 ] && [ "$E" -le 5 ] && ok "locked then unlocked: app waits, then starts (${E}s)" || bad "wait then start ($E s)"
S=$(date +%s); MCPGW_WAIT_KEYRING_MAX=2 MCPGW_WAIT_KEYRING_PROC_UPTIME="$T/up" MCPGW_KEYRING_LOCKED_CMD="echo true" "$W" echo started > "$T/w3"
E=$(( $(date +%s) - S )); [ "$(cat $T/w3)" = started ] && [ "$E" -le 4 ] && ok "never unlocked: app starts after the limit" || bad "limit ($E s)"
echo 9999 > "$T/up"
S=$(date +%s); MCPGW_WAIT_KEYRING_PROC_UPTIME="$T/up" MCPGW_KEYRING_LOCKED_CMD="echo true" "$W" echo started > "$T/w4"
[ $(( $(date +%s) - S )) -le 1 ] && ok "long after boot: no waiting (locked by hand later)" || bad "uptime gate"
MCPGW_WAIT_KEYRING_PROC_UPTIME="$T/up" MCPGW_KEYRING_LOCKED_CMD="echo unknown" "$W" printf '%s|' "a b" c > "$T/w5"
[ "$(cat $T/w5)" = "a b|c|" ] && ok "arguments passed through unchanged" || bad "args ($(cat $T/w5))"

# ---- 3. mcpgw-keyring-gate --------------------------------------------------------------------
G="$D/mcpgw-keyring-gate"; mkdir -p "$T/auto" "$T/sys"
printf '[Desktop Entry]\nName=App\nExec=/usr/bin/app --flag %%U\nX-Other=1\n' > "$T/auto/app.desktop"
printf '[Desktop Entry]\nName=Sys\nExec=sysapp\n' > "$T/sys/sysapp.desktop"
cp "$T/auto/app.desktop" "$T/app.orig"
export MCPGW_AUTOSTART_DIR="$T/auto" MCPGW_SYS_AUTOSTART_DIR="$T/sys" MCPGW_WAIT_KEYRING=/opt/w/mcpgw-wait-keyring
python3 -I "$G" add app >/dev/null; grep -q '^Exec=/opt/w/mcpgw-wait-keyring /usr/bin/app --flag %U$' "$T/auto/app.desktop" && ok "gate wraps Exec" || bad "wrap"
python3 -I "$G" add app | grep -q already && [ "$(grep -c '^Exec=' $T/auto/app.desktop)" = 1 ] && ok "gate add twice changes nothing" || bad "double add"
python3 -I "$G" list | grep -qx app && ok "gate list shows it" || bad "list"
python3 -I "$G" remove app >/dev/null; cmp -s "$T/app.orig" "$T/auto/app.desktop" && ok "gate remove restores the file exactly" || bad "remove ($(diff $T/app.orig $T/auto/app.desktop))"
python3 -I "$G" add sysapp >/dev/null; grep -q '^Exec=/opt/w/mcpgw-wait-keyring sysapp$' "$T/auto/sysapp.desktop" && cmp -s <(printf '[Desktop Entry]\nName=Sys\nExec=sysapp\n') "$T/sys/sysapp.desktop" && ok "system entry copied to the user dir, system file untouched" || bad "sys entry"
python3 -I "$G" add ../etc/passwd 2>&1 | grep -q "bad name" && ok "gate refuses a path as a name" || bad "path name"
mkdir -p "$T/dsys" "$T/duser"; printf '[D-BUS Service]\nName=org.example.Svc\nExec=/usr/libexec/svc --x\n' > "$T/dsys/org.example.Svc.service"
export MCPGW_DBUS_SYS_DIR="$T/dsys" MCPGW_DBUS_USER_DIR="$T/duser"
python3 -I "$G" add-dbus org.example.Svc >/dev/null; grep -q '^Exec=/usr/bin/env MCPGW_WAIT_KEYRING_MAX=100 /opt/w/mcpgw-wait-keyring /usr/libexec/svc --x$' "$T/duser/org.example.Svc.service" && grep -q '^Name=org.example.Svc$' "$T/duser/org.example.Svc.service" && ok "gate add-dbus writes a waiting user copy" || bad "add-dbus"
python3 -I "$G" list | grep -qx dbus:org.example.Svc && ok "gate list shows the D-Bus copy" || bad "list dbus"
printf 'mine\n' > "$T/duser/org.other.service"; printf '[D-BUS Service]\nName=org.other\nExec=o\n' > "$T/dsys/org.other.service"
python3 -I "$G" add-dbus org.other | grep -q "left alone" && [ "$(cat $T/duser/org.other.service)" = mine ] && ok "gate never overwrites a user copy it didn't write" || bad "dbus overwrite"
python3 -I "$G" remove-dbus org.other >/dev/null; [ -f "$T/duser/org.other.service" ] && ok "gate remove-dbus leaves other copies" || bad "dbus remove other"
python3 -I "$G" remove-dbus org.example.Svc >/dev/null; [ ! -e "$T/duser/org.example.Svc.service" ] && ok "gate remove-dbus deletes its copy" || bad "remove-dbus"
unset MCPGW_DBUS_SYS_DIR MCPGW_DBUS_USER_DIR
unset MCPGW_AUTOSTART_DIR MCPGW_SYS_AUTOSTART_DIR MCPGW_WAIT_KEYRING

# ---- 4. helper shell checks ---------------------------------------------------------------------
bash -n "$D/mcpgw-reboot-once" && bash -n "$D/mcpgw-autologin-reset" && bash -n "$W" && ok "helpers parse" || bad "bash -n"
grep -q 'has-tpm2' "$D/mcpgw-reboot-once" && grep -q 'MCPGW_REBOOT_ONCE_NO_TPM' "$D/mcpgw-reboot-once" && ok "helper checks for a TPM before sealing" || bad "tpm check"
grep -q 'autologin-once.cred' "$D/mcpgw-autologin-reset" && ok "reset deletes the credential" || bad "reset cred"
grep -rq 'sekrit' "$T/conf" && bad "password text in PAM config" || ok "no password text in any config"

[ "$fails" = 0 ] && rm -rf -- "$T" || echo "kept $T"
echo "fails=$fails"; exit $fails
