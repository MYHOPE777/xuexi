#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把「只有声音、没有画面价值」的课，从 mp4 转成 m4a。

为什么：
    扫地僧那门课的视频就是老师在台上讲话，画面没有任何信息。
    但 mp4 里塞着 1080p 的视频流，白白占空间、白白耗流量。
    15 小时的课，1655 MB 的视频 → 420 MB 的音频（64k 单声道）。

    手机上要能听，音频还得传到 COS 上（本地文件夹在手机上选不了）。
    420 MB 存 COS 一个月几毛钱，听一集 1.5 小时大概 42 MB 流量。

用法：
    python build_audio.py sds --dry            # 只看会做什么
    python build_audio.py sds                  # 转码（不动原文件）
    python build_audio.py sds --delete-source  # 转完验证通过后删原 mp4
    python build_audio.py sds --upload         # 顺便传到 COS
    python build_audio.py sds --delete-source --upload --yes

安全措施：
    · 转完先比时长，差超过 2 秒就当失败，不删原文件
    · --delete-source 只有在**全部**转成功之后才动手
    · 删之前把原文件清单写到 _音频转换记录.json，删错了能查
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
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

BITRATE = "64k"
SAMPLE_RATE = "24000"
CHANNELS = "1"
DUR_TOLERANCE = 2.0     # 秒；超过就算失败


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def ffmpeg_bin():
    return os.environ.get("FFMPEG", "ffmpeg")


def ffprobe_bin():
    return os.environ.get("FFPROBE", "ffprobe")


