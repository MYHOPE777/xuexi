#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
管理员一键发布

用法：
    python publish.py                          # 处理 + 校验
    python publish.py --nas "\\\\NAS\\share\\course"   # 处理 + 校验 + 推送到 NAS
    python publish.py --check-only             # 只校验，不处理
    python publish.py --no-ai                  # 跳过 AI 总结（省钱）
    python publish.py --no-transcribe          # 只处理已有字幕的
    python publish.py --proofread              # 顺便校对错别字（会调 API）
    python publish.py --force                  # 重新生成 AI 总结

做的事：
    1. 环境体检（ffmpeg / python / 视频目录）
    2. 调 build.py：转码 → 转写 → AI 总结（已处理的自动跳过）
    3. 校验产物完整性
    4. 可选：推送到 NAS（自动排除 课程/ 目录联接，不会误传原始视频）
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

# 读 keys.env（密钥集中在那一个文件里，换机器拷一份就够）
try:
    sys.path.insert(0, HERE)
    import envfile
    envfile.load()
except Exception:
    pass

# 控制台颜色（Windows Terminal / pwsh 都认）
try:
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

NO_COLOR = os.environ.get("NO_COLOR") or not sys.stdout.isatty()


def c(text, code):
    if NO_COLOR:
        return str(text)
    return f"\033[{code}m{text}\033[0m"


def say(msg, color="0"):
    print("  " + c(msg, color), flush=True)


def title(t):
    print()
    print(c("  " + "─" * 58, "90"))
    print(c("  " + t, "96"))
    print(c("  " + "─" * 58, "90"))


# ══════════════════════ 1. 环境体检 ══════════════════════

def check_env():
    title("环境检查")

    ok = True
    for exe, why in (("ffmpeg", "转码和抽音频"), ("ffprobe", "读取视频信息")):
        if shutil.which(exe):
            say(f"{exe:<10} OK", "92")
        else:
            say(f"{exe:<10} 缺失 —— {why}都要它", "91")
            ok = False

    py = sys.version_info
    say(f"python     OK  {py.major}.{py.minor}.{py.micro}", "92")

    course = os.path.join(HERE, "课程")
    if not os.path.isdir(course):
        say("视频目录 课程\\ 不存在", "91")
        return None

    # 判断是不是目录联接，并显示真实位置
    real = os.path.realpath(course)
    kind = "  (目录联接)" if real != os.path.abspath(course) else ""
    say(f"视频目录   {real}{kind}", "90")

    exts = {".mp4", ".mkv", ".mov", ".m4v", ".flv", ".avi", ".ts", ".wmv", ".webm"}
    vids = []
    for root, _dirs, files in os.walk(course):
        for n in files:
            if os.path.splitext(n)[1].lower() in exts:
                vids.append(os.path.join(root, n))

    if not vids:
        say("视频目录里没有视频", "93")
        return None

    total = sum(os.path.getsize(v) for v in vids) / (1 << 30)
    say(f"发现 {len(vids)} 个视频，共 {total:.2f} GB", "92")
    return course


# ══════════════════════ 2. 调 build.py ══════════════════════

def run_build(args):
    title("开始处理")

    cmd = [sys.executable, "-u", "build.py"]
    if not args.no_transcribe:
        cmd.append("--transcribe")
    if not args.no_ai:
        cmd += ["--summarize"]
    if args.proofread and not args.no_ai:
        cmd.append("--proofread")
    if args.force:
        cmd.append("--force")

    if len(cmd) == 2:
        say("只做转码（没给 --transcribe / --summarize）", "93")
    else:
        say("build.py " + " ".join(cmd[3:]), "90")
    print()

    r = subprocess.run(cmd, cwd=HERE)
    if r.returncode != 0:
        say(f"build.py 失败，退出码 {r.returncode}", "91")
        return False
    return True


# ══════════════════════ 3. 校验 ══════════════════════

