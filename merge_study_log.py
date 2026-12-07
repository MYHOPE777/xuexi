#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把学员导出的「学习记录」合并，分析哪些概念最陌生。

为什么需要：
    网页是纯静态的，学员点术语的记录存在他自己浏览器里。
    现在没有后端（云函数要控制台授权），所以走「学员导出 → 发给你 → 你合并」。

    查得最多的词，大概率是新手没听过、需要单独讲的。
    这时候开一次公开课，比一集一集重复解释高效得多。

用法：
    python merge_study_log.py 学习记录*.json       # 几个文件一起
    python merge_study_log.py --dir 学习记录/       # 或者一整个文件夹
    python merge_study_log.py ... --out 学情报告.md

产出：
    终端里打一份排名，同时写一份 markdown 报告
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def load_files(patterns, folder):
    paths = []
    for pat in patterns or []:
        paths += glob.glob(pat)
    if folder:
        paths += [os.path.join(folder, n) for n in os.listdir(folder)
                  if n.lower().endswith(".json")]
    paths = sorted({os.path.abspath(p) for p in paths if os.path.isfile(p)})
    out = []
    for p in paths:
        try:
            with io.open(p, encoding="utf-8") as f:
                d = json.load(f)
            # 网页导出的带 kind="study-log"；
            # 云函数存到 COS 的那份没有 kind 字段，只有 sid/hits/missing。
            # 两种都要认，不然从 COS 拉下来的全被跳过。
            is_log = (d.get("kind") == "study-log"
                      or "hits" in d or "missing" in d)
            if not is_log:
                say(f"跳过（不是学习记录）：{os.path.basename(p)}", "!")
                continue
            if not d.get("_file"):
                d["_file"] = os.path.basename(p)
            d["_file"] = os.path.basename(p)
            out.append(d)
        except Exception as e:
            say(f"读不了 {os.path.basename(p)}：{e}", "!")
    return out


def main():
    ap = argparse.ArgumentParser(description="合并学习记录")
    ap.add_argument("files", nargs="*", help="导出的 json 文件")
    ap.add_argument("--dir", default="", help="或者给一个文件夹")
    ap.add_argument("--out", default=os.path.join(HERE, "学情报告.md"))
    ap.add_argument("--top", type=int, default=30)
    args = ap.parse_args()

    logs = load_files(args.files, args.dir)
    if not logs:
        print()
        say("没有可用的学习记录", "✗")
        say("让学员在网页上点「📊 导出学习记录」，把下载的 json 发给你", "▸")
        print()
        return 1

    # ── 合并 ──
    hit_n = Counter()          # 词 → 被查总次数
    hit_students = Counter()   # 词 → 有几个学员查过
    hit_eps = defaultdict(set)  # 词 → 涉及哪些集
    miss_n = Counter()         # 没收录的词
    miss_students = Counter()

    for lg in logs:
        for k, v in (lg.get("hits") or {}).items():
            t = str(v.get("term") or k)
            n = int(v.get("n") or 1)
            hit_n[t] += n
            hit_students[t] += 1
            for ep in v.get("eps") or []:
                hit_eps[t].add(str(ep))
        for k, v in (lg.get("missing") or {}).items():
            t = str(v.get("term") or k)
            miss_n[t] += int(v.get("n") or 1)
            miss_students[t] += 1

    # ── 终端报告 ──
    print()
    print("  " + "═" * 64)
    print("  学情分析")
    print("  " + "═" * 64)
    say(f"合并了 {len(logs)} 份记录")
    for lg in logs:
        nh = len(lg.get("hits") or {})
        nm = len(lg.get("missing") or {})
        print(f"    {lg['_file']:<34} 查过 {nh} 个词，未收录 {nm} 个")

    print()
    total_hits = sum(hit_n.values())
    say(f"总查询 {total_hits} 次，涉及 {len(hit_n)} 个词")

    # 有 glossary 就分一下哪些是已收录的
    gp = os.path.join(HERE, "glossary.json")
    levels = {}
    if os.path.exists(gp):
        with io.open(gp, encoding="utf-8") as f:
            g = json.load(f)
        for x in g.get("terms") or []:
            levels[x["term"]] = x.get("level", "")

    print()
    print(f"  查得最多的 {args.top} 个词：")
    print(f"    {'次数':>5}  {'人数':>4}  {'级别':<6}词 / 涉及的集")
    print("    " + "-" * 62)
    top = hit_n.most_common(args.top)
    for t, n in top:
        lv = levels.get(t, "未收录")
        eps = sorted(hit_eps.get(t) or [])
        ep_s = "、".join(eps[:5]) + ("…" if len(eps) > 5 else "")
        print(f"    {n:>5}  {hit_students[t]:>4}  {lv:<6}{t}   {ep_s}")

    if miss_n:
        print()
        say(f"术语表里没有、但学员查了的词（{len(miss_n)} 个）：", "⚠")
        for t, n in miss_n.most_common(20):
            print(f"    {n:>4} 次  {t}")
        say("这些词下次跑 build_glossary.py 会自动带上", "▸")

    # ── 建议 ──
    print()
    print("  " + "─" * 64)
    # 「多人反复查」才有开课价值。只有一个学员查过的不算。
    need = 2 if len(logs) >= 2 else 1
    hot = [t for t, n in hit_n.most_common(15) if hit_students[t] >= need]
    if hot:
        say("建议单独讲一节的（多人反复查）：", "★")
        for t in hot:
            print(f"    · {t}   {hit_students[t]} 人查过，共 {hit_n[t]} 次")
    else:
        say("还没有哪个词被多人反复查，数据太少或大家都懂", "▸")

    # ── 写报告 ──
    lines = []
    lines.append("# 学情分析")
    lines.append("")
    lines.append(f"- 合并记录：{len(logs)} 份")
    lines.append(f"- 总查询：{total_hits} 次，涉及 {len(hit_n)} 个词")
    lines.append(f"- 未收录词：{len(miss_n)} 个")
    lines.append("")
    lines.append("## 查得最多的词")
    lines.append("")
    lines.append("| 词 | 次数 | 人数 | 级别 | 涉及集 |")
    lines.append("|---|---|---|---|---|")
    for t, n in top:
        eps = sorted(hit_eps.get(t) or [])
        lines.append(f"| {t} | {n} | {hit_students[t]} | "
                     f"{levels.get(t, '未收录')} | {'、'.join(eps[:6])} |")
    if miss_n:
        lines.append("")
        lines.append("## 术语表没有、但学员查了")
        lines.append("")
        lines.append("| 词 | 次数 |")
        lines.append("|---|---|")
        for t, n in miss_n.most_common(30):
            lines.append(f"| {t} | {n} |")
    if hot:
        lines.append("")
        lines.append("## 建议单独开课讲")
        lines.append("")
        for t in hot:
            lines.append(f"- **{t}** —— {hit_students[t]} 人查过，共 {hit_n[t]} 次")
    lines.append("")
    lines.append("## 每个学员")
    lines.append("")
    for lg in logs:
        lines.append(f"- {lg['_file']}：查过 {len(lg.get('hits') or {})} 个词，"
                     f"未收录 {len(lg.get('missing') or {})} 个")

    with io.open(args.out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    print()
    say(f"报告写到 {args.out}", "✓")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
