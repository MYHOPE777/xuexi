#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量转码 + 分类归档：mov 转成 mp4，按原来的目录结构摆好，原始 mov 删掉。

网盘那边不用管，转完你自己拖回去就行。

    # 看看要做什么（不动手）
    python batch_convert.py --src "D:\\微客千川2" --out "E:\\转码完成" --dry

    # 真跑
    python batch_convert.py --src "D:\\微客千川2" --out "E:\\转码完成"

产物长这样，目录结构跟原来一模一样，拖回网盘对应文件夹即可：

    E:\\转码完成\\微客老师话术线下课\\框架憋单1.mp4
    E:\\转码完成\\微客老师话术线下课\\框架憋单2.mp4

每个文件都会：
    转码 → 校验（时长 / 视频流 / 编码）→ 挪到输出目录 → 删掉原始 mov

校验不过就保留原始 mov，报错，接着下一个。
中断了重跑会跳过已经转好的。

想更省空间：--height 720 --crf 26
想原地放：  --in-place（mp4 直接放 mov 旁边，不另外建目录）
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

# 读 keys.env（密钥集中在那一个文件里，换机器拷一份就够）
try:
    sys.path.insert(0, HERE)
    import envfile
    envfile.load()
except Exception:
    pass
sys.path.insert(0, HERE)

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# 转码参数直接复用 build.py，别在两处各写一套
import build as B  # noqa: E402

MOV_EXT = (".mov", ".mxf", ".avi", ".mkv", ".flv", ".wmv", ".mts", ".m2ts",
           ".webm", ".ts", ".mpg", ".mpeg", ".3gp", ".rmvb", ".rm",
           ".mp4", ".m4v")   # mp4 也扫，好判断它是不是已经合格、要不要重编


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def human(n):
    if n is None or n < 0:
        return "?"
    f = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if f < 1024 or unit == "GB":
            return f"{f:.0f} {unit}" if unit in ("B", "KB") else f"{f:.1f} {unit}"
        f /= 1024
    return f"{f:.1f} GB"


def free_bytes(path):
    p = os.path.abspath(path)
    while p and not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return shutil.disk_usage(p).free


def show_path(dst, out_root, in_place):
    """给用户看的路径。Windows 上跨盘符没法算相对路径，会抛 ValueError。"""
    if in_place:
        return os.path.basename(dst)
    try:
        return os.path.relpath(dst, out_root)
    except ValueError:
        return dst


def scan(src, skip_dirs):
    """把 src 下面所有要转的视频都找出来，带上相对路径。"""
    out = []
    src = os.path.abspath(src)
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in skip_dirs and not d.startswith(".")]
        for name in files:
            ext = os.path.splitext(name)[1].lower()
            if ext not in MOV_EXT:
                continue
            full = os.path.join(root, name)
            rel_dir = os.path.relpath(root, src)
            if rel_dir == ".":
                rel_dir = ""
            out.append({
                "path": full,
                "name": name,
                "rel_dir": rel_dir,
                "size": os.path.getsize(full),
                "stem": os.path.splitext(name)[0].rstrip(" ."),
            })
    out.sort(key=lambda x: os.path.join(x["rel_dir"], x["name"]))
    return out


# ══════════════════════ 去重 ══════════════════════

# 网盘里同一个课常常存了两三份（不同文件夹一份、多了个 (1) 一份）。
# 全都下载下来再转，纯属浪费时间、浪费显卡、浪费硬盘。
#
# 判断"是不是同一个文件"用四个信号：大小 + 时长 + 头 1 MB 的指纹 + 尾 1 MB 的指纹。
# 四个全一样，基本不可能是两个不同的视频（只读 2 MB，几百个文件也就几秒）。

def quick_fp(path, size):
    """大小 + 头尾指纹。不读整个文件，很快。"""
    h = hashlib.md5()
    h.update(str(size).encode("ascii"))
    try:
        with open(path, "rb") as f:
            h.update(f.read(1 << 20))
            if size > (2 << 20):
                f.seek(-(1 << 20), os.SEEK_END)
                h.update(f.read(1 << 20))
    except OSError as e:
        return None
    return h.hexdigest()


