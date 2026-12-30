#!/usr/bin/env bash
# The SDDM, LightDM and greetd backends with Ubuntu 24.04's real packages (their PAM files, configs and LightDM's own
# config parser), the real sudo and a fake systemctl, in one throwaway container. Nothing on this computer is
# touched: the repo folder is mounted read-only and the container is removed at the end. A pass here is a container
# pass only: these backends stay "Experimental / not tested" until they run on real hardware.
# Usage: tests/live_login_screens.sh      (prints PASS/FAIL lines, exit 0 when all pass; needs docker and the network)
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
docker run --rm -i -v "$REPO/scripts/linux/reboot-once:/src:ro" ubuntu:24.04 bash -s <<'INNER'
set -u
fails=0; ok(){ echo "PASS $1"; }; bad(){ echo "FAIL $1"; fails=$((fails+1)); }
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null 2>&1 && apt-get install -y -qq --no-install-recommends gcc libc6-dev libpam0g-dev \
    python3 pamtester sudo sddm lightdm greetd libpam-kwallet5 libpam-gnome-keyring >/dev/null 2>&1 ||
    { echo "FAIL apt-get in the container"; echo "fails=1"; exit 1; }
echo "packages: $(dpkg-query -W -f '${Package} ${Version}\n' sddm lightdm greetd libpam-kwallet5 | tr '\n' ';')"

