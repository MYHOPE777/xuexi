#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
课程库构建器：视频 + 字幕 → data.json（给播放器用）

三步，按需全做或只做一步：

    python build.py                          # 只扫描：把视频清单写进 data.json
    python build.py --transcribe             # 没有字幕的，用 whisper 自动转写
    python build.py --summarize              # 调推理模型，出总结 / 导图 / 卡片
    python build.py --ipad                   # 额外转一份 iPad 能播的 mp4

    python build.py --transcribe --summarize --ipad     # 一条龙

模型配置（环境变量，至少要有 key）：
    setx LLM_API_KEY   "sk-..."
    setx LLM_BASE_URL  "https://api.deepseek.com"        # 不填就是这个
    setx LLM_MODEL     "deepseek-reasoner"               # 不填就是这个
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

# Windows 控制台默认按本地编码解，中文会变成一堆问号，统一成 UTF-8
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))

# 读 keys.env（密钥集中在那一个文件里，换机器拷一份就够）
try:
    sys.path.insert(0, HERE)
    import envfile
    envfile.load()
except Exception:
    pass
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")


def register_cuda_dlls():
    """pip 装的 CUDA 库（cublas / cudnn）不会自动进 PATH，
    faster-whisper 用 GPU 时会报 "cublas64_12.dll not found"。这里手动挂上。"""
    if os.name != "nt":
        return
    try:
        import site
        bases = list(site.getsitepackages())
        try:
            bases.append(site.getusersitepackages())
        except Exception:
            pass
    except Exception:
        return

    hit = []
    for base in bases:
        for d in glob.glob(os.path.join(base, "nvidia", "*", "bin")):
            try:
                os.add_dll_directory(d)
                hit.append(d)
            except Exception:
                pass
            os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
    return hit


def hf_endpoints() -> list:
    """模型下载源，按顺序试：已配的 → 官方 → 国内镜像。
    开了 VPN 走官方，没开走镜像，不用手动切换。"""
    cur = (os.environ.get("HF_ENDPOINT") or "").strip()
    order = ([cur] if cur else []) + ["", "https://hf-mirror.com"]
    seen, out = set(), []
    for e in order:
        if e not in seen:
            seen.add(e)
            out.append(e)
    return out

VIDEO_EXT = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".flv", ".avi", ".ts", ".wmv"}
PLAYABLE = {".mp4", ".m4v", ".webm", ".mov"}      # iPad 真正能播的容器


# ══════════════════════ 小工具 ══════════════════════

def log(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kw)


def have(bin_name):
    return shutil.which(bin_name) is not None


_ENC = None


def pick_encoder(force_cpu: bool = False) -> str:
    """有 N 卡就用显卡转，没有就走 CPU。差 5~10 倍速度。"""
    global _ENC
    if _ENC is not None and not force_cpu:
        return _ENC
    enc = "cpu"
    if not force_cpu and have("ffmpeg"):
        try:
            r = run(["ffmpeg", "-hide_banner", "-encoders"])
            if "h264_nvenc" in (r.stdout or ""):
                enc = "nvenc"
        except Exception:
            pass
    if not force_cpu:
        _ENC = enc
    return enc


def video_args(enc: str, crf: int = 23) -> list[str]:
    """crf 越小画质越好、文件越大。课程录屏看字的话 23~26 合适，28 以上字会发糊。"""
    if enc == "nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq",
                "-rc", "vbr", "-cq", str(crf), "-b:v", "0",
                "-profile:v", "high", "-pix_fmt", "yuv420p",
                "-spatial-aq", "1", "-rc-lookahead", "20"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
            "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p"]


# ══════════════════════ 时间 / 字幕 ══════════════════════

TS_RE = re.compile(r"(?:(\d{1,2}):)?(\d{1,2}):(\d{1,2})(?:[,.](\d{1,3}))?")


def to_sec(text) -> float:
    """'01:03:21,500' / '03:21' / '00:05:23' / '125.4' → 秒
    模型一般返回不带毫秒的 HH:MM:SS，SRT 是带毫秒的，两种都要认。"""
    text = str(text).strip()
    try:
        return float(text)
    except ValueError:
        pass
    m = TS_RE.search(text)
    if not m:
        return 0.0
    h, mi, s, ms = m.groups()
    frac = int(ms.ljust(3, "0")) / 1000.0 if ms else 0.0
    return int(h or 0) * 3600 + int(mi) * 60 + int(s) + frac


def fmt_ts(sec: float) -> str:
    sec = max(0, int(sec))
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def read_srt(path: str) -> list[dict]:
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        raw = f.read()
    cues = []
    for block in re.split(r"\r?\n\r?\n+", raw.strip()):
        lines = [l for l in block.split("\n") if l.strip() != ""]
        if not lines:
            continue
        idx = 0
        if re.fullmatch(r"\d+", lines[0].strip()):
            idx = 1
        if idx >= len(lines) or "-->" not in lines[idx]:
            continue
        left, _, right = lines[idx].partition("-->")
        text = " ".join(l.strip() for l in lines[idx + 1:]).strip()
        text = re.sub(r"<[^>]+>", "", text)           # 去掉 <i> 之类
        if not text:
            continue
        cues.append({"s": round(to_sec(left), 3), "e": round(to_sec(right.split()[0] if right.split() else right), 3), "text": text})
    cues.sort(key=lambda c: c["s"])
    return cues


def write_srt(cues: list[dict], path: str):
    def t(x):
        x = max(0.0, float(x))
        h, r = divmod(x, 3600)
        m, s = divmod(r, 60)
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s % 1) * 1000)):03d}"
    with open(path, "w", encoding="utf-8") as f:
        for i, c in enumerate(cues, 1):
            f.write(f"{i}\n{t(c['s'])} --> {t(c['e'])}\n{c['text']}\n\n")


