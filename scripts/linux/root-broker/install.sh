#!/bin/bash
# Move the sudo broker to a root-owned system service (docs/SUDO.md "The root-owned broker"). Run it yourself:
#   sudo scripts/linux/root-broker/install.sh [--user NAME] [--keep-phones | --no-phones]
# Run it again to update. Undo: sudo scripts/linux/root-broker/uninstall.sh
# It copies files from this checkout into root-owned folders, so read what changed before you run it: whatever is in
# the checkout at that moment becomes part of root.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

LIB=/usr/local/lib/mcpgw-sudo
CONF=/etc/mcpgw-sudo.conf
UNIT=/etc/systemd/system/mcpgw-sudo.service
WRAPPER=/usr/local/bin/mcp-gateway-sudo

die() { echo "root-broker: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "run it with sudo"
# started through the broker itself, stopping the old broker would kill this script halfway
if grep -q 'mcp-gateway-sudo\.service\|mcpgw-sudo\.service' /proc/self/cgroup 2>/dev/null; then
  die "run it from a terminal, or detached: systemd-run --wait --collect $(readlink -f "$0") --user NAME --keep-phones"
fi
repo=$(cd "$(dirname "$0")/../../.." && pwd)
user=${SUDO_USER:-}
phones=()
while [ $# -gt 0 ]; do
  case "$1" in
    --user) user=${2:-}; shift 2 ;;
    --keep-phones | --no-phones) phones=("$1"); shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
[ -n "$user" ] && [ "$user" != root ] || die "name the user the broker serves: --user NAME"
uid=$(id -u "$user") || die "no such user: $user"
home=$(getent passwd "$user" | cut -d: -f6)
for f in gateway/sudo_broker.py gateway/sudo_mcp.py gateway/crash_login.py templates/mcpgw-sudo-root.service; do
  [ -f "$repo/$f" ] || die "missing in this checkout: $f"
done
as_user() { runuser -u "$user" -- env HOME="$home" XDG_RUNTIME_DIR="/run/user/$uid" \
  DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" PATH="$PATH" "$@"; }

install -d -m 755 -o root -g root "$LIB"
for f in sudo_broker.py sudo_mcp.py crash_login.py; do
  python3 -I -c 'import sys; compile(open(sys.argv[1], "rb").read(), sys.argv[1], "exec")' "$repo/gateway/$f"
  install -m 644 -o root -g root "$repo/gateway/$f" "$LIB/$f"
done
printf '%s\n' "$user" > "$CONF.new"
chmod 644 "$CONF.new"
mv -f "$CONF.new" "$CONF"
install -d -m 700 -o root -g root /var/lib/mcpgw-sudo

# the old user-level broker: stop it (it refuses to start while $CONF exists)
as_user systemctl --user disable --now mcp-gateway-sudo.service 2>/dev/null || true

python3 -I "$LIB/sudo_broker.py" import-state "${phones[@]}"

install -m 644 -o root -g root "$repo/templates/mcpgw-sudo-root.service" "$UNIT"
printf '#!/bin/sh\nexec /usr/bin/python3 -I %s/sudo_broker.py "$@"\n' "$LIB" > "$WRAPPER.new"
chmod 755 "$WRAPPER.new"
mv -f "$WRAPPER.new" "$WRAPPER"

# The files in the user's own folders are written AS the user, so a link planted there cannot point root elsewhere.
# The gateway's sudo tool stays where the gateway looks for it; the old command in ~/.local/bin now runs root's copy.
if [ -d "$home/.local/lib/mcpgw-sudo" ]; then
  as_user install -m 755 "$LIB/sudo_mcp.py" "$home/.local/lib/mcpgw-sudo/sudo_mcp.py"
fi
if [ -f "$home/.local/bin/mcp-gateway-sudo" ]; then
  as_user install -m 755 "$WRAPPER" "$home/.local/bin/mcp-gateway-sudo"
fi
# the reboot and crash log-in helpers check who called them: they must know about the root-owned broker
if [ -f /usr/local/sbin/mcpgw-login-backend ]; then
  install -m 755 -o root -g root "$repo/scripts/linux/reboot-once/mcpgw-login-backend" /usr/local/sbin/mcpgw-login-backend
fi

systemctl daemon-reload
systemctl enable mcpgw-sudo.service >/dev/null
systemctl restart mcpgw-sudo.service
sleep 3
systemctl is-active --quiet mcpgw-sudo.service || die "installed, but not running: journalctl -u mcpgw-sudo -n 30"
echo "root-broker: running for $user. Restart the gateway's sudo tool:  mcp-gateway backend restart sudo"
