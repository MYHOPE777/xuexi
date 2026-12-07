#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把课件资料（照片 / PDF 笔记）整理成网页能看的图片。

为什么需要：
    线下课的课件是手机拍的 491 张照片，1.39 GB。
    直接放网页上没人等得动，手机流量也扛不住。
    压成两档：
      缩略图 400px  ≈ 11 KB   网格里浏览用
      大图   1600px ≈ 160 KB  点开看用
    491 张压完约 80 MB，缩到原来的 6%。

同时还做一件事：**去掉连拍的重复**。
    手机连拍一次会出十几张几乎一样的，逐张看是折磨。
    用感知哈希比相邻两张，太像就只留一张。

用法：
    python build_materials.py sds                  # 处理 sds 这门课的资料
    python build_materials.py sds --dry            # 只数一数，不处理
    python build_materials.py sds --limit 20       # 只处理 20 张试试
    python build_materials.py sds --force          # 全部重做

资料从哪来：`courses/<id>/materials.src.json` 里写清楚

    {
      "groups": [
        {"name": "线下课件实拍（11-14）", "dir": "E:\\\\...\\\\线下课件实拍"},
        {"name": "课程学习笔记", "pdfs": "E:\\\\...\\\\扫地僧课程笔记"}
      ]
    }
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

THUMB_W = 400
BIG_W = 1600
THUMB_Q = 70
BIG_Q = 80
PDF_DPI = 150

# 相邻两张的「像不像」阈值：汉明距离 ≤ 这个数就当重复
DUP_HAMMING = 5


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


# ══════════════════════ 图片处理（子进程里跑）══════════════════════

def _ahash(im):
    """平均值哈希：缩到 8x8 灰度，跟平均值比大小，得到一个 64 位指纹。
    两张图指纹差得少 = 看着像。"""
    g = im.convert("L").resize((8, 8))
    px = list(g.getdata())
    avg = sum(px) / len(px)
    bits = 0
    for i, v in enumerate(px):
        if v >= avg:
            bits |= 1 << i
    return bits


def _hamming(a, b):
    return bin(a ^ b).count("1")


def proc_image(job):
    """压一张图，出缩略图 + 大图。返回索引项。"""
    from PIL import Image
    src, tid, bid, tpath, bpath = job
    try:
        im = Image.open(src)
        im = im.convert("RGB")
        w, h = im.size
        hash_ = _ahash(im)

        out = {}
        for path, maxw, q in ((tpath, THUMB_W, THUMB_Q), (bpath, BIG_W, BIG_Q)):
            x = im.copy()
            x.thumbnail((maxw, maxw * 4), Image.LANCZOS)
            x.save(path, "JPEG", quality=q, optimize=True, progressive=True)
            out[maxw] = (x.size[0], x.size[1], os.path.getsize(path))

        bw, bh, _ = out[BIG_W]
        return {
            "ok": True, "id": tid, "hash": hash_,
            "w": bw, "h": bh,
            "thumb": "t/" + os.path.basename(tpath),
            "big": "b/" + os.path.basename(bpath),
            "src": os.path.basename(src),
        }
    except Exception as e:
        return {"ok": False, "src": os.path.basename(src),
                "err": f"{type(e).__name__}: {str(e)[:80]}"}


def proc_pdf(job):
    """把一个 PDF 的每一页转成图。"""
    import pymupdf
    src, prefix, tdir, bdir = job
    try:
        doc = pymupdf.open(src)
        items = []
        for pno in range(doc.page_count):
            page = doc.load_page(pno)
            pix = page.get_pixmap(dpi=PDF_DPI)
            from PIL import Image
            im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

            tid = f"{prefix}p{pno + 1:02d}"
            tpath = os.path.join(tdir, tid + ".jpg")
            bpath = os.path.join(bdir, tid + ".jpg")
            for path, maxw, q in ((tpath, THUMB_W, THUMB_Q),
                                  (bpath, BIG_W, BIG_Q)):
                x = im.copy()
                x.thumbnail((maxw, maxw * 4), Image.LANCZOS)
                x.save(path, "JPEG", quality=q, optimize=True, progressive=True)
            bw, bh = Image.open(bpath).size
            items.append({
                "id": tid, "page": pno + 1,
                "w": bw, "h": bh,
                "thumb": os.path.basename(tpath),
                "big": os.path.basename(bpath),
                "src": os.path.basename(src),
            })
        n = doc.page_count
        doc.close()
        return {"ok": True, "items": items, "pages": n,
                "src": os.path.basename(src)}
    except Exception as e:
        return {"ok": False, "src": os.path.basename(src),
                "err": f"{type(e).__name__}: {str(e)[:80]}"}


# ══════════════════════ 主流程 ══════════════════════

def load_src(cid):
    p = os.path.join(HERE, "courses", cid, "materials.src.json")
    if not os.path.exists(p):
        sys.exit(f"  没有 courses/{cid}/materials.src.json\n"
                 f"  先写一个，说明资料在哪")
    with io.open(p, encoding="utf-8") as f:
        return json.load(f)


def collect_jpg(d):
    out = []
    for root, _dirs, files in os.walk(d):
        for n in files:
            if n.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                out.append(os.path.join(root, n))
    out.sort()
    return out


def collect_pdf(d):
    if os.path.isfile(d):
        return [d]
    out = []
    for root, _dirs, files in os.walk(d):
        for n in files:
            if n.lower().endswith(".pdf"):
                out.append(os.path.join(root, n))
    out.sort()
    return out