# fake systemctl, also in place of the real one the packages brought (the backend looks in /usr/bin first)
printf '#!/bin/sh\necho "$@" >> /tmp/systemctl.log\n' > /usr/local/bin/systemctl; chmod 755 /usr/local/bin/systemctl
[ -e /usr/bin/systemctl ] && cp /usr/local/bin/systemctl /usr/bin/systemctl
# loginctl: the auto-login user's session is up (for the reset script)
printf '#!/bin/sh\n[ "$1" = list-sessions ] && echo "3 1000 tester seat0 tty7 active no -"\nexit 0\n' > /usr/local/bin/loginctl
chmod 755 /usr/local/bin/loginctl
useradd -m -G sudo tester; echo 'tester:testpw' | chpasswd
mkdir -p /opt/fakebroker; printf 'import subprocess, sys
sys.exit(subprocess.run(sys.argv[2:], input=b"testpw\\n").returncode)
' > /opt/fakebroker/sudo_broker.py
fb(){ runuser -u tester -- python3 /opt/fakebroker/sudo_broker.py serve sudo -S -k -p "" -- "$@"; }
mkdir -p /usr/share/wayland-sessions /usr/share/xsessions
printf '[Desktop Entry]\nName=Plasma\nExec=startplasma-wayland\n' > /usr/share/wayland-sessions/plasma.desktop
snap(){ find /etc /usr/local /usr/lib/*/security /home /var/lib/mcpgw -type f ! -path '*/__pycache__/*' \
        ! -name .sudo_as_admin_successful -exec sha256sum {} + 2>/dev/null | sort -k2; }
PAMDIR="$(dirname "$(find /usr/lib -name pam_permit.so -print -quit)")"

case_dm() {   # case_dm DM UNIT CONF PAMFILE "install options" "armed line" "keyring"
    local dm="$1" unit="$2" conf="$3" pam="$4" opts="$5" line="$6" kr="$7" before
    : > /tmp/systemctl.log
    ln -sf "/usr/lib/systemd/system/$unit.service" /etc/systemd/system/display-manager.service
    snap > /tmp/before.$dm
    python3 -I /src/mcpgw-login-backend detect --mode reboot > /tmp/d.$dm.json
    grep -q "\"backend\": \"$dm\"" /tmp/d.$dm.json && grep -q '"supported": true' /tmp/d.$dm.json &&
        grep -q '"level": "experimental"' /tmp/d.$dm.json && grep -q "\"keyring\": \"$kr\"" /tmp/d.$dm.json &&
        ok "$dm: detected, supported, Experimental / not tested, keyring $kr" || bad "$dm detect ($(cat /tmp/d.$dm.json))"
    # Experimental needs an explicit yes: without a terminal and without --experimental-ok nothing is installed
    bash /src/install.sh tester $opts </dev/null >/tmp/i0.$dm.log 2>&1; rc=$?
    snap > /tmp/mid.$dm
    [ $rc = 3 ] && grep -q 'WARNING: Experimental' /tmp/i0.$dm.log && diff -q /tmp/before.$dm /tmp/mid.$dm >/dev/null &&
        ok "$dm: install without a yes refuses and leaves every file as it was" || bad "$dm no-yes ($rc $(cat /tmp/i0.$dm.log); $(diff /tmp/before.$dm /tmp/mid.$dm))"
    echo yes | script -qec "bash /src/install.sh tester $opts" /dev/null >/tmp/i1.$dm.log 2>&1
    grep -q "installed for tester" /tmp/i1.$dm.log && ok "$dm: install after typing yes at the prompt" || bad "$dm yes ($(cat /tmp/i1.$dm.log))"
    bash /src/install.sh --remove >/dev/null 2>&1
    bash /src/install.sh tester $opts --experimental-ok >/tmp/i.$dm.log 2>&1 && grep -q "installed for tester" /tmp/i.$dm.log &&
        ok "$dm: install with --experimental-ok" || bad "$dm install ($(cat /tmp/i.$dm.log))"
    if [ -n "$pam" ]; then
        a="$(grep -n -m1 '^auth.*pam_mcpgw_autologin.so' "$pam" | cut -d: -f1)"
        k="$(grep -En -m1 '^-?auth.*pam_(gnome_keyring|kwallet5)' "$pam" | cut -d: -f1)"
        [ -f "$PAMDIR/pam_mcpgw_autologin.so" ] && [ -n "$a" ] && [ -n "$k" ] && [ "$a" -lt "$k" ] &&
            ok "$dm: module built; our auth line comes right before the keyring's auth line" || bad "$dm pam order ($(cat "$pam"))"
        for m in $(grep -E '^-?(auth|session)' "$(dirname "$pam")/$dm" | grep -Eo 'pam_(gnome_keyring|kwallet5)\.so' | sort -u); do
            grep -Eq "^-?auth.*$m" "$pam" && grep -Eq "^-?session.*$m auto_start" "$pam" &&
                ok "$dm: $m from the password log-in is in the auto-login file (auth and session)" || bad "$dm $m ($(cat "$pam"))"
        done
        pamtester "$(basename "$pam")" tester authenticate >/tmp/pt.$dm.log 2>&1 &&
            ok "$dm: $(basename "$pam") still authenticates with the added lines" || bad "$dm pamtester ($(cat /tmp/pt.$dm.log))"
    else
        grep -q 'no auto-login PAM step' /tmp/i.$dm.log && ok "$dm: says the keyring waits for the phone (no PAM step)" || bad "$dm pam note"
    fi
    grep -q "Experimental / not tested" /tmp/i.$dm.log && ok "$dm: install shows the support level" || bad "$dm level text"
    # the block, with the real sudo
    /usr/local/sbin/mcpgw-reboot-once </dev/null >/tmp/b1.$dm.log 2>&1; [ $? = 77 ] && ok "$dm: block: root shell refused" || bad "$dm block root ($(cat /tmp/b1.$dm.log))"
    fb /bin/bash -c /usr/local/sbin/mcpgw-relogin-once >/tmp/b2.$dm.log 2>&1; [ $? = 77 ] &&
        ok "$dm: block: plain sudo_run (bash -c) refused" || bad "$dm block sudo_run ($(cat /tmp/b2.$dm.log))"
    # dry run of the reboot path: arms with this login screen's file, prints it, puts it back
    before="$( [ -f "$conf" ] && sha256sum "$conf")"
    MCPGW_REBOOT_ONCE_DRY=1 /usr/local/sbin/mcpgw-reboot-once </dev/null >/tmp/dry.$dm.log 2>&1
    grep -qF "$line" /tmp/dry.$dm.log && grep -q 'dry run: restored' /tmp/dry.$dm.log &&
        [ "$( [ -f "$conf" ] && sha256sum "$conf")" = "$before" ] && ! grep -q reboot /tmp/systemctl.log &&
        ok "$dm: reboot-once dry run goes to the backend, arms and restores" || bad "$dm dry ($(cat /tmp/dry.$dm.log))"
    # the dedicated crash relogin through the real sudo
    : > /tmp/systemctl.log
    fb /usr/local/sbin/mcpgw-relogin-once >/tmp/rl.$dm.log 2>&1 && grep -qF "$line" "$conf" &&
        grep -qx "restart $unit" /tmp/systemctl.log && grep -qx 'start --no-block mcpgw-autologin-reset.service' /tmp/systemctl.log &&
        ! grep -q reboot /tmp/systemctl.log && ok "$dm: crash relogin through the real sudo arms it and restarts only $unit" ||
        bad "$dm relogin ($(cat /tmp/rl.$dm.log); $(cat /tmp/systemctl.log))"
    case "$dm" in
        lightdm) lightdm --show-config 2>/dev/null | grep -q 'autologin-user=tester' &&
                     ok "lightdm: its own parser sees autologin-user=tester" || bad "lightdm show-config ($(lightdm --show-config 2>&1))" ;;
        greetd) python3 -c 'import tomllib,sys; c=tomllib.load(open("/etc/greetd/config.toml","rb")); i=c["initial_session"]
assert i["user"]=="tester" and i["command"]=="/bin/sh" and c["default_session"]["user"]=="_greetd", c' &&
                     ok "greetd: armed config.toml parses as TOML with initial_session for tester" || bad "greetd toml ($(cat $conf))" ;;
        sddm) python3 -c 'import configparser; c=configparser.ConfigParser(); c.read("/etc/sddm.conf.d/zz-mcpgw-autologin.conf")
assert c["Autologin"]["User"]=="tester" and c["Autologin"]["Session"]=="plasma"' &&
                     ok "sddm: the one-time file parses with User=tester, Session=plasma" || bad "sddm ini" ;;
    esac
    # the reset at boot: the user's session is up, so the one-time setting goes
    timeout 60 /usr/local/sbin/mcpgw-autologin-reset >/tmp/rs.$dm.log 2>&1
    [ "$( [ -f "$conf" ] && sha256sum "$conf")" = "$before" ] && [ ! -f /var/lib/mcpgw/autologin-once ] && [ -f /run/mcpgw/autologin-used ] &&
        ok "$dm: the reset after the log-in turns it off" || bad "$dm reset ($(cat /tmp/rs.$dm.log); $(cat "$conf" 2>&1))"
    rm -f /run/mcpgw/autologin-used
    # removed while still armed: removal turns it off too
    fb /usr/local/sbin/mcpgw-relogin-once >/dev/null 2>&1
    /usr/local/sbin/mcpgw-login-backend uninstall >/tmp/rm.$dm.log 2>&1 && ok "$dm: uninstall runs (while armed)" || bad "$dm uninstall ($(cat /tmp/rm.$dm.log))"
    snap > /tmp/after.$dm
    diff /tmp/before.$dm /tmp/after.$dm > /tmp/diff.$dm && ok "$dm: after removal every file is as before (PAM, config, home)" ||
        bad "$dm left over: $(cat /tmp/diff.$dm)"
}

case_dm sddm sddm /etc/sddm.conf.d/zz-mcpgw-autologin.conf /etc/pam.d/sddm-autologin "" "User=tester" kwallet
case_dm lightdm lightdm /etc/lightdm/lightdm.conf.d/zz-mcpgw-autologin.conf /etc/pam.d/lightdm-autologin "" "autologin-user=tester" gnome-keyring
case_dm greetd greetd /etc/greetd/config.toml "" "" 'user = "tester"' gnome-keyring

# greetd: a relogin removes the runfile (greetd runs initial_session only when it is missing)
bash /src/install.sh tester --experimental-ok >/dev/null 2>&1; touch /run/greetd.run
fb /usr/local/sbin/mcpgw-relogin-once >/dev/null 2>&1; [ ! -f /run/greetd.run ] && ok "greetd: relogin removed /run/greetd.run" || bad "greetd runfile"
bash /src/install.sh --remove >/dev/null 2>&1
# an unknown login screen: not offered, says why, nothing installed
ln -sf /usr/lib/systemd/system/xdm.service /etc/systemd/system/display-manager.service
snap > /tmp/before.xdm
bash /src/install.sh tester --experimental-ok >/tmp/xdm.log 2>&1; rc=$?
snap > /tmp/after.xdm
[ $rc = 2 ] && grep -q 'Not supported here: no supported login screen found (xdm)' /tmp/xdm.log && diff -q /tmp/before.xdm /tmp/after.xdm >/dev/null &&
    ok "xdm: not supported, says why, nothing installed" || bad "xdm ($rc $(cat /tmp/xdm.log))"
echo "fails=$fails"; exit $fails
INNER
