#!/usr/bin/env python3
"""Tiny MCP streamable-HTTP client for the live-style tests (stdlib only).

  python3 -I tests/mcpclient.py URL TOKEN list
  python3 -I tests/mcpclient.py URL TOKEN call TOOL '{"command": "echo ok"}'
  python3 -I tests/mcpclient.py URL TOKEN status

Prints JSON. Never prints the token.
"""
import json, sys, urllib.error, urllib.request


class Client:
    def __init__(self, url, token, timeout=60):
        self.url = url.rstrip("/") + "/mcp"
        self.token = token
        self.sid = None
        self.timeout = timeout
        self.n = 0

    def _post(self, msg):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.token:
            h["Authorization"] = "Bearer " + self.token
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        req = urllib.request.Request(self.url, data=json.dumps(msg).encode(), headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                sid = r.headers.get("Mcp-Session-Id")
                if sid:
                    self.sid = sid
                body = r.read()
                return r.status, (json.loads(body) if body.strip() else None)
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(errors="replace")

    def request(self, method, params=None):
        self.n += 1
        return self._post({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}})

    def initialize(self, name="gw-test"):
        code, r = self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                              "clientInfo": {"name": name, "version": "1"}})
        if code == 200 and isinstance(r, dict) and "result" in r:
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return code, r

    def tools(self):
        code, r = self.request("tools/list")
        if code != 200 or not isinstance(r, dict) or "result" not in r:
            return code, r
        return code, [t["name"] for t in r["result"]["tools"]]

    def call(self, name, args=None):
        code, r = self.request("tools/call", {"name": name, "arguments": args or {}})
        if code != 200 or not isinstance(r, dict):
            return code, r
        if "error" in r:
            return code, {"jsonrpc_error": r["error"]}
        res = r["result"]
        text = "".join(c.get("text", "") for c in res.get("content", []) if isinstance(c, dict))
        return code, {"isError": bool(res.get("isError")), "text": text}


def main():
    url, tok, cmd = sys.argv[1], sys.argv[2], sys.argv[3]
    c = Client(url, tok)
    code, r = c.initialize()
    if code != 200:
        print(json.dumps({"initialize": code, "body": r}))
        sys.exit(1)
    if cmd == "list":
        print(json.dumps(c.tools()[1]))
    elif cmd == "call":
        print(json.dumps(c.call(sys.argv[4], json.loads(sys.argv[5]) if len(sys.argv) > 5 else {})[1]))
    elif cmd == "status":
        print(c.call("gateway_status")[1]["text"])


if __name__ == "__main__":
    main()