def main():
    ap = argparse.ArgumentParser(description="整理课件资料成网页图片")
    ap.add_argument("cid", help="课程 id")
    ap.add_argument("--dry", action="store_true", help="只数一数")
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 张")
    ap.add_argument("--force", action="store_true", help="全部重做")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--dup", type=int, default=DUP_HAMMING,
                    help=f"连拍去重阈值，默认 {DUP_HAMMING}（0 表示不去重）")
    args = ap.parse_args()

    cfg = load_src(args.cid)
    out_root = os.path.join(HERE, "courses", args.cid, "materials")
    tdir = os.path.join(out_root, "t")
    bdir = os.path.join(out_root, "b")

    print()
    print("  " + "═" * 60)
    print(f"  整理课件资料 · {args.cid}")
    print("  " + "═" * 60)

    groups, all_items, total_src, total_out = [], [], 0, 0

    for g in cfg.get("groups") or []:
        name = g.get("name") or "资料"
        print()
        say(f"【{name}】", "▸")

        if g.get("dir"):
            files = collect_jpg(g["dir"])
            if not files:
                say("这个目录里没有图片", "!")
                continue
            sz = sum(os.path.getsize(p) for p in files)
            total_src += sz
            say(f"{len(files)} 张图，{sz/1024/1024:.0f} MB")

            if args.dry:
                continue

            os.makedirs(tdir, exist_ok=True)
            os.makedirs(bdir, exist_ok=True)
            if args.limit:
                files = files[:args.limit]

            jobs = []
            for i, src in enumerate(files, 1):
                tid = f"g{len(groups)}{i:04d}"
                jobs.append((src, tid, tid,
                             os.path.join(tdir, tid + ".jpg"),
                             os.path.join(bdir, tid + ".jpg")))

            t0 = time.time()
            done, okn, fail = 0, 0, []
            results = []
            with ProcessPoolExecutor(max_workers=args.workers) as ex:
                futs = [ex.submit(proc_image, j) for j in jobs]
                for fu in as_completed(futs):
                    r = fu.result()
                    done += 1
                    if r.get("ok"):
                        okn += 1
                        results.append(r)
                    else:
                        fail.append(r)
                    if done % 30 == 0 or done == len(jobs):
                        pct = done / len(jobs) * 100
                        print(f"    {done}/{len(jobs)}  {pct:.0f}%  "
                              f"{time.time()-t0:.0f}秒", flush=True)

            # 按原文件名顺序排回来
            order = {os.path.basename(j[0]): i for i, j in enumerate(jobs)}
            results.sort(key=lambda r: order.get(r["src"], 0))

            # 连拍去重
            kept, dropped = [], 0
            if args.dup > 0:
                prev = None
                for r in results:
                    if prev is not None and _hamming(prev, r["hash"]) <= args.dup:
                        dropped += 1
                        continue
                    kept.append(r)
                    prev = r["hash"]
            else:
                kept = results

            for r in kept:
                r.pop("hash", None)
                r.pop("ok", None)
            say(f"处理好 {okn} 张，连拍去掉 {dropped} 张，留下 {len(kept)} 张",
                "✓")
            if fail:
                say(f"{len(fail)} 张失败，例如 {fail[0].get('src')}: "
                    f"{fail[0].get('err')}", "!")

            groups.append({"id": f"g{len(groups)}", "name": name,
                           "kind": "photo",
                           "items": [{"id": r["id"]} for r in kept]})
            all_items.extend([{**r, "group": f"g{len(groups)-1}"} for r in kept])

        elif g.get("pdfs"):
            files = collect_pdf(g["pdfs"])
            if not files:
                say("这个目录里没有 PDF", "!")
                continue
            sz = sum(os.path.getsize(p) for p in files)
            total_src += sz
            say(f"{len(files)} 个 PDF，{sz/1024/1024:.1f} MB")

            if args.dry:
                continue

            os.makedirs(tdir, exist_ok=True)
            os.makedirs(bdir, exist_ok=True)
            gid = f"g{len(groups)}"
            items = []
            for i, src in enumerate(files):
                r = proc_pdf((src, f"{gid}_{i:02d}_", tdir, bdir))
                if not r.get("ok"):
                    say(f"{r.get('src')} 失败：{r.get('err')}", "!")
                    continue
                print(f"    {r['src'][:38]:<40} {r['pages']:>2} 页", flush=True)
                for it in r["items"]:
                    items.append({**it, "group": gid})
            say(f"共 {len(items)} 页", "✓")
            groups.append({"id": gid, "name": name, "kind": "pdf",
                           "items": [{"id": it["id"]} for it in items]})
            all_items.extend(items)

    if args.dry:
        print()
        say(f"原始大小 {total_src/1024/1024:.0f} MB", "★")
        say("去掉 --dry 就会真的处理", "▸")
        print()
        return 0

    # 算实际输出大小
    for d in (tdir, bdir):
        if os.path.isdir(d):
            total_out += sum(os.path.getsize(os.path.join(d, n))
                             for n in os.listdir(d))

    idx = {
        "course": args.cid,
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "groups": groups,
        "items": all_items,
        "totals": {"images": len(all_items),
                   "srcMB": round(total_src / 1048576, 1),
                   "outMB": round(total_out / 1048576, 1)},
    }
    p = os.path.join(out_root, "materials.json")
    with io.open(p, "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, separators=(",", ":"))

    print()
    print("  " + "─" * 60)
    say(f"{len(all_items)} 张，原始 {total_src/1048576:.0f} MB → "
        f"压缩后 {total_out/1048576:.0f} MB "
        f"（{total_out/max(total_src,1)*100:.1f}%）", "★")
    say(f"写到 {p}", "✓")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
