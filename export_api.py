#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把课程数据导出成一份机器能读的数据包，给复盘工具和投流系统用。

为什么单独做一份：
    data.json 是给网页看的（字幕、总结、导图混在一起）。
    另一个系统要的是「条件 → 判断 → 建议动作」这种结构化的规则，
    还得知道每条规则出自哪一集哪一秒、有没有别的课说法不一样。

产出（都在 api/ 下）：

    index.json      元信息：集数、生成时间、版本、各文件的 sha256
    episodes.json   每集的结构化数据（时间轴、要点、原话、话术节点）
    rules.json      判定规则：if / then / action / 出处 / 置信度 / 分歧
    glossary.json   术语表
    conflicts.json  跨课分歧（同一件事不同说法）

给投流系统的定位（重要）：
    这些规则是**提醒用**，不是自动执行用。
    每条都带 sources，人能点回原视频核对。
    标了 conflicts 的表示不同课说法不一致，不能当成硬标准。

用法：
    python export_api.py                # 全量
    python export_api.py                # 只抽新集的规则（旧的不动）
    python export_api.py --rules        # 全部重新抽（会花钱，改提示词时才用）
    python export_api.py --limit 6      # 只处理 6 集（先试）
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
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

OUT = os.path.join(HERE, "api")
VERSION = "1"

SYS = (
    "你在把直播电商课程的讲稿整理成可执行的判断规则，给投放系统做特征检测用。"
    "只依据给出的要点，不补充外部知识。输出必须是纯 JSON。"
)

RULE_PROMPT = """下面是几集课程的「运营视角」要点，每条带时间戳和出处。

请把它们提炼成**判定规则**：条件 → 判断 → 建议动作。

输出 JSON：

{{
  "rules": [
    {{
      "if": "什么条件下触发。要带具体数字或明确标准，写清看哪个指标",
      "then": "这个条件说明什么问题",
      "action": "该做什么。一句话，具体到动作",
      "kind": "阈值 | 现象 | 话术 | 数据",
      "ep": "出自哪一集，填集号",
      "t": 秒数（整数）,
      "quote": "原文里最能支撑这条规则的那句话"
    }}
  ]
}}

规矩：
1. 只提炼**有判断标准**的。纯话术技巧（比如「要真诚」）不算规则。
2. 数字必须保留原样（7 到 11、3 到 5 秒、10 倍、20 单）。
3. 一条规则只讲一件事。宁可多拆几条。
4. action 要写「做什么」，不要写「注意」「重视」这种。
5. ep 和 t 必须来自下面给的数据，不要编。找不到对应的就不提这条。
6. 只输出 JSON。

要点数据：
{body}
"""


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def llm_cfg():
    return {
        "key": os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY", ""),
        "base": os.environ.get("LLM_BASE_URL", "https://api.deepseek.com"),
        "model": os.environ.get("LLM_MODEL", "deepseek-chat"),
        "timeout": 300,
    }


def norm_topic(t):
    import re
    return re.sub(r"[\s\-_/、，。·（）()【】]", "", str(t or "")).lower()


# ══════════════════════ 1. 每集结构化 ══════════════════════

def build_episodes(data):
    out = []
    for e in data.get("episodes") or []:
        ai = e.get("ai") or {}
        views = ai.get("views") or {}
        ep = {
            "id": e.get("id"),
            "title": e.get("title"),
            "chapter": e.get("chapter") or "",
            "duration": e.get("duration"),
            "videoKey": e.get("id"),      # 播放器用它找本地文件
            "transcode": e.get("transcode"),
            "keywords": ai.get("keywords") or [],
            "quotes": [{"t": q.get("t"), "text": q.get("text")}
                       for q in (ai.get("quotes") or [])],
            "views": {},
            "timeline": [{"t": c.get("s"), "e": c.get("e"), "text": c.get("text")}
                         for c in (e.get("cues") or [])],
        }
        for k in ("operator", "host"):
            v = views.get(k) or {}
            if not v:
                continue
            ep["views"][k] = {
                "oneLine": v.get("oneLine", ""),
                "playbook": v.get("playbook") or [],
                "pitfalls": v.get("pitfalls") or [],
                "sections": [{
                    "t": s.get("t"),
                    "title": s.get("title", ""),
                    "points": [{"t": p.get("t"), "text": p.get("text")}
                               if isinstance(p, dict) else {"t": 0, "text": str(p)}
                               for p in (s.get("points") or [])],
                } for s in (v.get("sections") or [])],
                "questions": v.get("questions") or [],
            }
        out.append(ep)
    return out


