#!/bin/bash
# Go back to the user-level sudo broker: sudo scripts/linux/root-broker/uninstall.sh
# The paired phones are copied back. /var/lib/mcpgw-sudo (root's state and history) is left in place.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

die() { echo "root-broker: $*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || die "run it with sudo"
CONF=/etc/mcpgw-sudo.conf
[ -f "$CONF" ] || die "the root-owned broker is not installed"
user=$(cat "$CONF")
uid=$(id -u "$user") || die "no such user: $user"
home=$(getent passwd "$user" | cut -d: -f6)
lib="$home/.local/lib/mcpgw-sudo"
as_user() { runuser -u "$user" -- env HOME="$home" XDG_RUNTIME_DIR="/run/user/$uid" \
  DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" PATH="$PATH" "$@"; }

systemctl disable --now mcpgw-sudo.service 2>/dev/null || true
as_user mkdir -p "$lib" "$home/.mcp-gateway" "$home/.local/bin"
for f in sudo_broker.py sudo_mcp.py crash_login.py; do
  as_user install -m 755 "/usr/local/lib/mcpgw-sudo/$f" "$lib/$f"
done
printf '#!/bin/sh\nexec /usr/bin/python3 -I %q "$@"\n' "$lib/sudo_broker.py" |
  as_user sh -c 'cat > "$HOME/.local/bin/mcp-gateway-sudo" && chmod 755 "$HOME/.local/bin/mcp-gateway-sudo"'
if [ -f /var/lib/mcpgw-sudo/sudo-broker.json ]; then
  as_user sh -c 'umask 077; cat > "$HOME/.mcp-gateway/sudo-broker.json"' < /var/lib/mcpgw-sudo/sudo-broker.json
fi
rm -f /etc/systemd/system/mcpgw-sudo.service /usr/local/bin/mcp-gateway-sudo "$CONF"
rm -f /usr/local/lib/mcpgw-sudo/sudo_broker.py /usr/local/lib/mcpgw-sudo/sudo_mcp.py /usr/local/lib/mcpgw-sudo/crash_login.py
systemctl daemon-reload
if as_user systemctl --user enable --now mcp-gateway-sudo.service 2>/dev/null; then
  echo "root-broker: removed; the user-level broker is running again"
else
  echo "root-broker: removed. Start the user-level broker:  mcp-gateway setup laptop --sudo-broker yes"
fi
