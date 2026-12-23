#!/bin/bash
# Opt-in "reboot and log in once" for GNOME/GDM (Linux adapter). Run as root:
#   sudo scripts/linux/reboot-once/install.sh USER        install (USER = the account to log in once)
#   sudo scripts/linux/reboot-once/install.sh --remove    remove everything it installed
# What it installs (all root-owned):
#   /usr/local/sbin/mcpgw-reboot-once     turns GDM auto-login on for ONE boot, then reboots
#   /usr/local/sbin/mcpgw-autologin-reset puts /etc/gdm3/custom.conf back once that user's session started
#   /etc/systemd/system/mcpgw-autologin-reset.service  runs the reset at boot, only when the one-time flag exists
#   /etc/mcpgw/autologin-user             the user name (root-owned; the helper never takes it from its caller)
# The gateway's sudo broker calls only /usr/local/sbin/mcpgw-reboot-once (action "reboot-once"), and only after
# the owner approves it on the phone (never silently, even in bypass mode). A normal boot or a reboot from the
# desktop still shows the login screen: auto-login is on only while the flag file exists.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
if [ "$(id -u)" != 0 ]; then echo "run as root" >&2; exit 1; fi
if [ "${1:-}" = "--remove" ]; then
    systemctl disable mcpgw-autologin-reset.service 2>/dev/null || true
    rm -f /etc/systemd/system/mcpgw-autologin-reset.service /usr/local/sbin/mcpgw-reboot-once \
          /usr/local/sbin/mcpgw-autologin-reset /etc/mcpgw/autologin-user
    if [ -f /var/lib/mcpgw/autologin-once ] && [ -f /var/lib/mcpgw/custom.conf.orig ]; then
        cp -a /var/lib/mcpgw/custom.conf.orig /etc/gdm3/custom.conf
    fi
    rm -f /var/lib/mcpgw/autologin-once
    systemctl daemon-reload
    echo "removed"; exit 0
fi
U="${1:?usage: install.sh USER | --remove}"
id "$U" >/dev/null 2>&1 || { echo "no such user: $U" >&2; exit 1; }
[ -f /etc/gdm3/custom.conf ] || { echo "no /etc/gdm3/custom.conf: GDM only for now" >&2; exit 1; }
install -d -m 755 -o root -g root /etc/mcpgw /var/lib/mcpgw
printf '%s\n' "$U" > /etc/mcpgw/autologin-user
chmod 644 /etc/mcpgw/autologin-user
install -m 755 -o root -g root "$HERE/mcpgw-reboot-once" /usr/local/sbin/mcpgw-reboot-once
install -m 755 -o root -g root "$HERE/mcpgw-autologin-reset" /usr/local/sbin/mcpgw-autologin-reset
install -m 644 -o root -g root "$HERE/mcpgw-autologin-reset.service" /etc/systemd/system/mcpgw-autologin-reset.service
systemctl daemon-reload
systemctl enable mcpgw-autologin-reset.service
echo "installed for $U"
