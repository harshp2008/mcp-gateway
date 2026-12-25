#!/bin/bash
# Opt-in "reboot and log in once" for GNOME/GDM (Linux adapter). Run as root:
#   sudo scripts/linux/reboot-once/install.sh USER        install (USER = the account to log in once)
#   sudo scripts/linux/reboot-once/install.sh --remove    undo everything it installed
#   scripts/linux/reboot-once/install.sh --detect         is this computer supported, at which level (no root)
# What it installs:
#   root   /usr/local/sbin/mcpgw-reboot-once     turns GDM auto-login on for ONE boot, then reboots
#          /usr/local/sbin/mcpgw-relogin-once    after a crash: auto-login for ONE log-in, restarts only the login screen
#          /usr/local/sbin/mcpgw-login-backend   the one interface (detect, status, enable-once, reset, uninstall, guard)
#          /usr/local/lib/mcpgw/reboot-once/     a copy of these files, so `mcpgw-login-backend uninstall` can undo
#          /usr/local/sbin/mcpgw-autologin-reset puts /etc/gdm3/custom.conf back once that user's session started
#          /etc/systemd/system/mcpgw-autologin-reset.service  runs the reset at boot, only when the one-time flag exists
#          /etc/mcpgw/autologin-user             the user name (root-owned; the helper never takes it from its caller)
#          <PAM module folder>/pam_mcpgw_autologin.so   built here from pam_mcpgw_autologin.c (needs gcc and
#                                                libpam0g-dev), and one line in /etc/pam.d/gdm-autologin right before
#                                                pam_gnome_keyring.so: the keyring unlocks at the one auto-login
#   USER   ~/.local/bin/mcpgw-wait-keyring, ~/.local/bin/mcpgw-keyring-gate  (no-TPM fallback: apps wait for the keyring)
#          ~/.local/share/dbus-1/services/org.gnome.OnlineAccounts.service    (the same wait for GNOME Online Accounts)
# The gateway's sudo broker calls only /usr/local/sbin/mcpgw-reboot-once (action "reboot-once"), after the owner
# approves it on the phone, or at once while bypass is on (docs/SUDO.md), and mcpgw-relogin-once after a signed
# crash log-in answer (docs/plans/safe-login.md). Both refuse to run through plain sudo_run (docs/REBOOT.md). A normal boot or a reboot from the desktop
# still shows the login screen: auto-login is on only while the flag file exists.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

STATE=/var/lib/mcpgw
PAM=/etc/pam.d/gdm-autologin
MARK="# mcp-gateway one-time auto-login:"
DBUS_WAIT=org.gnome.OnlineAccounts

home_of() { getent passwd "$1" | cut -d: -f6; }
# as_user USER CMD...: everything inside the user's home is done as that user, never as root.
as_user() { local u="$1"; shift; runuser -u "$u" -- env HOME="$(home_of "$u")" "$@"; }
pam_dir() { local p; p="$(find /usr/lib /lib -name pam_permit.so -print -quit 2>/dev/null)"; [ -n "$p" ] && dirname "$p"; }

