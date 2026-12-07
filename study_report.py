#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一条命令：从 COS 把学员记录拉下来 → 分析 → 出报告。

不用去控制台一个个点。跑这一条就行：

    python study_report.py

它会：
    ① 列出 COS 里 study-logs/ 下的所有上报
    ② 下载到 学情记录/（本地留一份，下次只下新的）
    ③ 调用 merge_study_log.py 生成报告

想只看不下载：
    python study_report.py --dry

想清掉本地缓存重新下：
    python study_report.py --refresh
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    import envfile
    envfile.load()
except Exception:
    pass

CACHE = os.path.join(HERE, "学情记录")
PREFIX = "study-logs/"


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def list_remote(client, bucket):
    """把 study-logs 下所有对象列出来。"""
    out, marker = [], ""
    while True:
        kw = {"Bucket": bucket, "MaxKeys": 1000, "Prefix": PREFIX}
        if marker:
            kw["Marker"] = marker
        r = client.list_objects(**kw)
        batch = r.get("Contents") or []
        out.extend(batch)
        if r.get("IsTruncated") != "true" or not batch:
            break
        marker = batch[-1]["Key"]
    return out


def main():
    ap = argparse.ArgumentParser(description="拉取并分析学员学习记录")
    ap.add_argument("--out", default=CACHE, help="本地缓存目录")
    ap.add_argument("--refresh", action="store_true", help="清掉缓存重新下")
    ap.add_argument("--dry", action="store_true", help="只列出，不下载")
    ap.add_argument("--top", type=int, default=30)
    args = ap.parse_args()

    print()
    print("  " + "═" * 62)
    print("  学员学习记录")
    print("  " + "═" * 62)

    try:
        from qcloud_cos import CosConfig, CosS3Client
    except ImportError:
        raise SystemExit("  没装 SDK：pip install cos-python-sdk-v5")

    region = os.environ.get("COS_REGION", "ap-chengdu")
    bucket = os.environ.get("COS_BUCKET", "")
    if not bucket:
        raise SystemExit("  keys.env 里没有 COS_BUCKET")

    client = CosS3Client(CosConfig(
        Region=region,
        SecretId=os.environ["COS_SECRET_ID"],
        SecretKey=os.environ["COS_SECRET_KEY"]))

    try:
        items = list_remote(client, bucket)
    except Exception as e:
        say(f"列不出来：{type(e).__name__}: {str(e)[:140]}", "✗")
        return 1

    if not items:
        say("还没有任何上报", "!")
        print()
        say("学员在网页上点术语后会自动上报。", "▸")
        say("如果刚部署，等有人用一段时间再看。", "▸")
        print()
        return 0

    # 按日期分组统计
    days = {}
    for o in items:
        parts = o["Key"].split("/")
        d = parts[1] if len(parts) > 2 else "?"
        days.setdefault(d, []).append(o)
    total_size = sum(int(o["Size"]) for o in items)

    say(f"共 {len(items)} 条上报，{total_size/1024:.0f} KB", "★")
    for d in sorted(days):
        n = len(days[d])
        sz = sum(int(o["Size"]) for o in days[d]) / 1024
        print(f"    {d}   {n:>3} 个学员   {sz:>6.1f} KB")

    # 最新几条
    latest = sorted(items, key=lambda o: o["LastModified"])[-5:]
    print()
    say("最近的几次：", "▸")
    for o in reversed(latest):
        print(f"    {o['LastModified'][:19]}  {o['Key'].split('/')[-1]}  "
              f"{o['Size']} 字节")

    if args.dry:
        print()
        say("只看没下。去掉 --dry 就会下载并出报告", "▸")
        print()
        return 0

    # ── 下载 ──
    out_dir = os.path.abspath(args.out)
    if args.refresh and os.path.isdir(out_dir):
        import shutil
        shutil.rmtree(out_dir)
        say("清掉本地缓存", "▸")
    os.makedirs(out_dir, exist_ok=True)

    print()
    say(f"下载到 {out_dir}", "▸")
    got = skip = 0
    for o in items:
        key = o["Key"]
        name = key.replace("/", "_")
        dst = os.path.join(out_dir, name)
        if os.path.exists(dst) and os.path.getsize(dst) == int(o["Size"]):
            skip += 1
            continue
        try:
            r = client.get_object(Bucket=bucket, Key=key)
            body = r["Body"].get_raw_stream().read()
            with open(dst, "wb") as f:
                f.write(body)
            got += 1
        except Exception as e:
            say(f"  {name} 失败：{str(e)[:60]}", "!")
    say(f"新下载 {got} 个，已有 {skip} 个", "✓")

    # ── 分析 ──
    print()
    print("  " + "═" * 62)
    import subprocess
    rows = [os.path.join(out_dir, n) for n in os.listdir(out_dir)
            if n.endswith(".json")]
    cmd = [sys.executable, "-u", "merge_study_log.py", "--top", str(args.top)] + rows
    subprocess.run(cmd, cwd=HERE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
