#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查重：找出「同一节课录了两遍」的集。

为什么需要：
    录屏软件有时会把同一场直播录两份（手机一份、电脑一份），
    或者中途停了又重开。时间上它们互相重叠，内容也重复。
    直接入库就是重复的两集，学员点哪个都一样。

怎么判断：
    拿字幕比。先去掉标点和空格，切成 12 个字一段的「碎片」，
    然后看两份字幕的碎片有多重合。

    用「包含度」而不是「相似度」：
        A 全部碎片里有 95% 出现在 B 里 → A 是 B 的一部分
    因为录两份的时候常常一份录早了、一份录晚了，长度不一样，
    算普通的相似度会偏低，看不出是同一节课。

    包含度 > 0.6 就当成重复。这个阈值是拿真数据试出来的。

用法：
    python dedupe_episodes.py                 # 只看报告
    python dedupe_episodes.py --min 0.5       # 阈值放宽一点
    python dedupe_episodes.py --drop          # 把重复的短的删掉
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# 判重前先去掉这些，它们不影响内容
SURE = 0.85        # 到这个程度基本就是同一节课
NOISE = re.compile(r"[\s，。！？、,.!?;；:：\"'“”‘’()（）\[\]【】—\-…·]")


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def shingles(text, k=12):
    """把字幕切成 k 个字一段的碎片集合。"""
    t = NOISE.sub("", str(text or ""))
    if len(t) < k:
        return {t} if t else set()
    return {t[i:i + k] for i in range(0, len(t) - k + 1)}


def containment(a, b):
    """a 有多少比例出现在 b 里。0~1。"""
    if not a or not b:
        return 0.0
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    return len(small & big) / len(small)


def load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser(description="找出同一节课录了两遍的集")
    ap.add_argument("--data", default=os.path.join(HERE, "data.json"))
    ap.add_argument("--min", type=float, default=0.6,
                    help="包含度超过多少算重复（默认 0.6）")
    ap.add_argument("--drop", action="store_true",
                    help="真的把重复的删掉（留字数多的那份）")
    ap.add_argument("--report", default="", help="报告存成 json")
    args = ap.parse_args()

    d = load(args.data)
    eps = [e for e in (d.get("episodes") or []) if e.get("cues")]
    if len(eps) < 2:
        say("不到两集，没什么好比的")
        return 0

    print()
    print("  " + "═" * 66)
    print("  查重")
    print("  " + "═" * 66)
    say(f"比 {len(eps)} 集的字幕，去掉标点后切 12 字碎片")

    # 先把每集的碎片算出来，别在双重循环里反复算
    bags = {}
    texts = {}
    for e in eps:
        t = "".join(c.get("text", "") for c in e["cues"])
        texts[e["id"]] = t
        bags[e["id"]] = shingles(t)
    say(f"每集碎片数：最多 {max(len(v) for v in bags.values())}，"
        f"最少 {min(len(v) for v in bags.values())}")

    pairs = []
    ids = [e["id"] for e in eps]
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = ids[i], ids[j]
            c = containment(bags[a], bags[b])
            if c >= args.min:
                pairs.append((c, a, b))

    pairs.sort(reverse=True)
    by_id = {e["id"]: e for e in eps}

    print()
    if not pairs:
        say(f"没有包含度超过 {args.min} 的组合 —— 内容都是独立的", "✓")
        print()
        return 0

    # 分两档：极高 = 几乎肯定是同一节课录了两遍；
    # 中高 = 可能重复，也可能是老师在相邻两段里把同一件事又讲了一遍。
    # 拿真数据试过：同一门课连续两段讲同一个主题，能到 78%，
    # 那不是重复，是老师重讲。真正的重复录制会高得多。
    sure = [x for x in pairs if x[0] >= SURE]
    maybe = [x for x in pairs if x[0] < SURE]

    def show(title, rows, tag):
        if not rows:
            return
        print()
        say(title, tag)
        print()
        print(f"  {'包含度':>7}   {'集':<24}{'集':<24}")
        print("  " + "-" * 62)
        for c, a, b in rows:
            ta = by_id[a]["title"][:18]
            tb = by_id[b]["title"][:18]
            print(f"  {c*100:6.1f}%   {a} {ta:<22}{b} {tb:<22}")

    show(f"几乎肯定是同一节课录了两遍（包含度 ≥ {SURE*100:.0f}%）", sure, "⚠")
    show(f"高度相似，值得看一眼（{args.min*100:.0f}%~{SURE*100:.0f}%）",
         maybe, "~")

    # 建议留哪个：字数多的
    drop = set()
    for c, a, b in sure:
        keep, kill = (a, b) if len(texts[a]) >= len(texts[b]) else (b, a)
        if keep not in drop:
            drop.add(kill)

    print()
    if drop:
        say("建议删掉这些（留字数多的那份）：", "▸")
        for i in sorted(drop):
            e = by_id[i]
            say(f"  {i}  {e['title'][:30]}  {len(texts[i])} 字", "  ")
    if maybe:
        say("中高相似度的那些没算进删除，要不要删你自己看", "▸")

    if args.report:
        with io.open(args.report, "w", encoding="utf-8") as f:
            json.dump([{"containment": round(c, 3), "a": a, "b": b,
                        "a_title": by_id[a]["title"],
                        "b_title": by_id[b]["title"]} for c, a, b in pairs],
                      f, ensure_ascii=False, indent=1)
        say(f"报告存在 {args.report}")

    if not args.drop:
        print()
        say("只是看看，没动 data.json。确认了再加 --drop", "▸")
        print()
        return 0

    before = len(d["episodes"])
    d["episodes"] = [e for e in d["episodes"] if str(e["id"]) not in drop]
    tmp = args.data + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, args.data)
    print()
    say(f"删掉 {before - len(d['episodes'])} 集，现在 {len(d['episodes'])} 集", "✓")
    say("记得重跑：python package.py && python cos_deploy.py --prune", "▸")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
