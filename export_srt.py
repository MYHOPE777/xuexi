#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 data.json 里的字幕导成 srt / txt，一集一个文件。

能干什么：
    · srt 直接拖进剪映、PotPlayer、B 站投稿
    · txt 拿去别的地方再加工

用法：
    python export_srt.py               # 全导，srt + txt
    python export_srt.py --srt         # 只导 srt
    python export_srt.py --out 字幕    # 换个输出目录
"""
from __future__ import annotations

import argparse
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


def clock(sec, sep=","):
    """秒 → 00:01:23,456"""
    ms = int(round((sec - int(sec)) * 1000))
    s = int(sec)
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}{sep}{ms:03d}"


def safe_name(s):
    """文件名里不能有 \\/:*?"<>|"""
    return re.sub(r'[\\/:*?"<>|]', "_", str(s or "")).strip() or "未命名"


def main():
    ap = argparse.ArgumentParser(description="导出字幕")
    ap.add_argument("--data", default=os.path.join(HERE, "data.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "字幕"))
    ap.add_argument("--srt", action="store_true", help="只导 srt，不导 txt")
    ap.add_argument("--txt", action="store_true", help="只导 txt，不导 srt")
    args = ap.parse_args()

    with open(args.data, encoding="utf-8") as f:
        d = json.load(f)
    eps = [e for e in d.get("episodes") or [] if e.get("cues")]

    want_srt = not args.txt
    want_txt = not args.srt

    os.makedirs(args.out, exist_ok=True)
    print()
    print(f"  导出 {len(eps)} 集到 {args.out}")
    print()

    for e in eps:
        base = safe_name(f"{e['id']} {e.get('title') or ''}")
        cues = e["cues"]

        if want_srt:
            lines = []
            for i, c in enumerate(cues, 1):
                lines.append(str(i))
                lines.append(f"{clock(c['s'], ',')} --> {clock(c['e'], ',')}")
                lines.append(c["text"])
                lines.append("")
            p = os.path.join(args.out, base + ".srt")
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(lines))

        if want_txt:
            # txt 每行带时间戳，方便对着视频找
            rows = []
            for c in cues:
                t = clock(c["s"], ".")[:8]
                rows.append(f"[{t}] {c['text']}")
            p = os.path.join(args.out, base + ".txt")
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(rows) + "\n")

        print(f"  ✓ {base}   {len(cues)} 句")

    print()
    print(f"  完成，去 {args.out} 里拿")
    print()


if __name__ == "__main__":
    main()
