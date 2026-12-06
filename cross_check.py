#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨课对照：把 15 集里的具体断言抽出来，按主题归类，标出一致 / 矛盾。

为什么要做：
    不同的课讲同一个概念，说法经常不一样。学员不知道信哪个。
    这里把「谁在哪一集说了什么」摆在一起，矛盾的地方明确标出来，
    而不是给一个假惺惺的「置信度 87%」。

做法：
    ① 每集抽 10~15 条「可验证断言」（有数字或明确标准的，不要空话）
    ② 按归一化主题聚簇
    ③ 同一个主题有 ≥2 个不同集的说法时，交给模型判断
       一致 / 部分一致 / 矛盾
    ④ 写成 cross.json，供飞书和网页引用

用法：
    python cross_check.py                  # 全量跑
    python cross_check.py --limit 3        # 先试 3 集
    python cross_check.py --only 05,08     # 只跑指定集
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    import envfile
    envfile.load()
except Exception:
    pass

import build as B  # noqa: E402

OUT = os.path.join(HERE, "cross.json")

SYS = (
    "你是严谨的课程内容校对。只依据给出的文字工作，不补充外部知识。"
    "输出必须是纯 JSON，不要解释、不要 markdown 围栏。"
)

CLAIM_PROMPT = """下面是一门课第 {ep} 集的字幕。

请提取 10~15 条**可验证的具体断言** —— 必须带数字、区间、阈值，或者
明确的判断标准。不要提取「要重视」「要灵活」这类空话。

输出 JSON：

{{
  "claims": [
    {{
      "topic": "归一化主题，6 字以内。同一个概念在不同课里要用同一个词，比如：曝光精准区间 / 千次阈值 / 逼单时机 / 洗透标准 / 封单说法 / 上车话术结构",
      "claim": "断言本身，一句话，数字必须保留原样",
      "t": "时间戳，原样复制字幕里的 [ ]"
    }}
  ]
}}

规矩：
1. 一条只讲一件事。
2. 老师说了具体数字就原样搬（7 到 11、3 到 5 秒、10 倍、20 单）。
3. topic 尽量用常见说法，方便跨课对照。
4. 只输出 JSON。

字幕内容：
{body}
"""

JUDGE_PROMPT = """下面几组断言，每组来自不同的课，说的应该是同一个概念。

请逐组判断它们的说法是否一致：

{groups}

输出 JSON：

{{
  "verdicts": [
    {{
      "topic": "原样复制该组的 topic",
      "verdict": "一致 | 部分一致 | 矛盾",
      "note": "一句话说清差别在哪；一致的写「说法相同」",
      "key_diff": "如果矛盾，指出具体冲突的数字或标准；否则留空"
    }}
  ]
}}

判断标准：
· 一致：数字、区间、标准都对得上，只是措辞不同
· 部分一致：大方向一样，但具体数值或条件有出入
· 矛盾：同一个问题上给了互相冲突的结论
只输出 JSON。
"""


TOPIC_PROMPT = """下面是一堆从课程里抽出来的主题名，很多说的是同一个东西，
   只是叫法不一样（比如「曝光精准区间」「曝光区间」「曝光精准度」）。

请把它们合并成若干组，每组给一个标准名：

{topics}

输出 JSON：

{{"groups": [
  {{"canonical": "标准名，6 字以内",
    "members": ["原始主题名1", "原始主题名2"]}}
]}}

规矩：
1. 只有确实指同一个概念的才合并，沾边不算。
2. 每个原始主题名必须出现在且只出现在一个组里。
3. 实在归不了类的，单独成组，members 里只有它自己。
4. 只输出 JSON。
"""


def canonicalize(topics, cfg):
    """把主题名归类，返回 {归一化原名: 标准名}。"""
    uniq = sorted({t for t in topics if t})
    if len(uniq) < 2:
        return {norm_topic(t): t for t in uniq}
    listed = "\n".join(f"  {i+1}. {t}" for i, t in enumerate(uniq))
    try:
        raw = B.llm_chat(SYS, TOPIC_PROMPT.format(topics=listed), cfg)
        j = B.extract_json(raw)
    except Exception as e:
        print(f"  ! 归一失败：{e}")
        return {norm_topic(t): t for t in uniq}

    m = {}
    for g in j.get("groups") or []:
        canon = str(g.get("canonical") or "").strip()
        if not canon:
            continue
        for mem in g.get("members") or []:
            mem = str(mem).strip()
            if mem:
                m[norm_topic(mem)] = canon
    # 没归到的自己一组
    for t in uniq:
        m.setdefault(norm_topic(t), t)
    return m


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def norm_topic(t):
    return re.sub(r"[\s\-_/、，。·（）()【】]", "", str(t or "")).lower()


def llm_cfg():
    return {
        "key": os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY", ""),
        "base": os.environ.get("LLM_BASE_URL", "https://api.deepseek.com"),
        "model": os.environ.get("LLM_MODEL", "deepseek-chat"),
        "timeout": 300,
    }


