import re, html, sys

t = open(sys.argv[1], encoding="utf8", errors="ignore").read()
t = re.sub(r"(?s)<(script|style|svg)[^>]*>.*?</\1>", "", t)
t = re.sub(r"<[^>]+>", "\n", t)
t = html.unescape(t)
lines = [l.strip() for l in t.split("\n") if l.strip()]
open(sys.argv[2], "w").write("\n".join(lines))
