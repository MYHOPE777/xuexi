# -*- coding: utf-8 -*-
"""三集全部用 Qwen 重新识别，再重新生成总结。"""
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import envfile  # noqa: E402
envfile.load()
import asr_cloud as A  # noqa: E402
import build as B  # noqa: E402

PATH = os.path.join(HERE, "data.json")
MP4 = {
    "框架憋单1": r"E:\转码完成\微客老师话术线下课\框架憋单1.mp4",
    "框架憋单2": r"E:\转码完成\微客老师话术线下课\框架憋单2.mp4",
    "微客老师点对点": r"E:\转码完成\微客老师话术线下课\微客老师点对点.mp4",
}
d = json.load(io.open(PATH, encoding="utf-8"))
cfg = A.asr_config()
llm = {
    "key": os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY", ""),
    "base": os.environ.get("LLM_BASE_URL", "https://api.deepseek.com"),
    "model": os.environ.get("LLM_MODEL", "deepseek-chat"),
    "timeout": 300,
}

print()
print("  ══ 用 Qwen 重新识别三集 ══")
for e in d["episodes"]:
    key = next((k for k in MP4 if k in e["title"]), None)
    if not key:
        print(f"  跳过 {e['title']}（找不到对应 mp4）")
        continue
    mp4 = MP4[key]
    if not os.path.exists(mp4):
        print(f"  跳过 {e['title']}（{mp4} 不在）")
        continue
    print()
    print(f"  ── {e['title']} ──")
    old_n = len(e.get("cues") or [])
    t0 = time.time()
    cues = A.transcribe_cloud(mp4, cfg)
    if not cues:
        print("  失败，保持原样")
        continue
    e["cues"] = cues
    print(f"  {old_n} 句 → {len(cues)} 句，用了 {time.time()-t0:.0f} 秒")
    json.dump(d, io.open(PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

print()
print("  ══ 用新字幕重新生成总结 ══")
for e in d["episodes"]:
    print()
    print(f"  ── {e['title']}（{len(e['cues'])} 句）──")
    t0 = time.time()
    try:
        user = B.USER_PROMPT.format(ep=e["title"], body=B.build_transcript_text(e["cues"]))
        raw = B.llm_chat(B.SYS_PROMPT, user, llm)
        ai = B.normalize_ai(B.extract_json(raw))
    except Exception as ex:
        print(f"  失败：{ex}")
        continue
    e["ai"] = ai
    pts = sum(len(s["points"]) for s in ai["sections"])
    print(f"  {time.time()-t0:.0f} 秒：{len(ai['sections'])} 段 / {pts} 条要点 / "
          f"{len(ai['playbook'])} 步 / {len(ai['quotes'])} 句原话")
    json.dump(d, io.open(PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

print()
print("  全部完成")
