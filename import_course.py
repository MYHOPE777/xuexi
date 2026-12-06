#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一条命令把整个目录的课程入库。

    python import_course.py --src "E:\\新课程"

它会依次干完：

    ① 转码       mov/hevc → 720p mp4（显卡，能并发）
    ② 识别       阿里云 Qwen，出字幕
    ③ 整理       DeepSeek，出运营视角 + 主播视角
    ④ 改名       按内容起名字，顺便把章节内的顺序排对
    ⑤ 跨课对照   找出跟已有课程说法不一致的地方
    ⑥ 网页       打包 + 传到腾讯云
    ⑦ 飞书       一集一篇推上去

不想跑某一步就关掉，比如只转码不推飞书：

    python import_course.py --src "E:\\新课程" --no-feishu

先看看会做什么，不动手：

    python import_course.py --src "E:\\新课程" --dry
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

PY = sys.executable


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def run_step(no, total, name, cmd, args_list):
    """跑一步，返回 (成功吗, 秒数)。"""
    print()
    print("  " + "═" * 60)
    say(f"[{no}/{total}] {name}", "★")
    print("  " + "═" * 60)
    t0 = time.time()
    try:
        r = subprocess.run(cmd + args_list, cwd=HERE)
        sec = time.time() - t0
        if r.returncode == 0:
            say(f"{name} 完成，{sec:.0f} 秒", "✓")
            return True, sec
        say(f"{name} 失败（退出码 {r.returncode}），{sec:.0f} 秒", "✗")
        return False, sec
    except Exception as e:
        say(f"{name} 起不来：{e}", "✗")
        return False, 0.0


def main():
    ap = argparse.ArgumentParser(
        description="一条命令把目录里的视频全部入库")
    ap.add_argument("--src", required=True, help="视频目录（会钻进子目录）")
    ap.add_argument("--out", default=os.path.join("E:\\", "转码完成"),
                    help="转好的 mp4 放哪（默认 E:\\转码完成）")

    ap.add_argument("--no-retitle", action="store_true", help="不按内容改名")
    ap.add_argument("--no-cross", action="store_true", help="不做跨课对照")
    ap.add_argument("--no-web", action="store_true", help="不打包不上传")
    ap.add_argument("--no-feishu", action="store_true", help="不推飞书")

    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--crf", type=int, default=26)
    ap.add_argument("--jobs", type=int, default=2, help="转码并发")
    ap.add_argument("--asr-jobs", type=int, default=4, help="识别并发")
    ap.add_argument("--keep-video", action="store_true", help="原视频不删")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--match", default="")

    ap.add_argument("--dry", action="store_true", help="只看看会做什么")
    ap.add_argument("--yes", action="store_true", help="不问，直接跑")
    args = ap.parse_args()

    src = os.path.abspath(args.src)
    if not os.path.isdir(src):
        raise SystemExit(f"  目录不存在：{src}")

    # ── 先把要做的事列出来 ──
    steps = []
    steps.append(("转码 + 识别 + 整理", [PY, "-u", "pipeline.py",
                    "--src", src, "--out", os.path.abspath(args.out),
                    "--height", str(args.height), "--crf", str(args.crf),
                    "--jobs", str(args.jobs), "--asr-jobs", str(args.asr_jobs)]
                  + (["--keep-video"] if args.keep_video else [])
                  + (["--limit", str(args.limit)] if args.limit else [])
                  + (["--match", args.match] if args.match else [])))
    if not args.no_retitle:
        steps.append(("按内容改名 + 修顺序", [PY, "-u", "retitle.py"]))
    if not args.no_cross:
        steps.append(("跨课对照", [PY, "-u", "cross_check.py"]))
    if not args.no_web:
        steps.append(("打包网站", [PY, "-u", "package.py"]))
        steps.append(("上传腾讯云", [PY, "-u", "cos_deploy.py", "--prune"]))
    if not args.no_feishu:
        steps.append(("推飞书", [PY, "-u", "feishu_push.py"]))

    print()
    print("  " + "═" * 60)
    print("  一条命令入库")
    print("  " + "═" * 60)
    say(f"视频目录  {src}")
    say(f"输出目录  {os.path.abspath(args.out)}")
    say(f"画质      {args.height}p crf {args.crf}")
    say(f"并发      转码 {args.jobs} 路，识别 {args.asr_jobs} 路")
    say(f"原视频    {'留着' if args.keep_video else '处理完就删'}")
    print()
    say("会依次做这些：", "▸")
    for i, (name, _) in enumerate(steps, 1):
        print(f"      {i}. {name}")

    if args.dry:
        print()
        say("只是看看，没动手。确认没问题就去掉 --dry", "▸")
        print()
        return 0

    if not args.yes:
        print()
        try:
            if input("  开始吗？(y/n) ").strip().lower() not in ("y", "yes", "是"):
                print()
                say("取消了，什么都没动")
                print()
                return 0
        except (EOFError, KeyboardInterrupt):
            return 0

    # ── 开始跑 ──
    t_all = time.time()
    results = []
    for i, (name, cmd) in enumerate(steps, 1):
        ok, sec = run_step(i, len(steps), name, cmd, [])
        results.append((name, ok, sec))
        if not ok:
            print()
            say("这一步没过，后面的先停下。把上面的报错解决了再重跑就行，"
                f"已经做完的不会重做。", "!")
            break

    # ── 汇总 ──
    print()
    print("  " + "═" * 60)
    print("  汇总")
    print("  " + "═" * 60)
    for name, ok, sec in results:
        print(f"    {'✓' if ok else '✗'} {name:<24}{sec:>7.0f} 秒")
    done = sum(1 for _, ok, _ in results if ok)
    total_sec = time.time() - t_all
    print("  " + "-" * 60)
    say(f"{done}/{len(steps)} 步成功，总共 {total_sec/60:.1f} 分钟",
        "★" if done == len(steps) else "!")
    print()

    if len(results) < len(steps):
        print("  还没做的：")
        for name, _ in steps[done:]:
            print(f"    · {name}")
        print()

    return 0 if done == len(steps) else 1


if __name__ == "__main__":
    sys.exit(main())
