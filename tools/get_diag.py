#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""看手机端上传的布局诊断（study-logs/diag/ 下最新的几条）。

配合页面上的 ?diag=1：
    手机打开 https://xuexi.bzfeicui.com/weike/?diag=1
    等 8 秒（左下角会显示一堆数字，同时自动上传一份）
    这边跑 python tools/get_diag.py 就能看到

用法：
    python tools/get_diag.py            # 最新 3 条
    python tools/get_diag.py --n 10     # 最新 10 条
    python tools/get_diag.py --raw      # 原样 json
"""
from __future__ import annotations

import argparse
import json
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
    ap = argparse.ArgumentParser(description="读布局诊断")
    ap.add_argument("--n", type=int, default=3, help="看最新几条")
    ap.add_argument("--raw", action="store_true", help="原样打印 json")
    args = ap.parse_args()

    try:
        from qcloud_cos import CosConfig, CosS3Client
    except ImportError:
        sys.exit("  缺少 cos-python-sdk-v5：pip install cos-python-sdk-v5")

    cfg = load_config(require_creds=True)
    bucket, region = cfg["bucket"], cfg["region"]
    client = CosS3Client(CosConfig(Region=region, SecretId=cfg["secret_id"],
                                   SecretKey=cfg["secret_key"], Scheme="https"))

    r = client.list_objects(Bucket=bucket, Prefix="study-logs/diag/", MaxKeys=1000)
    items = [(o["Key"], o.get("LastModified", "")) for o in (r.get("Contents") or [])]
    if not items:
        say("还没有诊断记录。手机上打开 ?diag=1 等 8 秒就有了", "!")
        return 1
    items.sort(key=lambda x: x[0], reverse=True)
    say(f"共 {len(items)} 条，下面是最新 {min(args.n, len(items))} 条", "▸")

    for key, lm in items[:args.n]:
        body = client.get_object(Bucket=bucket, Key=key)["Body"].get_raw_stream().read()
        if args.raw:
            print(body.decode("utf-8", "replace"))
            continue
        try:
            d = json.loads(body.decode("utf-8", "replace"))
        except Exception:
            print(f"  {key}  解析失败")
            continue
        print()
        print(f"  ── {key}")
        print(f"     时间   {d.get('at')}   课程 {d.get('course')}  第 {(d.get('ep') or 0) + 1} 集")
        print(f"     视口   {d.get('vw')}×{d.get('vh')}   DPR {d.get('dpr')}"
              f"   文档 {d.get('docW')}×{d.get('docH')}")
        over = ''
        try:
            if int(d.get('docW') or 0) > int(d.get('vw') or 0):
                over = '   ← 横向溢出！'
        except Exception:
            pass
        print(f"     布局   {d.get('appCls') or '普通'}{over}")
        print(f"            cols {d.get('cols')}")
        print(f"            rows {d.get('rows')}")
        print(f"     播放区 {d.get('stage')}   播放条高 {d.get('barH')}")
        print(f"     字幕   {d.get('subs')}（宽/可见宽）")
        print(f"     UA     {str(d.get('ua'))[:110]}")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
