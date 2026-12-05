#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证线上加密站点的内容。"""
import base64
import hashlib
import json
import sys

import requests
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

U = (_cfg.get("domain") or "https://" + W).rstrip("/")
PW = sys.argv[1] if len(sys.argv) > 1 else "weike2026qc"

r = requests.get(U + "/data.enc", timeout=20,
                 headers={"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache"})
print()
print(f"  下载 data.enc: HTTP {r.status_code}  {len(r.content)} 字节")
if not r.ok:
    sys.exit("  下载失败")
blob = r.json()

key = hashlib.pbkdf2_hmac("sha256", PW.encode(),
                          base64.b64decode(blob["salt"]), blob["iter"], 32)
plain = AESGCM(key).decrypt(base64.b64decode(blob["iv"]),
                            base64.b64decode(blob["ct"]), None)
d = json.loads(plain)
print("  解密成功 ✓")
print()
for e in d["episodes"]:
    print(f"  第{e['id']}集  {len(e['cues'])} 句   "
          f"总结 {len(e['ai']['sections'])} 段   "
          f"卡片 {len(e['ai']['questions'])} 张")

print()
print("  抽查第02集 55~76 秒：")
for c in d["episodes"][1]["cues"]:
    if 55 <= c["s"] <= 76:
        m, sec = divmod(int(c["s"]), 60)
        print(f"    [{m:02d}:{sec:02d}] {c['text']}")

print()
bad = ["叫罢了", "没洗洞", "麻痺", "硬浮力", "吸流", "喜流"]
allt = "".join(c["text"] for e in d["episodes"] for c in e["cues"])
print("  旧版错误词残留检查：")
for w in bad:
    n = allt.count(w)
    print(f"    {w:<6} {n} 次  {'✓' if n == 0 else '✗'}")
print()
