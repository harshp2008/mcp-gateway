#!/bin/bash
# Opt-in "restart and log in once" and "log back in after a crash" (Linux adapter). Run as root:
#   sudo scripts/linux/reboot-once/install.sh USER [--session NAME] [--experimental-ok]
#                                                        install (USER = the account to log in once)
#   sudo scripts/linux/reboot-once/install.sh --remove   undo everything it installed
#   scripts/linux/reboot-once/install.sh --detect        is this computer supported, at which level (no root)
# Works with every login screen mcpgw-login-backend has a backend for: GDM (Tested on Ubuntu 24.04), SDDM, LightDM
# and greetd (built, Experimental / not tested). Anything not Tested needs an explicit yes (or --experimental-ok).
# --session NAME: the desktop session to start (SDDM, LightDM: a .desktop name such as plasma; greetd: the command,
# such as sway), for when the backend cannot tell by itself (`--detect` says so).
# What it installs:
#   root   /usr/local/sbin/mcpgw-reboot-once     turns auto-login on for ONE boot, then reboots
#          /usr/local/sbin/mcpgw-relogin-once    after a crash: auto-login for ONE log-in, restarts only the login screen
#          /usr/local/sbin/mcpgw-login-backend   the one interface (detect, status, enable-once, reset, uninstall, guard)
#          /usr/local/lib/mcpgw/reboot-once/     a copy of these files, so `mcpgw-login-backend uninstall` can undo
#          /usr/local/sbin/mcpgw-autologin-reset turns auto-login back off once that user's session started
#          /etc/systemd/system/mcpgw-autologin-reset.service  runs the reset at boot, only when the one-time flag exists
#          /etc/mcpgw/autologin-user             the user name (root-owned; the helper never takes it from its caller)
#          /etc/mcpgw/autologin-session          only with --session
#          <PAM module folder>/pam_mcpgw_autologin.so   built here from pam_mcpgw_autologin.c (needs gcc and
#                                                libpam0g-dev), and one line in the login screen's auto-login PAM file
#                                                (gdm-autologin, sddm-autologin or lightdm-autologin) right before the
#                                                keyring's module (pam_gnome_keyring or pam_kwallet5): the keyring
#                                                unlocks at the one auto-login. Keyring lines the password log-in has
#                                                and the auto-login file lacks are added too (Ubuntu's sddm-autologin
#                                                and lightdm-autologin have none). greetd has no such step.
#   USER   ~/.local/bin/mcpgw-wait-keyring, ~/.local/bin/mcpgw-keyring-gate  (no-TPM fallback: apps wait for the keyring)
#          ~/.local/share/dbus-1/services/org.gnome.OnlineAccounts.service    (the same wait for GNOME Online Accounts)
# The gateway's sudo broker calls only /usr/local/sbin/mcpgw-reboot-once (action "reboot-once"), after the owner
# approves it on the phone, or at once while bypass is on (docs/SUDO.md), and mcpgw-relogin-once after a signed
# crash log-in answer (docs/plans/safe-login.md). Both refuse to run through plain sudo_run (docs/REBOOT.md). A normal
# boot or a reboot from the desktop still shows the login screen: auto-login is on only while the flag file exists.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

STATE=/var/lib/mcpgw
PAM=""                    # the login screen's auto-login PAM file, from detection (empty: none, as with greetd)
PAM_PASSWORD=""           # its password log-in PAM file (where the keyring lines to copy come from)
PAM_FILES="/etc/pam.d/gdm-autologin /etc/pam.d/sddm-autologin /etc/pam.d/lightdm-autologin"
# Every line this installer adds to a PAM file comes right after one of these mark lines; --remove drops both.
MARK="# mcp-gateway one-time auto-login:"
KEYRING_AUTH='^-?auth[[:space:]].*(pam_gnome_keyring|pam_kwallet5?)\.so'
DBUS_WAIT=org.gnome.OnlineAccounts
BACKEND="$HERE/mcpgw-login-backend"

home_of() { getent passwd "$1" | cut -d: -f6; }
# as_user USER CMD...: everything inside the user's home is done as that user, never as root.
as_user() { local u="$1"; shift; runuser -u "$u" -- env HOME="$(home_of "$u")" "$@"; }
pam_dir() { local p; p="$(find /usr/lib /lib -name pam_permit.so -print -quit 2>/dev/null)"; [ -n "$p" ] && dirname "$p"; }
# field NAME: one value of the detection JSON in $DETECTED
field() {
    printf '%s' "$DETECTED" | /usr/bin/python3 -I -c '
import json, sys
v = json.load(sys.stdin).get(sys.argv[1])
print("" if v is None else v)' "$1"
}