def extract_claims(ep, cfg):
    body = B.build_transcript_text(ep["cues"], limit=40000)
    raw = B.llm_chat(SYS, CLAIM_PROMPT.format(ep=ep["title"], body=body), cfg)
    j = B.extract_json(raw)
    out = []
    for c in j.get("claims") or []:
        topic = str(c.get("topic") or "").strip()
        claim = str(c.get("claim") or "").strip()
        if not topic or not claim:
            continue
        out.append({
            "topic": topic,
            "claim": claim,
            "t": round(B.to_sec(c.get("t", 0)), 1),
            "ep": ep["id"],
            "title": ep["title"],
        })
    return out


def judge(group_map, cfg):
    """每组一个模型判断。一次全塞进去。"""
    groups = []
    idx = 0
    for topic, items in group_map.items():
        idx += 1
        lines = "\n".join(
            f"  {i+1}. 《{it['title']}》说：{it['claim']}"
            for i, it in enumerate(items))
        groups.append(f"{idx}. topic：{items[0]['canonical']}\n{lines}")
    if not groups:
        return {}

    prompt = JUDGE_PROMPT.format(groups="\n\n".join(groups))
    try:
        raw = B.llm_chat(SYS, prompt, cfg)
        j = B.extract_json(raw)
    except Exception as e:
        say(f"判断失败：{e}", "!")
        return {}

    out = {}
    for v in j.get("verdicts") or []:
        key = norm_topic(v.get("topic"))
        if key:
            out[key] = {
                "verdict": str(v.get("verdict") or "").strip(),
                "note": str(v.get("note") or "").strip(),
                "key_diff": str(v.get("key_diff") or "").strip(),
            }
    return out


def main():
    ap = argparse.ArgumentParser(description="跨课对照")
    ap.add_argument("--data", default=os.path.join(HERE, "data.json"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default="", help="只跑这几集，逗号分隔")
    args = ap.parse_args()

    with open(args.data, encoding="utf-8") as f:
        d = json.load(f)
    eps = [e for e in d.get("episodes") or [] if e.get("cues")]
    if args.only:
        want = {x.strip() for x in args.only.split(",")}
        eps = [e for e in eps if str(e["id"]) in want]
    if args.limit:
        eps = eps[:args.limit]

    cfg = llm_cfg()
    print()
    print("  " + "═" * 58)
    print("  跨课对照")
    print("  " + "═" * 58)
    say(f"要分析 {len(eps)} 集")

    all_claims = []
    t0 = time.time()
    for i, ep in enumerate(eps, 1):
        try:
            cs = extract_claims(ep, cfg)
            all_claims += cs
            say(f"[{i}/{len(eps)}] {ep['id']} {ep['title'][:18]} → {len(cs)} 条")
        except Exception as e:
            say(f"[{i}/{len(eps)}] {ep['id']} 失败：{e}", "!")

    say(f"共抽出 {len(all_claims)} 条断言，用了 {time.time()-t0:.0f} 秒")

    # 先把不同叫法归到同一个主题上，再聚簇
    print()
    say("正在把不同叫法归类…", "▸")
    cmap = canonicalize([c["topic"] for c in all_claims], cfg)
    for c in all_claims:
        c["canonical"] = cmap.get(norm_topic(c["topic"]), c["topic"])

    groups = {}
    for c in all_claims:
        groups.setdefault(norm_topic(c["canonical"]), []).append(c)

    multi = {k: v for k, v in groups.items()
             if len({x["ep"] for x in v}) >= 2}
    single = {k: v for k, v in groups.items()
              if len({x["ep"] for x in v}) < 2}
    say(f"跨集主题 {len(multi)} 个，只有单集说法的 {len(single)} 个")

    print()
    say("正在判断说法是否一致…", "▸")
    verdicts = judge(multi, cfg)

    # 汇总
    topics = []
    for key, items in sorted(multi.items(), key=lambda kv: -len(kv[1])):
        v = verdicts.get(key) or {}
        topics.append({
            "topic": items[0]["canonical"],
            "verdict": v.get("verdict", "未判断"),
            "note": v.get("note", ""),
            "key_diff": v.get("key_diff", ""),
            "claims": items,
        })

    cnt = {}
    for t in topics:
        cnt[t["verdict"]] = cnt.get(t["verdict"], 0) + 1

    result = {
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "episodes": len(eps),
        "claims": len(all_claims),
        "topics": topics,
        "single": [{"topic": v[0]["canonical"], "claim": v[0]["claim"],
                    "ep": v[0]["ep"], "t": v[0]["t"], "title": v[0]["title"]}
                   for v in single.values()],
    }
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)

    print()
    print("  " + "═" * 58)
    for k, n in sorted(cnt.items(), key=lambda kv: -kv[1]):
        print(f"  {k}：{n} 个主题")
    print("  " + "═" * 58)
    print()
    for t in topics[:6]:
        mark = {"一致": "✓", "部分一致": "~", "矛盾": "✗"}.get(t["verdict"], "?")
        print(f"  {mark} 【{t['topic']}】{t['verdict']}")
        if t["note"]:
            print(f"     {t['note']}")
        for c in t["claims"][:3]:
            print(f"       {c['ep']}·{c['title'][:12]}   {c['claim'][:50]}")
        print()
    say(f"存到 {OUT}", "✓")
    print()


if __name__ == "__main__":
    main()
