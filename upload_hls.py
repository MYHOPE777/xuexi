#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 HLS 切片传上云（media/<课程>-hls/<集名>/ 下）。

一集 = 一个目录：index.m3u8 + init.mp4 + 几百个 seg_*.m4s。
分片小（几十~几百 KB），并发传比大文件快。

用法：
    python upload_hls.py --course weike --dir E:\\weike-hls
    python upload_hls.py --course weike --dir E:\\weike-hls --only "05 流量断线"
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from cos_deploy import load_config, say   # noqa: E402

CT = {
    ".m3u8": "application/vnd.apple.mpegurl",
    ".m4s": "video/iso.segment",
    ".mp4": "video/mp4",
}
CACHE = "public, max-age=604800"


def human(n):
    return f"{n/1024/1024:.1f} MB" if n < 1024**3 else f"{n/1024**3:.2f} GB"


def main():
    ap = argparse.ArgumentParser(description="上传 HLS 切片")
    ap.add_argument("--course", required=True)
    ap.add_argument("--dir", required=True)
    ap.add_argument("--only", default="", help="只传名字里含这段字符的集")
    ap.add_argument("--threads", type=int, default=8, help="并发数，默认 8")
    ap.add_argument("--wipe", action="store_true",
                    help="先删掉这个前缀下的旧对象（切片的切割参数变了才需要）")
    args = ap.parse_args()

    try:
        from qcloud_cos import CosConfig, CosS3Client
    except ImportError:
        sys.exit("  缺少 cos-python-sdk-v5")

    cfg = load_config(require_creds=True)
    bucket, region = cfg["bucket"], cfg["region"]
    root = args.dir if os.path.isabs(args.dir) else os.path.join(HERE, args.dir)
    if not os.path.isdir(root):
        sys.exit(f"  找不到 {root}")

    prefix = f"media/{args.course}-hls"
    client = CosS3Client(CosConfig(Region=region, SecretId=cfg["secret_id"],
                                   SecretKey=cfg["secret_key"], Scheme="https"))

    eps = sorted(d for d in os.listdir(root)
                 if os.path.isdir(os.path.join(root, d)))
    if args.only:
        eps = [e for e in eps if args.only in e]
    if not eps:
        sys.exit("  没有可传的集")

    print()
    say(f"{len(eps)} 集 → {prefix}/", "▸")

    if args.wipe:
        old = []
        marker = ""
        while True:
            r = client.list_objects(Bucket=bucket, Prefix=prefix + "/",
                                    Marker=marker, MaxKeys=1000)
            for o in (r.get("Contents") or []):
                old.append(o["Key"])
            if r.get("IsTruncated") == "true":
                marker = r.get("NextMarker", "")
            else:
                break
        say(f"先删掉旧对象 {len(old)} 个…", "▸")

        def rm(k):
            client.delete_object(Bucket=bucket, Key=k)

        with ThreadPoolExecutor(max_workers=max(1, args.threads)) as ex:
            list(ex.map(rm, old))
        say("旧对象清空", "✓")

    total_files = total_bytes = ok = skip = fail = 0
    t_all = time.time()

    for ep in eps:
        ep_dir = os.path.join(root, ep)
        files = sorted(os.listdir(ep_dir))
        size = sum(os.path.getsize(os.path.join(ep_dir, f)) for f in files)
        total_files += len(files)
        total_bytes += size
        say(f"{ep[:34]}  {len(files)} 个文件  {human(size)}", "▸")

        def up(fname):
            p = os.path.join(ep_dir, fname)
            key = f"{prefix}/{ep}/{fname}"
            sz = os.path.getsize(p)
            try:
                head = client.head_object(Bucket=bucket, Key=key)
                if int(head.get("Content-Length") or 0) == sz:
                    return "skip", sz
            except Exception:
                pass
            ctype = CT.get(os.path.splitext(fname)[1].lower(),
                           "application/octet-stream")
            with open(p, "rb") as fh:
                client.put_object(Bucket=bucket, Key=key, Body=fh,
                                  ContentType=ctype, CacheControl=CACHE,
                                  ACL="private")
            return "ok", sz

        with ThreadPoolExecutor(max_workers=max(1, args.threads)) as ex:
            futs = [ex.submit(up, f) for f in files]
            for fu in as_completed(futs):
                try:
                    st, _sz = fu.result()
                    if st == "ok":
                        ok += 1
                    else:
                        skip += 1
                except Exception as e:
                    fail += 1
                    if fail <= 3:
                        say(f"  失败：{str(e)[:110]}", "✗")

    used = time.time() - t_all
    print()
    say(f"新传 {ok}，已存在 {skip}，失败 {fail}，用时 {used/60:.1f} 分钟", "★")
    say(f"合计 {total_files} 个文件 {human(total_bytes)}", "·")
    say(f"播放清单示例：{cfg.get('domain','').rstrip('/')}/{prefix}/{eps[0]}/index.m3u8", "→")
    print()
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
