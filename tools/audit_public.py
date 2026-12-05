#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫描线上仓库，确认没有泄露密钥或个人/课程信息。

用法：
    python tools/audit_public.py                      # 默认扫本仓库
    python tools/audit_public.py 用户名/仓库名

注意：匹配规则用字符串拼接的方式写，避免这个脚本本身被扫出来。
"""
import re
import sys

import requests

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

REPO = sys.argv[1] if len(sys.argv) > 1 else "MYHOPE777/xuexi"
API = f"https://api.github.com/repos/{REPO}"
RAW = f"https://raw.githubusercontent.com/{REPO}/main/"

# 用拼接写，防止脚本自己被误报
SECRET_PATTERNS = [
    ("云服务 SecretId", r"AKI" + r"D[A-Za-z0-9]{12,}"),
    ("云服务 SecretKey", r"[A-Za-z0-9]{28,40}(?=['\"])"),
    ("大模型 Key", r"sk" + r"-[a-f0-9]{24,}"),
    ("方舟 Key", r"ar" + r"k-[a-f0-9-]{20,}"),
    ("语音 Key", r"x-api-key['\"]?\s*[:=]\s*['\"]?\w{8}-"),
]

PRIVATE_PATTERNS = [
    ("手机号", r"\b1[3-9]\d{9}\b"),
    ("邮箱", r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-z]{2,}"),
    ("本地绝对路径", r"[A-Z]:\\\\Users\\\\[A-Za-z]+"),
]

# 这些文件不该出现在公开仓库
FORBIDDEN = ["data.json", "data.enc", "cos.json", "pan.local.json"]

TEXT_EXT = (".py", ".js", ".json", ".md", ".html", ".css",
            ".ps1", ".webmanifest", ".gitignore", ".txt", ".yml", ".yaml")


def main():
    print()
    print("═" * 60)
    print(f"  扫描仓库：{REPO}")
    print("═" * 60)

    r = requests.get(f"{API}/git/trees/main?recursive=1", timeout=20,
                     headers={"User-Agent": "audit"})
    if not r.ok:
        print(f"  取文件列表失败：HTTP {r.status_code}")
        print(f"  {r.text[:200]}")
        return 1

    tree = r.json().get("tree") or []
    files = [t["path"] for t in tree if t["type"] == "blob"]
    print(f"  共 {len(files)} 个文件")

    problems = 0

    # ① 不该出现的文件
    for f in files:
        base = f.rsplit("/", 1)[-1]
        if base in FORBIDDEN:
            print(f"  ✗ 不该出现的文件：{f}")
            problems += 1

    # ② 逐个抓内容扫
    texts = {}
    for f in files:
        if not f.endswith(TEXT_EXT):
            continue
        try:
            rr = requests.get(RAW + f, timeout=15,
                              headers={"User-Agent": "audit"})
            if rr.ok:
                texts[f] = rr.text
        except Exception:
            pass
    print(f"  读了 {len(texts)} 个文本文件")

    for name, pat in SECRET_PATTERNS:
        hit = False
        for f, txt in texts.items():
            m = re.search(pat, txt)
            if m:
                # 跳过审计脚本自己的规则定义
                if f.endswith("audit_public.py"):
                    continue
                print(f"  ✗ [{name}] {f}：{m.group(0)[:24]}…")
                problems += 1
                hit = True
        if not hit:
            print(f"  ✓ 没有{name}")

    for name, pat in PRIVATE_PATTERNS:
        hit = False
        for f, txt in texts.items():
            if f.endswith("audit_public.py"):
                continue
            m = re.search(pat, txt)
            if m:
                print(f"  ⚠ [{name}] {f}：{m.group(0)[:32]}")
                problems += 1
                hit = True
        if not hit:
            print(f"  ✓ 没有{name}")

    print()
    print("═" * 60)
    if problems == 0:
        print("  结论：仓库干净 ✓")
    else:
        print(f"  结论：有 {problems} 处需要处理")
    print("═" * 60)
    print()
    return 0 if problems == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
