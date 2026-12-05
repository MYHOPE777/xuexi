#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查 COS 部署状态。"""
import sys

import requests

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import json as _json, os as _os
_cfg = _json.load(open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "cos.json"), encoding="utf-8"))
W = f"{_cfg['bucket']}.cos-website.{_cfg['region']}.myqcloud.com"
D = (_cfg.get("domain") or "").replace("https://", "").replace("http://", "").rstrip("/")
UA = {"User-Agent": "Mozilla/5.0"}

print()
print("=== 1. 静态网站配置保存了吗 ===")
try:
    r = requests.get(f"http://{W}/", timeout=15, headers=UA)
    print(f"  HTTP {r.status_code}")
    if "NoSuchWebsiteConfiguration" in r.text:
        print("  ✗ 还是没有配置 —— 静态网站那页的「保存」没生效")
    elif r.status_code == 200:
        print("  ✓ 配置已保存，首页能返回了")
    else:
        print("  内容:", r.text[:200].replace("\n", " "))
except Exception as e:
    print("  失败:", str(e)[:100])

print()
print("=== 2. 你的域名：HTTPS ===")
for path in ("/", "/index.html", "/assets/app.js", "/sw.js"):
    url = f"https://{D}{path}"
    try:
        r = requests.get(url, timeout=15, headers=UA)
        ct = r.headers.get("Content-Type", "")[:32]
        print(f"  {path:<18} → {r.status_code}  {len(r.content):>7} 字节  {ct}")
    except requests.exceptions.SSLError:
        print(f"  {path:<18} → SSL 证书不匹配")
    except Exception as e:
        print(f"  {path:<18} → {str(e)[:70]}")

print()
print("=== 3. 你的域名：HTTP ===")
for path in ("/", "/index.html", "/data.json"):
    url = f"http://{D}{path}"
    try:
        r = requests.get(url, timeout=15, headers=UA)
        tag = ""
        if "UserCnameInvalid" in r.text:
            tag = "  ⚠ 域名未按静态网站源站绑定"
        print(f"  {path:<18} → {r.status_code}  {len(r.content):>7} 字节{tag}")
    except Exception as e:
        print(f"  {path:<18} → {str(e)[:70]}")
