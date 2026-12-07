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
import io
import json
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


def save_course_data(idx, total, name):
    """把这次跑出来的 data.json 存进 courses/<课程id>/。

    这一步很关键：以前所有课共用项目根的一份 data.json，
    导新课就把老课覆盖了。现在一门课一份，互不影响。
    """
    print()
    print(f"  [{idx}/{total}] {name}")
    print("  " + "─" * 56)
    t0 = time.time()
    src = os.path.join(HERE, "data.json")
    if not os.path.exists(src):
        say("没有 data.json，pipeline 可能没跑完", "✗")
        return False, time.time() - t0
    try:
        with io.open(src, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        say(f"data.json 读不了：{e}", "✗")
        return False, time.time() - t0
    os.makedirs(cdir, exist_ok=True)
    with io.open(cdata, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    n = len(data.get("episodes") or [])
    say(f"存到 courses/{course}/data.json（{n} 集，"
        f"{os.path.getsize(cdata)/1024/1024:.2f} MB）", "✓")
    # 课程名如果还没有 course.json，给个默认的
    mp = os.path.join(cdir, "course.json")
    if not os.path.exists(mp):
        with io.open(mp, "w", encoding="utf-8") as f:
            json.dump({"name": course, "teacher": "", "desc": ""},
                      f, ensure_ascii=False, indent=1)
        say(f"建了 courses/{course}/course.json（想改显示名就编辑它）", "▸")
    return True, time.time() - t0


def main():
    ap = argparse.ArgumentParser(
        description="一条命令把目录里的视频全部入库")
    ap.add_argument("--src", required=True, help="视频目录（会钻进子目录）")
    ap.add_argument("--course", default="",
                    help="课程 id（courses/<id>/）。不同老师不同课必须分开，"
                         "不然会串到同一份数据里")
    ap.add_argument("--out", default="",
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

    # ── 课程 id ──
    # 每门课一份数据、一个输出目录。以前默认都往 E:\转码完成 里塞，
    # 结果不同老师的课串在一起 —— 就是这么混的。
    course = (args.course or "").strip()
    if not course:
        course = os.path.basename(src.rstrip("\\/"))
    course = "".join(c for c in course if c.isalnum() or c in "-_") or "course"
    cdir = os.path.join(HERE, "courses", course)
    cdata = os.path.join(cdir, "data.json")

    # 输出目录默认跟着课程走
    if not args.out:
        args.out = os.path.join("E:\\", "转码完成", course)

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
        # 先把这次的数据存进 courses/<id>/，再按课程打包
        steps.append(("存这门课的数据", None))
        steps.append(("打包网站（多课程）", [PY, "-u", "build_courses.py", course]))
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
        # cmd 为 None 表示这一步是「把数据存到 courses/<id>/」
        if cmd is None:
            ok, sec = save_course_data(i, len(steps), name)
        else:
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