install_pam() {
    local dir tmp ok=1
    if [ ! -f "$PAM" ] || ! grep -Eq '^-?auth[[:space:]].*pam_gnome_keyring\.so' "$PAM"; then
        echo "note: no pam_gnome_keyring line in $PAM: the keyring unlock at login is not installed" >&2; return 0
    fi
    dir="$(pam_dir)" || { echo "note: no PAM module folder found: the keyring unlock at login is not installed" >&2; return 0; }
    tmp="$(mktemp -d /tmp/w11c-sandbox.XXXXXX)"
    if command -v gcc >/dev/null 2>&1 && gcc -O2 -fPIC -shared -o "$tmp/pam_mcpgw_autologin.so" \
            "$HERE/pam_mcpgw_autologin.c" -lpam 2>"$tmp/gcc.log"; then
        install -m 644 -o root -g root "$tmp/pam_mcpgw_autologin.so" "$dir/pam_mcpgw_autologin.so"
    else
        ok=0
    fi
    rm -f "$tmp/pam_mcpgw_autologin.so" "$tmp/gcc.log"; rmdir "$tmp"
    if [ "$ok" = 0 ]; then
        echo "note: could not build the login module; the keyring unlock at login is NOT installed." >&2
        echo "      sudo apt install gcc libpam0g-dev    then run this install again" >&2
        return 0
    fi
    if ! grep -q '^[^#]*pam_mcpgw_autologin\.so' "$PAM"; then
        [ -f "$STATE/gdm-autologin.orig" ] || cp -a "$PAM" "$STATE/gdm-autologin.orig"
        awk -v mark="$MARK hands the TPM-sealed password to gnome-keyring" '
            !done && /^-?auth[[:space:]].*pam_gnome_keyring\.so/ { print mark; print "auth\toptional\tpam_mcpgw_autologin.so"; done = 1 }
            { print }' "$PAM" > "$STATE/gdm-autologin.new"
        install -m 644 -o root -g root "$STATE/gdm-autologin.new" "$PAM.mcpgw-tmp"
        mv -f "$PAM.mcpgw-tmp" "$PAM"
        rm -f "$STATE/gdm-autologin.new"
    fi
}

remove_pam() {
    local dir
    if [ -f "$PAM" ]; then
        sed -i -e "/^$MARK/d" -e '/^[^#]*pam_mcpgw_autologin\.so/d' "$PAM"
    fi
    dir="$(pam_dir)" || return 0
    if ! grep -rqs '^[^#]*pam_mcpgw_autologin\.so' /etc/pam.d; then rm -f "$dir/pam_mcpgw_autologin.so"; fi
}

install_user() {
    local u="$1" bin f
    bin="$(home_of "$u")/.local/bin"
    as_user "$u" mkdir -p "$bin"
    for f in mcpgw-wait-keyring mcpgw-keyring-gate; do
        as_user "$u" sh -c 'cat > "$1.new" && chmod 755 "$1.new" && mv -f "$1.new" "$1"' sh "$bin/$f" < "$HERE/$f"
    done
    as_user "$u" env MCPGW_WAIT_KEYRING="$bin/mcpgw-wait-keyring" "$bin/mcpgw-keyring-gate" add-dbus "$DBUS_WAIT" ||
        echo "note: $DBUS_WAIT is not set up to wait (no such D-Bus service here)" >&2
}

# Put back every autostart entry and D-Bus file the gate changed, THEN delete the two tools: an entry still wrapped
# would point at a program that is gone.
remove_user() {
    local u="$1" uh bin names n
    uh="$(home_of "$u")"; bin="$uh/.local/bin"
    gate() { as_user "$u" env MCPGW_WAIT_KEYRING="$bin/mcpgw-wait-keyring" python3 -I - "$@" < "$HERE/mcpgw-keyring-gate"; }
    names="$(gate list)"
    while IFS= read -r n; do
        case "$n" in
            "") ;;
            dbus:*) gate remove-dbus "${n#dbus:}" ;;
            *) gate remove "$n" ;;
        esac
    done <<< "$names"
    if [ -n "$(gate list)" ]; then
        echo "some entries are still wrapped (mcpgw-keyring-gate list); $bin/mcpgw-wait-keyring is kept" >&2
        return 1
    fi
    as_user "$u" rm -f -- "$bin/mcpgw-wait-keyring" "$bin/mcpgw-keyring-gate" "$bin/mcpgw-keyring-watch" \
        "$uh/.config/autostart/mcpgw-keyring-watch.desktop"
}

if [ "${1:-}" = "--detect" ]; then
    exec /usr/bin/python3 -I "$HERE/mcpgw-login-backend" status --mode "${2:-reboot}"