def merge_cues(cues: list[dict], max_span: float) -> list[dict]:
    """把碎句并成一行行好读的段落，同时保留精确起点。"""
    if max_span <= 0 or not cues:
        return cues
    out, buf = [], None
    for c in cues:
        if buf is None:
            buf = dict(c)
            continue
        same_run = (c["s"] - buf["e"]) < 1.2
        room = (c["e"] - buf["s"]) <= max_span
        long_enough = len(buf["text"]) >= 60
        if same_run and room and not (long_enough and c["s"] - buf["s"] > max_span):
            buf["e"] = c["e"]
            buf["text"] = buf["text"] + " " + c["text"]
        else:
            out.append(buf)
            buf = dict(c)
    if buf:
        out.append(buf)
    # 太长的一行也别太离谱
    final = []
    for c in out:
        if len(c["text"]) > 260:
            parts = re.split(r"(?<=[。！？；.!?;])", c["text"])
            cur, t0 = "", c["s"]
            dur = max(0.1, (c["e"] - c["s"]) / max(1, len(parts)))
            for p in parts:
                if not p.strip():
                    continue
                if len(cur) + len(p) > 200 and cur:
                    final.append({"s": round(t0, 3), "e": round(t0 + dur, 3), "text": cur.strip()})
                    t0 += dur
                    cur = ""
                cur += p
            if cur.strip():
                final.append({"s": round(t0, 3), "e": round(c["e"], 3), "text": cur.strip()})
        else:
            final.append(c)
    return final


def fix_punct(t: str) -> str:
    """Whisper 输出的半角标点和多余空格，转成中文习惯。
    纯规则，不花钱，先把可读性拉起来。"""
    t = (t or "").strip()
    if not t:
        return t
    t = re.sub(r"\s+", " ", t)
    # 中文字之间不要空格（Whisper 常常「然后 成交」）
    t = re.sub(r"(?<=[\u4e00-\u9fa5，。！？、；：])\s+(?=[\u4e00-\u9fa5])", "", t)
    # 半角 → 全角
    for a, b in ((",", "，"), ("?", "？"), ("!", "！"),
                 (";", "；"), (":", "：")):
        t = t.replace(a, b)
    t = re.sub(r"(?<=[\u4e00-\u9fa5])\.(?=[\u4e00-\u9fa5]|$)", "。", t)
    t = t.lstrip("，。、；： ")
    return t


# ══════════════════════ 模型校对（改错别字，不动时间轴）══════════════════════

PROOF_SYS = (
    "你是中文语音转写的校对员。你只修正错别字、同音字和标点，"
    "不改写句子、不增删内容、不合并也不拆分任何一行。"
    "输出必须是纯文本，每行以 #数字 开头，与输入一一对应。"
)

PROOF_PROMPT = """这是一节抖音千川投放 / 直播间话术课程的语音转写，可能有错别字。

领域术语（这些是对的，不要改）：
千川、憋单、拉流、福利、背书、定人、拆价、上车、承接、塑品、曝光进入率、
停留、转化、投产、自然流、付费流、话术、人群、尺码、五五（也可能写成 5-5）。

请逐行校对，规则：
1. 只改明显的错别字和同音字，比如「输到」→「说到」、「素品」→「塑品」
2. 标点统一用中文全角；每句结尾要有句号、问号或感叹号
3. 一行进一行出，行数必须完全一致，绝对不要合并或拆分
4. 拿不准的保持原样，不要瞎改、不要润色、不要补充内容
5. 口语里的「啊、吧、对吧、这个」都保留，那是老师原话

输出格式（严格遵守）：
#1 校对后的第一行
#2 校对后的第二行
...

待校对字幕：
{body}
"""


def parse_proof(text: str, n: int) -> list:
    """把模型返回的 #1 xxx 解析回列表，缺失的留空。"""
    got = {}
    for line in (text or "").splitlines():
        m = re.match(r"^\s*#\s*(\d{1,4})\s*[\.、:：]?\s*(.*)$", line.strip())
        if m:
            idx = int(m.group(1))
            if 1 <= idx <= n:
                got[idx] = m.group(2).strip()
    return [got.get(i + 1, "") for i in range(n)]


def proofread_cues(cues: list[dict], cfg: dict, chunk: int = 25, workers: int = 3) -> list[dict]:
    """逐行校对错别字，时间戳完全不动。"""
    if not cues:
        return cues

    parts = [cues[i:i + chunk] for i in range(0, len(cues), chunk)]
    fixed: dict = {}

    def work(idx, part):
        body = "\n".join(f"#{j + 1} {c['text']}" for j, c in enumerate(part))
        try:
            raw = llm_chat(PROOF_SYS, PROOF_PROMPT.format(body=body), cfg)
            lines = parse_proof(raw, len(part))
            # 行数对不上一半以上就当这次失败，保留原文，别把字幕搞乱
            if sum(1 for x in lines if x) < len(part) * 0.6:
                return idx, None
            return idx, lines
        except Exception:
            return idx, None

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = [pool.submit(work, i, p) for i, p in enumerate(parts)]
        for f in as_completed(futs):
            i, lines = f.result()
            if lines:
                fixed[i] = lines
            log(f"  校对 {i + 1}/{len(parts)} 段",
                "✓" if lines else "!")

    out = []
    for i, part in enumerate(parts):
        lines = fixed.get(i)
        for j, c in enumerate(part):
            orig_t = c["text"]
            t = orig_t
            if lines and j < len(lines) and lines[j]:
                t = lines[j]
            t = fix_punct(t)
            # 很短的碎片（「啊」「然后」）别硬加句号，那是口语停顿不是句子
            if len(orig_t) <= 8 and t.endswith("。") \
                    and not orig_t.rstrip().endswith(("。", "？", "！")):
                t = t[:-1]
            out.append({**c, "text": t})
    return out


# ══════════════════════ 视频信息 ══════════════════════

def probe(path: str) -> dict:
    if not have("ffprobe"):
        return {}
    r = run(["ffprobe", "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,codec_name,height",
             "-of", "json", path])
    try:
        d = json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        return {}
    out = {"duration": 0.0, "vcodec": "", "acodec": "", "height": 0}
    try:
        out["duration"] = float(d.get("format", {}).get("duration", 0) or 0)
    except (TypeError, ValueError):
        pass
    for st in d.get("streams", []):
        if st.get("codec_type") == "video" and not out["vcodec"]:
            out["vcodec"] = st.get("codec_name", "")
            out["height"] = int(st.get("height") or 0)
        elif st.get("codec_type") == "audio" and not out["acodec"]:
            out["acodec"] = st.get("codec_name", "")
    return out