# ══════════════════════ 2. 抽规则 ══════════════════════

def rule_body(eps):
    """把几集的运营要点拼成给模型看的文本。"""
    lines = []
    for e in eps:
        op = (e.get("views") or {}).get("operator") or {}
        if not op:
            continue
        lines.append(f"### 第 {e['id']} 集《{e['title']}》")
        for s in op.get("sections") or []:
            for p in s.get("points") or []:
                t = int(p.get("t") or 0)
                lines.append(f"[{e['id']}|{t}] {p.get('text','')}")
        lines.append("")
    return "\n".join(lines)


def extract_rules(eps, cfg, batch=6):
    rules = []
    groups = [eps[i:i + batch] for i in range(0, len(eps), batch)]
    for n, g in enumerate(groups, 1):
        body = rule_body(g)
        if not body.strip():
            continue
        try:
            raw = B.llm_chat(SYS, RULE_PROMPT.format(body=body), cfg)
            j = B.extract_json(raw)
        except Exception as ex:
            say(f"[{n}/{len(groups)}] 失败：{str(ex)[:70]}", "✗")
            continue
        got = j.get("rules") or []
        for r in got:
            if not isinstance(r, dict):
                continue
            if not (r.get("if") and r.get("action")):
                continue
            rules.append({
                "if": str(r["if"]).strip(),
                "then": str(r.get("then") or "").strip(),
                "action": str(r["action"]).strip(),
                "kind": str(r.get("kind") or "现象").strip(),
                "ep": str(r.get("ep") or "").strip(),
                "t": int(float(r.get("t") or 0)),
                "quote": str(r.get("quote") or "").strip(),
            })
        say(f"[{n}/{len(groups)}] {len(got)} 条 → 累计 {len(rules)}")
    return rules


def dedupe_rules(rules):
    """条件文字几乎一样的合并，出处并在一起。"""
    def key(r):
        import re
        return re.sub(r"[\s，。、,.]", "", r["if"])[:40]
    seen = {}
    for r in rules:
        k = key(r)
        if k in seen:
            src = seen[k].setdefault("sources", [])
            src.append({"ep": r["ep"], "t": r["t"], "quote": r["quote"]})
            continue
        r2 = dict(r)
        r2["sources"] = [{"ep": r["ep"], "t": r["t"], "quote": r["quote"]}]
        seen[k] = r2
    return list(seen.values())


def attach_conflicts(rules, cross):
    """把跨课分歧挂到规则上。有分歧的 rule 不能当硬标准用。"""
    if not cross:
        return rules
    topics = cross.get("topics") or []
    for r in rules:
        hit = []
        txt = (r["if"] + r["then"] + r["action"])
        for t in topics:
            if t.get("verdict") not in ("矛盾", "部分一致"):
                continue
            name = norm_topic(t.get("topic"))
            if not name:
                continue
            # 主题名或它的关键字出现在规则里就算相关
            if name in norm_topic(txt):
                hit.append(t.get("topic"))
            else:
                for c in t.get("claims") or []:
                    k = norm_topic((c.get("claim") or "")[:8])
                    if k and k in norm_topic(txt):
                        hit.append(t.get("topic"))
                        break
        if hit:
            r["conflicts"] = sorted(set(hit))
    return rules


def rate_confidence(rules):
    for r in rules:
        n = len({s["ep"] for s in r.get("sources") or []})
        if r.get("conflicts"):
            r["confidence"] = "有分歧"
        elif n >= 2:
            r["confidence"] = "多源一致"
        else:
            r["confidence"] = "单源"
        r["usageNote"] = "仅作提醒依据，不自动执行；点开 sources 可核对原视频"
    return rules


# ══════════════════════ 主流程 ══════════════════════

