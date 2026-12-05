#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
环境体检

换电脑、第一次跑、报错排查 —— 都先跑这个。

    python doctor.py

它会告诉你：
    · Python 版本够不够
    · ffmpeg 装没装
    · 各个 Python 包齐不齐
    · 密钥配没配
    · 目录和数据在不在

缺什么会直接给对应的安装命令（Windows / Mac 分开写）。
"""
from __future__ import annotations

import importlib
import os
import platform
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# 读 keys.env（密钥集中在那一个文件里，换机器拷一份就够）
try:
    sys.path.insert(0, HERE)
    import envfile
    envfile.load()
except Exception:
    pass

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform.startswith("win")
IS_LINUX = sys.platform.startswith("linux")
OS_NAME = "macOS" if IS_MAC else ("Windows" if IS_WIN else "Linux")

OK, WARN, BAD = "✓", "!", "✗"
problems = []


def line(tag, text, color=""):
    mark = {"✓": "92", "!": "93", "✗": "91", "·": "90"}.get(tag, "0")
    try:
        print(f"  \033[{mark}m{tag}\033[0m {text}", flush=True)
    except Exception:
        print(f"  {tag} {text}", flush=True)


def section(title):
    print()
    print("  " + "─" * 56)
    print(f"  {title}")
    print("  " + "─" * 56)


def need(msg):
    problems.append(msg)


# ══════════════════════ 1. 系统 ══════════════════════

section("系统")

line("·", f"操作系统  {OS_NAME}  ({platform.machine()})")
line("·", f"项目目录  {HERE}")

py = sys.version_info
ver = f"{py.major}.{py.minor}.{py.micro}"
if py >= (3, 9):
    line(OK, f"Python    {ver}")
else:
    line(BAD, f"Python    {ver}  —— 太老了，要 3.9 以上")
    if IS_MAC:
        need("brew install python@3.12")
    elif IS_WIN:
        need("去 https://www.python.org/downloads/ 装 3.11 或更高（勾选 Add to PATH）")

# ══════════════════════ 2. ffmpeg ══════════════════════

section("ffmpeg（转码和抽音频要它）")

ff = shutil.which("ffmpeg")
fp = shutil.which("ffprobe")

if ff and fp:
    try:
        out = subprocess.run(["ffmpeg", "-version"], capture_output=True,
                             text=True, timeout=10).stdout.splitlines()[0]
        line(OK, out[:70])
        line("·", f"位置  {ff}")
    except Exception:
        line(OK, "ffmpeg 已安装")
else:
    miss = "、".join(x for x, y in (("ffmpeg", ff), ("ffprobe", fp)) if not y)
    line(BAD, f"缺少 {miss}")
    if IS_MAC:
        need("brew install ffmpeg")
    elif IS_WIN:
        need("winget install Gyan.FFmpeg    （或者去 ffmpeg.org 下压缩包，解压后把 bin 加进 PATH）")
    else:
        need("sudo apt install ffmpeg")

# ══════════════════════ 3. Python 包 ══════════════════════

section("Python 包")

PKGS = [
    ("requests",      "requests",       "核心",     "pip install requests"),
    ("cryptography",  "cryptography",   "加密打包", "pip install cryptography"),
    ("oss2",          "oss2",           "标准版中转", "pip install -r requirements-oss.txt"),
    ("faster_whisper", "faster-whisper", "本地识别（可选）", "pip install -r requirements-asr.txt"),
    ("qcloud_cos",    "cos-python-sdk-v5", "COS 部署", "pip install -r requirements-cos.txt"),
]

for mod, pipname, why, cmd in PKGS:
    try:
        m = importlib.import_module(mod)
        v = getattr(m, "__version__", "")
        line(OK, f"{pipname:<22} {v:<12} ({why})")
    except ImportError:
        if why == "核心":
            line(BAD, f"{pipname:<22} 没装      ({why}) —— 必须要")
            need(cmd)
        else:
            line(WARN, f"{pipname:<22} 没装      ({why}) —— 可选")
            print(f"        需要时装：{cmd}")

# 本地识别装了吗
try:
    import faster_whisper  # noqa: F401
    has_fw = True
except ImportError:
    has_fw = False

if has_fw:
    cuda = False
    try:
        import ctranslate2
        cuda = ctranslate2.get_cuda_device_count() > 0
    except Exception:
        pass
    if cuda:
        line(OK, "显卡      CUDA 可用，本地识别会快很多")
    else:
        line("·", "显卡      没有 CUDA，本地识别走 CPU（会慢一些）" if not IS_MAC
             else "显卡      Mac 统一内存，走 CPU（够用）")

# ══════════════════════ 4. 密钥 ══════════════════════

section("密钥和环境变量")

ENVS = [
    ("ASR_API_KEY",   "云端语音识别", False),
    ("ASR_APP_ID",    "旧版语音鉴权（可选）", False),
    ("ASR_PROVIDER",  "语音服务商", False),
    ("ASR_TIER",      "火山版本 flash/standard", False),
    ("LLM_API_KEY",   "大模型（生成总结）", False),
    ("LLM_BASE_URL",  "大模型接口地址", False),
    ("LLM_MODEL",     "大模型名字", False),
    ("OSS_ACCESS_KEY_ID",     "阿里云 OSS（标准版要用）", False),
    ("OSS_ACCESS_KEY_SECRET", "阿里云 OSS 密钥", False),
    ("OSS_BUCKET",            "OSS 桶名", False),
    ("OSS_ENDPOINT",          "OSS 地域地址", False),
]

for k, why, must in ENVS:
    v = os.environ.get(k, "").strip()
    if not v:
        v = os.environ.get(k, "").strip()
    if v:
        show = (v[:8] + "…") if ("KEY" in k or "SECRET" in k) else v
        line(OK, f"{k:<14} {show:<14} ({why})")
    else:
        line(WARN if not must else BAD, f"{k:<14} 未设置          ({why})")

print()
print("  说明：")
print("    · 默认走云端识别 → 要 ASR_API_KEY")
print("    · 云端分两个版本：")
print("        ASR_TIER=flash      极速版，同步快，稍贵（默认）")
print("        ASR_TIER=standard   标准版，异步便宜，但要配 OSS 做中转")
if IS_MAC:
    print("    · 设置方法：echo 'export ASR_API_KEY=\"xxx\"' >> ~/.zshrc && source ~/.zshrc")
else:
    print("    · 设置方法：setx ASR_API_KEY \"xxx\"   然后重开一个终端")

# ══════════════════════ 5. 目录和数据 ══════════════════════

section("项目文件")

course = os.path.join(HERE, "课程")
if os.path.isdir(course):
    real = os.path.realpath(course)
    vids = []
    exts = {".mp4", ".mkv", ".mov", ".m4v", ".flv", ".avi", ".ts", ".webm"}
    for root, _d, files in os.walk(course):
        for n in files:
            if os.path.splitext(n)[1].lower() in exts:
                vids.append(os.path.join(root, n))
    tag = "  (目录联接 → " + real + ")" if real != os.path.abspath(course) else ""
    line(OK, f"课程/       {len(vids)} 个视频{tag}")
    if not vids:
        line(WARN, "            放点视频进去吧")
else:
    line(WARN, "课程/       不存在（第一次跑 build.py 会自动建）")

for f, desc in (("data.json", "课程数据"),
                ("dist", "打包产物"),
                ("asr_cache", "转写缓存")):
    p = os.path.join(HERE, f)
    if os.path.exists(p):
        if os.path.isdir(p):
            n = len(os.listdir(p))
            line(OK, f"{f:<11} 有  ({n} 个文件, {desc})")
        else:
            kb = os.path.getsize(p) / 1024
            line(OK, f"{f:<11} 有  ({kb:.0f} KB, {desc})")
    else:
        line("·", f"{f:<11} 还没有  ({desc})")

for f, tag in (("cos.json", "腾讯云配置"), ("pan.json", "网盘地址")):
    p = os.path.join(HERE, f)
    if os.path.exists(p):
        line(OK, f"{f:<11} 有  ({tag})")
    else:
        line("·", f"{f:<11} 没有  ({tag}，需要时再建)")

# ══════════════════════ 结论 ══════════════════════

print()
print("  " + "═" * 56)

if not problems:
    print("  \033[92m环境没问题，可以开始用了\033[0m")
    print()
    print("    快速开始：")
    print("      python admin.py --open      # 网页管理后台（推荐）")
    print("      python build.py --transcribe --summarize")
    print("      python serve.py --open")
else:
    print(f"  \033[91m有 {len(problems)} 项要处理：\033[0m")
    print()
    for i, p in enumerate(problems, 1):
        print(f"    {i}. {p}")
    print()
    print("  装完再跑一次  python doctor.py")

print("  " + "═" * 56)
print()

sys.exit(0 if not problems else 1)