# 浏览器真正认得的东西（Chrome / Edge / Safari / iPad 通吃）
OK_EXT = {".mp4", ".m4v", ".webm"}


def browser_ok(info: dict, path: str) -> bool:
    """这个文件能不能直接丢进网页里播。"""
    ext = os.path.splitext(path)[1].lower()
    if ext not in OK_EXT:
        return False
    v = info.get("vcodec", "")
    if ext == ".webm":
        if v not in ("vp8", "vp9", "av1"):
            return False
    elif v != "h264":
        return False
    return info.get("acodec", "") in ("aac", "mp3", "")


def _run_ffmpeg(cmd, duration: float, quiet: bool = False,
                on_progress=None):
    """跑 ffmpeg，顺便画个进度条。返回 (是否成功, 最后一行输出)。"""
    proc = subprocess.Popen(
        cmd, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
    )
    tail = ""
    for line in proc.stderr:
        line = line.strip()
        if not line:
            continue
        if not line.startswith(("out_time", "frame=", "fps=", "speed=", "progress=", "dup_frames", "drop_frames", "bitrate", "total_size", "stream_")):
            tail = line
        m = re.search(r"out_time=(\d+):(\d+):([\d.]+)", line)
        if m and duration > 0:
            t = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
            if on_progress:
                # 交给调用方画，并发时不打架
                on_progress(t)
                continue
            if quiet:
                continue
            pct = max(0, min(99, int(t / duration * 100)))
            filled = pct * 30 // 100
            sys.stdout.write("\r      [" + "#" * filled + "." * (30 - filled) + f"] {pct:3d}%")
            sys.stdout.flush()
    proc.wait()
    if duration > 0 and not quiet and not on_progress:
        sys.stdout.write("\r" + " " * 48 + "\r")
        sys.stdout.flush()
    return proc.returncode == 0, tail


def convert_web(src: str, dst: str, max_h: int, duration: float = 0,
                enc: str = "cpu", crf: int = 23):
    """转成网页能播的 H.264 MP4。返回 (说明文字, 是否成功)。"""
    if not have("ffmpeg"):
        return "没装 ffmpeg，跳过（https://www.gyan.dev/ffmpeg/builds/）", False

    info = probe(src)
    v = info.get("vcodec", "")
    # 已经是兼容参数的话，只换容器，几秒钟搞定
    copyable = (v == "h264" and 0 < info.get("height", 0) <= max_h
                and info.get("acodec") in ("aac", "mp3", "")
                and src.lower().endswith((".mp4", ".m4v", ".mov")))

    if copyable:
        cmd = ["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-i", src,
               "-map", "0:v:0", "-map", "0:a:0?",
               "-c", "copy", "-movflags", "+faststart", dst]
        tag, bar = "格式已兼容，只换 mp4 外壳", 0
    else:
        cmd = (["ffmpeg", "-y", "-nostdin", "-loglevel", "error",
                "-progress", "pipe:2", "-nostats", "-i", src,
                "-map", "0:v:0", "-map", "0:a:0?"]        # 丢掉 mov 里那些奇怪的数据轨
               + video_args(enc, crf)
               + ["-vf", f"scale=-2:'min({max_h},ih)'",
                  "-c:a", "aac", "-b:a", "128k", "-ac", "2",
                  "-movflags", "+faststart", dst])
        who = "显卡" if enc == "nvenc" else "CPU"
        tag = f"{v or '未知编码'} → H.264（{who}编码）"
        bar = duration or info.get("duration", 0)

    t0 = time.time()
    ok, tail = _run_ffmpeg(cmd, bar)
    if not ok or not os.path.exists(dst):
        return "失败：" + (tail or "ffmpeg 报错"), False
    mb = os.path.getsize(dst) / 1048576
    return f"{tag}，{mb:.0f} MB，用了 {time.time() - t0:.0f} 秒", True


# ══════════════════════ 转写 ══════════════════════

def transcribe(path: str, model_size: str, device: str) -> list[dict]:
    register_cuda_dlls()          # 必须在 import faster_whisper 之前
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise SystemExit(
            "\n  需要先装 faster-whisper：\n"
            "      pip install faster-whisper\n"
        )
    if device == "auto":
        device = "cuda" if shutil.which("nvidia-smi") else "cpu"
    ctype = "float16" if device == "cuda" else "int8"

    log(f"加载模型 {model_size} / {device} …")
    model, last_err = None, None
    for ep in hf_endpoints():
        label = ep or "HuggingFace 官方"
        try:
            if ep:
                os.environ["HF_ENDPOINT"] = ep
                log(f"  下载源：{label}")
            else:
                os.environ.pop("HF_ENDPOINT", None)
            model = WhisperModel(model_size, device=device, compute_type=ctype)
            break
        except Exception as e:
            last_err = e
            log(f"  {label} 不通（{type(e).__name__}），换下一个", "!")

    if model is None:
        raise SystemExit(
            f"\n  模型 {model_size} 下不下来：{last_err}\n"
            "  办法：接上 VPN 再跑一次；或者手动下载模型文件夹，\n"
            "        然后 --whisper-model <本地文件夹路径>\n"
        )

    segs, info = model.transcribe(path, language="zh", vad_filter=True,
                                  beam_size=5, condition_on_previous_text=False)
    cues = []
    for s in segs:
        txt = (s.text or "").strip()
        if txt:
            cues.append({"s": round(s.start, 3), "e": round(s.end, 3), "text": txt})
    log(f"转写完成，{len(cues)} 句")
    return cues


# ══════════════════════ 模型总结 ══════════════════════

SYS_PROMPT = (
    "你是给直播带货团队写课程笔记的。你只根据给出的字幕工作，不补充字幕里没有的知识。"
    "你写的东西必须能让人第二天直接照着做，不是听完就忘的空话。"
    "你的输出必须是纯 JSON 对象，不要任何解释、不要 markdown 代码块围栏。"
)

