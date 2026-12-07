#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把一门课的视频压小一份，专门给云上用。

为什么要压：
    45 GB 原件放云上，一小时要 1 块钱流量费，手机上也看不出多清楚；
    压到 720p/24fps 之后 10 GB，一小时 2 毛，手机上几乎看不出区别。

用法：
    python make_small.py --course weike --out E:\\weike-720p
    python make_small.py --course weike --out E:\\weike-720p --height 540 --cq 30

说明：
    · 用的是显卡编码（nvenc），实测 20 倍速，24 小时课程约 40 分钟
    · 声音统一压成 64k 单声道（讲课内容，听不出差别，体积只有原来 1/4）
    · 已有且时长对的自动跳过，中断了重跑就行
"""
from __future__ import annotations

import argparse
import json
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

DUR_TOLERANCE = 2.0


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def src_path(p):
    s = str(p or "").strip()
    if len(s) > 1 and s[1] == ":":
        return s.replace("/", os.sep)
    return ""


def probe_duration(path):
    """读时长（秒）。读不出来返回 0。"""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            capture_output=True, text=True, timeout=60).stdout.strip()
        return float(out)
    except Exception:
        return 0.0


def encode(src, dst, height, fps, cq, abr):
    """一集：缩到 height，fps 帧，显卡编码。

    先写 .tmp.mp4 再改名 —— 扩展名必须还是 .mp4，
    否则 ffmpeg 猜不出要封装成什么格式，会报 Invalid argument。
    """
    tmp = dst + ".tmp.mp4"
    vf = f"scale=-2:{height}"
    if fps:
        vf += f",fps={fps}"
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-hwaccel", "cuda", "-i", src,
        "-vf", vf,
        "-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq",
        "-rc", "vbr", "-b:v", "0", "-cq", str(cq), "-spatial-aq", "1",
        "-c:a", "aac", "-b:a", abr, "-ac", "1",
        "-movflags", "+faststart",
        tmp,
    ]
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        try:
            os.remove(tmp)
        except OSError:
            pass
        tail = [ln for ln in (r.stderr or "").strip().splitlines() if ln.strip()][-3:]
        raise RuntimeError(" / ".join(tail) or "ffmpeg 失败")
    os.replace(tmp, dst)
    return time.time() - t0


def main():
    ap = argparse.ArgumentParser(description="压一份给云上用的视频")
    ap.add_argument("--course", required=True, help="课程 id，例如 weike")
    ap.add_argument("--out", required=True, help="输出目录")
    ap.add_argument("--height", type=int, default=720, help="短边像素，默认 720")
    ap.add_argument("--fps", type=int, default=24, help="帧率，默认 24（0 = 保持原样）")
    ap.add_argument("--cq", type=int, default=28, help="质量参数，越小越清晰越大，默认 28")
    ap.add_argument("--abr", default="64k", help="声音码率，默认 64k 单声道")
    ap.add_argument("--jobs", type=int, default=2, help="并行几个，默认 2")
    ap.add_argument("--force", action="store_true", help="已经有也重压")
    args = ap.parse_args()

    dp = os.path.join(HERE, "courses", args.course, "data.json")
    if not os.path.isfile(dp):
        sys.exit(f"  找不到 {dp}")
    data = json.load(open(dp, encoding="utf-8"))
    if data.get("audioOnly"):
        sys.exit("  这是纯音频课，没有视频可压")

    out = args.out if os.path.isabs(args.out) else os.path.join(HERE, args.out)
    os.makedirs(out, exist_ok=True)

    jobs = []
    for e in data.get("episodes", []):
        src = src_path(e.get("videoWeb") or e.get("video"))
        if not src or not os.path.isfile(src):
            say(f"源文件不在，跳过：{e.get('id')}", "!")
            continue
        name = os.path.basename(src)
        dst = os.path.join(out, name)
        jobs.append((e.get("id"), src, dst))

    print()
    say(f"课程 {data.get('course')}　{len(jobs)} 集 → {out}", "▸")
    say(f"规格 {args.height}p / {args.fps or '原'}fps / cq{args.cq}　"
        f"{args.jobs} 路并行", "▸")
    print()

    done = skip = fail = 0
    total_bytes = 0
    t_start = time.time()

    def work(item):
        eid, src, dst = item
        sdur = probe_duration(src)
        if not args.force and os.path.exists(dst):
            ddur = probe_duration(dst)
            if sdur and ddur and abs(sdur - ddur) <= DUR_TOLERANCE:
                return ("skip", eid, os.path.getsize(dst), sdur, 0.0)
            if not sdur and os.path.getsize(dst) > 0:
                return ("skip", eid, os.path.getsize(dst), 0.0, 0.0)
        cost = encode(src, dst, args.height, args.fps, args.cq, args.abr)
        return ("ok", eid, os.path.getsize(dst), sdur, cost)

    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = {ex.submit(work, j): j for j in jobs}
        for f in as_completed(futs):
            eid = futs[f][0]
            try:
                state, _eid, size, sdur, cost = f.result()
            except Exception as exc:
                fail += 1
                say(f"第 {eid} 集失败：{exc}", "✗")
                continue
            total_bytes += size
            mb = size / 1024 / 1024
            speed = (sdur / cost) if cost and sdur else 0
            if state == "skip":
                skip += 1
                say(f"第 {eid} 集 已有 {mb:7.1f} MB　跳过", "=")
            else:
                done += 1
                say(f"第 {eid} 集 {mb:7.1f} MB　{speed:4.1f}× 实时　"
                    f"{cost:5.0f}s", "✓")

    used = time.time() - t_start
    print()
    say(f"新压 {done} 集，跳过 {skip} 集，失败 {fail} 集，用时 {used/60:.1f} 分钟", "★")
    say(f"合计 {total_bytes/1024**3:.2f} GB"
        f"（每个小时约 {total_bytes/1024**3/23.9:.2f} GB 的参考值仅限本课）", "·")
    if fail:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
