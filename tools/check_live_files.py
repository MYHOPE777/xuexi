import re
import sys, urllib.request
sys.stdout.reconfigure(encoding="utf-8")

BASE = "https://xuexi.bzfeicui.com/weike/"
CHECKS = [
    ("assets/app.js", ["makeSignLoader", "PAGE_T", "reportPageTiming", "foldv2", "start-timing"]),
    ("assets/lock.js", ["name === 'gate.json'", "tiny ? name"]),
    ("sw.js", ["course-shell-v6", "|enc)"]),
    ("index.html", ["foldTip", "hls.light.min.js", "fold-tip"]),
    ("assets/style.css", [".fold-tip"]),
]

for path, marks in CHECKS:
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0 Chrome/126"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read().decode("utf-8", "replace")
            etag = r.headers.get("ETag", "")
            cc = r.headers.get("Cache-Control", "")
    except Exception as e:
        print(f"  ✗ {path}: {e}")
        continue
    hits = [m for m in marks if m in body]
    miss = [m for m in marks if m not in body]
    flag = "✓ 新" if not miss else "✗ 旧"
    print(f"  {flag}  {path:<18} {len(body)/1024:7.1f} KB  ETag={etag[:18]}  Cache={cc}")
    if miss:
        print(f"        缺：{miss}")
    m = re.search(r'__BUILD__="([^"]+)"', body)
    if m:
        print(f"        构建号：{m.group(1)}")