# ── 两个学员角色，看同一集，关注点完全不同 ──
VIEWS = {
    "operator": {
        "label": "运营视角",
        "who": "投手 / 运营，管流量、管数据、管投放",
        "focus": (
            "流量结构（曝光、进入率、千次、UV）、人群标签怎么看、"
            "出价与预算怎么调、开播时段与节奏、转化链路哪一环断了、"
            "什么指标到什么数值该做什么动作"
        ),
        "example_ok": (
            "罗盘看曝光和千次两个点：7 到 11 是极度精准，"
            "11 到 15 相对精准，15 到 20 只是有标签，20 以上标签就飞了——"
            "所以曝光涨了但转化掉了，先去看千次是不是掉了"
        ),
        "example_bad": "要关注人群标签，把流量做精准",
    },
    "host": {
        "label": "主播视角",
        "who": "主播 / 场控，站在镜头前，管节奏和话术",
        "focus": (
            "什么时机说什么话、上场后先做什么、怎么接上一句、"
            "冷场了怎么救、有人拍/没人拍分别怎么反应、"
            "具体话术怎么念、动作配合（打开链接、点关注）"
        ),
        "example_ok": (
            "上车后只讲保障话术：运费险、7天无理由，一边说一边把链接打开，"
            "不要回公屏；说完等 3 到 5 秒，没人拍就说"
            "「我看到李哥明哥已经下了，我老慌啊」，别硬逼"
        ),
        "example_bad": "要多互动，提升直播间氛围",
    },
}

VIEW_PROMPT = """下面是一门课第 {ep} 集的字幕，每行格式是 [时间戳] 内容。

这次只写 **{label}** 的内容 —— 读者是{who}，他关心的是：{focus}。
跟这个角色无关的内容，一个字都不要写。

输出一个 JSON 对象：

{{
  "oneLine": "站在{label}角度，40 字内说清这一集能解决什么问题。要写「遇到…就…」，不要写「讲了…」",

  "sections": [
    {{
      "t": "这一段的起始时间戳，原样复制字幕里的某个 [时间戳]，例如 00:03:21",
      "title": "主题，12 字以内",
      "points": [
        {{"t": "这条要点对应的时间戳，原样复制字幕里的某个 [时间戳]",
          "text": "一条要点，写清：做什么动作 + 凭什么判断 + 具体数字或原话"}}
      ]
    }}
  ],

  "playbook": [
    "把这个角色能照着做的步骤按先后顺序列出来，一步一句",
    "……"
  ],

  "pitfalls": ["这个角色容易搞错的地方，说清错在哪、正确该怎么做"],

  "questions": [
    {{"q": "考自己的问题，具体到能一句话答上来",
       "a": "答案，20 字以上，不能写「见视频」",
       "t": "对应时间戳，原样复制"}}
  ]
}}

═══ 合格与不合格 ═══

❌ 不合格（太虚）：
   {bad}

✅ 合格（带动作、判据、数字）：
   {good}

规矩：
1. 老师报了数字，原样搬进来，并且说清这个数指的是什么。
   只丢一个数字不算写清。
2. 老师给了原话，就抄原话，不要转述。
3. 一条只讲一件事，30~60 字。宁可多写几条。
4. 这几类词一律不许出现：重视、注意、要用心、要灵活、多加练习、因人而异、
   视情况而定、做好服务、提升氛围。出现就等于没写。
5. 每段 4~8 条要点。
6. **必须按时间顺序覆盖全片**，最后一段要接近片尾。漏掉后半段等于没做完。
7. 全片要点总数不少于 20 条，但**不要超过 60 条** —— 超出会被截断，
   宁可每段少写几条，也不要后面写不完。
8. 时间戳一律 "HH:MM:SS"，从下面字幕复制，不要自己算。
9. 每条要点都要带 t —— 指回它出自哪一句。学员点一下要能跳到那段视频。
   一条要点涉及好几句，就填最关键的那句。

只输出 JSON。

字幕内容：
{body}
"""


def view_prompt(view: str, ep: str, body: str) -> str:
    v = VIEWS[view]
    return VIEW_PROMPT.format(
        ep=ep, label=v["label"], who=v["who"], focus=v["focus"],
        bad=v["example_bad"], good=v["example_ok"], body=body)


# 共用部分：原话、关键词、导图（不分视角）
SHARED_PROMPT = """下面是一门课第 {ep} 集的字幕。

只提取三样东西，跟视角无关，整集共用：

{{
  "quotes": [
    {{"t": "时间戳，原样复制", "text": "老师说的原话，一字不改，连语气词都留着"}}
  ],
  "keywords": ["关键术语，8~12 个"],
  "mindmap": "markdown 标题大纲。第一行 # 主题，然后 ## 一级分支，### 二级，#### 叶子。最多 4 层、40 行"
}}

quotes 挑 8~15 句最值钱的——口诀、判断标准、反驳客户的话、能直接念的话术。
必须是字幕里真实出现的句子，不许改写成书面语。

只输出 JSON。

字幕内容：
{body}
"""


def make_ai(cues: list, title: str, cfg: dict) -> dict:
    """一次生成两个视角 + 共用部分。返回合并后的 ai 字典。"""
    body = build_transcript_text(cues)
    out = {"model": cfg.get("model", ""), "views": {}}

    for view in ("operator", "host"):
        raw = llm_chat(SYS_PROMPT, view_prompt(view, title, body), cfg)
        part = normalize_view(extract_json(raw))
        out["views"][view] = part

    raw = llm_chat(SYS_PROMPT, SHARED_PROMPT.format(ep=title, body=body), cfg)
    shared = extract_json(raw)
    out["quotes"] = normalize_quotes(shared.get("quotes"))
    out["keywords"] = [str(k).strip() for k in (shared.get("keywords") or [])
                       if str(k).strip()]
    out["mindmap"] = (shared.get("mindmap") or "").strip()

    # 兼容旧字段：顶层放运营视角的内容，老页面不至于白屏
    op = out["views"].get("operator") or {}
    out["oneLine"] = op.get("oneLine", "")
    out["sections"] = op.get("sections", [])
    out["playbook"] = op.get("playbook", [])
    out["pitfalls"] = op.get("pitfalls", [])
    out["questions"] = op.get("questions", [])
    return out