def duration(path):
    try:
        r = subprocess.run(
            [ffprobe_bin(), "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=60)
        return float((r.stdout or "0").strip() or 0)
    except Exception:
        return 0.0


def convert(src, dst):
    """mp4 → m4a。返回 (成功, 说明)"""
    cmd = [
        ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y",
        "-i", src,
        "-vn",                          # 丢掉视频流
        "-c:a", "aac", "-b:a", BITRATE,
        "-ac", CHANNELS, "-ar", SAMPLE_RATE,
        "-movflags", "+faststart",      # 边下边播
        dst,
    ]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    except subprocess.TimeoutExpired:
        return False, "转码超时"
    if r.returncode != 0 or not os.path.exists(dst):
        return False, (r.stderr or "")[:120]
    return True, f"{time.time()-t0:.0f} 秒"


def main():
    ap = argparse.ArgumentParser(description="视频转音频")
    ap.add_argument("cid", help="课程 id")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--delete-source", action="store_true")
    ap.add_argument("--upload", action="store_true")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--force", action="store_true", help="已经转过的也重来")
    ap.add_argument("--upload-only", action="store_true",
                    help="只传已有的 m4a，不转码")
    args = ap.parse_args()

    cdir = os.path.join(HERE, "courses", args.cid)
    dpath = os.path.join(cdir, "data.json")
    if not os.path.exists(dpath):
        sys.exit(f"  没有 courses/{args.cid}/data.json")

    with io.open(dpath, encoding="utf-8") as f:
        data = json.load(f)
    eps = data.get("episodes") or []

    # 找实际文件。原 mp4 转完就删了，所以先看 audioWeb；
    # 没有 audioWeb 才回去看 videoWeb（第一次转的时候是这样）。
    jobs = []
    for e in eps:
        aw = (e.get("audioWeb") or "").strip().replace("/", os.sep)
        vw = (e.get("videoWeb") or "").strip().replace("/", os.sep)
        dst = ""
        if aw and os.path.isabs(aw) and os.path.exists(aw):
            dst = aw
        src = ""
        if vw and os.path.isabs(vw) and os.path.exists(vw):
            src = vw
        if dst and not src:
            # 原视频没了，只有音频：补一条，上传时用得上
            jobs.append({"ep": e.get("id"), "src": "", "dst": dst})
            continue
        if not src:
            continue
        if not dst:
            dst = os.path.splitext(src)[0] + ".m4a"
        jobs.append({"ep": e.get("id"), "src": src, "dst": dst})

    if not jobs:
        sys.exit("  没有可转的文件（episodes 里要有 videoWeb 绝对路径）")

    print()
    print("  " + "═" * 60)
    print(f"  视频转音频 · {data.get('course') or args.cid}")
    print("  " + "═" * 60)

    src_total = sum(os.path.getsize(j["src"]) for j in jobs
                    if j["src"] and os.path.exists(j["src"]))
    say(f"{len(jobs)} 个文件，共 {src_total/1048576:.0f} MB")
    say(f"目标：AAC {BITRATE} / {CHANNELS} 声道 / {SAMPLE_RATE} Hz → .m4a")

    if args.dry:
        print()
        for j in jobs:
            d = duration(j["src"])
            est = d * int(BITRATE.rstrip("k")) * 1000 / 8 / 1048576
            print(f"    {os.path.basename(j['src'])[:40]:<42} "
                  f"{d/60:>6.1f} 分钟  ≈ {est:>6.0f} MB")
        print()
        say(f"预计总大小约 {sum(duration(j['src']) for j in jobs) * int(BITRATE.rstrip('k')) * 1000 / 8 / 1048576:.0f} MB", "★")
        print()
        return 0

    # ── 转 ──
    print()
    done, failed = [], []
    for i, j in enumerate(jobs, 1):
        name = os.path.basename(j["src"] or j["dst"])
        if os.path.exists(j["dst"]) and not args.force:
            say(f"[{i}/{len(jobs)}] {name[:34]} 已有 m4a，跳过", "▸")
            done.append(j)
            continue
        print(f"  [{i}/{len(jobs)}] {name[:40]}")
        if not j["src"]:
            done.append(j)     # 只有音频，没有可转的
            continue
        ok, msg = convert(j["src"], j["dst"])
        if not ok:
            say(f"失败：{msg}", "✗")
            failed.append((name, msg))
            continue
        d1, d2 = duration(j["src"]), duration(j["dst"])
        diff = abs(d1 - d2)
        if diff > DUR_TOLERANCE:
            say(f"时长对不上：原 {d1:.1f}s / 转后 {d2:.1f}s（差 {diff:.1f}s）", "✗")
            failed.append((name, f"时长差 {diff:.1f}s"))
            continue
        s1 = os.path.getsize(j["src"]) / 1048576
        s2 = os.path.getsize(j["dst"]) / 1048576
        say(f"完成 {msg}  {s1:.0f} MB → {s2:.0f} MB（{s2/s1*100:.1f}%）"
            f"  时长差 {diff:.2f}s", "✓")
        done.append(j)

    out_total = sum(os.path.getsize(j["dst"]) for j in done if os.path.exists(j["dst"]))
    print()
    say(f"{len(done)}/{len(jobs)} 成功，{src_total/1048576:.0f} MB → "
        f"{out_total/1048576:.0f} MB", "★")
    if failed:
        say(f"{len(failed)} 个失败：", "✗")
        for n, m in failed:
            print(f"    {n}: {m}")

    # ── 更新 data.json ──
    if done:
        byep = {j["ep"]: j for j in done}
        for e in eps:
            j = byep.get(e.get("id"))
            if not j or not os.path.exists(j["dst"]):
                continue
            e["audioWeb"] = j["dst"].replace(os.sep, "/")
            e["audioBytes"] = os.path.getsize(j["dst"])
        data["audioOnly"] = True
        with io.open(dpath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        say(f"data.json 里加了 audioWeb 字段（{len(done)} 集）", "✓")

    # ── 删原文件（全部成功才删）──
    if args.delete_source:
        if failed:
            say("有失败项，原视频先不删", "!")
        elif len(done) != len(jobs):
            say("没有全部成功，原视频先不删", "!")
        else:
            print()
            say(f"要删掉 {len(jobs)} 个原 mp4，共 {src_total/1048576:.0f} MB", "▸")
            for j in jobs:
                print(f"    {os.path.basename(j['src'])}")
            if not args.yes:
                try:
                    if input("  确认删？(y/n) ").strip().lower() not in ("y", "yes", "是"):
                        print()
                        say("没删")
                        print()
                        return 0
                except (EOFError, KeyboardInterrupt):
                    return 0
            log = []
            for j in [x for x in jobs if x["src"]]:
                try:
                    sz = os.path.getsize(j["src"])
                    os.remove(j["src"])
                    log.append({"file": os.path.basename(j["src"]),
                                "bytes": sz,
                                "deleted": time.strftime("%Y-%m-%d %H:%M")})
                    print(f"    删了 {os.path.basename(j['src'])}")
                except Exception as e:
                    say(f"删不掉 {os.path.basename(j['src'])}：{e}", "!")
            with io.open(os.path.join(cdir, "_音频转换记录.json"), "w",
                         encoding="utf-8") as f:
                json.dump({"at": time.strftime("%Y-%m-%d %H:%M"),
                           "bitrate": BITRATE,
                           "deleted": log}, f, ensure_ascii=False, indent=1)
            say(f"释放 {sum(x['bytes'] for x in log)/1048576:.0f} MB", "✓")

    # ── 传 COS ──
    if args.upload and done:
        print()
        say("传到 COS…", "▸")
        try:
            from qcloud_cos import CosConfig, CosS3Client
            bucket = os.environ["COS_BUCKET"]
            region = os.environ["COS_REGION"]
            cos = CosS3Client(CosConfig(
                Region=region,
                SecretId=os.environ["COS_SECRET_ID"],
                SecretKey=os.environ["COS_SECRET_KEY"]))
            prefix = f"media/{args.cid}/"
            base = os.environ.get("COS_DOMAIN", "").rstrip("/")
            for j in done:
                key = prefix + os.path.basename(j["dst"])
                # 单个文件可能上百 MB，put_object 一次传会超时。
                # upload_file 自动分片 + 多线程重试。
                cos.upload_file(
                    Bucket=bucket, Key=key, LocalFilePath=j["dst"],
                    PartSize=4, MAXThread=4, EnableMD5=False,
                    ContentType="audio/mp4")
                print(f"    {os.path.basename(j['dst'])[:44]:<46}"
                      f"{os.path.getsize(j['dst'])/1048576:>6.0f} MB")
            # 写回 data.json 的公网地址
            urlbase = (base + "/" + prefix) if base else ("/" + prefix)
            for e in eps:
                j = next((x for x in done if x["ep"] == e.get("id")), None)
                if j:
                    e["audio"] = urlbase + os.path.basename(j["dst"])
                    e["videoMode"] = "server"
            with io.open(dpath, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            say(f"传完 {len(done)} 个，data.json 里写了 audio 地址", "✓")
            say(f"地址前缀 {urlbase}", "▸")
        except Exception as e:
            say(f"上传失败：{type(e).__name__}: {str(e)[:120]}", "✗")

    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
