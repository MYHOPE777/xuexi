#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把压好的视频/音频传到 COS 的 media/<课程>/ 下。

为什么要单独一个脚本：
    cos_deploy.py 是传网站文件的（几 MB，put_object 够用）；
    视频动辄几百 MB，必须分片 + 多线程，不然一定超时。

用法：
    python upload_media.py --course weike --dir E:\\weike-720p
    python upload_media.py --course weike --dir E:\\weike-720p --limit 1   # 先试一个
    python upload_media.py --course weike --dir E:\\weike-720p --force     # 大小一样也重传

已经传过的不重复传（比大小），中断了重跑就行。
"""
from __future__ import annotations

import argparse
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

from cos_deploy import load_config, say   # noqa: E402

MEDIA_EXT = {".mp4", ".m4a", ".mov", ".mkv", ".mp3"}
CONTENT_TYPE = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
}
CACHE = "public, max-age=604800"     # 同一个视频看第二遍不再走网络


def human(n):
    return f"{n/1024/1024:.1f} MB" if n < 1024**3 else f"{n/1024**3:.2f} GB"


def main():
    ap = argparse.ArgumentParser(description="上传视频/音频到 COS")
    ap.add_argument("--course", required=True, help="课程 id，传到 media/<id>/ 下")
    ap.add_argument("--dir", required=True, help="本地目录（make_small.py 的产出）")
    ap.add_argument("--limit", type=int, default=0, help="只传前 N 个（试水用）")
    ap.add_argument("--force", action="store_true", help="云端已有同大小也重传")
    ap.add_argument("--part", type=int, default=8, help="分片大小 MB，默认 8")
    ap.add_argument("--threads", type=int, default=4, help="分片并发，默认 4")
    ap.add_argument("--acl", default="private",
                    help="对象权限，默认 private（要签名才读）；填 default 则跟桶一致")
    args = ap.parse_args()

    try:
        from qcloud_cos import CosConfig, CosS3Client
    except ImportError:
        sys.exit("  缺少 cos-python-sdk-v5：pip install cos-python-sdk-v5")

    cfg = load_config(require_creds=True)
    src = args.dir if os.path.isabs(args.dir) else os.path.join(HERE, args.dir)
    if not os.path.isdir(src):
        sys.exit(f"  目录不存在：{src}")

    files = []
    for name in sorted(os.listdir(src)):
        p = os.path.join(src, name)
        if not os.path.isfile(p):
            continue
        if name.endswith(".tmp.mp4"):
            continue
        if os.path.splitext(name)[1].lower() not in MEDIA_EXT:
            continue
        files.append((name, p))
    if args.limit:
        files = files[:args.limit]
    if not files:
        sys.exit("  目录里没有可上传的媒体文件")

    prefix = f"media/{args.course}"
    bucket, region = cfg["bucket"], cfg["region"]
    client = CosS3Client(CosConfig(
        Region=region, SecretId=cfg["secret_id"],
        SecretKey=cfg["secret_key"], Scheme="https"))

    print()
    print(f"  存储桶 : {bucket}  ({region})")
    print(f"  目标   : {prefix}/")
    print(f"  文件数 : {len(files)}")
    print("  " + "─" * 58)

    ok = skip = fail = 0
    moved = 0
    t_all = time.time()

    for i, (name, p) in enumerate(files, 1):
        key = f"{prefix}/{name}"
        size = os.path.getsize(p)
        ctype = CONTENT_TYPE.get(os.path.splitext(name)[1].lower(), "application/octet-stream")

        if not args.force:
            try:
                head = client.head_object(Bucket=bucket, Key=key)
                remote = int(head.get("Content-Length") or 0)
                if remote == size:
                    skip += 1
                    say(f"[{i}/{len(files)}] 已在云端 {human(size):>10}  {name}", "=")
                    continue
            except Exception:
                pass                      # 不存在，正常往下走

        t0 = time.time()
        try:
            client.upload_file(
                Bucket=bucket, Key=key, LocalFilePath=p,
                PartSize=args.part, MAXThread=args.threads, EnableMD5=False,
                ContentType=ctype, CacheControl=CACHE,
                # 私有读：不给签名就打不开，链接被转发出去也会过期
                ACL=args.acl,
            )
        except Exception as e:
            fail += 1
            say(f"[{i}/{len(files)}] 失败 {name}：{str(e)[:160]}", "✗")
            continue

        cost = max(0.001, time.time() - t0)
        speed = size / cost / 1024 / 1024
        ok += 1
        moved += size
        say(f"[{i}/{len(files)}] {human(size):>10}  {speed:5.1f} MB/s  "
            f"{cost:5.0f}s  {name}", "✓")

    used = time.time() - t_all
    print()
    print("  " + "─" * 58)
    say(f"新传 {ok} 个，已存在 {skip} 个，失败 {fail} 个，用时 {used/60:.1f} 分钟", "★")
    if moved:
        say(f"这次传了 {human(moved)}，平均 {moved/used/1024/1024:.1f} MB/s", "·")
    say(f"访问前缀：{cfg.get('domain','').rstrip('/')}/{prefix}/", "→")
    print()
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
