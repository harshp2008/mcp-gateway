#!/usr/bin/env python3
"""tcpfwd.py LISTEN_HOST LISTEN_PORT TARGET_HOST TARGET_PORT: a plain TCP forwarder (test scaffolding that stands in
for the tailnet between two containers: each side reaches the other on 127.0.0.1, which the gateway accepts as
plain http)."""
import socket
import sys
import threading

lh, lp, th, tp = sys.argv[1], int(sys.argv[2]), sys.argv[3], int(sys.argv[4])


def pipe(a, b):
    try:
        while True:
            d = a.recv(65536)
            if not d:
                break
            b.sendall(d)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


srv = socket.socket()
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind((lh, lp))
srv.listen(64)
while True:
    c, _ = srv.accept()
    try:
        u = socket.create_connection((th, tp), timeout=10)
        u.settimeout(None)
    except OSError:
        c.close()
        continue
    threading.Thread(target=pipe, args=(c, u), daemon=True).start()
    threading.Thread(target=pipe, args=(u, c), daemon=True).start()
