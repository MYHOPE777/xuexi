#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证 COS 部署状态。"""
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import requests

cfg = json.load(open(os.path.join(HERE, "cos.json"), encoding="utf-8"))
BUCKET = cfg["bucket"]
REGION = cfg["region"]
DOMAIN = (cfg.get("domain") or "").rstrip("/")
WEBSITE = f"{BUCKET}.cos-website.{REGION}.myqcloud.com"

print()
print("═" * 62)
print("  ① 桶里的文件")
print("═" * 62)
try:
    from qcloud_cos import CosConfig, CosS3Client
    c = CosS3Client(CosConfig(Region=REGION, SecretId=cfg["secret_id"],
                              SecretKey=cfg["secret_key"], Scheme="https"))
    r = c.list_objects(Bucket=BUCKET, MaxKeys=200)
    objs = r.get("Contents") or []
    print(f"  共 {len(objs)} 个对象")
    for o in objs:
        print(f"    {o['Key']:<32} {int(o['Size'])/1024:>8.1f} KB")
except Exception as e:
    print("  列目录失败:", str(e)[:200])


def probe(url, label):
    print()
    print(f"  {label}")
    print(f"  {url}")
    try:
        r = requests.get(url, timeout=20, allow_redirects=True,
                         headers={"User-Agent": "Mozilla/5.0"})
        print(f"    HTTP {r.status_code}   {len(r.content)} 字节")
        for h in ("Content-Type", "Content-Disposition", "Cache-Control",
                  "x-cos-request-id", "Server"):
            v = r.headers.get(h)
            if v:
                print(f"    {h}: {v}")
        ct = (r.headers.get("Content-Type") or "")
        if "xml" in ct or r.content[:1] == b"<":
            body = r.text[:400]
            print(f"    返回内容: {body}")
    except Exception as e:
        print(f"    请求失败: {e}")


print()
print("═" * 62)
print("  ② 静态网站域名（COS 官方，验证内容）")
print("═" * 62)
probe(f"http://{WEBSITE}/index.html", "首页文件")
probe(f"http://{WEBSITE}/", "根路径（需要静态网站索引文档）")
probe(f"http://{WEBSITE}/data.json", "数据文件")

if DOMAIN:
    print()
    print("═" * 62)
    print("  ③ 你的自定义域名")
    print("═" * 62)
    probe(f"{DOMAIN}/index.html", "首页文件")
    probe(f"{DOMAIN}/", "根路径（需要静态网站源站）")
    probe(f"{DOMAIN}/data.json", "数据文件")
    probe(f"{DOMAIN}/assets/app.js", "脚本")
    probe(f"{DOMAIN}/sw.js", "Service Worker")

print()