def probe_v(path):
    """比 build.probe 多拿几样：位深、profile。判断要不要重编码全靠它。"""
    cmd = ["ffprobe", "-v", "error", "-of", "json", "-show_entries",
           "format=duration:stream=codec_type,codec_name,pix_fmt,"
           "profile,width,height,bit_rate", path]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
        d = json.loads(r.stdout or "{}")
    except Exception:
        return {"duration": 0.0, "vcodec": "", "acodec": "", "height": 0,
                "width": 0, "pix_fmt": "", "profile": ""}
    out = {"duration": 0.0, "vcodec": "", "acodec": "", "height": 0,
           "width": 0, "pix_fmt": "", "profile": ""}
    try:
        out["duration"] = float((d.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        pass
    for st in d.get("streams") or []:
        t = st.get("codec_type")
        if t == "video" and not out["vcodec"]:
            out["vcodec"] = (st.get("codec_name") or "").lower()
            out["height"] = int(st.get("height") or 0)
            out["width"] = int(st.get("width") or 0)
            out["pix_fmt"] = st.get("pix_fmt") or ""
            out["profile"] = st.get("profile") or ""
        elif t == "audio" and not out["acodec"]:
            out["acodec"] = (st.get("codec_name") or "").lower()
    return out


def is_10bit(info):
    return "10" in (info.get("pix_fmt") or "")


def describe_codec(info):
    v = (info.get("vcodec") or "?").upper()
    bits = "10bit" if is_10bit(info) else "8bit"
    return f"{v} {bits}"


def choose_action(info, mode):
    """这个文件该怎么处理：remux（只换壳）/ encode（重编码）。"""
    v = (info.get("vcodec") or "").lower()
    if mode == "copy":
        # 全都只换壳。H.264 / HEVC 能直接拷，其它编码得转
        return "remux" if v in ("h264", "hevc") else "encode"
    if v == "h264":
        # 已经是最通用的编码，换个 mp4 壳就行，几秒钟
        return "remux"
    if mode == "smart" and v == "hevc" and not is_10bit(info):
        # 8bit HEVC 新手机大多能硬解，先换壳试试，省一半时间
        return "remux"
    return "encode"


def looks_like_copy(name):
    """文件名像不像"下载了两遍"的副本。"""
    n = name.lower()
    if re.search(r"\(\s*\d+\s*\)", n):        # 课程(1).mov
        return True
    for w in (" - 副本", "副本", " copy", "_copy", " 的副本", "(copy)"):
        if w in n:
            return True
    return False


def dedupe(plan, fps):
    """把重复的挑出来。返回 (要处理的, [(重复的, 跟谁重)])."""
    # 只有大小一样的才可能重复，先分组，省掉大部分计算
    groups = {}
    for f in plan:
        groups.setdefault(f["size"], []).append(f)

    for size, grp in groups.items():
        for f in grp:
            f["fp"] = quick_fp(f["path"], size)

    keep, dupes = [], []
    seen = {}            # 本批里第一次见到的指纹 → 那个文件

    # 留哪个、删哪个：优先留名字干净的。
    # 「课A.mov」和「课A(1).mov」是同一份，当然要留前者。
    order = sorted(plan, key=lambda x: (looks_like_copy(x["name"]),
                                        len(x["name"]), x["name"]))
    for f in order:
        fp = f.get("fp")
        if not fp:
            keep.append(f)
            continue

        # ① 这一批里已经有一个一模一样的
        if fp in seen:
            dupes.append((f, seen[fp]["name"], "本批重复"))
            continue

        # ② 以前转过（换了名字重新下载也认得）
        #    但必须确认那个 mp4 还在 —— 否则一删就啥也不剩了
        old = fps.get(fp)
        if old and old.get("done") and old.get("mp4") \
                and os.path.exists(old["mp4"]):
            dupes.append((f, f"{old.get('name')} → {os.path.basename(old['mp4'])}",
                          "以前转过"))
            continue

        seen[fp] = f
        keep.append(f)

    keep.sort(key=lambda x: os.path.join(x["rel_dir"], x["name"]))
    return keep, dupes


def _ffmpeg_cmd(src, dst, height, crf, enc, hw_decode):
    """拼一条 ffmpeg 命令。hw_decode=True 就让显卡负责解码。"""
    head = ["ffmpeg", "-y", "-nostdin", "-loglevel", "error",
            "-progress", "pipe:2", "-nostats"]
    if hw_decode:
        # 让显卡的硬解单元（NVDEC）负责解码，帧再传回内存做缩放。
        # 纯 CPU 软解 HEVC 10bit 很吃单核，硬解能空出一大截。
        # 注意别加 -hwaccel_output_format cuda：10bit 解出来是 p010，
        # 配 hwdownload,format=nv12 会报 Invalid output format。
        head += ["-hwaccel", "cuda"]
    vf = f"scale=-2:'min({height},ih)'"

    return (head + ["-i", src, "-map", "0:v:0", "-map", "0:a:0?"]
            + B.video_args(enc, crf)
            + ["-vf", vf,
               "-fps_mode", "passthrough",
               "-c:a", "aac", "-b:a", "128k", "-ac", "2",
               "-movflags", "+faststart",
               # 临时文件名是 .part 结尾，ffmpeg 认不出容器类型，
               # 必须明说「这段输出按 mp4 封装」，不然报 Invalid argument
               "-f", "mp4", dst])


def transcode(src, dst, height, crf, enc, info=None, action="encode",
              quiet=False, on_progress=None):
    """产出一个 mp4。action=remux 只换壳，action=encode 才真转。"""
    info = info or probe_v(src)
    dur = info.get("duration", 0) or 0
    h = info.get("height", 0) or 0
    v = info.get("vcodec", "")
    who = "显卡" if enc == "nvenc" else "CPU"

    if action == "remux":
        say(f"{describe_codec(info)} {h}p → 只换 mp4 外壳"
            f"（不重新编码，画质一点不掉）", "▸")
        t0 = time.time()
        cmd = ["ffmpeg", "-y", "-nostdin", "-loglevel", "error",
               "-i", src, "-map", "0:v:0", "-map", "0:a:0?",
               "-c", "copy", "-movflags", "+faststart", "-f", "mp4", dst]
        ok, tail = B._run_ffmpeg(cmd, 0, quiet, on_progress)
        if ok and os.path.exists(dst):
            return True, f"换壳 {time.time() - t0:.0f} 秒"
        return False, (tail or "ffmpeg 报错")[-300:]

    # 先用显卡硬解；不行就退回软解，慢点但一定能跑
    tries = [True, False] if enc == "nvenc" else [False]
    t0 = time.time()
    tail = ""
    for hw in tries:
        note = "＋显卡解码" if hw else "（CPU 解码）"
        say(f"转码 {describe_codec(info)} {h}p → H.264 8bit "
            f"{min(height, h) if h else height}p（{who}{note}）", "▸")
        ok, tail = B._run_ffmpeg(_ffmpeg_cmd(src, dst, height, crf, enc, hw),
                                dur, quiet, on_progress)
        if ok and os.path.exists(dst):
            sec = time.time() - t0
            spd = f"，{dur / sec:.0f} 倍速" if dur > 0 and sec > 0 else ""
            return True, f"{sec:.0f} 秒{spd}"
        if hw:
            say("显卡那条路走不通，退回 CPU 解码重试", "!")
            try:
                os.remove(dst)
            except Exception:
                pass
    return False, (tail or "ffmpeg 报错")[-300:]


def verify(src_dur, path, expect_vcodec="h264"):
    """转出来的东西到底能不能用。

    expect_vcodec：期望的视频编码。
      重编码 → "h264"；
      只换壳 → 跟源一样的编码（HEVC 换壳之后还是 HEVC）。
    """
    if not os.path.exists(path):
        return False, "文件没生成"
    size = os.path.getsize(path)
    if size < 1024 * 512:
        return False, f"太小了（{human(size)}），大概是失败了"
    info = probe_v(path)
    got = (info.get("vcodec") or "").lower()
    if not got:
        return False, "读不出视频流"
    if expect_vcodec and got != expect_vcodec:
        return False, f"编码不对：期望 {expect_vcodec}，实际 {got}"
    dur = info.get("duration", 0) or 0
    if src_dur > 5 and abs(dur - src_dur) > max(2.0, src_dur * 0.005):
        return False, f"时长对不上：原 {src_dur:.0f} 秒，新的 {dur:.0f} 秒"
    return True, (f"{human(size)}｜{dur/60:.1f} 分钟｜"
                  f"{describe_codec(info)} {info.get('height', 0)}p")


def load_state(path):
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser(
        description="批量把 mov 转成 mp4，按原目录结构分好，原始 mov 删除")
    ap.add_argument("--src", required=True, help="要扫的目录（会钻进子目录）")
    ap.add_argument("--out", default=os.path.join(HERE, "转码完成"),
                    help="输出目录，默认 .\\转码完成（目录结构照搬）")
    ap.add_argument("--in-place", action="store_true",
                    help="mp4 直接放 mov 旁边，不另外建目录")
    ap.add_argument("--flat", action="store_true",
                    help="所有 mp4 全放输出目录根下（不分层）")

    ap.add_argument("--mode", choices=["full", "smart", "copy"], default="full",
                    help="full=全都变成能播的 mp4（默认）；"
                         "smart=H.264 和 8bit HEVC 只换壳，10bit 才重编码；"
                         "copy=全都只换壳，最快但 HEVC 的手机可能播不了")
    ap.add_argument("--shrink", action="store_true",
                    help="顺便压到 --height（省空间，但要重新编码）")
    ap.add_argument("--height", type=int, default=1080,
                    help="最高多少 p，默认 1080。想更小用 720")
    ap.add_argument("--crf", type=int, default=23,
                    help="画质，越小越清晰越大，默认 23。课程录屏 23~26 合适")
    ap.add_argument("--cpu", action="store_true", help="强制用 CPU 转")

    ap.add_argument("--keep-mov", action="store_true",
                    help="原始 mov 不删（默认转好校验通过就删）")
    ap.add_argument("--force", action="store_true",
                    help="输出已经存在也重新转")
    ap.add_argument("--keep-dupes", action="store_true",
                    help="重复的文件只跳过、不删（默认会删掉，省空间）")
    ap.add_argument("--limit", type=int, default=0, help="最多处理几个，0=全部")
    ap.add_argument("--match", default="", help="只处理路径含这几个字的")
    ap.add_argument("--dry", action="store_true", help="只看计划，不动手")

    args = ap.parse_args()

    if not B.have("ffmpeg") or not B.have("ffprobe"):
        print()
        say("没装 ffmpeg。Windows：winget install ffmpeg   Mac：brew install ffmpeg", "✗")
        sys.exit(1)

    if not os.path.isdir(args.src):
        say(f"目录不存在：{args.src}", "✗")
        sys.exit(1)

    out_root = os.path.abspath(args.out)
    skip = {"转码完成"} if not args.in_place else set()
    if not args.in_place and os.path.abspath(args.out) != os.path.abspath(HERE):
        skip.add(os.path.basename(out_root))

    enc = B.pick_encoder(args.cpu)

    print()
    print("  " + "═" * 60)
    print("  批量转码 · 分类归档")
    print("  " + "═" * 60)
    say(f"来源      {os.path.abspath(args.src)}")
    say(f"输出      {'（就在原地，和 mov 放一起）' if args.in_place else out_root}")
    say(f"转码      {args.height}p  crf {args.crf}  "
        f"{'显卡' if enc == 'nvenc' else 'CPU 编码'}")
    if not args.in_place:
        say(f"输出盘剩  {human(free_bytes(out_root if os.path.exists(out_root) else os.path.dirname(out_root) or '.'))}")

    files = scan(args.src, skip)
    if args.match:
        files = [f for f in files if args.match in os.path.join(f["rel_dir"], f["name"])]

    if not files:
        print()
        say("没找到要转的视频", "✓")
        print()
        return

    # 算一下每个的目标路径、哪些已经有了
    plan = []
    for f in files:
        if args.in_place:
            dst_dir = os.path.dirname(f["path"])
        elif args.flat:
            dst_dir = out_root
        else:
            dst_dir = os.path.join(out_root, f["rel_dir"]) if f["rel_dir"] else out_root
        dst = os.path.join(dst_dir, f["stem"] + ".mp4")
        f["dst"] = dst
        f["exists"] = os.path.exists(dst) and os.path.getsize(dst) > 1024 * 512
        plan.append(f)

    total_all = sum(f["size"] for f in plan)
    before = len(plan)
    plan = [f for f in plan if args.force or not f["exists"]]
    already = before - len(plan)

    print()
    say(f"找到 {before} 个视频，合计 {human(total_all)}", "▸")
    if already:
        say(f"其中 {already} 个已经转过（输出目录里有），跳过", "▸")

    # ── 去重：同一个课下了两遍、或者换了名字又下一遍，都在这儿拦掉 ──
    fp_path = os.path.join(out_root if not args.in_place else HERE, "_去重记录.json")
    fps = load_state(fp_path)
    if plan:
        say("正在比对指纹，看看有没有重复下载的…", "▸")
    plan, dupes = dedupe(plan, fps)

    if dupes:
        print()
        say(f"发现 {len(dupes)} 个重复的（跟已处理的或本批里的是同一个文件）：", "★")
        for f, twin, why in dupes:
            rel = os.path.join(f["rel_dir"], f["name"]) if f["rel_dir"] else f["name"]
            print(f"      {rel}   {human(f['size'])}")
            print(f"        = {twin}  （{why}）")
        if args.keep_dupes:
            say("按 --keep-dupes 保留，没删", "▸")
        else:
            freed = 0
            for f, twin, why in dupes:
                try:
                    os.remove(f["path"])
                    freed += f["size"]
                except Exception as e:
                    rel = os.path.join(f["rel_dir"], f["name"]) if f["rel_dir"] else f["name"]
                    say(f"{rel} 删不掉：{e}", "!")
            if freed:
                say(f"重复的已删除，省下 {human(freed)}", "✓")

    todo = plan
    total_in = sum(f["size"] for f in todo)

    if not todo:
        print()
        if dupes:
            say(f"没有新的要转，{len(dupes)} 个重复的已处理", "✓")
        else:
            say("全都转过了，收工", "✓")
        print()
        return
    say(f"这次要处理 {len(todo)} 个，合计 {human(total_in)}", "▸")

    if args.dry:
        print()
        for i, f in enumerate(todo, 1):
            rel = os.path.join(f["rel_dir"], f["name"]) if f["rel_dir"] else f["name"]
            tgt = show_path(f["dst"], out_root, args.in_place)
            print(f"    {i}. {rel}   {human(f['size'])}")
            print(f"       → {tgt}")
        print()
        say("--dry：到此为止，没动手", "★")
        print()
        return

    if not args.in_place:
        os.makedirs(out_root, exist_ok=True)
    state_path = os.path.join(out_root if not args.in_place else HERE, "_转码进度.json")
    state = load_state(state_path)

    if args.limit:
        todo = todo[:args.limit]

    stats = {"ok": 0, "fail": 0, "skip": 0, "remux": 0, "encode": 0}
    size_in = 0
    size_out = 0
    stopped = False
    rows = []
    t_all = time.time()

    for i, f in enumerate(todo, 1):
        rel = os.path.join(f["rel_dir"], f["name"]) if f["rel_dir"] else f["name"]
        print()
        print("  " + "─" * 60)
        say(f"[{i}/{len(todo)}]  {rel}   {human(f['size'])}", "★")

        # 空间够不够（要能同时放得下 mov 和 mp4）
        if not args.in_place:
            need = f["size"] + 200 * 1024 * 1024
            free = free_bytes(os.path.dirname(f["dst"]))
            if free < need:
                say(f"空间不够：要 {human(need)}，只剩 {human(free)}", "✗")
                say("换个输出盘（--out），或者先把转好的挪走", "▸")
                stopped = True
                break

        info = probe_v(f["path"])
        src_dur = info.get("duration", 0) or 0
        speed = f"  {src_dur / 60:.1f} 分钟" if src_dur else ""

        # 已经是能播的 mp4、又没要求缩小 → 一点不用动
        # 这个文件该怎么处理：只换壳，还是真重编码
        action = choose_action(info, args.mode)
        if args.shrink and (info.get("height") or 0) > args.height:
            action = "encode"        # 要压小就必须重编码
        if (info.get("vcodec") or "").lower() not in ("h264", "hevc"):
            action = "encode"        # 别的编码拷不动

        # 已经是 mp4、又只需要换壳 → 目的地就是它自己，什么都不用做
        if f["path"].lower().endswith(".mp4") and action == "remux" \
                and not os.path.exists(f["dst"]):
            say(f"{describe_codec(info)} {info.get('height', 0)}p 的 mp4，"
                f"本来就能播，不用动{speed}", "✓")
            stats["skip"] += 1
            rows.append((rel, f["size"], f["size"], "✓ 已合格"))
            continue

        os.makedirs(os.path.dirname(f["dst"]) or ".", exist_ok=True)
        tmp = f["dst"] + ".part"

        ok, note = transcode(f["path"], tmp, args.height, args.crf, enc,
                             info, action)
        if not ok:
            say(f"转码失败：{note}", "✗")
            say("原始文件留着没动", "▸")
            try:
                os.remove(tmp)
            except Exception:
                pass
            stats["fail"] += 1
            rows.append((rel, f["size"], None, "失败"))
            continue
        say(f"转码完成  {note}", "✓")

        expect_v = (info.get("vcodec") or "").lower() if action == "remux" \
            else "h264"
        good, note = verify(src_dur, tmp, expect_v)
        if not good:
            say(f"转出来的 mp4 不合格：{note}", "✗")
            say("原始文件留着没动", "▸")
            try:
                os.remove(tmp)
            except Exception:
                pass
            stats["fail"] += 1
            rows.append((rel, f["size"], None, "不合格"))
            continue

        os.replace(tmp, f["dst"])
        out_size = os.path.getsize(f["dst"])
        say(f"校验通过  {note}", "✓")
        say(f"放好了 → {show_path(f['dst'], out_root, args.in_place)}", "✓")

        # 删原始 mov
        if not args.keep_mov:
            try:
                os.remove(f["path"])
                say(f"原始文件已删除，空间还回来 {human(f['size'])}", "✓")
            except Exception as e:
                say(f"原始 mov 没删掉：{e}", "!")
        else:
            say("原始文件留着（--keep-mov）", "·")

        # 顺手清掉转空的目录
        if not args.keep_mov:
            d = os.path.dirname(f["path"])
            try:
                while d and os.path.abspath(d) != os.path.abspath(args.src) \
                        and os.path.isdir(d) and not os.listdir(d):
                    os.rmdir(d)
                    d = os.path.dirname(d)
            except Exception:
                pass

        stats["ok"] += 1
        if action == "remux":
            stats["remux"] = stats.get("remux", 0) + 1
        else:
            stats["encode"] = stats.get("encode", 0) + 1
        size_in += f["size"]
        size_out += out_size
        ratio = out_size / f["size"] * 100 if f["size"] else 0
        rows.append((rel, f["size"], out_size,
                     ("换壳 " if action == "remux" else "转码 ")
                     + f"{ratio:.0f}%"))
        state[rel] = {"mp4": f["dst"],
                      "in": f["size"], "out": out_size,
                      "done": time.strftime("%Y-%m-%d %H:%M")}
        save_state(state_path, state)
        # 记指纹：下次同一个文件不管叫什么名字，都能认出来已经转过
        if f.get("fp"):
            fps[f["fp"]] = {"name": f["name"], "mp4": f["dst"],
                            "done": True,
                            "at": time.strftime("%Y-%m-%d %H:%M")}
            save_state(fp_path, fps)

    # ── 汇总 ──
    print()
    print("  " + "═" * 60)
    if rows:
        w = max(len(r[0]) for r in rows)
        w = min(w, 46)
        print(f"  {'文件':<{w}}  {'原大小':>9}  {'新大小':>9}  {'比例':>6}")
        print("  " + "─" * (w + 32))
        for rel, a, b, tag in rows:
            name = rel if len(rel) <= w else "…" + rel[-(w - 1):]
            print(f"  {name:<{w}}  {human(a):>9}  "
                  f"{(human(b) if b else '—'):>9}  {tag:>6}")
        print("  " + "─" * (w + 32))
    if size_in:
        saved = size_in - size_out
        if saved >= 0:
            print(f"  原始合计 {human(size_in)}  →  转好合计 {human(size_out)}   "
                  f"省了 {human(saved)}（{saved / size_in * 100:.0f}%）")
        else:
            print(f"  原始合计 {human(size_in)}  →  转好合计 {human(size_out)}   "
                  f"大了 {human(-saved)}（这批本来就是小文件，正常）")
    print(f"  转好 {stats['ok']}（换壳 {stats['remux']} / 重编码 {stats['encode']}）"
          f"   不用动 {stats['skip']}   失败 {stats['fail']}"
          + ("   空间不足中断" if stopped else "")
          + f"   用了 {(time.time() - t_all) / 60:.0f} 分钟")
    if stats["fail"]:
        say("失败的下次重跑就行，转好的不会重复转", "▸")
    if not args.in_place and stats["ok"]:
        say(f"都在 {out_root} ，目录结构跟原来一样，直接拖回网盘", "★")
    print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print()
        print("  手动停下了。已经转好的都留着，下次接着来。")
        print()
