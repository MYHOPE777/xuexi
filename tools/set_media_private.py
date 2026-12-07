#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 media/ 下的视频/音频设成「私有读」——不给签名就打不开。

为什么要单独一步：
    桶本身是公共读（网页要能被人打开），但 media/ 里的东西不该人人可下。
    COS 支持「对象级 ACL」，正好用来只把媒体锁起来。

用法：
    python tools/set_media_private.py --course weike            # 整门课
    python tools/set_media_private.py --key "media/weike/01 xx.mp4"   # 单个
    python tools/set_media_private.py --course weike --check    # 只看现状
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from cos_deploy import load_config, say   # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="把 media/ 下的对象设成私有读")
    ap.add_argument("--course", default="", help="只处理 media/<这个课>/ 下的")
    ap.add_argument("--key", action="append", default=[], help="只处理这个 key（可多次）")
    ap.add_argument("--prefix", default="media/", help="前缀，默认 media/")
    ap.add_argument("--check", action="store_true", help="只看现状，不改")
    ap.add_argument("--public", action="store_true", help="反过来：改回公共读（后悔药）")
    args = ap.parse_args()

    try:
        from qcloud_cos import CosConfig, CosS3Client
    except ImportError:
        sys.exit("  缺少 cos-python-sdk-v5：pip install cos-python-sdk-v5")

    cfg = load_config(require_creds=True)
    bucket, region = cfg["bucket"], cfg["region"]
    client = CosS3Client(CosConfig(
        Region=region, SecretId=cfg["secret_id"],
        SecretKey=cfg["secret_key"], Scheme="https"))

    keys = list(args.key)
    if not keys:
        prefix = args.prefix + (args.course + "/" if args.course else "")
        marker = ""
        while True:
            r = client.list_objects(Bucket=bucket, Prefix=prefix,
                                    Marker=marker, MaxKeys=1000)
            for o in (r.get("Contents") or []):
                keys.append(o["Key"])
            if r.get("IsTruncated") == "true":
                marker = r.get("NextMarker", "")
            else:
                break

    if not keys:
        sys.exit(f"  {args.prefix} 下没有对象")
    say(f"共 {len(keys)} 个对象", "▸")

    acl = "public-read" if args.public else "private"
    ok = fail = 0
    for i, k in enumerate(keys, 1):
        if args.check:
            try:
                h = client.head_object(Bucket=bucket, Key=k)
                cur = h.get("x-cos-acl") or h.get("X-Cos-Acl") or "?"
                say(f"[{i}/{len(keys)}] {cur:<12} {k[-60:]}", "·")
            except Exception as e:
                say(f"[{i}/{len(keys)}] 读不到 {k[-40:]}：{str(e)[:80]}", "✗")
                fail += 1
            continue
        try:
            client.put_object_acl(Bucket=bucket, Key=k, ACL=acl)
            ok += 1
            if i <= 3 or i % 10 == 0:
                say(f"[{i}/{len(keys)}] 已设 {acl}  {k[-50:]}", "✓")
        except Exception as e:
            fail += 1
            say(f"[{i}/{len(keys)}] 失败 {k[-40:]}：{str(e)[:120]}", "✗")

    if not args.check:
        say(f"成功 {ok}，失败 {fail}", "★")
    print()
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
