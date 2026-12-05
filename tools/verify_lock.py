#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查线上站点的访问控制效果。

看三件事：
  ① 敏感文件（字幕原文、转写缓存、视频）还能不能猜到地址直接下载
  ② 课程数据是不是真的要密码才拿得到
  ③ 缓存头设置对不对

注意：门口密码模式（gate.json）下 data.json 本来就是公开的 ——
     那道锁挡的是"随手点进来的人"，不是"知道路径的人"。
     想连那种人也挡，用 python package.py --password 整块加密。
"""
import os
import re
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _site import base_url, join, load  # noqa: E402

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

U = base_url(load())
UA = {"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache"}


def head(path):
    """取一个路径的状态码和内容。加时间戳绕开 CDN 缓存。"""
    try:
        r = requests.get(join(U, path) + "?v=" + str(int(time.time())),
                         timeout=15, headers=UA)
        return r.status_code, len(r.content), r
    except Exception as e:
        return None, 0, str(e)[:40]


# 先判断是哪种模式
gate_code, _, _ = head("/gate.json")
enc_code, _, _ = head("/data.enc")
if gate_code == 200:
    mode = "gate"
    mode_text = "门口密码（gate.json）—— 挡门口，data.json 本来是公开的"
elif enc_code == 200:
    mode = "enc"
    mode_text = "整块加密（data.enc）—— 连 data.json 都不存在"
else:
    mode = "open"
    mode_text = "没设密码 —— 谁拿到网址都能看"

print()
print(f"  站点：{U}")
print(f"  模式：{mode_text}")
print()
print("=== ① 敏感文件还能不能拿到 ===")

# (路径, 这个模式下本来该不该公开)
paths = [
    ("/01-字幕/框架憋单1 .srt", False),
    ("/asr_cache/de27cef6428636f1.json", False),
    ("/课程-通用/01.mp4", False),
    ("/课程/", False),
    ("/data.json", mode == "gate"),
    ("/data.enc", mode == "enc"),
    ("/gate.json", mode == "gate"),
    ("/index.html", True),
    ("/robots.txt", True),
]
leak = 0
for p, expected in paths:
    code, size, _ = head(p)
    if code is None:
        print(f"  {p:<36} 请求失败")
        continue
    if code != 200:
        note = "   ✓ 拿不到"
    elif expected:
        note = "   ✓ 本来就该公开"
    else:
        note = "   ← 能拿到！"
        leak += 1
    print(f"  {p:<36} {code}  {size:>7} 字节{note}")

print()
print("=== ② 课程数据要不要密码 ===")
if mode == "gate":
    code, _, r = head("/gate.json")
    try:
        g = r.json()
        print(f"  gate.json：{g.get('alg')}  {g.get('iter')} 次迭代")
        print(f"  指纹长度：{len(g.get('hash', ''))} 字符")
        print(f"  里面有没有明文密码：{'有！' if re.search(r'[A-Za-z0-9]{6,}', g.get('hash','')) and len(g.get('hash',''))<20 else '没有（只是个指纹）✓'}")
    except Exception as e:
        print("  解析失败:", str(e)[:60])
    print("  提醒：data.json 是明文，知道路径的人能直接下。")
    print("        要连这种人也挡，换整块加密：python package.py --password 密码")
elif mode == "enc":
    code, _, r = head("/data.enc")
    try:
        d = r.json()
        print(f"  算法：{d.get('alg')}  /  {d.get('kdf')}  {d.get('iter')} 次")
        print(f"  密文长度：{len(d.get('ct', ''))} 字符")
        cn = re.findall(r"[\u4e00-\u9fff]{2,}", r.text)
        print(f"  密文里能读到的中文片段：{len(cn)} 段"
              + ("  ✓ 全是乱码" if not cn else f"  例如 {cn[:3]}"))
    except Exception as e:
        print("  解析失败:", str(e)[:60])
else:
    print("  ✗ 没密码，爬虫来了直接全拿走")

print()
print("=== ③ 缓存头 ===")
for p in ("/gate.json", "/data.json", "/data.enc", "/sw.js", "/index.html"):
    code, _, r = head(p)
    if code != 200:
        continue
    print(f"  {p:<14} {r.headers.get('Cache-Control') or '(没设)'}")

print()
print(f"  结论：{'敏感文件都拿不到 ✓' if leak == 0 else f'{leak} 个文件不该公开！'}")
print()
