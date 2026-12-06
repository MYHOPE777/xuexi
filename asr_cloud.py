#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
云端 ASR —— 把视频里的声音送去云端识别，本地不再跑模型。

设计要点
--------
1. 音频先在「静音处」切开，再分别送云端。
   → 这样即使云端只返回整段文字（比如 SenseVoice），我们也有精确时间戳。
2. 每段识别完，按标点把长句切回短句，再把这一段的时长按字数比例分配。
   → 最终每句 5~8 秒，和本地 whisper 的效果一致。
3. 走 OpenAI 兼容的 /audio/transcriptions 接口。
   → 硅基流 / OpenAI / Groq / 自建的 faster-whisper 服务，都能用。

配置（环境变量）
----------------
    ASR_PROVIDER  siliconflow | openai | groq | custom
    ASR_API_KEY   你的 key
    ASR_BASE_URL  仅 custom 时需要
    ASR_MODEL     仅 custom 时需要
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    import requests
except ImportError:                                   # pragma: no cover
    requests = None

# ── 内置服务商预设 ──
PROVIDERS = {
    "volcengine": {
        "base": "",                     # 下面单独走火山协议
        "model": "bigmodel",
        "label": "火山引擎 豆包语音（懂抖音，带逐句时间戳）",
        "native": "volc",
    },
    "siliconflow": {
        "base": "https://api.siliconflow.cn/v1",
        "model": "FunAudioLLM/SenseVoiceSmall",
        "label": "硅基流 SenseVoice（中文强，便宜）",
    },
    "openai": {
        "base": "https://api.openai.com/v1",
        "model": "whisper-1",
        "label": "OpenAI whisper-1",
    },
    "groq": {
        "base": "https://api.groq.com/openai/v1",
        "model": "whisper-large-v3",
        "label": "Groq whisper-large-v3（快）",
    },
    "qwen": {
        "base": "https://dashscope.aliyuncs.com",
        "model": "qwen-audio-3.1-asr-flash",
        "label": "阿里云百炼 Qwen-Audio-ASR（词级时间戳，能喂热词）",
        "native": "qwen",
    },
    "custom": {
        "base": "",
        "model": "",
        "label": "自建 / 其它 OpenAI 兼容服务",
    },
}

# 火山引擎极速版
VOLC_FLASH = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/recognize/flash"
VOLC_SUBMIT = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/submit"
VOLC_QUERY = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/query"