def main():
    ap = argparse.ArgumentParser(description="导出机读数据包")
    ap.add_argument("--data", default=os.path.join(HERE, "data.json"))
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--rules", action="store_true",
                    help="全部重新抽规则（默认只抽还没抽过的集）")
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 集")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    with io.open(args.data, encoding="utf-8") as f:
        data = json.load(f)

    print()
    print("  " + "═" * 62)
    print("  导出数据包")
    print("  " + "═" * 62)

    t0 = time.time()

    # ① 每集
    eps = build_episodes(data)
    if args.limit:
        eps = eps[:args.limit]
    p = os.path.join(args.out, "episodes.json")
    with io.open(p, "w", encoding="utf-8") as f:
        json.dump({"version": VERSION, "episodes": eps}, f,
                  ensure_ascii=False, separators=(",", ":"))
    say(f"episodes.json  {len(eps)} 集，{os.path.getsize(p)/1024:.0f} KB", "✓")

    # ② 术语
    gp = os.path.join(HERE, "glossary.json")
    if os.path.exists(gp):
        with io.open(gp, encoding="utf-8") as f:
            g = json.load(f)
        with io.open(os.path.join(args.out, "glossary.json"), "w",
                     encoding="utf-8") as f:
            json.dump(g, f, ensure_ascii=False, separators=(",", ":"))
        say(f"glossary.json  {len(g.get('terms') or [])} 个词", "✓")

    # ③ 跨课分歧
    cp = os.path.join(HERE, "cross.json")
    cross = None
    if os.path.exists(cp):
        with io.open(cp, encoding="utf-8") as f:
            cross = json.load(f)
        with io.open(os.path.join(args.out, "conflicts.json"), "w",
                     encoding="utf-8") as f:
            json.dump(cross, f, ensure_ascii=False, separators=(",", ":"))
        n = len(cross.get("topics") or [])
        say(f"conflicts.json {n} 个跨集主题", "✓")

    # ④ 规则
    rp = os.path.join(args.out, "rules.json")

    # 增量：只抽还没抽过的集。规则是从课程要点来的，
    # 老集的内容不变，重抽一遍结果也一样，纯属白花钱。
    old_rules, covered = [], set()
    if os.path.exists(rp) and not args.rules:
        try:
            with io.open(rp, encoding="utf-8") as f:
                prev = json.load(f)
            old_rules = prev.get("rules") or []
            covered = set(prev.get("covered") or [])
        except Exception:
            pass

    todo_eps = [e for e in eps if str(e.get("id")) not in covered]
    if not args.rules and not todo_eps and old_rules:
        say(f"rules.json 已有 {len(old_rules)} 条，没有新集，直接用", "▸")

    elif not llm_cfg()["key"]:
        say("没有 LLM_API_KEY，跳过抽规则", "!")

    else:
        print()
        say(f"要抽规则的是 {len(todo_eps)} 集"
            + (f"（已有 {len(covered)} 集不重抽）" if covered else ""), "▸")
        if todo_eps:
            new_rules = dedupe_rules(extract_rules(todo_eps, llm_cfg()))
        else:
            new_rules = []
        rules = dedupe_rules((old_rules or []) + new_rules)
        rules = attach_conflicts(rules, cross)
        rules = rate_confidence(rules)
        for i, r in enumerate(rules, 1):
            r["id"] = f"r{i:03d}"
        all_covered = sorted(covered | {str(e.get("id")) for e in todo_eps})
        with io.open(rp, "w", encoding="utf-8") as f:
            json.dump({"version": VERSION,
                       "note": "这些规则是提醒依据，不自动执行。"
                               "标了 conflicts 的表示不同课说法不一致，"
                               "不能当硬标准。",
                       "covered": all_covered,
                       "rules": rules}, f,
                      ensure_ascii=False, indent=1)
            cnt = {}
            for r in rules:
                cnt[r["confidence"]] = cnt.get(r["confidence"], 0) + 1
            say(f"rules.json  {len(rules)} 条规则  {cnt}", "✓")

    # ⑤ 索引
    files = {}
    for n in ("episodes.json", "rules.json", "glossary.json", "conflicts.json"):
        fp = os.path.join(args.out, n)
        if os.path.exists(fp):
            files[n] = {"sha256_16": sha(fp), "bytes": os.path.getsize(fp)}
    idx = {
        "version": VERSION,
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "course": data.get("course"),
        "episodes": len(eps),
        "files": files,
        "schemaNote": {
            "episodes": "每集：id/title/chapter/duration/views{operator,host}/timeline/quotes",
            "rules": "判定规则：if(特征)→then(判断)→action(建议)；"
                     "confidence=多源一致|单源|有分歧",
            "timeline": "字幕时间轴：[{t:开始秒, e:结束秒, text}]",
            "usage": "投流系统按 rules[].if 做特征检测，命中后展示 then/action 提醒人；"
                     "不自动执行。有 conflicts 的标注分歧来源。",
        },
    }
    with io.open(os.path.join(args.out, "index.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, indent=1)
    say(f"index.json  {len(files)} 个文件", "✓")

    print()
    total = sum(v["bytes"] for v in files.values())
    say(f"数据包共 {total/1024:.0f} KB，用时 {time.time()-t0:.0f} 秒", "★")
    say(f"在 {args.out}", "▸")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
