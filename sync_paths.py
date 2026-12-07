#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 data.json 里的视频路径和章节，同步成磁盘上实际的目录结构。

什么时候用：
    你在资源管理器里把 mp4 挪了位置、改了文件夹名、顺手把文件名缩短了。
    网页和飞书都靠 data.json 里的路径找视频，不同步就全断。

怎么匹配：
    按文件名开头的集号（'08 xxx.mp4' 里的 08）对。
    不按全名对，因为你可能手动改过名字。

章节从哪来：
    文件所在的文件夹名。所以你把 mp4 放进「微客运营课」文件夹，
    那一集在网页上的章节就变成「微客运营课」。

用法：
    python sync_paths.py --root "E:\\转码完成"          # 只看差异
    python sync_paths.py --root "E:\\转码完成" --do     # 真改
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
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".m4v"}


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def find_videos(root):
    """扫出一个 {集号: (路径, 所在文件夹名)} 的映射。

    集号取文件名开头的两位数字。同名集号出现在两个目录就报冲突。
    """
    found = {}
    dup = []
    for dirpath, _dirs, files in os.walk(root):
        folder = os.path.basename(dirpath)
        if folder.startswith("_") or folder.startswith("."):
            continue
        for n in files:
            if os.path.splitext(n)[1].lower() not in VIDEO_EXT:
                continue
            m = re.match(r"^\s*(\d{1,3})\s+\S", n)
            if not m:
                continue
            eid = f"{int(m.group(1)):02d}"
            p = os.path.join(dirpath, n)
            if eid in found:
                dup.append((eid, found[eid][0], p))
                continue
            found[eid] = (p, folder)
    return found, dup


def main():
    ap = argparse.ArgumentParser(description="同步视频路径和章节")
    ap.add_argument("--root", required=True, help="视频根目录")
    ap.add_argument("--data", default=os.path.join(HERE, "data.json"))
    ap.add_argument("--do", action="store_true", help="真的写回 data.json")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        raise SystemExit(f"  目录不存在：{root}")

    with io.open(args.data, encoding="utf-8") as f:
        d = json.load(f)
    eps = d.get("episodes") or []

    print()
    print("  " + "═" * 66)
    print("  同步视频路径和章节")
    print("  " + "═" * 66)
    say(f"扫 {root}")
    found, dup = find_videos(root)
    say(f"找到 {len(found)} 个带集号的视频")

    if dup:
        for eid, a, b in dup:
            say(f"集号 {eid} 重复：{a}", "!")
            say(f"                  {b}", "  ")

    path_fix = []
    chap_fix = []
    missing = []

    for e in eps:
        eid = f"{int(str(e.get('id')).lstrip('0') or 0):02d}"
        hit = found.get(eid)
        if not hit:
            missing.append(e)
            continue
        new_path, new_chap = hit
        old_path = (e.get("videoWeb") or "").replace("\\", "/")
        np = new_path.replace("\\", "/")
        if os.path.abspath(np) != os.path.abspath(old_path.replace("/", os.sep)):
            path_fix.append((e, old_path, np))
        if new_chap and (e.get("chapter") or "") != new_chap:
            chap_fix.append((e, e.get("chapter") or "", new_chap))

    print()
    if path_fix:
        say(f"路径要改的 {len(path_fix)} 集：", "▸")
        for e, old, new in path_fix[:40]:
            print(f"    {e['id']} {os.path.basename(old)[:38]}")
            print(f"       → {new[-58:]}")
        if len(path_fix) > 40:
            print(f"    …还有 {len(path_fix)-40} 集")
    else:
        say("路径全都是对的", "✓")

    print()
    if chap_fix:
        say(f"章节要改的 {len(chap_fix)} 集：", "▸")
        for e, old, new in chap_fix[:40]:
            print(f"    {e['id']} 「{old or '(无)'}」 → 「{new}」")
        if len(chap_fix) > 40:
            print(f"    …还有 {len(chap_fix)-40} 集")
    else:
        say("章节全都是对的", "✓")

    if missing:
        print()
        say(f"磁盘上找不到的 {len(missing)} 集：", "!")
        for e in missing[:20]:
            print(f"    {e['id']} {e['title'][:40]}")
            print(f"       原来指向：{e.get('videoWeb')}")
        if len(missing) > 20:
            print(f"    …还有 {len(missing)-20} 集")

    print()
    if not path_fix and not chap_fix:
        say("没什么要改的，收工")
        print()
        return 0

    if not args.do:
        say("只是看看，没动 data.json。确认了再加 --do", "▸")
        print()
        return 0

    # 备份
    bak = os.path.join(HERE, f"_backup-sync-{time.strftime('%m%d-%H%M')}.json")
    with io.open(bak, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    say(f"备份到 {os.path.basename(bak)}", "▸")

    for e, _old, new in path_fix:
        e["videoWeb"] = new
    for e, _old, new in chap_fix:
        e["chapter"] = new

    tmp = args.data + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, args.data)

    print()
    say(f"改了 {len(path_fix)} 条路径、{len(chap_fix)} 个章节", "✓")
    say("接下来：python package.py && python cos_deploy.py --prune", "▸")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