def validate():
    title("产物校验")

    p = os.path.join(HERE, "data.json")
    if not os.path.exists(p):
        say("data.json 不存在", "91")
        return False

    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        say(f"data.json 解析失败：{e}", "91")
        return False

    eps = data.get("episodes") or []
    say(f"课程：{data.get('course', '?')}", "97")
    say(f"集数：{len(eps)}", "97")
    print()

    bad = 0
    for e in eps:
        flags = []

        # 视频
        vw = e.get("videoWeb")
        if vw and os.path.exists(os.path.join(HERE, vw)):
            mb = os.path.getsize(os.path.join(HERE, vw)) / (1 << 20)
            flags.append(f"视频{mb:.0f}MB")
        elif vw:
            flags.append("视频✗文件丢失")
            bad += 1
        else:
            flags.append("视频✗")
            bad += 1

        # 字幕
        cues = e.get("cues") or []
        if cues:
            flags.append(f"字幕{len(cues)}句")
        else:
            flags.append("字幕✗")
            bad += 1

        # 总结
        ai = e.get("ai")
        if ai:
            flags.append(f"总结{len(ai.get('sections') or [])}段")
        else:
            flags.append("总结—")

        line = f"[{e.get('id','??')}] {e.get('title','?')}   " + "  ".join(flags)
        color = "93" if "✗" in line else "90"
        say(line, color)

    # 统计体积
    def dir_size(d):
        p = os.path.join(HERE, d)
        if not os.path.isdir(p):
            return 0, 0
        n, s = 0, 0
        for root, _d, files in os.walk(p):
            for f in files:
                fp = os.path.join(root, f)
                if os.path.isfile(fp):
                    n += 1
                    s += os.path.getsize(fp)
        return n, s

    _, vbytes = dir_size("课程-通用")
    _, sbytes = dir_size("01-字幕")
    ncache, _ = dir_size("asr_cache")
    dkb = os.path.getsize(p) / 1024

    print()
    say(f"视频 {vbytes/(1<<30):.2f} GB   字幕 {sbytes/1024:.0f} KB   "
        f"data.json {dkb:.0f} KB   转写缓存 {ncache} 份", "97")

    if bad:
        say(f"有 {bad} 项不完整", "91")
        return False
    say("全部完整 ✓", "92")
    return True


# ══════════════════════ 4. 推送到 NAS ══════════════════════

# 只推这些。注意：绝不能带上 课程/（那是指向原始视频的目录联接，会多传几个 GB）
DEPLOY_ITEMS = [
    "index.html", "review.html", "sw.js", "manifest.webmanifest",
    "data.json", "assets", "课程-通用", "01-字幕", "asr_cache",
]

SKIP_NAMES = {"__pycache__", ".DS_Store", "Thumbs.db"}


def _robocopy(src, dst):
    """用 robocopy 镜像目录，比 shutil 快很多（大视频尤其明显）。"""
    if not shutil.which("robocopy"):
        return None
    r = subprocess.run(
        ["robocopy", src, dst, "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/NP",
         "/R:2", "/W:1", "/XD", "__pycache__"],
        capture_output=True, text=True, errors="replace")
    # robocopy 退出码 <8 都算成功
    return r.returncode is not None and r.returncode < 8


def _shutil_copy(src, dst):
    ignore = shutil.ignore_patterns(*SKIP_NAMES)
    shutil.copytree(src, dst, dirs_exist_ok=True, ignore=ignore)


def push_to_nas(nas):
    title(f"推送到 NAS：{nas}")

    if not os.path.isdir(nas):
        say("目标路径不存在（NAS 没挂载？先连上）", "91")
        return False

    items = [i for i in DEPLOY_ITEMS if os.path.exists(os.path.join(HERE, i))]
    missing = [i for i in DEPLOY_ITEMS if i not in items]
    say("推送：" + "、".join(items), "90")
    if missing:
        say("跳过（不存在）：" + "、".join(missing), "93")
    say("排除：课程\\（原始视频联接）、*.py、tools\\、_shots\\", "90")
    print()

    t0 = time.time()
    fail = 0
    for item in items:
        src = os.path.join(HERE, item)
        dst = os.path.join(nas, item)
        print(f"  → {item}", end="", flush=True)

        try:
            if os.path.isdir(src):
                done = _robocopy(src, dst)
                if done is None:
                    _shutil_copy(src, dst)
                elif not done:
                    raise RuntimeError("robocopy 失败")
            else:
                os.makedirs(os.path.dirname(dst) or nas, exist_ok=True)
                shutil.copy2(src, dst)
            print(c("  ok", "92"))
        except Exception as e:
            print(c(f"  失败：{e}", "91"))
            fail += 1

    el = time.time() - t0
    print()
    if fail:
        say(f"{fail} 项失败，用时 {el:.0f} 秒", "91")
        return False
    say(f"推送完成，用时 {el:.0f} 秒", "92")
    say("同事现在打开 NAS 地址就能看到新内容", "97")
    return True


# ══════════════════════ 主流程 ══════════════════════

def main():
    ap = argparse.ArgumentParser(description="管理员一键发布")
    ap.add_argument("--nas", default="", metavar="路径",
                    help="推送到这个路径（NAS 共享目录）")
    ap.add_argument("--check-only", action="store_true", help="只校验，不处理")
    ap.add_argument("--no-ai", action="store_true", help="跳过 AI 总结（省钱）")
    ap.add_argument("--no-transcribe", action="store_true", help="只处理已有字幕的")
    ap.add_argument("--proofread", action="store_true",
                    help="顺便校对错别字（会调 API，按需开）")
    ap.add_argument("--force", action="store_true", help="重新生成 AI 总结")
    args = ap.parse_args()

    os.chdir(HERE)

    if not check_env():
        sys.exit(1)

    if not args.check_only:
        if not run_build(args):
            sys.exit(1)

    ok = validate()

    if args.nas:
        pushed = push_to_nas(args.nas)
        ok = ok and pushed

    title("完成")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
