#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 mp4 切成 HLS 片段 —— 这是"能播放但不能下载"的关键一步。

为什么 HLS 能挡下载：
    · 一个 mp4 就是一个文件，右键/长按就能存；
    · HLS 是一堆 6 秒小片段 + 一个播放清单，播放器一段一段拉。
      iOS 上长按视频不会出现「存储到照片」，桌面浏览器也没有"另存为"。
      （真要扒，还是能把这些片段下下来再拼回去 —— 但那已经不是"随手保存"了。）

注意：这里只「重新封装」（-c copy），不重新压缩，画质一点不掉。
      速度取决于硬盘读写，几百 MB 的一集十几秒。

用法：
    python make_hls.py --dir E:\\weike-720p --out E:\\weike-hls
    python make_hls.py --dir E:\\weike-720p --out E:\\weike-hls --seg 6
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def make_one(src, out_dir, seg):
    """一集 → out_dir/index.m3u8 + 片段。已经切过就跳过。"""
    playlist = os.path.join(out_dir, "index.m3u8")
    if os.path.isfile(playlist) and os.path.getsize(playlist) > 200:
        return "skip", 0, 0
    os.makedirs(out_dir, exist_ok=True)
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", src,
        "-c", "copy",
        "-f", "hls",
        "-hls_time", str(seg),
        "-hls_playlist_type", "vod",
        "-hls_segment_type", "fmp4",
        "-hls_fmp4_init_filename", "init.mp4",
        "-hls_segment_filename", os.path.join(out_dir, "seg_%05d.m4s"),
        playlist,
    ]
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        tail = [l for l in (r.stderr or "").splitlines() if l.strip()][-2:]
        raise RuntimeError(" / ".join(tail) or "ffmpeg 失败")
    n = len([f for f in os.listdir(out_dir) if f.startswith("seg_")])
    size = sum(os.path.getsize(os.path.join(out_dir, f))
               for f in os.listdir(out_dir))
    return "ok", n, size


def main():
    ap = argparse.ArgumentParser(description="mp4 → HLS 切片")
    ap.add_argument("--dir", required=True, help="mp4 所在目录")
    ap.add_argument("--out", required=True, help="输出目录")
    ap.add_argument("--seg", type=int, default=6, help="每片几秒，默认 6")
    ap.add_argument("--jobs", type=int, default=3, help="并行几个，默认 3")
    ap.add_argument("--force", action="store_true", help="已切过也重切")
    args = ap.parse_args()

    src_dir = args.dir if os.path.isabs(args.dir) else os.path.join(HERE, args.dir)
    out_root = args.out if os.path.isabs(args.out) else os.path.join(HERE, args.out)
    if not os.path.isdir(src_dir):
        sys.exit(f"  找不到 {src_dir}")
    os.makedirs(out_root, exist_ok=True)

    files = [f for f in sorted(os.listdir(src_dir))
             if os.path.splitext(f)[1].lower() in (".mp4", ".m4a", ".mov", ".mkv")
             and ".tmp." not in f]
    if not files:
        sys.exit("  目录里没有 mp4 / m4a")

    jobs = []
    for f in files:
        base = os.path.splitext(f)[0]
        jobs.append((f, os.path.join(src_dir, f), os.path.join(out_root, base)))

    print()
    say(f"{len(jobs)} 集 → {out_root}（每片 {args.seg} 秒，{args.jobs} 路并行）", "▸")
    print()

    done = skip = fail = 0
    segs = 0
    total = 0
    t_start = time.time()

    def work(j):
        name, src, out = j
        if args.force and os.path.isdir(out):
            for x in os.listdir(out):
                os.remove(os.path.join(out, x))
        state, n, size = make_one(src, out, args.seg)
        return name, state, n, size

    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = [ex.submit(work, j) for j in jobs]
        for fu in as_completed(futs):
            try:
                name, state, n, size = fu.result()
            except Exception as e:
                fail += 1
                print(f"  ✗ {e}", flush=True)
                continue
            if state == "skip":
                skip += 1
                say(f"已有，跳过：{name[:34]}", "=")
            else:
                done += 1
                segs += n
                total += size
                say(f"{name[:34]}  {n} 片  {size/1024**2:.0f} MB", "✓")

    used = time.time() - t_start
    print()
    say(f"新切 {done} 集，跳过 {skip} 集，失败 {fail} 集，用时 {used/60:.1f} 分钟", "★")
    if done:
        say(f"片段共 {segs} 个，合计 {total/1024**3:.2f} GB", "·")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