def log(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


# ══════════════════════ 配置 ══════════════════════

def asr_config() -> dict:
    provider = os.environ.get("ASR_PROVIDER", "volcengine").strip().lower()
    preset = PROVIDERS.get(provider, PROVIDERS["custom"])
    base = os.environ.get("ASR_BASE_URL") or preset["base"]
    model = os.environ.get("ASR_MODEL") or preset["model"]

    # 火山有两个版本：
    #   flash    极速版，同步，音频 base64 直接塞请求里（默认）
    #   standard 标准版，异步，要一个公网 URL，便宜一半左右
    #
    # 优先看 ASR_TIER；没设才看 ASR_RESOURCE_ID；都没设就是极速版。
    tier = os.environ.get("ASR_TIER", "").strip().lower()
    rid = os.environ.get("ASR_RESOURCE_ID", "").strip()

    if tier in ("flash", "standard"):
        # 版本明确指定了，资源 ID 跟着它走
        rid = "volc.bigasr.auc" if tier == "standard" else "volc.bigasr.auc_turbo"
    elif rid:
        # 只给了资源 ID，反推版本
        tier = "standard" if rid == "volc.bigasr.auc" else "flash"
    else:
        tier, rid = "flash", "volc.bigasr.auc_turbo"

    return {
        "provider": provider,
        "label": preset["label"],
        "native": preset.get("native", ""),
        "base": base.rstrip("/"),
        "model": model,
        "key": os.environ.get("ASR_API_KEY", "").strip(),
        "app_id": os.environ.get("ASR_APP_ID", "").strip(),
        "resource_id": rid,
        "tier": tier,
        "timeout": int(os.environ.get("ASR_TIMEOUT", "600")),
        "workers": int(os.environ.get("ASR_WORKERS", "3")),
        # Qwen 专用：上下文提示、热词表、每段多少秒
        "context": os.environ.get("ASR_CONTEXT", "").strip(),
        "hotword": os.environ.get("ASR_HOTWORD", "").strip(),
        "seg": int(os.environ.get("QWEN_ASR_SEG", "600")),
    }


def check_config(cfg: dict) -> str:
    """返回空字符串表示没问题，否则返回错误说明。"""
    if requests is None:
        return "缺少 requests 库：pip install requests"

    if cfg["native"] == "volc":
        # 两种鉴权方式，有 key 就行：
        #   新版：只给 x-api-key（不需要 AppID）
        #   旧版：AppID + Access Token
        if not cfg["key"]:
            return ("火山语音缺少密钥。二选一：\n"
                    "      新版（推荐）setx ASR_API_KEY \"你控制台里的 API Key\"\n"
                    "      旧版        setx ASR_APP_ID \"AppID\" 并 setx ASR_API_KEY \"Access Token\"")
        return ""

    if not cfg["key"]:
        return ("没有 ASR_API_KEY。先拿一个云端 ASR 的 key：\n"
                "      火山引擎 https://console.volcengine.com/speech/app （豆包语音，有免费额度）\n"
                "      硅基流   https://cloud.siliconflow.cn\n"
                "      然后 setx ASR_API_KEY \"sk-...\" 并重开终端")
    if not cfg["base"]:
        return "没有 ASR_BASE_URL（provider=custom 时必须填）"
    if not cfg["model"]:
        return "没有 ASR_MODEL（provider=custom 时必须填）"
    return ""


# ══════════════════════ 音频处理 ══════════════════════

def extract_audio(video: str, out_wav: str) -> bool:
    """抽成 16k 单声道 wav（云端都认这个）。"""
    r = subprocess.run(
        ["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-i", video,
         "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", out_wav],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        log("抽音频失败：" + (r.stderr or "")[-200:], "!")
        return False
    return True


def detect_silence(wav: str, noise_db: int = -32, min_sil: float = 0.35) -> list:
    """返回所有停顿结束时刻（秒）。"""
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-i", wav,
         "-af", f"silencedetect=noise={noise_db}dB:d={min_sil}", "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    pts = []
    for m in re.finditer(r"silence_end:\s*([\d.]+)", r.stderr or ""):
        try:
            pts.append(float(m.group(1)))
        except ValueError:
            pass
    return sorted(pts)


def plan_chunks(wav: str, target: float = 26.0, hard_max: float = 45.0) -> list:
    """按停顿点把音频切成一段段，每段尽量接近 target 秒。
    返回 [(start, end), …]"""
    dur = audio_duration(wav)
    if dur <= 0:
        return []
    silent = detect_silence(wav)

    cuts, cur = [0.0], 0.0
    for t in silent:
        if t <= cur:
            continue
        if t - cur >= target:
            cuts.append(t)
            cur = t
        elif t - cur >= hard_max:          # 实在没停顿，硬切
            cuts.append(t)
            cur = t
    if dur - cur > 1.0:
        cuts.append(dur)
    else:
        cuts[-1] = dur

    return [(cuts[i], cuts[i + 1]) for i in range(len(cuts) - 1)
            if cuts[i + 1] - cuts[i] > 0.5]


def audio_duration(wav: str) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", wav],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return float((r.stdout or "0").strip())
    except ValueError:
        return 0.0


def cut_audio(wav: str, start: float, end: float, out: str) -> bool:
    r = subprocess.run(
        ["ffmpeg", "-y", "-nostdin", "-loglevel", "error",
         "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", wav,
         "-c", "copy", out],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode == 0 and os.path.exists(out):
        return True
    # copy 失败就重编码
    r = subprocess.run(
        ["ffmpeg", "-y", "-nostdin", "-loglevel", "error",
         "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", wav,
         "-c:a", "pcm_s16le", out],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode == 0 and os.path.exists(out)


# ══════════════════════ 云端识别 ══════════════════════

def post_audio(path: str, cfg: dict, language: str = "zh") -> str:
    """调一次云端识别，返回纯文本。"""
    url = cfg["base"] + "/audio/transcriptions"
    with open(path, "rb") as f:
        files = {"file": (os.path.basename(path), f, "audio/wav")}
        data = {"model": cfg["model"], "language": language}
        r = requests.post(
            url, headers={"Authorization": "Bearer " + cfg["key"]},
            files=files, data=data, timeout=cfg["timeout"])
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
    try:
        j = r.json()
    except json.JSONDecodeError:
        return r.text.strip()
    return (j.get("text") or "").strip()


def split_text_by_punct(text: str) -> list:
    """把一段话按标点切成短句。"""
    t = (text or "").strip()
    if not t:
        return []
    parts = re.split(r"(?<=[。！？；!?;])", t)
    out = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        # 太长的再用逗号切
        if len(p) > 60:
            out.extend(x.strip() for x in re.split(r"(?<=[，,])", p) if x.strip())
        else:
            out.append(p)
    return out


def cues_from_chunk(text: str, start: float, end: float) -> list:
    """一段文字 → 若干带时间戳的短句（按字数比例分配时长）。"""
    parts = split_text_by_punct(text)
    if not parts:
        return []
    total_chars = sum(len(p) for p in parts) or 1
    span = max(0.5, end - start)
    cues, t = [], start
    for p in parts:
        d = span * (len(p) / total_chars)
        cues.append({"s": round(t, 2), "e": round(t + d, 2), "text": p})
        t += d
    return cues


# ══════════════════════ 火山引擎 豆包语音（原生协议）══════════════════════

def _volc_headers(cfg: dict) -> dict:
    """火山语音的两种鉴权方式：

    · 新版（推荐）：只放 x-api-key，不需要 AppID
    · 旧版：X-Api-App-Key(AppID) + X-Api-Access-Key(Token)

    哪个能用取决于账号拿的是哪种密钥，这里按有没有 AppID 自动选。
    """
    import uuid
    h = {
        "Content-Type": "application/json",
        "X-Api-Resource-Id": cfg["resource_id"] or "volc.bigasr.auc_turbo",
        "X-Api-Request-Id": str(uuid.uuid4()),
        "X-Api-Sequence": "-1",
    }
    if cfg.get("app_id"):
        h["X-Api-App-Key"] = cfg["app_id"]
        h["X-Api-Access-Key"] = cfg["key"]
    else:
        h["x-api-key"] = cfg["key"]
    return h


def volc_recognize(wav_path: str, cfg: dict, offset: float = 0.0,
                   span_hint: float = 0.0) -> list:
    """识别一个音频文件，返回带时间戳的 cues。offset 是这个文件在整片里的起点。"""
    import base64

    with open(wav_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()

    body = {
        "user": {"uid": "course-player"},
        "audio": {
            "data": b64,
            "format": "wav",
            "codec": "raw",
            "rate": 16000,
            "bits": 16,
            "channel": 1,
        },
        "request": {
            "model_name": cfg["model"] or "bigmodel",
            "show_utterances": True,      # 关键：要这个才会返回逐句时间戳
            "enable_itn": True,
            "enable_punc": True,
            "enable_ddc": True,
        },
    }

    r = requests.post(VOLC_FLASH, headers=_volc_headers(cfg),
                      data=json.dumps(body), timeout=cfg["timeout"])

    status = r.headers.get("X-Api-Status-Code", "")
    if status and status != "20000000":
        raise RuntimeError(f"火山返回 {status}: {r.headers.get('X-Api-Message', '')}")
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")

    j = r.json()
    res = j.get("result") or j
    utts = res.get("utterances") or []

    # 时间单位判断：毫秒还是秒
    raw_max = max((float(u.get("end_time") or 0) for u in utts), default=0)
    per_ms = raw_max > max(1.0, span_hint) * 2 if span_hint else raw_max > 10000
    scale = 0.001 if per_ms else 1.0

    cues = []
    for u in utts:
        txt = (u.get("text") or "").strip()
        if not txt:
            continue
        s = float(u.get("start_time") or 0) * scale + offset
        e = float(u.get("end_time") or 0) * scale + offset
        if e <= s:
            e = s + 1.0
        cues.append({"s": round(s, 2), "e": round(e, 2), "text": txt})
    return cues


def plan_fixed_chunks(dur: float, seg: float = 480.0) -> list:
    """火山走的是整段上传，不需要在静音处切；按固定时长切就行。"""
    out, t = [], 0.0
    while t < dur - 0.5:
        e = min(dur, t + seg)
        out.append((t, e))
        t = e
    return out


# ══════════════════════ 阿里云 OSS（给标准版做中转链接）══════════════════════
#
#  标准版接口不吃 base64，它要一个「公网的音频地址」，自己跑去下载。
#  所以先把音频传到阿里云 OSS，生成一个 1 小时有效的签名 URL 给它。
#  识别完立刻删掉，OSS 上不留东西。

def oss_config() -> dict:
    return {
        "key_id":     os.environ.get("OSS_ACCESS_KEY_ID", "").strip(),
        "key_secret": os.environ.get("OSS_ACCESS_KEY_SECRET", "").strip(),
        "bucket":     os.environ.get("OSS_BUCKET", "").strip(),
        "endpoint":   os.environ.get("OSS_ENDPOINT", "oss-cn-hangzhou.aliyuncs.com").strip(),
        "prefix":     os.environ.get("OSS_PREFIX", "course-asr/").strip(),
        "expire":     int(os.environ.get("OSS_URL_EXPIRE", "3600")),
    }


def oss_ready(cfg: dict | None = None) -> tuple:
    """返回 (能不能用, 缺什么)。"""
    try:
        import oss2  # noqa: F401
    except ImportError:
        return False, "没装 oss2：pip install -r requirements-oss.txt"
    o = cfg or oss_config()
    miss = [k for k, v in (("OSS_ACCESS_KEY_ID", o["key_id"]),
                           ("OSS_ACCESS_KEY_SECRET", o["key_secret"]),
                           ("OSS_BUCKET", o["bucket"])) if not v]
    if miss:
        return False, "缺环境变量：" + "、".join(miss)
    return True, ""


def oss_put(local_path: str, o: dict) -> tuple:
    """上传一个文件到 OSS，返回 (签名 URL, 对象 key)。"""
    import uuid

    import oss2

    auth = oss2.Auth(o["key_id"], o["key_secret"])
    ep = o["endpoint"]
    if not ep.startswith("http"):
        ep = "https://" + ep
    bucket = oss2.Bucket(auth, ep, o["bucket"])

    ext = os.path.splitext(local_path)[1].lower() or ".wav"
    key = o["prefix"] + uuid.uuid4().hex + ext

    bucket.put_object_from_file(key, local_path)
    url = bucket.sign_url("GET", key, o["expire"], slash_safe=True)
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    return url, key


def oss_delete(key: str, o: dict):
    """删掉 OSS 上的临时文件。失败也不影响主流程。"""
    try:
        import oss2
        auth = oss2.Auth(o["key_id"], o["key_secret"])
        ep = o["endpoint"]
        if not ep.startswith("http"):
            ep = "https://" + ep
        oss2.Bucket(auth, ep, o["bucket"]).delete_object(key)
        return True
    except Exception:
        return False


def extract_audio_mp3(video: str, out_mp3: str, bitrate: str = "64k") -> bool:
    """抽成 mp3 —— 比 wav 小 8 倍左右，上传 OSS 快很多，识别质量没区别。"""
    cmd = [
        "ffmpeg", "-y", "-nostdin", "-loglevel", "error",
        "-i", video, "-vn",
        "-ac", "1", "-ar", "16000",
        "-c:a", "libmp3lame", "-b:a", bitrate,
        out_mp3,
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=1800)
        return r.returncode == 0 and os.path.exists(out_mp3) \
            and os.path.getsize(out_mp3) > 1024
    except Exception:
        return False


# ══════════════════════ 火山标准版（异步，要公网 URL）══════════════════════

VOLC_WAIT = ("20000001", "20000002")   # 处理中 / 排队中
VOLC_DONE = "20000000"


def _volc_std_headers(cfg: dict, task_id: str | None = None) -> dict:
    import uuid
    h = {
        "Content-Type": "application/json",
        "X-Api-Resource-Id": "volc.bigasr.auc",     # 标准版固定这个
        "X-Api-Request-Id": task_id or str(uuid.uuid4()),
        "X-Api-Sequence": "-1",
    }
    if cfg.get("app_id"):
        h["X-Api-App-Key"] = cfg["app_id"]
        h["X-Api-Access-Key"] = cfg["key"]
    else:
        h["x-api-key"] = cfg["key"]
    return h


def _parse_volc_utts(res: dict, span_hint: float = 0.0) -> list:
    """把火山的 utterances 转成 cues，自动判断毫秒还是秒。"""
    utts = res.get("utterances") or []
    raw_max = max((float(u.get("end_time") or 0) for u in utts), default=0)
    per_ms = raw_max > max(1.0, span_hint) * 2 if span_hint else raw_max > 10000
    scale = 0.001 if per_ms else 1.0

    cues = []
    for u in utts:
        txt = (u.get("text") or "").strip()
        if not txt:
            continue
        s = float(u.get("start_time") or 0) * scale
        e = float(u.get("end_time") or 0) * scale
        if e <= s:
            e = s + 1.0
        cues.append({"s": round(s, 2), "e": round(e, 2), "text": txt})
    return cues


def volc_submit(url: str, cfg: dict, audio_fmt: str = "mp3") -> str:
    """提交一个公网音频地址，返回 task_id。"""
    body = {
        "user": {"uid": "course-player"},
        "audio": {
            "url": url,
            "format": audio_fmt,
            "codec": "raw",
            "rate": 16000,
            "bits": 16,
            "channel": 1,
        },
        "request": {
            "model_name": cfg["model"] or "bigmodel",
            "show_utterances": True,
            "enable_itn": True,
            "enable_punc": True,
            "enable_ddc": False,
            "enable_speaker_info": False,
            "enable_channel_split": False,
            "vad_segment": False,
        },
    }
    h = _volc_std_headers(cfg)
    r = requests.post(VOLC_SUBMIT, headers=h, data=json.dumps(body),
                      timeout=cfg.get("timeout", 300))

    code = r.headers.get("X-Api-Status-Code", "")
    msg = r.headers.get("X-Api-Message", "")
    if r.status_code != 200 or (code and code != VOLC_DONE):
        raise RuntimeError(f"提交失败 {code or r.status_code}: {msg or r.text[:200]}")

    # task_id 就是这次请求的 ID
    return r.headers.get("X-Api-Request-Id") or h["X-Api-Request-Id"]


def volc_poll(task_id: str, cfg: dict, span_hint: float = 0.0,
              max_wait: float = 3600) -> list:
    """轮询直到识别完成，返回 cues。"""
    t0 = time.time()
    delay = 3.0
    last = ""

    while time.time() - t0 < max_wait:
        time.sleep(delay)
        delay = min(delay * 1.4, 15.0)      # 慢慢拉长间隔，别一直猛刷

        h = _volc_std_headers(cfg, task_id)
        try:
            r = requests.post(VOLC_QUERY, headers=h, data="{}", timeout=60)
        except Exception as ex:
            last = f"查询异常：{ex}"
            continue

        code = r.headers.get("X-Api-Status-Code", "")
        msg = r.headers.get("X-Api-Message", "")

        if code in VOLC_WAIT or (not code and r.status_code == 200):
            el = int(time.time() - t0)
            sys.stdout.write(f"\r      等待识别… {el}s")
            sys.stdout.flush()
            continue

        if code == VOLC_DONE:
            print()
            j = r.json()
            res = j.get("result") or j
            return _parse_volc_utts(res, span_hint)

        last = f"{code} {msg}".strip()
        raise RuntimeError(f"识别失败：{last or r.text[:200]}")

    print()
    raise RuntimeError(f"等太久了（{max_wait}秒），最后一次状态：{last}")


def transcribe_volc_standard(video: str, cfg: dict) -> list:
    """标准版：抽 mp3 → 传 OSS → 给公网地址 → 异步识别 → 删 OSS 文件。

    好处：
      · 比极速版便宜一半左右
      · 不吃 base64 的体积限制，最长 5 小时、512 MB 一次性传完，不用切段
    """
    log(f"服务商：{cfg['label']}  （标准版·异步）")

    ok, why = oss_ready()
    if not ok:
        raise SystemExit(
            "\n  标准版需要一个公网音频地址，得先配好阿里云 OSS。\n"
            f"  现在：{why}\n\n"
            "  配法：\n"
            "    setx OSS_ACCESS_KEY_ID     \"你的 AccessKey ID\"\n"
            "    setx OSS_ACCESS_KEY_SECRET \"你的 AccessKey Secret\"\n"
            "    setx OSS_BUCKET            \"你的 bucket 名\"\n"
            "    setx OSS_ENDPOINT          \"oss-cn-hangzhou.aliyuncs.com\"\n"
            "  然后重开一个终端。\n"
            "  不想配 OSS 就用极速版：--asr-tier flash\n")

    o = oss_config()
    tmpdir = tempfile.mkdtemp(prefix="asr_std_")
    mp3 = os.path.join(tmpdir, "audio.mp3")
    oss_key = None

    try:
        log("抽音频（mp3，体积小上传快）…")
        if not extract_audio_mp3(video, mp3):
            raise SystemExit("  抽音频失败")
        dur = audio_duration(mp3)
        mb = os.path.getsize(mp3) / 1048576
        log(f"音频 {dur/60:.1f} 分钟，{mb:.1f} MB")

        log(f"上传到 OSS（{o['bucket']}）…")
        url, oss_key = oss_put(mp3, o)
        log(f"拿到临时链接，{o['expire']} 秒后失效", "✓")

        log("提交给火山…")
        task = volc_submit(url, cfg, "mp3")
        log(f"任务已提交：{task}")

        t0 = time.time()
        cues = volc_poll(task, cfg, span_hint=dur)
        cues.sort(key=lambda c: c["s"])

        total_ch = sum(len(c["text"]) for c in cues)
        log(f"完成：{len(cues)} 句 / {total_ch} 字 / 用时 {time.time()-t0:.0f} 秒", "✓")
        return cues

    finally:
        if oss_key:
            if oss_delete(oss_key, o):
                log("已删掉 OSS 上的临时文件", "✓")
            else:
                log(f"OSS 临时文件没删掉，手动清一下：{oss_key}", "!")
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)



# ══════════════════════ 百炼 Qwen-Audio-ASR ══════════════════════

QWEN_URL = ("https://dashscope.aliyuncs.com/api/v1/services/aigc/"
            "multimodal-generation/generation")

# 句末标点：遇到这些就断一句
_STOP_PUNCT = "。！？；?!"
# 逗号类：攒够一定字数也断一句，不然一句话太长点不动
_COMMA_PUNCT = "，、,;；"


def qwen_words_to_cues(words: list, offset: float = 0.0) -> list:
    """把 Qwen 的词级时间戳拼成句级 cues。

    返回 [{s, e, text}]，时间单位秒。
    """
    cues = []
    buf, start = [], None
    for w in words or []:
        txt = (w.get("text") or "").strip()
        if not txt:
            continue
        b = float(w.get("begin_time") or 0) / 1000.0 + offset
        e = float(w.get("end_time") or 0) / 1000.0 + offset
        if start is None:
            start = b
        punct = w.get("punctuation") or ""
        buf.append(txt + punct)

        joined = "".join(buf).strip()
        cut = punct and punct[0] in _STOP_PUNCT
        if not cut and punct and punct[0] in _COMMA_PUNCT and len(joined) >= 14:
            cut = True
        if cut and joined:
            cues.append({"s": round(start, 2), "e": round(e, 2), "text": joined})
            buf, start = [], None

    if buf:
        joined = "".join(buf).strip()
        if joined:
            end = cues[-1]["e"] if cues else offset
            cues.append({"s": round(start if start is not None else end, 2),
                         "e": round(end, 2), "text": joined})
    return cues


def _qwen_call(mp3_path: str, cfg: dict) -> dict:
    """调一次接口，返回 output 字典。"""
    import base64 as _b64

    with open(mp3_path, "rb") as f:
        raw = _b64.b64encode(f.read()).decode("ascii")

    content = []
    if cfg.get("context"):
        # 上下文提示：把行业术语告诉它，识别时往这上面靠
        content.append({"type": "input_text", "text": cfg["context"]})
    content.append({"type": "input_audio",
                    "input_audio": {"data": "data:audio/mpeg;base64," + raw}})

    params = {"format": "mp3", "sample_rate": "16000"}
    if cfg.get("hotword"):
        # 即时热词：权重 5 是「比较想让它出现」
        params["vocabulary"] = {w: 5 for w in cfg["hotword"].split() if w}

    body = {
        "model": cfg["model"],
        "input": {"messages": [{"role": "user", "content": content}]},
        "parameters": params,
    }
    r = requests.post(QWEN_URL,
                      headers={"Authorization": "Bearer " + cfg["key"],
                               "Content-Type": "application/json"},
                      json=body, timeout=cfg.get("timeout", 600))
    j = r.json()
    if j.get("code"):
        raise RuntimeError(f"{j.get('code')}: {str(j.get('message'))[:200]}")
    out = j.get("output") or {}
    # 有的版本多套一层 output
    if "sentence" not in out and isinstance(out.get("output"), dict):
        out = out["output"]
    return out


def transcribe_qwen(video: str, cfg: dict) -> list:
    """视频 → cues。按 seg 秒切段，逐段识别，时间戳加偏移。"""
    if requests is None:
        raise SystemExit("  缺少 requests 库")
    if not cfg.get("key"):
        raise SystemExit("  keys.env 里没有 QWEN_API_KEY")

    seg = max(60, int(cfg.get("seg") or 600))
    tmpdir = tempfile.mkdtemp(prefix="qwen_asr_")
    mp3 = os.path.join(tmpdir, "full.mp3")
    try:
        log("抽音频（16k 单声道 mp3）…")
        if not extract_audio_mp3(video, mp3):
            raise SystemExit("  抽音频失败")

        dur = audio_duration(mp3)
        if dur <= 0:
            raise SystemExit("  读不出音频时长")
        MB = os.path.getsize(mp3) / 1048576
        log(f"音频 {dur/60:.1f} 分钟，{MB:.0f} MB")
        log(f"模型 {cfg['model']}" +
            (f"，热词 {len(cfg['hotword'].split())} 个" if cfg.get("hotword") else ""))

        chunks = plan_fixed_chunks(dur, seg)
        log(f"按 {seg} 秒切成 {len(chunks)} 段")

        all_cues = []
        t0 = time.time()
        for idx, (s0, e0) in enumerate(chunks, 1):
            piece = os.path.join(tmpdir, f"p{idx:03d}.mp3")
            cmd = ["ffmpeg", "-y", "-nostdin", "-loglevel", "error",
                   "-ss", f"{s0:.2f}", "-t", f"{e0 - s0:.2f}",
                   "-i", mp3, "-ac", "1", "-ar", "16000",
                   "-c:a", "libmp3lame", "-b:a", "64k", piece]
            if subprocess.run(cmd, capture_output=True).returncode != 0:
                log(f"  第 {idx} 段切不出来，跳过", "!")
                continue

            last = None
            for attempt in range(3):
                try:
                    out = _qwen_call(piece, cfg)
                    words = ((out.get("sentence") or {}).get("words")) or []
                    cues = qwen_words_to_cues(words, offset=s0)

                    if not cues:      # 没词级时间戳就退回整段文本
                        txt = (out.get("text") or "").strip()
                        if txt:
                            cues = cues_from_chunk(txt, s0, e0)

                    all_cues += cues
                    log(f"  [{idx}/{len(chunks)}] {s0/60:.1f}~{e0/60:.1f} 分钟 "
                        f"→ {len(cues)} 句")
                    last = None
                    break
                except Exception as ex:
                    last = ex
                    time.sleep(2 + attempt * 3)
            if last:
                log(f"  第 {idx} 段失败：{last}", "!")
            try:
                os.remove(piece)
            except Exception:
                pass

        all_cues.sort(key=lambda c: c["s"])
        log(f"识别完成：{len(all_cues)} 句，用了 {time.time()-t0:.0f} 秒", "✓")
        return all_cues
    finally:
        try:
            os.remove(mp3)
        except Exception:
            pass
        try:
            os.rmdir(tmpdir)
        except Exception:
            pass


def transcribe_volc(video: str, cfg: dict) -> list:
    log(f"服务商：{cfg['label']}")
    log(f"资源 ID：{cfg['resource_id']}")

    tmpdir = tempfile.mkdtemp(prefix="asr_volc_")
    wav = os.path.join(tmpdir, "full.wav")
    try:
        log("抽音频（16k 单声道）…")
        if not extract_audio(video, wav):
            raise SystemExit("  抽音频失败")

        dur = audio_duration(wav)
        size_mb = os.path.getsize(wav) / 1048576
        log(f"音频 {dur/60:.1f} 分钟，{size_mb:.0f} MB")

        # 按「体积上限」算每段能放多长，别傻切固定时长。
        # 16k 单声道 16bit = 32000 字节/秒；base64 后 ×4/3。
        BYTES_PER_SEC = 32000
        MAX_B64_MB = 90                      # 留 10MB 余量给 JSON 和请求头
        seg = MAX_B64_MB * 1048576 / (4 / 3) / BYTES_PER_SEC   # ≈ 2210 秒 ≈ 36 分钟

        chunks = plan_fixed_chunks(dur, seg)
        log(f"每段可放 {seg/60:.0f} 分钟，切成 {len(chunks)} 段上传")

        pieces = []
        for i, (s, e) in enumerate(chunks):
            p = os.path.join(tmpdir, f"c{i:03d}.wav")
            if cut_audio(wav, s, e, p):
                pieces.append((i, s, e, p))
        if not pieces:
            raise SystemExit("  切音频失败")

        t0 = time.time()
        results = {}

        def work(item):
            i, s, e, p = item
            for attempt in range(2):
                try:
                    return i, volc_recognize(p, cfg, 0.0, e - s), None
                except Exception as ex:
                    if attempt == 1:
                        return i, None, ex
                    time.sleep(2)

        with ThreadPoolExecutor(max_workers=max(1, cfg["workers"])) as pool:
            futs = [pool.submit(work, it) for it in pieces]
            for n, f in enumerate(as_completed(futs), 1):
                i, cu, ex = f.result()
                results[i] = (cu, ex)
                sys.stdout.write(f"\r      识别 {n}/{len(pieces)}")
                sys.stdout.flush()
        print()

        cues, failed = [], 0
        for i, s, e, _ in pieces:
            cu, ex = results.get(i, (None, "missing"))
            if cu is None:
                failed += 1
                log(f"第 {i+1} 段失败：{ex}", "!")
                continue
            # 段内时间戳是相对的，加上本段起点
            for c in cu:
                cues.append({"s": round(c["s"] + s, 2),
                             "e": round(c["e"] + s, 2),
                             "text": c["text"]})

        if failed == len(pieces):
            raise SystemExit("  所有分段都失败了，检查 AppID / Token / 资源ID")

        cues.sort(key=lambda c: c["s"])
        total_ch = sum(len(c["text"]) for c in cues)
        log(f"完成：{len(cues)} 句 / {total_ch} 字 / 用时 {time.time()-t0:.0f} 秒", "✓")
        if failed:
            log(f"{failed} 段失败，这部分内容会缺", "!")
        return cues
    finally:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)


# ══════════════════════ 主入口 ══════════════════════

def transcribe_cloud(video: str, cfg: dict) -> list:
    """视频 → 带时间戳的字幕。全程不跑本地模型。"""
    err = check_config(cfg)
    if err:
        raise SystemExit("\n  " + err + "\n")

    # 百炼 Qwen-Audio-ASR：同步接口，返回词级时间戳
    if cfg["native"] == "qwen":
        return transcribe_qwen(video, cfg)

    # 火山引擎走自己的协议（原生逐句时间戳）
    if cfg["native"] == "volc":
        if cfg.get("tier") == "standard":
            return transcribe_volc_standard(video, cfg)
        return transcribe_volc(video, cfg)

    log(f"服务商：{cfg['label']}  ({cfg['model']})")

    tmpdir = tempfile.mkdtemp(prefix="asr_cloud_")
    wav = os.path.join(tmpdir, "full.wav")
    try:
        log("抽音频…")
        if not extract_audio(video, wav):
            raise SystemExit("  抽音频失败")

        dur = audio_duration(wav)
        log(f"音频 {dur/60:.1f} 分钟，{os.path.getsize(wav)//1048576} MB")

        chunks = plan_chunks(wav)
        if not chunks:
            raise SystemExit("  没能切出音频片段")
        log(f"按停顿切成 {len(chunks)} 段，最长 {max(e-s for s,e in chunks):.0f} 秒")

        # 切文件
        pieces = []
        for i, (s, e) in enumerate(chunks):
            p = os.path.join(tmpdir, f"p{i:04d}.wav")
            if cut_audio(wav, s, e, p):
                pieces.append((i, s, e, p))
        log(f"切好 {len(pieces)} 个片段，开始上传识别…")

        results = {}
        done = 0
        t0 = time.time()

        def work(item):
            i, s, e, p = item
            try:
                return i, post_audio(p, cfg), None
            except Exception as ex:
                return i, None, ex

        with ThreadPoolExecutor(max_workers=max(1, cfg["workers"])) as pool:
            futs = [pool.submit(work, it) for it in pieces]
            for f in as_completed(futs):
                i, text, ex = f.result()
                results[i] = text
                done += 1
                if done % 10 == 0 or done == len(pieces):
                    rate = done / max(0.01, time.time() - t0)
                    sys.stdout.write(f"\r      识别 {done}/{len(pieces)}"
                                     f"  ({rate:.1f} 段/秒)")
                    sys.stdout.flush()
        print()

        # 组装字幕
        cues = []
        for i, s, e, _ in pieces:
            txt = results.get(i) or ""
            cues.extend(cues_from_chunk(txt, s, e))

        failed = sum(1 for v in results.values() if not v)
        if failed:
            log(f"{failed} 段没识别出内容（可能是静音）", "!")
        log(f"完成：{len(cues)} 句，用时 {time.time() - t0:.0f} 秒", "✓")
        return cues
    finally:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    # 单文件自测：python asr_cloud.py <视频> [输出.srt]
    import build as _b

    if len(sys.argv) < 2:
        print("用法: python asr_cloud.py <视频文件> [输出.srt]")
        sys.exit(1)
    src = sys.argv[1]
    cfg = asr_config()
    cu = transcribe_cloud(src, cfg)
    if len(sys.argv) >= 3:
        _b.write_srt(cu, sys.argv[2])
        print("  已写入", sys.argv[2])
    else:
        for c in cu[:20]:
            print(f"  {c['s']:7.1f}  {c['text']}")
