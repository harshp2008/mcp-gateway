"""Shrink the captured shots into the repo and write the side-by-side index.

usage: python3 -I publish_shots.py SANDBOX_OUT REPO_SHOTS_DIR
  SANDBOX_OUT/071/*.png, SANDBOX_OUT/070/*.png  ->  REPO_SHOTS_DIR/0.7.1/*.png, REPO_SHOTS_DIR/0.7.0/*.png (half size,
  256 colours), REPO_SHOTS_DIR/README.md
"""
import os, sys
from PIL import Image, ImageDraw, ImageFont

SRC, DST = sys.argv[1], sys.argv[2]

SCREENS = [
    ("home", "Home as Harsh saw it: both laptops on No limit"),
    ("home-end", "Home, scrolled to the end"),
    ("home-menu", "Home, the overflow menu"),
    ("dialog-tailscale", "The Tailscale dialog (tap the chip)"),
    ("home-request", "Home with a request waiting (main laptop's bypass off for it)"),
    ("approval", "Approval screen"),
    ("approval-end", "Approval screen, scrolled to the end"),
    ("computer", "Main laptop's screen, top"),
    ("computer-bypass", "\"Don't ask me for\" at No limit"),
    ("tooltip", "The (i) tooltip of \"Don't ask me for\""),
    ("computer-chats", "\"Trust a chat\" with one chat allowed"),
    ("computer-end", "End of the computer screen"),
    ("dialog-password", "Password dialog (Set)"),
    ("dialog-remove", "Removing a computer"),
    ("computer-off", "Old laptop's screen, bypass off"),
    ("computer-off-end", "Old laptop's screen, bypass off, end"),
    ("dialog-bypass", "Turning bypass on (4 h): the countdown"),
    ("dialog-bypass-end", "Turning bypass on, the dialog scrolled"),
    ("home-offline", "Home with one computer offline"),
    ("home-setup", "Home with setup to finish"),
    ("home-empty", "Home with no computer paired"),
    ("history", "History, main laptop"),
    ("history-all", "History, every computer"),
    ("updates", "App updates"),
    ("add-computer", "Add a computer"),
] + [(f"onboarding-{i}", f"Setup, step {i} of 7") for i in range(1, 8)]
VARIANTS = [("dark", "default"), ("light", "default"), ("dark", "large"), ("light", "large")]


KEY = ["home", "computer-bypass", "computer-chats", "approval", "dialog-bypass", "history"]
KEY_VARIANTS = [("dark", "default"), ("light", "default"), ("dark", "large")]


def pair(a, b, dst, label):
    """0.7.1 left, 0.7.0 right, each a third of full size, with a caption bar."""
    ia, ib = (Image.open(x).convert("RGB") for x in (a, b))
    w, h = ia.width // 3, ia.height // 3
    ia, ib = ia.resize((w, h), Image.LANCZOS), ib.resize((w, h), Image.LANCZOS)
    bar = 44
    m = Image.new("RGB", (2 * w + 12, h + bar), (40, 40, 40))
    m.paste(ia, (0, bar)); m.paste(ib, (w + 12, bar))
    d = ImageDraw.Draw(m)
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 22)
    except OSError:
        f = ImageFont.load_default()
    d.text((10, 10), "0.7.1 " + label, fill=(255, 255, 255), font=f)
    d.text((w + 22, 10), "0.7.0 " + label, fill=(255, 255, 255), font=f)
    m.quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(dst, optimize=True)


def shrink(src, dst):
    im = Image.open(src).convert("RGB")
    im = im.resize((im.width // 2, im.height // 2), Image.LANCZOS)
    im.quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(dst, optimize=True)


have = {}
for v, ver in (("071", "0.7.1"), ("070", "0.7.0")):
    os.makedirs(os.path.join(DST, ver), exist_ok=True)
    for f in sorted(os.listdir(os.path.join(SRC, v))):
        if f.endswith(".png"):
            shrink(os.path.join(SRC, v, f), os.path.join(DST, ver, f))
            have[(ver, f)] = True

lines = ["# Gateway app: 0.7.1 and 0.7.0 side by side (for the M3 audit)", "",
         "Taken 2026-12-25 for [the M3 Expressive audit](../../experiments/2026-12-25_0822_m3-audit.md). Both versions are "
         "demo builds of their release tags (`v0.7.1`, `v0.7.0`) with their own app ids, against the same two throwaway "
         "brokers in the same state: **both laptops on \"No limit\"** (as on Harsh's phone at 05:39 IST), one chat "
         "trusted on the main laptop for 12 h, a few history entries. Taken on the tablet (SM-X616B) on an off-screen "
         "display at phone size (1080x2340, 450 dpi, like his SM-A556E) and tablet size (2560x1600, 340 dpi). "
         "\"Largest font\" is Android's font scale 2.0, set inside the demo app through its Configuration, so Android's "
         "own non-linear scaling applies. Images are half size, 256 colours.", "",
         "Each cell links 0.7.1 first, then 0.7.0. A dash: not captured (the reason is in the record).", ""]
for size in ("phone", "tablet"):
    vs = [x for x in VARIANTS if any(have.get((ver, f"{size}-{s}-{x[0]}-{x[1]}.png")) for ver in ("0.7.1", "0.7.0") for s, _ in SCREENS)]
    if not vs:
        continue
    lines += [f"## {size.capitalize()} size", "",
              "| Screen | " + " | ".join(f"{t}, {'default font' if f == 'default' else 'largest font'}" for t, f in vs) + " |",
              "| --- |" + " --- |" * len(vs)]
    for s, title in SCREENS:
        cells = []
        for t, f in vs:
            name = f"{size}-{s}-{t}-{f}.png"
            c = " / ".join(f"[{ver}]({ver}/{name})" if have.get((ver, name)) else "-" for ver in ("0.7.1", "0.7.0"))
            cells.append(c)
        if any(c != "- / -" for c in cells):
            lines.append(f"| {title} | " + " | ".join(cells) + " |")
    lines.append("")
pairs = []
os.makedirs(os.path.join(DST, "pairs"), exist_ok=True)
for size in ("phone", "tablet"):
    for s_ in KEY:
        for t, f in KEY_VARIANTS:
            name = f"{size}-{s_}-{t}-{f}.png"
            a, b = os.path.join(SRC, "071", name), os.path.join(SRC, "070", name)
            if os.path.exists(a) and os.path.exists(b):
                pair(a, b, os.path.join(DST, "pairs", name), f"{t}, {'default font' if f == 'default' else 'largest font'}")
                pairs.append((size, s_, t, f, name))
if pairs:
    head = lines[:4]
    body = ["## At a glance: 0.7.1 left, 0.7.0 right", ""]
    titles = dict(SCREENS)
    for size, s_, t, f, name in pairs:
        body.append(f"**{size.capitalize()}, {titles[s_]}, {t}, {'default font' if f == 'default' else 'largest font'}**")
        body += ["", f"![0.7.1 and 0.7.0](pairs/{name})", ""]
    lines = head + body + ["## Every screen", ""] + lines[4:]
lines += ["Older sets: [0.7.1 release screenshots](../0.7.1/README.md) (one laptop on 4 h), "
          "[0.7.0 release screenshots](../0.7.0/) (22 files, dark and light, default font).", ""]
open(os.path.join(DST, "README.md"), "w").write("\n".join(lines))
print(len(have), "images")
