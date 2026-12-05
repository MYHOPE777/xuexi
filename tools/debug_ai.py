#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""调试：看模型到底返回了什么 t 字段。"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from build import SYS_PROMPT, USER_PROMPT, build_transcript_text, llm_chat, extract_json

with open("data.json", "r", encoding="utf-8") as f:
    data = json.load(f)
ep = data["episodes"][0]

cfg = {
    "key": os.environ["LLM_API_KEY"],
    "base": os.environ.get("LLM_BASE_URL", "https://api.deepseek.com"),
    "model": os.environ.get("LLM_MODEL", "deepseek-chat"),
    "timeout": 300,
}

body = build_transcript_text(ep["cues"])
print(f"字幕 {len(ep['cues'])} 句，送进模型 {len(body)} 字符")
print("前 3 行字幕：")
for line in body.split("\n")[:3]:
    print("   ", line)
print()

user = USER_PROMPT.format(ep=ep["id"], body=body)
raw = llm_chat(SYS_PROMPT, user, cfg)
print("模型原始返回前 400 字符：")
print(raw[:400])
print()

ai = extract_json(raw)
print("解析出的 sections 的 t 字段：")
for s in (ai.get("sections") or [])[:10]:
    print(f"   t={s.get('t')!r:>14}   type={type(s.get('t')).__name__:<6}  {s.get('title')}")

print("\nquestions 的 t 字段：")
for q in (ai.get("questions") or [])[:5]:
    print(f"   t={q.get('t')!r:>14}   {q.get('q')[:30]}")
