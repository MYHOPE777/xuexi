#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把一次连续录制的多个片段合并成一集。

为什么需要：
    录屏软件经常把一节课切成好几个文件（断流、换卡、手滑停录）。
    一个 20 分钟的课变成「20 分钟 + 4 分钟」，识别出来是两集，
    学员得自己拼。合并成一集才对。

怎么判断「连续」：
    文件名里一般带开始时间（2025-09-09 232209.mov、VID_20250909_193726.mp4）。
    算出每个文件的 [开始, 结束]，按开始时间排序，
    上一个结束到下一个开始之间隔得够近 → 当成同一场。

    间隔阈值默认 5 分钟：中场休息、换设备、重新开始录通常在这之内。

重叠是另一回事：
    如果两个文件时间上互相覆盖，那不是「连续」，是「录了两遍」。
    这种情况会单独标出来，不自动合并 —— 合并了会重复。

用法：
    python merge_plan.py --src "E:\\课程"              # 只看会怎么合
    python merge_plan.py --src "E:\\课程" --do         # 真的合，输出到 --out
    python merge_plan.py --src "E:\\课程" --gap 10     # 间隔放宽到 10 分钟
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import shutil
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

VIDEO_EXT = {".mov", ".mp4", ".mkv", ".m4v", ".avi", ".flv", ".ts", ".wmv"}


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def hms(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def probe(path):
    """返回 (时长秒, 编码, 宽高)，失败返回 (0, '', '')"""
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0",
           "-show_entries", "stream=codec_name,width,height:format=duration",
           "-of", "default=noprint_wrappers=1", path]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True,
                             encoding="utf-8", errors="replace").stdout
    except Exception:
        return 0.0, "", ""
    dur, codec, size = 0.0, "", ""
    for line in out.splitlines():
        if line.startswith("duration="):
            try:
                dur = float(line.split("=", 1)[1])
            except ValueError:
                pass
        elif line.startswith("codec_name="):
            codec = line.split("=", 1)[1].strip()
        elif line.startswith("width="):
            size = line.split("=", 1)[1].strip()
        elif line.startswith("height="):
            size += "x" + line.split("=", 1)[1].strip()
    return dur, codec, size


def start_time(name):
    """从文件名里抠开始时间，抠不出返回 None。"""
    base = os.path.splitext(os.path.basename(name))[0]
    pats = [
        r"(\d{4})-(\d{2})-(\d{2})[ _](\d{2})[:\-]?(\d{2})[:\-]?(\d{2})",
        r"VID_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})",
        r"(\d{4})(\d{2})(\d{2})[ _](\d{2})(\d{2})(\d{2})",
    ]
    for pat in pats:
        m = re.search(pat, base)
        if m:
            try:
                import datetime
                return datetime.datetime(*[int(x) for x in m.groups()])
            except ValueError:
                continue
    return None


def scan(src, exclude=""):
    items = []
    ex = os.path.abspath(exclude) if exclude else ""
    for root, _dirs, files in os.walk(src):
        # 输出目录不能当输入，不然合出来的又被合一遍
        if ex and os.path.abspath(root).startswith(ex):
            continue
        for n in files:
            if os.path.splitext(n)[1].lower() not in VIDEO_EXT:
                continue
            p = os.path.join(root, n)
            dur, codec, size = probe(p)
            st = start_time(n)
            items.append({
                "path": p,
                "name": n,
                "dir": os.path.relpath(root, src),
                "dur": dur,
                "codec": codec,
                "size": size,
                "start": st,
                "end": (st + __import__("datetime").timedelta(seconds=dur)) if st else None,
                "mtime": os.path.getmtime(p),
            })
    return items


def plan(items, gap_min):
    """把文件分组。返回 (组列表, 重叠列表)。"""
    import datetime

    # 有开始时间的按时间排，没有的放最后单独一组
    timed = [x for x in items if x["start"]]
    untimed = [x for x in items if not x["start"]]
    timed.sort(key=lambda x: x["start"])

    groups, overlaps = [], []
    cur = []
    cur_end = None
    for it in timed:
        if cur and cur_end and it["start"] < cur_end:
            # 时间上重叠 → 大概率是重复录制（手机录一遍、电脑又录一遍），
            # 拼在一起内容会重复。把自己的组收掉，这个单独成一组，人来判断。
            overlaps.append((cur[-1], it, (it["start"] - cur_end).total_seconds() / 60))
            groups.append((cur, None))
            cur = [it]
            cur_end = it["end"]
            continue
        if cur and cur_end:
            gapm = (it["start"] - cur_end).total_seconds() / 60
            if gapm <= gap_min:
                cur.append(it)
                cur_end = it["end"]
                continue
            groups.append((cur, gapm))
        cur = [it]
        cur_end = it["end"]
    if cur:
        groups.append((cur, None))

    for it in untimed:
        groups.append(([it], None))
    return groups, overlaps