def normalize_view(ai: dict) -> dict:
    """整理单个视角的输出。"""
    out = {
        "oneLine": (ai.get("oneLine") or "").strip(),
        "sections": [],
        "playbook": [str(x).strip() for x in (ai.get("playbook") or [])
                     if str(x).strip()],
        "pitfalls": [str(x).strip() for x in (ai.get("pitfalls") or [])
                     if str(x).strip()],
        "questions": [],
    }
    for sec in ai.get("sections") or []:
        pts = []
        for x in (sec.get("points") or []):
            if isinstance(x, dict):
                txt = str(x.get("text") or "").strip()
                if not txt:
                    continue
                pts.append({"t": round(to_sec(x.get("t", 0)), 1), "text": txt})
            else:
                txt = str(x).strip()
                if txt:
                    # 老格式没时间戳，先给个 0，页面会退化成不显示
                    pts.append({"t": 0, "text": txt})
        if not pts and not sec.get("title"):
            continue
        out["sections"].append({
            "t": round(to_sec(sec.get("t", 0)), 1),
            "title": str(sec.get("title") or "").strip(),
            "points": pts,
        })
    for q in ai.get("questions") or []:
        if not q.get("q"):
            continue
        out["questions"].append({
            "q": str(q.get("q")).strip(),
            "a": str(q.get("a") or "").strip(),
            "t": round(to_sec(q.get("t", 0)), 1),
        })
    return out


def normalize_quotes(items) -> list:
    out = []
    for q in items or []:
        txt = str((q or {}).get("text") or "").strip()
        if not txt:
            continue
        out.append({"t": round(to_sec((q or {}).get("t", 0)), 1), "text": txt})
    return out


