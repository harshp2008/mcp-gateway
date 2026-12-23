#!/usr/bin/env python3
"""A fake `adb` for tests/unit_app_install.py: phones described in a JSON file (MCPGW_FAKE_ADB_STATE); every call
is appended to MCPGW_FAKE_ADB_STATE + ".log" (one JSON argv per line). Only what gateway/app_install.py uses."""
import json, os, re, sys

STATE = os.environ["MCPGW_FAKE_ADB_STATE"]


def load():
    return json.load(open(STATE))


def save(st):
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w"), indent=1)
    os.replace(tmp, STATE)


def dev(st, serial):
    for d in st["devices"]:
        if d["serial"] == serial:
            return d
    print(f"adb: device '{serial}' not found", file=sys.stderr)
    sys.exit(1)


def main(argv):
    with open(STATE + ".log", "a") as f:
        f.write(json.dumps(argv) + "\n")
    st = load()
    serial = None
    if argv[:1] == ["-s"]:
        serial, argv = argv[1], argv[2:]
    cmd = argv[0] if argv else ""
    if cmd == "devices":
        print("List of devices attached")
        for d in st["devices"]:
            extra = " usb:1-2 product:x" if d.get("usb", True) else ""
            print(f"{d['serial']}\t{d.get('state', 'device')}{extra} model:{d.get('model', 'X').replace(' ', '_')} transport_id:1")
        return 0
    if cmd in ("start-server", "get-state", "mdns") and argv[1:2] != ["services"]:
        return 0 if not (cmd == "mdns" and st.get("mdns_broken")) else 1
    if cmd == "mdns":
        for s in st.get("mdns", []):
            print(f"{s['name']}\t{s['type']}.\t{s['addr']}")
        return 0
    if cmd == "pair":
        print("Successfully paired to " + argv[1] + " [guid=adb-X]" if argv[2] == st.get("pair_code") else "Failed: Wrong password or connection was dropped.")
        return 0
    if cmd == "connect":
        print(f"connected to {argv[1]}")
        return 0
    if cmd == "disconnect":
        print(f"disconnected {argv[1]}")
        return 0
    if cmd == "install":
        d = dev(st, serial)
        assert argv[1] == "-r" and "-d" not in argv, argv
        res = d.get("install_result", "Success")
        print("Performing Streamed Install")
        print(res)
        if res == "Success":
            d["app"] = d.get("install_sets") or {"code": 500900, "name": "0.5.0"}
            save(st)
            return 0
        return 1
    if cmd == "uninstall":
        print("NEVER", file=sys.stderr)
        return 99
    if cmd == "shell":
        d = dev(st, serial)
        script = " ".join(argv[1:])
        out = []
        for part in [p.strip() for p in script.split(";") if p.strip()]:
            if part.startswith("getprop "):
                prop = part.split()[1]
                out.append({"ro.serialno": d.get("hw", ""), "ro.product.manufacturer": d.get("maker", "maker"),
                            "ro.product.model": d.get("model", "X"), "ro.build.version.release": d.get("release", "14"),
                            "ro.build.version.sdk": str(d.get("sdk", 34))}.get(prop, ""))
            elif part.startswith("pm list packages"):
                if d.get("app"):
                    out.append(f"package:dev.harshp.mcpgw versionCode:{d['app']['code']}")
                    out.append(f"package:dev.harshp.mcpgw.other versionCode:1")
            elif part.startswith("dumpsys package"):
                if d.get("app"):
                    out.append(f"    versionName={d['app']['name']}")
            elif part.startswith("dumpsys activity"):
                out.append(d.get("resumed", "  mResumedActivity: ActivityRecord{1 u0 com.android.launcher3/.Launcher t1}"))
            elif part.startswith("am broadcast"):
                if "StatusReceiver" in part:
                    data = d.get("status_data")
                    out.append("Broadcasting: Intent { flg=0x400000 cmp=dev.harshp.mcpgw/.features.adb.StatusReceiver }")
                    out.append(f'Broadcast completed: result=-1, data="{data}"' if data is not None and d.get("app") else "Broadcast completed: result=0")
                elif "IdentifyReceiver" in part:
                    ok = d.get("app") and d.get("identify", True)
                    out.append('Broadcast completed: result=-1, data="posted"' if ok else "Broadcast completed: result=0")
            elif part.startswith("cmd notification post"):
                d.setdefault("notifications", []).append(part)
                save(st)
                out.append("Notification <id> posted")
            elif part.startswith("cmd vibrator_manager"):
                pass
            elif part.startswith(("appops set", "pm grant", "input keyevent", "am start")):
                d.setdefault("did", []).append(part)
                save(st)
            else:
                out.append(f"/system/bin/sh: unknown: {part}")
        print("\n".join(out))
        return 0
    if cmd == "track-devices":
        frame = "".join(f"{d['serial']}\t{d.get('state', 'device')}\n" for d in st["devices"])
        sys.stdout.write(f"{len(frame):04x}{frame}")
        return 0
    print(f"fake adb: unknown {argv}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
