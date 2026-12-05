#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 GitHub 抓取已推送的文件，确认没有泄露。"""
import json
import re
import sys

import requests

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

REPO = "MYHOPE777/xuexi"
API = f"https://api.github.com/repos/{REPO}"

SECRETS = [
    ("火山语音 Key", r"644e5d87-241c-4b63"),
    ("腾讯 SecretId", r"AKID[A-Za-z0-9]{8,}"),
    ("腾讯 SecretKey", r"f9k8KMDtOhnhOsBID"),
    ("DeepSeek Key", r"sk-[a-f0-9]{32}"),
    ("方舟 Key", r"ark-[a-f0-9-]{20,}"),
    ("AppID", r"6167720366"),
    ("存储桶号", r"1385872531"),
    ("域名", r"bzfeicui"),
]
PRIVATE = [
    ("课程品牌", r"微客|千川|话术线下课"),
    ("个人路径", r"D:\\\\微客|C:\\\\Users\\\\Administrator"),
    ("手机号", r"\b1[3-9]\d{9}\b"),
]
FORBIDDEN_FILES = ["data.json", "data.enc", "cos.json"]

print()
print("═" * 60)
print("  扫描线上仓库")
print("═" * 60)

# 取文件列表
r = requests.get(f"{API}/git/trees/main?recursive=1", timeout=20,
                 headers={"User-Agent": "check"})
tree = r.json().get("tree") or []
files = [t["path"] for t in tree if t["type"] == "blob"]
print(f"  共 {len(files)} 个文件")

bad = 0
for f in files:
    if any(f.endswith(x) or f == x for x in FORBIDDEN_FILES):
        print(f"  ✗ 不该出现的文件：{f}")
        bad += 1

# 逐个抓内容扫
raw_base = f"https://raw.githubusercontent.com/{REPO}/main/"
texts = {}
for f in files:
    if not f.endswith((".py", ".js", ".json", ".md", ".html", ".css",
                       ".ps1", ".webmanifest", ".gitignore")):
        continue
    try:
        rr = requests.get(raw_base + f, timeout=15, headers={"User-Agent": "check"})
        if rr.ok:
            texts[f] = rr.text
    except Exception:
        pass

print(f"  读了 {len(texts)} 个文本文件")
print()

hits = 0
for name, pat in SECRETS:
    for f, txt in texts.items():
        m = re.search(pat, txt)
        if m:
            print(f"  ✗ [{name}] 出现在 {f}：{m.group(0)[:30]}")
            hits += 1
if not hits:
    print("  ✓ 没有任何密钥")

print()
private_hits = 0
for name, pat in PRIVATE:
    for f, txt in texts.items():
        m = re.search(pat, txt)
        if m:
            print(f"  ⚠ [{name}] 出现在 {f}：{m.group(0)[:40]}")
            private_hits += 1
if not private_hits:
    print("  ✓ 没有个人/课程信息")

print()
print("═" * 60)
if not hits and not private_hits and not bad:
    print("  结论：仓库干净，可以公开 ✓")
else:
    print(f"  结论：有 {hits + private_hits + bad} 处需要处理")
print("═" * 60)
print()