# keyring_modules FILE TYPE: the keyring modules (pam_gnome_keyring.so, pam_kwallet5.so) on TYPE lines of FILE
keyring_modules() {
    grep -E "^-?$2[[:space:]]" "$1" 2>/dev/null | grep -Eo 'pam_(gnome_keyring|kwallet5?)\.so' | sort -u | tr '\n' ' ' || true
}

# add_pam_lines FILE AUTH_MODS SESSION_MODS: our module right before the keyring's first auth line (or after the
# last auth line when there is none), then an auth line for each module in AUTH_MODS and, at the end, a session line
# for each in SESSION_MODS. Those are the keyring lines the password log-in has and the auto-login lacks (Ubuntu's
# sddm-autologin and lightdm-autologin have none): without them the keyring never sees the password.
add_pam_lines() {
    awk -v mark="$MARK" -v re="$KEYRING_AUTH" -v am="$2" -v sm="$3" '
        function ours(   n, a, i) {
            print mark " hands the TPM-sealed password to the keyring"; print "auth\toptional\tpam_mcpgw_autologin.so"
            n = split(am, a, " "); for (i = 1; i <= n; i++) { print mark " the keyring gets the password"; print "-auth\toptional\t" a[i] }
        }
        { line[NR] = $0; if ($0 ~ /^-?auth[[:space:]]/) last = NR; if (!first && $0 ~ re) first = NR }
        END {
            if (!first && !last) ours()
            for (i = 1; i <= NR; i++) {
                if (i == first) ours()
                print line[i]
                if (!first && i == last) ours()
            }
            n = split(sm, s, " "); for (i = 1; i <= n; i++) { print mark " the keyring opens"; print "-session\toptional\t" s[i] " auto_start" }
        }' "$1"
}

# drop_pam_lines FILE: each mark line and the line after it, then any stray line naming our module
drop_pam_lines() {
    awk -v mark="$MARK" 'skip { skip = 0; next } index($0, mark) == 1 { skip = 1; next }
        !/^[^#]*pam_mcpgw_autologin\.so/ { print }' "$1"
}

install_pam() {
    local dir tmp ok=1 want have am="" sm="" m
    if [ -z "$PAM" ]; then
        echo "note: this login screen has no auto-login PAM step: after a restart the keyring waits for the phone" >&2
        return 0
    fi
    # the keyrings this login screen opens at a password log-in (its password PAM file), or else in the auto-login one
    want="$(keyring_modules "$PAM_PASSWORD" auth) $(keyring_modules "$PAM_PASSWORD" session) $(keyring_modules "$PAM" auth) $(keyring_modules "$PAM" session)"
    if [ ! -f "$PAM" ] || [ -z "${want// /}" ]; then
        echo "note: no keyring module (pam_gnome_keyring or pam_kwallet5) for this login screen: the keyring unlock" \
             "at login is not installed" >&2
        return 0
    fi
    for m in $(printf '%s\n' $want | sort -u); do
        have="$(keyring_modules "$PAM" auth)"; case " $have " in *" $m "*) ;; *) am="$am $m" ;; esac
        have="$(keyring_modules "$PAM" session)"; case " $have " in *" $m "*) ;; *) sm="$sm $m" ;; esac
    done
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
        [ -f "$STATE/$(basename "$PAM").orig" ] || cp -a "$PAM" "$STATE/$(basename "$PAM").orig"
        add_pam_lines "$PAM" "$am" "$sm" > "$STATE/pam.new"
        install -m 644 -o root -g root "$STATE/pam.new" "$PAM.mcpgw-tmp"
        mv -f "$PAM.mcpgw-tmp" "$PAM"
        rm -f "$STATE/pam.new"
    fi
}