fi
if [ "$(id -u)" != 0 ]; then echo "run as root" >&2; exit 1; fi
if [ "${1:-}" = "--remove" ]; then
    rc=0
    U="${2:-$(head -n1 /etc/mcpgw/autologin-user 2>/dev/null || true)}"
    if [ -n "$U" ] && id "$U" >/dev/null 2>&1; then
        remove_user "$U" || rc=1
    else
        echo "note: no auto-login user recorded; nothing removed from a home folder (install.sh --remove USER)" >&2
    fi
    remove_pam
    systemctl disable mcpgw-autologin-reset.service 2>/dev/null || true
    rm -f /etc/systemd/system/mcpgw-autologin-reset.service /usr/local/sbin/mcpgw-reboot-once \
          /usr/local/sbin/mcpgw-autologin-reset /etc/mcpgw/reboot-once-dry /etc/mcpgw/reboot-once-no-tpm \
          /usr/local/sbin/mcpgw-relogin-once /usr/local/sbin/mcpgw-login-backend
    for f in /usr/local/lib/mcpgw/reboot-once/*; do [ -f "$f" ] && rm -f "$f"; done
    rmdir /usr/local/lib/mcpgw/reboot-once /usr/local/lib/mcpgw 2>/dev/null || true
    if [ -f "$STATE/autologin-once" ] && [ -f "$STATE/custom.conf.orig" ]; then
        cp -a "$STATE/custom.conf.orig" /etc/gdm3/custom.conf
    fi
    rm -f "$STATE/autologin-once" "$STATE/autologin-once.cred" "$STATE/custom.conf.orig" "$STATE/gdm-autologin.orig" \
          /run/mcpgw/autologin-used
    [ "$rc" = 0 ] && rm -f /etc/mcpgw/autologin-user
    rmdir /etc/mcpgw "$STATE" /run/mcpgw 2>/dev/null || true
    systemctl daemon-reload || true
    [ "$rc" = 0 ] && echo "removed" || echo "removed, except what is named above" >&2
    exit "$rc"
fi
U="${1:?usage: install.sh USER | --remove}"
id "$U" >/dev/null 2>&1 || { echo "no such user: $U" >&2; exit 1; }
[ -f /etc/gdm3/custom.conf ] || { echo "no /etc/gdm3/custom.conf: GDM only for now" >&2; exit 1; }
install -d -m 755 -o root -g root /etc/mcpgw "$STATE"
printf '%s\n' "$U" > /etc/mcpgw/autologin-user
chmod 644 /etc/mcpgw/autologin-user
install -m 755 -o root -g root "$HERE/mcpgw-reboot-once" /usr/local/sbin/mcpgw-reboot-once
install -m 755 -o root -g root "$HERE/mcpgw-autologin-reset" /usr/local/sbin/mcpgw-autologin-reset
install -m 755 -o root -g root "$HERE/mcpgw-relogin-once" /usr/local/sbin/mcpgw-relogin-once
install -m 755 -o root -g root "$HERE/mcpgw-login-backend" /usr/local/sbin/mcpgw-login-backend
install -d -m 755 -o root -g root /usr/local/lib/mcpgw/reboot-once
for f in "$HERE"/*; do       # files only (a checkout may hold __pycache__)
    [ -f "$f" ] && install -m 644 -o root -g root "$f" "/usr/local/lib/mcpgw/reboot-once/$(basename "$f")"
done
install -m 644 -o root -g root "$HERE/mcpgw-autologin-reset.service" /etc/systemd/system/mcpgw-autologin-reset.service
systemctl daemon-reload
systemctl enable mcpgw-autologin-reset.service
install_pam
install_user "$U"
echo "installed for $U"
echo "If an app still asks for the keyring right after the auto-login (no TPM): as $U,"
echo "  ~/.local/bin/mcpgw-keyring-gate add NAME    (NAME = its file in ~/.config/autostart or /etc/xdg/autostart)"
