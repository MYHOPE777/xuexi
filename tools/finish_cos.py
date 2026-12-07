#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""等压片跑完 → 上传 → 改地址 → 部署，一条龙。

为什么要串起来：
    压 40 集要一个多小时，传 12 GB 要半小时。中途没人守着，
    所以做成"上一段成功才做下一段"，任何一步失败就停在那儿不往下走，
    免得出现"地址改了但视频还没传完"这种半截状态。

用法：
    python tools/finish_cos.py --course weike --dir E:\\weike-720p
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def run(cmd, **kw):
    say("跑：" + " ".join(cmd[1:]), "▸")
    r = subprocess.run(cmd, cwd=HERE, **kw)
    return r.returncode


def wait_transcode(log_path, timeout_min=180):
    """等到压片日志出现收尾那行。返回 False 表示超时。"""
    t0 = time.time()
    last = -1
    while True:
        if os.path.isfile(log_path):
            try:
                txt = open(log_path, encoding="utf-8", errors="replace").read()
            except OSError:
                txt = ""
            if "★ 新压" in txt:
                # 把收尾那两行打出来
                for line in txt.strip().splitlines()[-3:]:
                    say(line.strip(), "·")
                return True
            n = txt.count("✓ 第") + txt.count("= 第")
            if n != last:
                last = n
                say(f"压片中…… 已完成 {n} 集", "…")
        if (time.time() - t0) > timeout_min * 60:
            say(f"等了 {timeout_min} 分钟还没压完，放弃", "✗")
            return False
        time.sleep(30)


def main():
    ap = argparse.ArgumentParser(description="压片后的一条龙")
    ap.add_argument("--course", required=True)
    ap.add_argument("--dir", required=True, help="压片产出目录")
    ap.add_argument("--site", default="https://xuexi.bzfeicui.com")
    ap.add_argument("--log", default="", help="压片日志路径，默认 <dir>\\_压片日志.txt")
    ap.add_argument("--timeout", type=int, default=180, help="等压片的分钟数上限")
    args = ap.parse_args()

    d = args.dir if os.path.isabs(args.dir) else os.path.join(HERE, args.dir)
    log = args.log or os.path.join(d, "_压片日志.txt")

    print()
    say("① 等压片收尾", "▸")
    if not wait_transcode(log, args.timeout):
        return 1

    print()
    say("② 上传到 COS", "▸")
    rc = run([sys.executable, "-u", "upload_media.py",
              "--course", args.course, "--dir", d])
    if rc != 0:
        say("上传没全成功，先不部署（地址改了一半会更麻烦）", "✗")
        return 1

    print()
    say("③ 把视频地址写进课程数据", "▸")
    rc = run([sys.executable, "-u", "build_courses.py", args.course,
              "--media-url", args.site])
    if rc != 0:
        say("打包失败", "✗")
        return 1

    print()
    say("④ 部署到 COS", "▸")
    rc = run([sys.executable, "-u", "cos_deploy.py", "--prune"])
    if rc != 0:
        say("部署失败", "✗")
        return 1

    print()
    say("全流程完成：视频在云上，点开就播", "★")
    say(f"抽查：{args.site}/{args.course}/", "→")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
