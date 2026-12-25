#!/bin/bash
# Watchdog for full freezes (docs/REBOOT.md "Watchdog"). PREPARED, NOT APPLIED by any run: turning it on needs the
# owner's yes, because a wrong watchdog setting can reboot the laptop by itself.
#   scripts/linux/watchdog/install.sh --check          what this laptop has (no root, changes nothing)
#   sudo scripts/linux/watchdog/install.sh --apply     panic-reboot sysctls + iTCO_wdt at boot + systemd RuntimeWatchdogSec
#   sudo scripts/linux/watchdog/install.sh --remove    undo all three
# --apply takes effect at the next boot for the module and systemd; the sysctls at once.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SYSCTL=/etc/sysctl.d/60-mcpgw-freeze-reboot.conf
MODS=/etc/modules-load.d/mcpgw-watchdog.conf
SYSD=/etc/systemd/system.conf.d/mcpgw-watchdog.conf
case "${1:-}" in
--check)
    echo "watchdog devices: $(ls /dev/watchdog* 2>/dev/null | tr '\n' ' ' || true)"
    for m in iTCO_wdt wdat_wdt softdog; do
        f="$(find /lib/modules/"$(uname -r)" -name "$m.ko*" -print -quit 2>/dev/null || true)"
        bl="$(grep -rlE "^blacklist $m\$" /etc/modprobe.d /lib/modprobe.d 2>/dev/null | head -1 || true)"
        loaded=""; if lsmod 2>/dev/null | grep -q "^$m "; then loaded=", loaded"; fi
        have=absent; if [ -n "$f" ]; then have=present; fi
        echo "module $m: $have${bl:+, blacklisted for auto-load in $bl}$loaded"
    done
    echo "systemd: $(systemctl show -p RuntimeWatchdogUSec -p RebootWatchdogUSec 2>/dev/null | tr '\n' ' ')"
    for k in panic softlockup_panic hardlockup_panic nmi_watchdog watchdog_thresh; do
        printf 'kernel.%s = %s\n' "$k" "$(cat /proc/sys/kernel/$k 2>/dev/null || echo '?')"
    done
    for f in "$SYSCTL" "$MODS" "$SYSD"; do if [ -f "$f" ]; then echo "installed: $f"; fi; done
    exit 0 ;;
--apply)
    [ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
    install -D -m 644 "$HERE/60-mcpgw-freeze-reboot.conf" "$SYSCTL"
    install -D -m 644 "$HERE/mcpgw-watchdog.modules.conf" "$MODS"
    install -D -m 644 "$HERE/mcpgw-watchdog.system.conf" "$SYSD"
    sysctl -p "$SYSCTL" >/dev/null
    if modprobe iTCO_wdt 2>/dev/null && ls /dev/watchdog* >/dev/null 2>&1; then
        echo "iTCO_wdt loaded: $(ls /dev/watchdog*)"
    else
        echo "note: iTCO_wdt gave no /dev/watchdog on this chipset; the panic-reboot settings still apply." >&2
        echo "      softdog (software only) instead: put the word softdog in $MODS" >&2
    fi
    systemctl daemon-reexec
    echo "applied; check with: $0 --check" ;;
--remove)
    [ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
    rm -f "$SYSCTL" "$MODS" "$SYSD"
    sysctl -w kernel.panic=0 kernel.softlockup_panic=0 kernel.hardlockup_panic=0 >/dev/null
    systemctl daemon-reexec
    echo "removed (the module stays loaded until the next boot)" ;;
*)
    sed -n '2,7p' "$0"; exit 2 ;;
esac
