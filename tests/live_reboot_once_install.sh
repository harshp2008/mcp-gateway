#!/usr/bin/env bash
# scripts/linux/reboot-once/install.sh and its --remove, in a throwaway Ubuntu 24.04 container (needs docker and the
# network for apt). Nothing on this computer is touched: the repo folder is mounted read-only and the container is
# removed at the end.
# Usage: tests/live_reboot_once_install.sh      (prints PASS/FAIL lines, exit 0 when all pass)
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
docker run --rm -i -v "$REPO/scripts/linux/reboot-once:/src:ro" ubuntu:24.04 bash -s <<'INNER'
set -u
fails=0; ok(){ echo "PASS $1"; }; bad(){ echo "FAIL $1"; fails=$((fails+1)); }
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null 2>&1 && apt-get install -y -qq gcc libc6-dev libpam0g-dev python3 pamtester >/dev/null 2>&1 ||
    { echo "FAIL apt-get in the container"; echo "fails=1"; exit 1; }

printf '#!/bin/sh\necho "$@" >> /tmp/systemctl.log\n' > /usr/local/bin/systemctl; chmod 755 /usr/local/bin/systemctl
useradd -m tester
mkdir -p /etc/gdm3 /usr/share/dbus-1/services
printf '[daemon]\n#  AutomaticLoginEnable = true\n' > /etc/gdm3/custom.conf
# Ubuntu 24.04's gdm-autologin
cat > /etc/pam.d/gdm-autologin <<'EOF'
#%PAM-1.0
auth    requisite       pam_nologin.so
auth	required	pam_succeed_if.so user != root quiet_success
auth	optional	pam_gdm.so
auth	optional	pam_gnome_keyring.so
auth    required        pam_permit.so
@include common-account
session optional        pam_gnome_keyring.so auto_start
@include common-password
EOF
printf '[D-BUS Service]\nName=org.gnome.OnlineAccounts\nExec=/usr/libexec/goa-daemon\n' > /usr/share/dbus-1/services/org.gnome.OnlineAccounts.service
runuser -u tester -- mkdir -p /home/tester/.config/autostart
printf '[Desktop Entry]\nType=Application\nName=X\nExec=xapp --bg\n' | runuser -u tester -- tee /home/tester/.config/autostart/x.desktop >/dev/null

snap(){ find /etc /usr/local /usr/lib/*/security /home /var/lib/mcpgw -type f ! -path '*/__pycache__/*' -exec sha256sum {} + 2>/dev/null | sort -k2; }
snap > /tmp/before
PAMDIR="$(dirname "$(find /usr/lib -name pam_permit.so -print -quit)")"
GD=/etc/pam.d/gdm-autologin
B=/home/tester/.local/bin
D=/home/tester/.local/share/dbus-1/services/org.gnome.OnlineAccounts.service

bash /src/install.sh tester >/tmp/install.log 2>&1 && ok "install runs" || bad "install ($(cat /tmp/install.log))"
[ -x /usr/local/sbin/mcpgw-reboot-once ] && [ -x /usr/local/sbin/mcpgw-autologin-reset ] && \
  [ -f /etc/systemd/system/mcpgw-autologin-reset.service ] && [ "$(cat /etc/mcpgw/autologin-user)" = tester ] && ok "helpers, service and user file installed" || bad "helpers"
grep -qx 'enable mcpgw-autologin-reset.service' /tmp/systemctl.log && ok "reset service enabled" || bad "service enable"
[ -f "$PAMDIR/pam_mcpgw_autologin.so" ] && ok "login module built from its .c and installed" || bad "module ($(cat /tmp/install.log))"
[ "$(grep -n -m1 'pam_mcpgw_autologin.so' $GD | cut -d: -f1)" = "$(( $(grep -n -m1 '^auth.*pam_gnome_keyring.so' $GD | cut -d: -f1) - 1 ))" ] && ok "gdm-autologin line is right before pam_gnome_keyring" || bad "pam line ($(cat $GD))"
[ -x $B/mcpgw-wait-keyring ] && [ -x $B/mcpgw-keyring-gate ] && [ "$(stat -c %U $B/mcpgw-wait-keyring)" = tester ] && ok "waiter and gate installed, owned by the user" || bad "user tools"
grep -q "^Exec=.*$B/mcpgw-wait-keyring /usr/libexec/goa-daemon" $D && [ "$(stat -c %U $D)" = tester ] && ok "GNOME Online Accounts waits for the keyring (user D-Bus file)" || bad "dbus wait"
bash /src/install.sh tester >/tmp/install2.log 2>&1 && [ "$(grep -c '^auth.*pam_mcpgw_autologin.so' $GD)" = 1 ] && ok "installing again adds nothing twice" || bad "idempotent ($(cat $GD))"
pamtester gdm-autologin tester authenticate >/tmp/pam.log 2>&1 && ok "gdm-autologin still authenticates with the module in the stack" || bad "pam auth ($(cat /tmp/pam.log))"
cp /etc/gdm3/custom.conf /tmp/custom.before
MCPGW_REBOOT_ONCE_DRY=1 /usr/local/sbin/mcpgw-reboot-once </dev/null >/tmp/dry.log 2>&1 && grep -q 'dry run: restored' /tmp/dry.log && cmp -s /etc/gdm3/custom.conf /tmp/custom.before && ok "helper dry run arms and restores custom.conf" || bad "dry run ($(cat /tmp/dry.log))"
runuser -u tester -- env HOME=/home/tester $B/mcpgw-keyring-gate add x >/dev/null && grep -q "^Exec=$B/mcpgw-wait-keyring xapp" /home/tester/.config/autostart/x.desktop && ok "an app wrapped after the install (for --remove to undo)" || bad "wrap"

bash /src/install.sh --remove >/tmp/remove.log 2>&1 && ok "remove runs" || bad "remove ($(cat /tmp/remove.log))"
snap > /tmp/after
diff /tmp/before /tmp/after > /tmp/diff && ok "after --remove every file is as before the install (PAM stack, autostart, D-Bus, homes)" || bad "left over: $(cat /tmp/diff)"
grep -qx 'disable mcpgw-autologin-reset.service' /tmp/systemctl.log && ok "reset service disabled" || bad "service disable"
pamtester gdm-autologin tester authenticate >/tmp/pam.log 2>&1 && ok "gdm-autologin authenticates after removal" || bad "pam after ($(cat /tmp/pam.log))"
bash /src/install.sh --remove >/tmp/remove2.log 2>&1 && ok "removing again is harmless" || bad "remove twice ($(cat /tmp/remove2.log))"

# a machine without a compiler: everything else is installed and it says what is missing
mv /usr/bin/gcc /usr/bin/gcc.off
bash /src/install.sh tester >/tmp/nogcc.log 2>&1 && grep -q 'apt install gcc libpam0g-dev' /tmp/nogcc.log && ! grep -q pam_mcpgw $GD && [ -x /usr/local/sbin/mcpgw-reboot-once ] && ok "no compiler: installs the rest, names the packages, leaves PAM alone" || bad "no gcc ($(cat /tmp/nogcc.log))"
bash /src/install.sh --remove >/dev/null 2>&1; mv /usr/bin/gcc.off /usr/bin/gcc
echo "fails=$fails"; exit $fails
INNER