def llm_chat(system: str, user: str, cfg: dict) -> str:
    url = cfg["base"].rstrip("/") + "/chat/completions"
    body = json.dumps({
        "model": cfg["model"],
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "temperature": 0.3,
        # 长课（40 分钟以上）的双视角 JSON 轻松破万，8000 会被截断
        "max_tokens": int(os.environ.get("LLM_MAX_TOKENS", "8192")),
        "stream": False,
    }).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer " + cfg["key"],
    })
    with urllib.request.urlopen(req, timeout=cfg["timeout"]) as r:
        data = json.loads(r.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def _salvage_json(text: str) -> dict:
    """模型输出被 token 上限截断时，尽量把完整的部分捞回来。

    做法：从末尾往回找，找到最后一个「括号能配平、字符串已闭合」的位置，
    按栈倒序补齐剩下的括号再解析。
    """
    t = text.strip()
    for cut in range(len(t), 0, -1):
        seg = t[:cut]
        stack = []
        in_str = False
        esc = False
        bad = False
        for ch in seg:
            if esc:
                esc = False
                continue
            if ch == "\\":
                esc = True
                continue
            if ch == '"':
                in_str = not in_str
                continue
            if in_str:
                continue
            if ch == "{":
                stack.append("}")
            elif ch == "[":
                stack.append("]")
            elif ch in "}]":
                if not stack or stack[-1] != ch:
                    bad = True
                    break
                stack.pop()
        if bad or in_str:
            continue
        # 倒序补齐：最后开的最先关
        fixed = seg.rstrip().rstrip(",") + "".join(reversed(stack))
        try:
            return json.loads(fixed)
        except Exception:
            continue
    raise ValueError("JSON 截断得太厉害，抢救不回来")


def extract_json(text: str) -> dict:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    i, j = text.find("{"), text.rfind("}")
    if i < 0 or j <= i:
        raise ValueError("模型没返回 JSON：" + text[:200])
    try:
        return json.loads(text[i:j + 1])
    except json.JSONDecodeError:
        # 被 token 上限截断了，捞多少算多少
        return _salvage_json(text[i:])


def normalize_ai(ai: dict) -> dict:
    """把模型可能写歪的时间戳统一成秒。"""
    out = {
        "oneLine": (ai.get("oneLine") or "").strip(),
        "playbook": [str(x).strip() for x in (ai.get("playbook") or [])
                     if str(x).strip()],
        "quotes": [],
        "keywords": [str(k).strip() for k in (ai.get("keywords") or []) if str(k).strip()],
        "sections": [],
        "questions": [],
        "pitfalls": [str(p).strip() for p in (ai.get("pitfalls") or []) if str(p).strip()],
        "mindmap": (ai.get("mindmap") or "").strip(),
    }
    for s in ai.get("sections") or []:
        pts = [str(p).strip() for p in (s.get("points") or []) if str(p).strip()]
        if not pts and not s.get("title"):
            continue
        out["sections"].append({
            "t": round(to_sec(s.get("t", 0)), 1),
            "title": str(s.get("title") or "").strip(),
            "points": pts,
        })
    for q in ai.get("quotes") or []:
        txt = str((q or {}).get("text") or "").strip()
        if not txt:
            continue
        out["quotes"].append({"t": round(to_sec((q or {}).get("t", 0)), 1),
                              "text": txt})
    for q in ai.get("questions") or []:
        if not q.get("q"):
            continue
        out["questions"].append({
            "q": str(q.get("q")).strip(),
            "a": str(q.get("a") or "").strip(),
            "t": round(to_sec(q.get("t", 0)), 1),
        })
    return out


def build_transcript_text(cues: list[dict], limit: int = 60000) -> str:
    lines, total = [], 0
    step = max(1, len(cues) // 400)         # 特别长的课，降采样到 400 行以内
    for i, c in enumerate(cues):
        if i % step:
            continue
        line = f"[{fmt_ts(c['s'])}] {c['text']}"
        total += len(line) + 1
        if total > limit:
            lines.append(f"[{fmt_ts(c['s'])}] ……（后面太长，已截断）")
            break
        lines.append(line)
    return "\n".join(lines)


# ══════════════════════ 主流程 ══════════════════════

def find_videos(directory: str) -> list[tuple[str, str, str]]:
    """递归扫，返回 (文件名, 绝对路径, 所在子文件夹)。
    课程常常按章节分文件夹，所以要往下钻。"""
    if not os.path.isdir(directory):
        return []
    out = []
    for root, dirs, files in os.walk(directory):
        dirs.sort(key=natural_key)
        for name in files:
            if os.path.splitext(name)[1].lower() not in VIDEO_EXT:
                continue
            p = os.path.join(root, name)
            rel = os.path.relpath(p, directory)
            chapter = os.path.dirname(rel).replace("\\", "/")
            out.append((os.path.splitext(name)[0], p, chapter))
    out.sort(key=lambda it: (natural_key(it[2]), order_key(it[0])))
    return out


# ══════════════════════ 转写缓存（按内容指纹，改名也能命中）══════════════════════

CACHE_DIR = os.path.join(HERE, "asr_cache")


def video_fingerprint(path: str) -> str:
    """用「文件大小 + 时长 + 编码」算指纹。
    视频改名、挪目录都不影响，只要内容还是那个视频，指纹就不变。
    不去读全文件——2 GB 算哈希太慢。"""
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    info = probe(path)
    dur = int((info.get("duration") or 0) * 10)      # 精确到 0.1 秒
    raw = f"{size}_{dur}_{info.get('vcodec', '')}_{info.get('height', 0)}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def cache_get(key: str):
    p = os.path.join(CACHE_DIR, key + ".json")
    if not os.path.exists(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        cues = data.get("cues")
        if isinstance(cues, list) and cues:
            return cues, data.get("source", ""), data.get("created", "")
    except Exception:
        pass
    return None


def cache_put(key: str, cues: list, source: str = ""):
    os.makedirs(CACHE_DIR, exist_ok=True)
    p = os.path.join(CACHE_DIR, key + ".json")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"source": source,
                   "created": time.strftime("%Y-%m-%d %H:%M"),
                   "count": len(cues),
                   "cues": cues}, f, ensure_ascii=False)
    os.replace(tmp, p)


def find_subtitle(stem: str, video_path: str, sub_dirs: list[str]) -> str | None:
    for d in sub_dirs:
        for ext in (".srt", ".vtt"):
            p = os.path.join(d, stem + ext)
            if os.path.isfile(p):
                return p
    for ext in (".srt", ".vtt"):
        p = os.path.splitext(video_path)[0] + ext
        if os.path.isfile(p):
            return p
    return None


def make_id(stem: str, idx: int, used: set) -> str:
    """从文件名里抠出集号：'01-xxx' → '01'，'第3讲' → '03'，认不出就用序号。"""
    m = re.match(r"^[^\d]{0,4}?(\d{1,4})", stem.strip())
    base = m.group(1).zfill(2) if m else f"{idx:02d}"
    eid, n = base, 2
    while eid in used:
        eid = f"{base}-{n}"
        n += 1
    used.add(eid)
    return eid


def make_title(stem: str, eid: str = "") -> str:
    """'01-课程介绍' → '第1集 · 课程介绍'；文件名没编号就用分配到的集号"""
    s = stem.strip()

    # 模式A：第01讲 xxx / 第2课 xxx
    m = re.match(r"^第\s*0*(\d{1,3})\s*[讲集课节]\s*[\-_、.．·:：]?\s*(.*)$", s)
    if m:
        num, rest = m.group(1), m.group(2).strip(" _-·.．、")
        return f"第{num}集 · {rest}" if rest else f"第{num}集"

    # 模式B：01-xxx / 01_xxx / 01 xxx / 01.xxx
    m = re.match(r"^0*(\d{1,3})(?=[\s\-_、.．·:：]|$)\s*[\-_、.．·:：]?\s*(.*)$", s)
    if m:
        num, rest = m.group(1), m.group(2).strip(" _-·.．、")
        return f"第{num}集 · {rest}" if rest else f"第{num}集"

    # 文件名里完全没有编号 —— 用分配到的集号兜底
    if eid and eid.isdigit():
        return f"第{eid}集 · {s}"
    return s


def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def order_key(stem: str):
    """按集号排，不是按文件名的编码顺序排。'第02讲' 要排在 '03' 前面。"""
    m = re.match(r"^[^\d]{0,4}?(\d{1,3})", stem) or re.search(r"(\d{1,3})", stem)
    num = int(m.group(1)) if m else 10 ** 6
    return (num, natural_key(stem))


def main():
    ap = argparse.ArgumentParser(description="课程库构建器")
    ap.add_argument("--dir", default="课程", help="视频目录（默认 ./课程）")
    ap.add_argument("--out", default="data.json")
    ap.add_argument("--course", default="", help="课程名，默认用目录名")
    ap.add_argument("--merge", type=float, default=6.0, help="字幕合并到最长几秒，0=不合并")
    ap.add_argument("--transcribe", action="store_true", help="没有字幕的用 ASR 转写")
    ap.add_argument("--asr", choices=["local", "cloud"], default="cloud",
                    help="cloud=云端 API（默认，要 key）；local=本地 faster-whisper（要装模型）")
    ap.add_argument("--asr-tier", choices=["flash", "standard"], default="",
                    help="火山版本：flash=极速版（默认，同步快）；"
                         "standard=标准版（便宜，异步，需要配阿里云 OSS 做中转）")
    ap.add_argument("--overwrite-srt", action="store_true",
                    help="已有 .srt 也重新识别（换 ASR 时用）")
    ap.add_argument("--whisper-model", default="medium")
    ap.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    ap.add_argument("--summarize", action="store_true", help="调模型生成总结/导图/卡片")
    ap.add_argument("--proofread", action="store_true",
                    help="调模型校对错别字（不动时间轴，只改文字）")
    ap.add_argument("--force", action="store_true",
                    help="已有总结也重新生成（只影响 AI，不会重转码）")
    ap.add_argument("--force-convert", action="store_true",
                    help="已有转码也重新转（很慢，慎用）")
    ap.add_argument("--workers", type=int, default=3, help="总结并发数")
    ap.add_argument("--convert", "--ipad", dest="convert", action="store_true",
                    help="强制转码成网页能播的 H.264 MP4")
    ap.add_argument("--no-convert", dest="convert", action="store_false",
                    help="不转码（HEVC / mov / mkv 在浏览器里会播不了）")
    ap.add_argument("--web-dir", "--ipad-dir", dest="web_dir", default="课程-通用",
                    help="转码输出目录，默认 课程-通用")
    ap.add_argument("--web-height", "--ipad-height", dest="web_height",
                    type=int, default=1080,
                    help="转码后最大高度，1080 够清晰；想省空间用 720")
    ap.add_argument("--cpu", action="store_true", help="不用显卡，强制走 CPU 转码")
    ap.add_argument("--crf", type=int, default=23,
                    help="画质档，越小越清晰也越大。23 默认；想省空间用 26~28")
    ap.add_argument("--only", default="",
                    help="只处理这几集，逗号分隔，如 --only 01,03（懒人提速神器）")
    ap.set_defaults(convert=None)
    args = ap.parse_args()

    # ── 找视频目录 ──
    candidates = [args.dir] if os.path.isabs(args.dir) else [
        os.path.join(HERE, args.dir),
        os.path.join(HERE, "课程"),
        os.path.join(HERE, "00-原始视频"),
    ]
    video_dir = next((c for c in candidates if os.path.isdir(c)), None)

    if video_dir is None:
        print(f"\n  找不到视频目录：{args.dir}")
        print("  在 course-player 下面有个 课程\\ 文件夹，把视频丢进去就行。\n")
        sys.exit(1)

    video_dir = os.path.abspath(video_dir)

    # 视频必须在「网页能看到的根目录」下面，否则浏览器取不到文件。
    # 大文件不要拷进来 —— 用目录联接把外部磁盘挂进来。
    root_abs = os.path.abspath(HERE)
    try:
        inside_root = os.path.commonpath([root_abs, video_dir]) == root_abs
    except ValueError:
        inside_root = False

    if not inside_root:
        link_path = os.path.join(HERE, "课程")
        print()
        print("  视频目录不在播放器文件夹里面，网页就取不到这些文件。")
        print("  正确做法是挂一个目录联接过去，而不是把文件搬进来。")
        print()
        print(f'    cmd /c mklink /J "{link_path}" "{video_dir}"')
        print()
        print()
        sys.exit(1)

    sub_dirs = [os.path.join(HERE, "01-字幕"), os.path.join(HERE, "字幕"), video_dir]
    ipad_dir = os.path.join(HERE, args.web_dir)
    os.makedirs(os.path.join(HERE, "01-字幕"), exist_ok=True)

    videos = find_videos(video_dir)
    if not videos:
        print(f"\n  {video_dir} 里没有视频文件\n")
        sys.exit(1)

    # --only：只看关键那几集时，别为别的集浪费十几分钟
    if args.only:
        toks = [t.strip() for t in args.only.split(",") if t.strip()]
        total = len(videos)
        videos = [v for v in videos if any(t in v[0] for t in toks)]
        print(f"\n  --only 过滤：{total} 集 → {len(videos)} 集")
        if not videos:
            print("  没匹配上，检查一下集号\n")
            sys.exit(1)

    print()
    print(f"  课程目录：{video_dir}")
    print(f"  发现 {len(videos)} 个视频")
    enc_mode = pick_encoder(args.cpu)
    if any(not browser_ok(probe(p), p) for _, p, _ in videos) and args.convert is not False:
        print(f"  转码引擎：{enc_mode}（{'RTX 显卡加速' if enc_mode == 'nvenc' else 'CPU'}）")
    print("  " + "─" * 52)

    # ── 读旧数据，好做 resume ──
    old = {}
    out_path = os.path.join(HERE, args.out)
    if os.path.isfile(out_path):
        try:
            with open(out_path, "r", encoding="utf-8") as f:
                oldj = json.load(f)
            for e in oldj.get("episodes", []):
                if e.get("id"):
                    old[e["id"]] = e
            log(f"读到旧 data.json，{len(old)} 集", "▸")
        except Exception:
            pass

    # ── 1. 视频 / 字幕 ──
    # 模型配置（校对和总结共用）
    llm_cfg = {
        "key": os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY", ""),
        "base": os.environ.get("LLM_BASE_URL", "https://api.deepseek.com"),
        "model": os.environ.get("LLM_MODEL", "deepseek-chat"),
        "timeout": int(os.environ.get("LLM_TIMEOUT", "300")),
    }

    episodes = []
    used_ids: set = set()
    for i, (stem, vpath, chapter) in enumerate(videos, 1):
        eid = make_id(stem, i, used_ids)
        sub = find_subtitle(stem, vpath, sub_dirs)
        cues: list[dict] = []

        if sub and not args.overwrite_srt:
            try:
                cues = read_srt(sub)
                log(f"[{eid}] 字幕 {len(cues)} 句 ← {os.path.basename(sub)}", "✓")
                cache_put(video_fingerprint(vpath), cues, os.path.basename(sub))
            except Exception as ex:
                log(f"[{eid}] 字幕读不了：{ex}", "!")
        else:
            # 先查「内容指纹」缓存：视频改了名、换了目录也能命中，不用重新识别
            fkey = video_fingerprint(vpath)
            hit = None if args.overwrite_srt else cache_get(fkey)
            if hit:
                cues, csrc, cwhen = hit
                log(f"[{eid}] 命中转写缓存（{len(cues)} 句，来自 {csrc or '?'} {cwhen}）→ 不重新识别", "✓")
                dst = os.path.join(HERE, "01-字幕", stem + ".srt")
                if not os.path.exists(dst):
                    write_srt(cues, dst)
            elif args.transcribe:
                if args.asr == "cloud":
                    log(f"[{eid}] 没有字幕，走云端识别 …")
                    from asr_cloud import asr_config, transcribe_cloud
                    acfg = asr_config()
                    if args.asr_tier:
                        acfg["tier"] = args.asr_tier
                        acfg["resource_id"] = ("volc.bigasr.auc"
                                               if args.asr_tier == "standard"
                                               else "volc.bigasr.auc_turbo")
                    cues = transcribe_cloud(vpath, acfg)
                else:
                    log(f"[{eid}] 没有字幕，开始本地转写 …")
                    cues = transcribe(vpath, args.whisper_model, args.device)
                dst = os.path.join(HERE, "01-字幕", stem + ".srt")
                write_srt(cues, dst)
                cache_put(fkey, cues, os.path.basename(vpath))
                log(f"[{eid}] 已存 {os.path.relpath(dst, HERE)}（同时写入缓存）", "✓")
            else:
                log(f"[{eid}] 没有字幕（加 --transcribe 自动生成）", "!")

        cues = merge_cues(cues, args.merge) if cues else []
        if not cues:
            pass
        elif args.proofread and llm_cfg["key"]:
            log(f"[{eid}] 校对 {len(cues)} 句（改错别字，不动时间轴）…")
            cues = proofread_cues(cues, llm_cfg)
            log(f"[{eid}] 校对完成", "✓")
        elif cues:
            cues = [{**c, "text": fix_punct(c["text"])} for c in cues]
        info = probe(vpath)

        ext = os.path.splitext(vpath)[1].lower()
        rel = os.path.relpath(vpath, HERE).replace("\\", "/")
        ep = {
            "id": eid,
            "title": make_title(stem, eid),
            "chapter": chapter,
            "video": rel,
            "duration": round(info.get("duration", 0), 1),
            "cues": cues,
        }

        # 后台改过的名字要留住，别被「按文件名重算」冲掉。
        # 改了名会打标记，有标记就以人改的为准。
        _prev = old.get(eid) or {}
        if _prev.get("titleEdited") and _prev.get("title"):
            ep["title"] = _prev["title"]
            ep["titleEdited"] = True
        if _prev.get("chapterEdited"):
            ep["chapter"] = _prev.get("chapter") or ""
            ep["chapterEdited"] = True

        # ── 2. 转成网页能播的版本 ──
        if not browser_ok(info, vpath):
            if args.convert is False:
                log(f"[{eid}] {ext} / {info.get('vcodec', '?')} 浏览器播不了，已按 --no-convert 跳过", "!")
            else:
                os.makedirs(ipad_dir, exist_ok=True)
                dst = os.path.join(ipad_dir, f"{eid}.mp4")
                fresh = (os.path.exists(dst) and not args.force_convert
                         and os.path.getmtime(dst) > os.path.getmtime(vpath))
                if fresh:
                    log(f"[{eid}] 网页版已存在，跳过", "▸")
                else:
                    log(f"[{eid}] {info.get('vcodec', '?')} → H.264，"
                        f"时长 {fmt_ts(info.get('duration', 0))}，开始转…")
                    msg, ok = convert_web(vpath, dst, args.web_height,
                                          info.get("duration", 0), enc_mode, args.crf)
                    log(f"[{eid}] {msg}", "✓" if ok else "!")
                if os.path.exists(dst) and os.path.getsize(dst) > 0:
                    ep["videoWeb"] = os.path.relpath(dst, HERE).replace("\\", "/")

        episodes.append(ep)
        print()

    # 没跑 --summarize 的时候，别把上一轮生成的 AI 结果弄丢
    if not args.summarize:
        for ep in episodes:
            prev = old.get(ep["id"])
            if prev and prev.get("ai"):
                ep["ai"] = prev["ai"]

    # ── 3. 模型总结 ──
    if args.summarize:
        cfg = llm_cfg
        if not cfg["key"]:
            print("  没有 LLM_API_KEY，跳过 AI 总结。")
            print("  先设置：setx LLM_API_KEY \"sk-...\"  然后重开一个终端。\n")
        else:
            print("  " + "─" * 52)
            log(f"模型：{cfg['model']} @ {cfg['base']}")
            todo = []
            for ep in episodes:
                prev = old.get(ep["id"])
                if (prev and prev.get("ai") and not args.force
                        and len(prev.get("cues") or []) == len(ep.get("cues") or [])):
                    ep["ai"] = prev["ai"]
                    log(f"[{ep['id']}] 已有总结，沿用（--force 可重做）", "▸")
                elif not ep.get("cues"):
                    log(f"[{ep['id']}] 没字幕，跳过总结", "!")
                else:
                    todo.append(ep)

            def work_one(ep):
                body = build_transcript_text(ep["cues"])
                user = USER_PROMPT.format(ep=ep["id"], body=body)
                last = None
                for attempt in range(2):
                    try:
                        raw = llm_chat(SYS_PROMPT, user, cfg)
                        return ep["id"], normalize_ai(extract_json(raw)), None
                    except Exception as ex:
                        last = ex
                        time.sleep(2 + attempt * 3)
                return ep["id"], None, last

            if todo:
                with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
                    futs = {pool.submit(work_one, ep): ep for ep in todo}
                    for fut in as_completed(futs):
                        eid, ai, err = fut.result()
                        if ai:
                            for ep in episodes:
                                if ep["id"] == eid:
                                    ep["ai"] = ai
                                    break
                            log(f"[{eid}] 总结完成：{ai['oneLine'][:24]}…", "✓")
                        else:
                            log(f"[{eid}] 失败：{err}", "!")

    # ── 4. 写盘 ──
    # 课程名：如果视频目录是个目录联接（比如 课程 → D:\MyCourses\某门课），
    # 就用真实目录名，别用「课程」这种通用名
    # ── 4. 写盘 ──
    # 网盘下载地址：用户自己下载视频时用这个（视频不走服务器）
    pan_file = os.path.join(HERE, "pan.json")
    if os.path.exists(pan_file):
        try:
            with open(pan_file, encoding="utf-8") as f:
                pan = json.load(f)
            n = 0
            for ep in episodes:
                item = pan.get(ep["id"])
                if not item:
                    continue
                if isinstance(item, str):
                    if item.strip():
                        ep["downloadUrl"] = item.strip()
                        n += 1
                elif isinstance(item, dict):
                    url = (item.get("url") or "").strip()
                    if url:
                        ep["downloadUrl"] = url
                        for k in ("code", "size", "name"):
                            if item.get(k):
                                ep["download" + k.capitalize()] = item[k]
                        n += 1
            if n:
                log(f"网盘下载地址：{n} 集已配置", "✓")
            else:
                log("pan.json 里还没填下载地址", "▸")
        except Exception as ex:
            log(f"pan.json 读不了：{ex}", "!")

    real_dir = os.path.realpath(video_dir)
    course_name = os.path.basename(real_dir.rstrip("\\/")) or os.path.basename(video_dir)

    data = {
        "course": args.course or course_name,
        "generatedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "episodes": episodes,
    }
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, out_path)

    with_ai = sum(1 for e in episodes if e.get("ai"))
    with_cue = sum(1 for e in episodes if e.get("cues"))
    print("  " + "─" * 52)
    print(f"  完成：{len(episodes)} 集 | 有字幕 {with_cue} | 有总结 {with_ai}")
    print(f"  已写入 {args.out}")
    print("  然后运行：python serve.py --open")
    print()


if __name__ == "__main__":
    main()
