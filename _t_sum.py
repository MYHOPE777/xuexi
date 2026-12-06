# -*- coding: utf-8 -*-
"""用新提示词重跑第02集的总结，跟旧的摆一起比。"""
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
import build as B  # noqa: E402

d = json.load(io.open(os.path.join(HERE, "data.json"), encoding="utf-8"))
ep = [x for x in d["episodes"] if "框架憋单2" in x["title"]][0]
old = ep["ai"]

cfg = {
    "key": os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY", ""),
    "base": os.environ.get("LLM_BASE_URL", "https://api.deepseek.com"),
    "model": os.environ.get("LLM_MODEL", "deepseek-chat"),
    "timeout": 300,
}
print()
print(f"  模型 {cfg['model']}   字幕 {len(ep['cues'])} 句")
print("  生成中（新提示词）…")
t0 = time.time()
user = B.USER_PROMPT.format(ep=ep["title"], body=B.build_transcript_text(ep["cues"]))
raw = B.llm_chat(B.SYS_PROMPT, user, cfg)
new = B.normalize_ai(B.extract_json(raw))
sec = time.time() - t0
print(f"  完成，{sec:.0f} 秒")


def stat(a, name):
    pts = [p for s in a.get("sections") or [] for p in s["points"]]
    chars = sum(len(p) for p in pts)
    q = a.get("questions") or []
    return {
        "段落数": len(a.get("sections") or []),
        "要点数": len(pts),
        "要点总字数": chars,
        "平均每条": round(chars / len(pts)) if pts else 0,
        "问答": len(q),
        "问答总字数": sum(len(x.get("a") or "") for x in q),
        "原话": len(a.get("quotes") or []),
        "步骤": len(a.get("playbook") or []),
        "导图行数": len((a.get("mindmap") or "").splitlines()),
    }


o, n = stat(old, "旧"), stat(new, "新")
print()
print("  ══ 旧 vs 新 ══")
print(f"  {'指标':<14}{'旧':>10}{'新':>10}")
print("  " + "-" * 36)
for k in o:
    print(f"  {k:<14}{o[k]:>10}{n[k]:>10}")

print()
print("  ══ 新的一句话 ══")
print(f"  {new['oneLine']}")

print()
print("  ══ 新的要点长什么样（前 2 段）══")
for s in (new.get("sections") or [])[:2]:
    print(f"  【{s['title']}】")
    for p in s["points"]:
        print(f"    - {p}")
    print()

print("  ══ 新的可照做步骤 ══")
for i, p in enumerate((new.get("playbook") or [])[:6], 1):
    print(f"    {i}. {p}")

print()
print("  ══ 老师原话摘录（前 5 条）══")
for q in (new.get("quotes") or [])[:5]:
    m, sec2 = divmod(int(q["t"]), 60)
    print(f"    [{m:02d}:{sec2:02d}] {q['text']}")

json.dump(new, io.open(os.path.join(HERE, "_新总结.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print()
print("  存到 _新总结.json")
