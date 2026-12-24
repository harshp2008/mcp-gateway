#!/usr/bin/env python3
"""Drive an interactive program through a real pseudo-terminal, like a person at the keyboard.

  ptydrive.py SCRIPT.json LOGFILE -- command args...

SCRIPT.json: [[pattern, keys], ...]. For each step: wait until `pattern` (plain text, ANSI codes removed) appears in
the output after the previous match, then type `keys` (JSON string escapes: "\\r" Enter, "\\u001b[B" Down). A step's
keys may contain {CODE}, replaced by the text after "CODE=" in the environment. Prints a timeline: when each
question appeared and the total time. Exit code: the program's, or 99 if a pattern never came (timeout per step:
TIMEOUT seconds, default 900).
"""
import json
import os
import pty
import re
import select
import sys
import time

script = json.load(open(sys.argv[1]))
logf = open(sys.argv[2], "wb")
cmd = sys.argv[sys.argv.index("--") + 1:]
TIMEOUT = float(os.environ.get("TIMEOUT", "900"))
ANSI = re.compile(rb"\x1b\[[0-9;?]*[A-Za-z]|\x1b[()][A-Z0-9]|\r")

pid, fd = pty.fork()
if pid == 0:
    import fcntl
    import struct
    import termios
    fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))   # a 120x40 terminal, like a window
    os.environ["TERM"] = "xterm-256color"
    os.execvp(cmd[0], cmd)

t0 = time.time()
buf = b""
pos = 0


def pump(timeout):
    global buf
    r, _, _ = select.select([fd], [], [], timeout)
    if not r:
        return True
    try:
        d = os.read(fd, 65536)
    except OSError:
        return False
    if not d:
        return False
    logf.write(d)
    logf.flush()
    buf += d
    return True


alive = True
for pat, keys in script:
    deadline = time.time() + TIMEOUT
    found = False
    while time.time() < deadline:
        plain = ANSI.sub(b"", buf).decode(errors="replace")
        i = plain.find(pat, pos)
        if i >= 0:
            pos = i + len(pat)
            found = True
            break
        if not alive or not pump(0.5):
            alive = False
            plain = ANSI.sub(b"", buf).decode(errors="replace")
            if plain.find(pat, pos) < 0:
                break
    if not found:
        print(f"{time.time() - t0:7.1f}s  NEVER SAW: {pat!r}")
        os.kill(pid, 9)
        sys.exit(99)
    print(f"{time.time() - t0:7.1f}s  saw {pat!r} -> typing {keys!r}")
    time.sleep(0.3)
    keys = keys.replace("{CODE}", os.environ.get("CODE", ""))
    for ch in keys:
        os.write(fd, ch.encode())
        time.sleep(0.03)
while alive and pump(1.0):
    pass
_, status = os.waitpid(pid, 0)
rc = os.waitstatus_to_exitcode(status)
print(f"{time.time() - t0:7.1f}s  program ended, exit {rc}")
sys.exit(rc)
