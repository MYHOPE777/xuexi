#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查线上站点的访问控制效果。"""
import sys

import requests

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

U = (_cfg.get("domain") or "https://" + W).rstrip("/")
UA = {"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache"}

print()
print("=== ① 敏感文件还能不能拿到 ===")
paths = [
    "/data.json",
    "/data.enc",
    "/robots.txt",
    "/01-字幕/框架憋单1 .srt",
    "/asr_cache/de27cef6428636f1.json",
    "/asr_cache/ad8a45c548848180.json",
    "/课程-通用/01.mp4",
]
for p in paths:
    try:
        r = requests.get(U + p, timeout=15, headers=UA)
        note = ""
        if r.status_code == 200:
            note = "   ← 能拿到！"
        print(f"  {p:<40} {r.status_code}  {len(r.content):>7} 字节{note}")
    except Exception as e:
        print(f"  {p:<40} 失败 {str(e)[:40]}")

print()
print("=== ② 密文里能不能看出内容 ===")
try:
    r = requests.get(U + "/data.enc", timeout=15, headers=UA)
    if r.ok:
        d = r.json()
        print(f"  __encrypted : {d.get('__encrypted')}")
        print(f"  算法        : {d.get('alg')}  /  {d.get('kdf')}  {d.get('iter')} 次")
        print(f"  密文长度    : {len(d.get('ct', ''))} 字符")
        # 密文里不该出现任何中文（出现了说明没加密干净）
        import re as _re
        cn = _re.findall(r"[\u4e00-\u9fff]{2,}", r.text)
        print(f"  密文里能读到的中文片段: {len(cn)} 段")
        if cn:
            print(f"    例如：{cn[:3]}")
        else:
            print("    没有，全是 base64 乱码 ✓")
    else:
        print("  取不到 data.enc")
except Exception as e:
    print("  失败:", str(e)[:80])

print()
print("=== ③ 缓存头 ===")
for p in ("/data.enc", "/robots.txt", "/sw.js", "/index.html"):
    try:
        r = requests.get(U + p, timeout=15, headers=UA)
        cc = r.headers.get("Cache-Control") or "(没设)"
        print(f"  {p:<14} {cc}")
    except Exception as e:
        print(f"  {p:<14} 失败 {str(e)[:40]}")

print()
