#!/usr/bin/env python3
"""Checks the CLI's built-in QR encoder by decoding its output with OpenCV (skips if cv2 is missing).

  python3 tests/qr_selftest.py
"""
import importlib.machinery, importlib.util, os, sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
loader = importlib.machinery.SourceFileLoader("cli", os.path.join(REPO, "bin", "mcp-gateway"))
spec = importlib.util.spec_from_loader("cli", loader)
cli = importlib.util.module_from_spec(spec)
loader.exec_module(cli)

try:
    import cv2
    import numpy as np
except ImportError:
    print("SKIP: opencv not installed")
    sys.exit(0)

samples = [
    "https://laptop.example-tailnet.ts.net/mcp",
    "https://hub.example-tailnet.ts.net:8766/join?code=ABCD-EFGH",
    "x",
    "https://a-much-longer-hostname-for-testing.example-tailnet.ts.net:8766/join?code=K7QX-M2PA&name=old-laptop",
    "A" * 200,
]
ok = True
for text in samples:
    m = cli.qr_matrix(text)
    n = len(m)
    scale, quiet = 8, 4
    img = np.full(((n + 2 * quiet) * scale,) * 2, 255, np.uint8)
    for y in range(n):
        for x in range(n):
            if m[y][x]:
                img[(y + quiet) * scale:(y + quiet + 1) * scale, (x + quiet) * scale:(x + quiet + 1) * scale] = 0
    got, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
    good = got == text
    ok &= good
    print(("PASS" if good else "FAIL"), f"v{(n - 17) // 4}", repr(text[:50]), "" if good else f"decoded={got!r}")
print("ALL PASSED" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
