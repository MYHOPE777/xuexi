#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""看每一集是用什么参数转出来的，以及源文件叫什么。

为什么需要：
    源文件转完就删了。万一发现参数选错了（比如 720p 字幕太小看不清），
    得知道要重下哪些源文件、当时用的什么参数。

用法：
    python show_transcode.py              # 全部列出来
    python show_transcode.py --mismatch   # 只看跟大多数不一样的
    python show_transcode.py --sources    # 看删掉的源文件清单
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def main():
    ap = argparse.ArgumentParser(description="看转码参数和源文件")
    ap.add_argument("--data", default=os.path.join(HERE, "data.json"))
    ap.add_argument("--sources", action="store_true", help="看源文件清单")
    ap.add_argument("--mismatch", action="store_true",
                    help="只看跟大多数不一样的集")
    args = ap.parse_args()

    if args.sources:
        path = os.path.join(HERE, "_源文件清单.json")
        if not os.path.exists(path):
            say("还没有清单（只有删过源文件才会有）", "!")
            return 0
        with io.open(path, encoding="utf-8") as f:
            d = json.load(f)
        files = d.get("files") or []
        print()
        print(f"  一共删过 {len(files)} 个源文件")
        print()
        print(f"  {'大小':>8}  {'删除时间':<16}  文件")
        print("  " + "-" * 70)
        for x in files:
            print(f"  {x.get('MB', 0):>6} MB  {x.get('at', ''):<16}  {x.get('name', '')}")
        dirs = Counter(x.get("dir", "") for x in files)
        print()
        say("原来在哪些目录：", "▸")
        for dpath, n in dirs.most_common():
            print(f"      {n:>3} 个  {dpath}")
        print()
        say("要重下就照这个名单去网盘找", "▸")
        print()
        return 0

    if not os.path.exists(args.data):
        raise SystemExit(f"  没有 {args.data}")
    with io.open(args.data, encoding="utf-8") as f:
        d = json.load(f)
    eps = d.get("episodes") or []

    rows = []
    for e in eps:
        t = e.get("transcode") or {}
        rows.append((e, t))

    have = [t for _e, t in rows if t]
    if not have:
        say("这些集没有转码记录（老数据，或者是改这个功能之前转的）", "!")
        print()
        return 0

    # 统计哪种参数用得最多
    combos = Counter((t.get("height"), t.get("crf"), t.get("enc")) for t in have)
    main_combo, main_n = combos.most_common(1)[0]

    print()
    print("  " + "═" * 70)
    print("  转码参数")
    print("  " + "═" * 70)
    say(f"{len(have)} 集有记录")
    print()
    for (h, c, enc), n in combos.most_common():
        mark = " ← 主力" if (h, c, enc) == main_combo else ""
        print(f"    {h}p  crf {c}  {enc}    {n} 集{mark}")

    if args.mismatch:
        others = [(e, t) for e, t in rows
                  if t and (t.get("height"), t.get("crf"), t.get("enc")) != main_combo]
        print()
        if not others:
            say(f"全是 {main_combo[0]}p crf {main_combo[1]}，没有不一致的", "✓")
            print()
            return 0
        say(f"这 {len(others)} 集跟主力参数不一样：", "⚠")
        print()
        for e, t in others:
            print(f"    {e['id']}  {t.get('height')}p crf {t.get('crf')}  "
                  f"{e['title'][:34]}")
            print(f"         源文件：{t.get('source')}  {t.get('sourceMB')} MB")
        print()
        say("要统一的话：从网盘重下这几个源文件，用统一参数重跑", "▸")
        print()
        return 0

    print()
    print(f"  {'集':<4}{'参数':<16}{'源文件':<36}{'大小':>8}")
    print("  " + "-" * 70)
    for e, t in rows:
        if not t:
            print(f"  {e['id']:<4}{'（无记录）':<16}{e['title'][:34]}")
            continue
        p = f"{t.get('height')}p crf {t.get('crf')}"
        mark = "" if (t.get("height"), t.get("crf"), t.get("enc")) == main_combo else "  ⚠"
        print(f"  {e['id']:<4}{p:<16}{str(t.get('source', ''))[:34]:<36}"
              f"{t.get('sourceMB', 0):>6} MB{mark}")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
