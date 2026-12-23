#!/usr/bin/env python3
"""A stand-in for GitHub inside a test container: serves install.sh, the API's releases/latest, and the release
files of DIST, optionally slowly (--rate bytes/s) and with the first --cut-times archive downloads cut at --cut-at.
Usage: fakegh.py PORT DIST_DIR INSTALL_SH VERSION [--rate N] [--cut-at N] [--cut-times K]"""
import http.server
import json
import os
import socket
import sys
import time

port, dist, inst, ver = int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
opt = dict(zip(sys.argv[5::2], sys.argv[6::2]))
RATE = int(opt.get("--rate", "0"))
CUT_AT = int(opt.get("--cut-at", "0"))
CUTS = [int(opt.get("--cut-times", "0"))]
LOG = open("/tmp/fakegh.log", "a")


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):
        LOG.write(time.strftime("%H:%M:%S ") + (fmt % a) + f" range={self.headers.get('Range')}\n")
        LOG.flush()

    def plain(self, code, body, ctype="application/octet-stream"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path
        if p == "/install.sh":
            return self.plain(200, open(inst, "rb").read(), "text/plain")
        if p == "/api/repos/o/r/releases/latest":
            return self.plain(200, json.dumps({"tag_name": f"v{ver}"}).encode(), "application/json")
        if p.startswith(f"/dl/v{ver}/"):
            f = os.path.join(dist, os.path.basename(p))
            if not os.path.isfile(f):
                return self.plain(404, b"Not Found")
            data = open(f, "rb").read()
            start = 0
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                start = int(rng[6:].split("-")[0])
            body = data[start:]
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Accept-Ranges", "bytes")
            if start:
                self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
            self.end_headers()
            cut = p.endswith(".tar.gz") and CUTS[0] > 0 and CUT_AT and start < CUT_AT
            if cut:
                CUTS[0] -= 1
            chunk = 16384
            for i in range(0, len(body), chunk):
                if cut and start + i >= CUT_AT:
                    self.close_connection = True
                    self.connection.shutdown(socket.SHUT_RDWR)
                    return
                self.wfile.write(body[i:i + chunk])
                if RATE and p.endswith(".tar.gz"):
                    time.sleep(chunk / RATE)
            return
        self.plain(404, b"Not Found")


srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
srv.handle_error = lambda *a: None
srv.serve_forever()