remove_pam() {
    local dir f
    for f in $PAM_FILES; do
        [ -f "$f" ] && grep -q -e "^$MARK" -e 'pam_mcpgw_autologin\.so' "$f" || continue
        drop_pam_lines "$f" > "$f.mcpgw-tmp"
        chmod 644 "$f.mcpgw-tmp"
        mv -f "$f.mcpgw-tmp" "$f"
    done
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
    exec /usr/bin/python3 -I "$BACKEND" status --mode "${2:-reboot}"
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
    # turn a still-armed auto-login off first (every login screen's one-time file), while the backend is here
    if [ -f "$BACKEND" ]; then /usr/bin/python3 -I "$BACKEND" reset >/dev/null 2>&1 || true; fi
    remove_pam
    systemctl disable mcpgw-autologin-reset.service 2>/dev/null || true
    rm -f /etc/systemd/system/mcpgw-autologin-reset.service /usr/local/sbin/mcpgw-reboot-once \
          /usr/local/sbin/mcpgw-autologin-reset /etc/mcpgw/reboot-once-dry /etc/mcpgw/reboot-once-no-tpm \
          /usr/local/sbin/mcpgw-relogin-once /usr/local/sbin/mcpgw-login-backend
    for f in /usr/local/lib/mcpgw/reboot-once/*; do [ -f "$f" ] && rm -f "$f"; done
    rmdir /usr/local/lib/mcpgw/reboot-once /usr/local/lib/mcpgw 2>/dev/null || true
    rm -f "$STATE/autologin-once" "$STATE/autologin-once.cred" "$STATE/custom.conf.orig" "$STATE/gdm-autologin.orig" \
          "$STATE/sddm-autologin.orig" "$STATE/lightdm-autologin.orig" "$STATE/greetd-config.toml.orig" \
          /run/mcpgw/autologin-used
    [ "$rc" = 0 ] && rm -f /etc/mcpgw/autologin-user /etc/mcpgw/autologin-session
    rmdir /etc/mcpgw "$STATE" /run/mcpgw 2>/dev/null || true
    systemctl daemon-reload || true
    [ "$rc" = 0 ] && echo "removed" || echo "removed, except what is named above" >&2
    exit "$rc"
fi
U="${1:?usage: install.sh USER [--session NAME] [--experimental-ok] | --remove | --detect}"
shift
SESSION="" EXP_OK=0
while [ $# -gt 0 ]; do
    case "$1" in
        --session) SESSION="${2:?--session NAME}"; shift 2 ;;
        --experimental-ok) EXP_OK=1; shift ;;
        *) echo "unknown option: $1" >&2; exit 2 ;;
    esac
done
case "$SESSION" in *'"'*|*$'\n'*) echo "--session: no double quotes or line breaks" >&2; exit 2 ;; esac
id "$U" >/dev/null 2>&1 || { echo "no such user: $U" >&2; exit 1; }
NEW_DIRS=""
for d in /etc/mcpgw "$STATE"; do [ -d "$d" ] || NEW_DIRS="$NEW_DIRS $d"; done
install -d -m 755 -o root -g root /etc/mcpgw "$STATE"
OLD_USER="$(cat /etc/mcpgw/autologin-user 2>/dev/null || true)"
OLD_SESSION="$(cat /etc/mcpgw/autologin-session 2>/dev/null || true)"
printf '%s\n' "$U" > /etc/mcpgw/autologin-user
chmod 644 /etc/mcpgw/autologin-user
if [ -n "$SESSION" ]; then printf '%s\n' "$SESSION" > /etc/mcpgw/autologin-session; chmod 644 /etc/mcpgw/autologin-session; fi
# Stopping before anything is installed: put the two files back as they were.
undo_files() {
    if [ -n "$OLD_USER" ]; then printf '%s\n' "$OLD_USER" > /etc/mcpgw/autologin-user; else rm -f /etc/mcpgw/autologin-user; fi
    if [ -n "$OLD_SESSION" ]; then printf '%s\n' "$OLD_SESSION" > /etc/mcpgw/autologin-session
    else rm -f /etc/mcpgw/autologin-session; fi
    for d in $NEW_DIRS; do rmdir "$d" 2>/dev/null || true; done
}
DETECTED="$(/usr/bin/python3 -I "$BACKEND" detect --mode reboot)"
echo "This computer: $(field os), login screen $(field display_manager), keyring $(field keyring)"
if [ "$(field supported)" != True ]; then
    echo "Not supported here: $(field reason)" >&2
    echo "(docs/REBOOT.md, \"Why not every Linux system?\")" >&2
    undo_files
    exit 2
fi
TESTED_ON="$(field tested_on)"
echo "Backend: $(field backend), $(field level_text)${TESTED_ON:+ ($TESTED_ON)}"
echo "Keyring after the one auto-login: $(field keyring), $(field keyring_level_text)"
if [ "$(field level)" != tested ]; then
    echo "WARNING: Experimental / not tested on this kind of computer: it has not been tried on real hardware like" >&2
    echo "         this one yet, so it may fail. Nothing logs you in without your phone's yes." >&2
    if [ "$EXP_OK" != 1 ]; then
        ans=""
        if [ -t 0 ]; then read -r -p "Type yes to set it up anyway: " ans || true; fi
        if [ "$ans" != yes ]; then
            echo "not installed (answer yes, or run again with --experimental-ok)" >&2
            undo_files
            exit 3
        fi
    fi
fi
[ -n "$(field session)" ] && echo "Session started at the one auto-login: $(field session)"
PAM="$(field pam_service)"
[ -n "$PAM" ] && PAM="/etc/pam.d/$PAM"
PAM_PASSWORD="$(field pam_password_service)"
[ -n "$PAM_PASSWORD" ] && PAM_PASSWORD="/etc/pam.d/$PAM_PASSWORD"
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
