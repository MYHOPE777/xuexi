#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地 FunASR 语音识别：完全免费，带真实时间戳。

用的是阿里达摩院开源的 Paraformer-large，中文效果最好的一批开源模型之一。
第一次跑会自动下模型（约 1.5 GB），之后就一直用本地的。

    python asr_funasr.py 视频.mp4
    python asr_funasr.py 视频.mp4 --device cuda
    python asr_funasr.py 视频.mp4 --out 结果.json
    python asr_funasr.py 视频.mp4 --srt 结果.srt

输出格式跟项目里其它模块一致：cues = [{s: 秒, e: 秒, text: "..."}]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    sys.path.insert(0, HERE)
    import envfile
    envfile.load()
except Exception:
    pass


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def have(bin_name):
    import shutil
    return shutil.which(bin_name) is not None


def extract_wav(video, out_wav):
    """抽成 16k 单声道 wav —— FunASR 只吃这个格式。"""
    cmd = ["ffmpeg", "-y", "-nostdin", "-loglevel", "error",
           "-i", video, "-vn", "-ac", "1", "-ar", "16000",
           "-c:a", "pcm_s16le", out_wav]
    r = subprocess.run(cmd, capture_output=True)
    return r.returncode == 0 and os.path.exists(out_wav)


_MODEL = None


def get_model(device="cpu"):
    global _MODEL
    if _MODEL is not None:
        return _MODEL
    from funasr import AutoModel

    say(f"加载模型（第一次会自动下载约 1.5 GB，之后不用再下）…", "▸")
    t0 = time.time()
    _MODEL = AutoModel(
        model="paraformer-zh",        # 声学模型：中文识别
        vad_model="fsmn-vad",         # 断句：找出哪段有人说话
        punc_model="ct-punc",         # 加标点
        device=device,
        disable_update=True,
        hub="ms",                     # 从魔搭下
    )
    say(f"模型就绪，用了 {time.time() - t0:.0f} 秒", "✓")
    return _MODEL


def transcribe_funasr(video, device="cpu", keep_wav="", verbose=True,
                      hotword=""):
    """视频 → cues。返回 (cues, 说明)。"""
    if not have("ffmpeg"):
        raise SystemExit("  没装 ffmpeg")

    tmpdir = tempfile.mkdtemp(prefix="funasr_")
    wav = keep_wav or os.path.join(tmpdir, "a.wav")
    try:
        if verbose:
            say("抽音频（16k 单声道）…", "▸")
        if not extract_wav(video, wav):
            raise SystemExit("  抽音频失败")
        dur = os.path.getsize(wav) / (16000 * 2)
        if verbose:
            say(f"音频 {dur/60:.1f} 分钟", "▸")

        model = get_model(device)

        if verbose:
            say("识别中…", "▸")
        t0 = time.time()
        kw = {}
        if hotword:
            # 热词：把课程里的行话告诉模型，识别时优先往这上面靠。
            # Paraformer-seaco 支持这个，空格分隔，不用加逗号。
            kw["hotword"] = hotword
            if verbose:
                say(f"热词 {len(hotword.split())} 个：{hotword[:60]}…", "▸")
        res = model.generate(
            input=wav,
            batch_size_s=300,             # 一次处理多少秒，显卡够大可以调高
            sentence_timestamp=True,      # 要句子级时间戳
            return_raw_text=False,
            **kw,
        )
        sec = time.time() - t0
        speed = (dur / sec) if sec > 0 else 0
        if verbose:
            say(f"识别完成，用了 {sec:.0f} 秒（{speed:.1f} 倍速）", "✓")

        return to_cues(res), f"{sec:.0f} 秒，{speed:.1f} 倍速"
    finally:
        if not keep_wav:
            try:
                os.remove(wav)
                os.rmdir(tmpdir)
            except Exception:
                pass


def to_cues(res):
    """把 FunASR 的结果整理成 [{s, e, text}]。"""
    cues = []
    if not res:
        return cues
    r0 = res[0] if isinstance(res, list) else res
    sents = r0.get("sentence_info") or []

    if sents:
        for s in sents:
            txt = (s.get("text") or "").strip()
            if not txt:
                continue
            # FunASR 给的是毫秒
            st = float(s.get("start", 0)) / 1000.0
            en = float(s.get("end", 0)) / 1000.0
            cues.append({"s": round(st, 2), "e": round(en, 2), "text": txt})
        return cues

    # 没有句子信息就退回整段
    txt = (r0.get("text") or "").strip()
    if txt:
        cues.append({"s": 0.0, "e": 0.0, "text": txt})
    return cues


def to_srt(cues):
    def t(x):
        h, rem = divmod(int(x), 3600)
        m, s = divmod(rem, 60)
        ms = int(round((x - int(x)) * 1000))
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    out = []
    for i, c in enumerate(cues, 1):
        out.append(str(i))
        out.append(f"{t(c['s'])} --> {t(c['e'])}")
        out.append(c["text"])
        out.append("")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="本地 FunASR 识别（免费，带时间戳）")
    ap.add_argument("video", help="视频或音频文件")
    ap.add_argument("--device", default="cpu", help="cpu 或 cuda")
    ap.add_argument("--out", help="结果存成 json")
    ap.add_argument("--srt", help="顺便导出 srt 字幕")
    ap.add_argument("--wav", help="把抽出来的 wav 留着（调试用）")
    ap.add_argument("--hotword", default="",
                    help="热词，空格分隔，比如 \"话术 逼单 拉流 罗盘 千次\"")
    args = ap.parse_args()

    if not os.path.exists(args.video):
        raise SystemExit(f"  文件不存在：{args.video}")

    print()
    print("  " + "═" * 56)
    print("  本地 FunASR 识别")
    print("  " + "═" * 56)
    say(f"输入  {os.path.basename(args.video)}")
    say(f"设备  {args.device}")
    print()

    t0 = time.time()
    cues, note = transcribe_funasr(args.video, args.device, args.wav or "",
                                   hotword=args.hotword)
    print()
    say(f"共 {len(cues)} 句，总耗时 {time.time() - t0:.0f} 秒", "★")
    for c in cues[:6]:
        print(f"    [{c['s']:7.2f} → {c['e']:7.2f}] {c['text']}")
    if len(cues) > 6:
        print(f"    … 还有 {len(cues) - 6} 句")

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump({"cues": cues, "note": note}, f,
                      ensure_ascii=False, indent=1)
        say(f"存到 {args.out}", "✓")
    if args.srt:
        with open(args.srt, "w", encoding="utf-8", newline="\n") as f:
            f.write(to_srt(cues))
        say(f"存到 {args.srt}", "✓")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