def merge_group(group, out_path, reencode_hint):
    """把一个组拼成一个文件。优先 -c copy（快、不掉画质）。"""
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    lst = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False,
                                     encoding="utf-8", newline="\n")
    try:
        for it in group:
            esc = it["path"].replace("'", "'\\''")
            lst.write(f"file '{esc}'\n")
        lst.close()

        def run(extra):
            cmd = ["ffmpeg", "-y", "-nostdin", "-loglevel", "error",
                   "-f", "concat", "-safe", "0", "-i", lst.name] + extra + [out_path]
            return subprocess.run(cmd, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace")

        # 全部同编码同尺寸才能 stream copy
        r = run(["-c", "copy", "-f", "mp4"])
        if r.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 1024:
            return True, "直接拼（不重新编码）"
        try:
            os.remove(out_path)
        except Exception:
            pass
        # 不行就重编码
        r = run(["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq",
                 "-rc", "vbr", "-cq", str(reencode_hint), "-b:v", "0",
                 "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-f", "mp4"])
        if r.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 1024:
            return True, "重编码拼的（编码不统一）"
        return False, (r.stderr or "")[-200:]
    finally:
        try:
            os.remove(lst.name)
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser(description="合并连续录制的片段")
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", default="", help="合并后的文件放哪（默认 源目录\_合并）")
    ap.add_argument("--gap", type=float, default=5.0,
                    help="间隔几分钟以内算同一场（默认 5）")
    ap.add_argument("--crf", type=int, default=26)
    ap.add_argument("--do", action="store_true", help="真的合并")
    args = ap.parse_args()

    src = os.path.abspath(args.src)
    if not os.path.isdir(src):
        raise SystemExit(f"  目录不存在：{src}")
    out = os.path.abspath(args.out or os.path.join(src, "_合并"))

    print()
    print("  " + "═" * 66)
    print("  合并连续录制的片段")
    print("  " + "═" * 66)

    items = scan(src, out)
    if not items:
        say("没找到视频", "✗")
        return 0
    say(f"扫到 {len(items)} 个视频，共 {sum(x['dur'] for x in items)/3600:.1f} 小时")

    groups, overlaps = plan(items, args.gap)

    print()
    print(f"  按「间隔 ≤ {args.gap:g} 分钟算同一场」分出来 {len(groups)} 组：")
    print()
    multi = 0
    for i, (g, gapm) in enumerate(groups, 1):
        tot = sum(x["dur"] for x in g)
        tag = "合并" if len(g) > 1 else "单独"
        if len(g) > 1:
            multi += 1
        print(f"  [{i:2d}] {tag}  {len(g)} 个 → {hms(tot)}"
              + (f"   （前面隔了 {gapm:.1f} 分钟）" if gapm else ""))
        for x in g:
            st = x["start"].strftime("%m-%d %H:%M") if x["start"] else "时间不明"
            print(f"        {st}  {hms(x['dur']):>7}  {x['name']}")

    if overlaps:
        print()
        say(f"有 {len(overlaps)} 处时间重叠，不自动合并（合并会重复）：", "!")
        for a, b, m in overlaps:
            print(f"      《{a['name']}》 和 《{b['name']}》 重叠 {-m:.0f} 分钟")

    saved = len(items) - len(groups)
    print()
    say(f"{len(items)} 个文件 → {len(groups)} 集，省掉 {max(0, saved)} 集")

    if not args.do:
        print()
        say("只是看看，没动手。确认没问题就加 --do", "▸")
        print()
        return 0

    # ── 真的合并 ──
    print()
    say(f"开始合并，输出到 {out}", "▸")
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    ok = fail = single = 0
    for i, (g, _gapm) in enumerate(groups, 1):
        if len(g) == 1:
            # 只有一个文件的也要放进 _合并，不然那个目录不是完整的一套，
            # 导入的时候还得从两个地方凑。
            # 用硬链接：不占空间、瞬间完成，删除其中一个另一个还在。
            src1 = g[0]["path"]
            stem = os.path.splitext(g[0]["name"])[0]
            if g[0]["start"]:
                stem = g[0]["start"].strftime("%Y%m%d-%H%M") + " " + stem[:20]
            ext = os.path.splitext(g[0]["name"])[1] or ".mov"
            dst1 = os.path.join(out, f"{i:02d} {stem}{ext}")
            if not os.path.exists(dst1):
                try:
                    os.link(src1, dst1)          # 硬链接，同一块盘才支持
                except Exception:
                    try:
                        shutil.copy2(src1, dst1)  # 跨盘就退化成正经复制
                    except Exception as e:
                        say(f"[{i}/{len(groups)}] {stem[:36]} 放不进 _合并：{e}", "✗")
                        fail += 1
                        continue
            single += 1
            continue
        name = os.path.splitext(g[0]["name"])[0]
        if g[0]["start"]:
            name = g[0]["start"].strftime("%Y%m%d-%H%M")
        dst = os.path.join(out, f"{i:02d} {name}.mp4")
        good, note = merge_group(g, dst, args.crf)
        if good:
            dur, _c, _s = probe(dst)
            say(f"[{i}/{len(groups)}] {os.path.basename(dst)[:44]}  "
                f"{len(g)} 个 → {hms(dur)}  {note}", "✓")
            ok += 1
        else:
            say(f"[{i}/{len(groups)}] {name} 失败：{note}", "✗")
            fail += 1

    print()
    say(f"合成了 {ok} 个，失败 {fail} 个，{single} 组本来就只有一个文件，不用合",
        "★" if not fail else "!")
    say(f"输出在 {out}，接下来对这个目录跑 import_course.py 就行", "▸")
    say(f"用时 {time.time()-t0:.0f} 秒")
    print()
    return 0 if not fail else 1


if __name__ == "__main__":
    sys.exit(main())
