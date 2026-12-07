#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把学员上报汇总成一份 json，给网站上的报表页读。

为什么要先汇总：
    COS 静态网站能读单个文件，但不能列目录。
    页面没法自己去 study-logs/ 里翻有哪些文件。
    所以在本机算好，输出一个 report_data.json，页面只读这一个。

用法：
    python report.py                 # 生成本地文件
    python report.py --publish       # 顺手打包上传（页面立刻能看到新数据）
    python report.py --dry           # 只看统计，不写文件
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict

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

CACHE = os.path.join(HERE, "学情记录")
PREFIX = "study-logs/"


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


# ══════════════════════ 从 COS 拉 ══════════════════════

def pull():
    from qcloud_cos import CosConfig, CosS3Client
    region = os.environ.get("COS_REGION", "ap-chengdu")
    bucket = os.environ.get("COS_BUCKET", "")
    if not bucket:
        raise SystemExit("  keys.env 里没有 COS_BUCKET")
    cli = CosS3Client(CosConfig(
        Region=region,
        SecretId=os.environ["COS_SECRET_ID"],
        SecretKey=os.environ["COS_SECRET_KEY"]))

    items, marker = [], ""
    while True:
        kw = {"Bucket": bucket, "MaxKeys": 1000, "Prefix": PREFIX}
        if marker:
            kw["Marker"] = marker
        r = cli.list_objects(**kw)
        batch = r.get("Contents") or []
        items.extend(batch)
        if r.get("IsTruncated") != "true" or not batch:
            break
        marker = batch[-1]["Key"]

    os.makedirs(CACHE, exist_ok=True)
    got = 0
    for o in items:
        key = o["Key"]
        if key.endswith("/"):
            continue
        name = key.replace("/", "_")
        dst = os.path.join(CACHE, name)
        if os.path.exists(dst) and os.path.getsize(dst) == int(o["Size"]):
            continue
        try:
            r = cli.get_object(Bucket=bucket, Key=key)
            with open(dst, "wb") as f:
                f.write(r["Body"].get_raw_stream().read())
            got += 1
        except Exception as e:
            say(f"{name} 下载失败：{str(e)[:60]}", "!")
    return len(items), got


# ══════════════════════ 汇总 ══════════════════════

def aggregate():
    """读 学情记录/ 里的全部 json，算出报表要的数字。"""
    d = os.path.join(CACHE)
    if not os.path.isdir(d):
        return None
    files = [n for n in os.listdir(d) if n.endswith(".json")]
    if not files:
        return None

    hit_n = Counter()            # 词 → 总次数
    hit_students = defaultdict(set)   # 词 → 学员集合
    hit_eps = defaultdict(set)   # 词 → 涉及集
    miss_n = Counter()
    miss_students = defaultdict(set)
    day_students = defaultdict(set)   # 日期 → 学员集合
    day_hits = Counter()         # 日期 → 查询次数
    student_hits = Counter()     # 学员 → 查询次数

    for n in files:
        try:
            with io.open(os.path.join(d, n), encoding="utf-8") as f:
                row = json.load(f)
        except Exception:
            continue
        if not ("hits" in row or "missing" in row):
            continue
        sid = str(row.get("sid") or n.split("_")[-1].replace(".json", ""))
        day = ""
        parts = n.split("_")
        if len(parts) >= 2:
            day = parts[1]
        if day:
            day_students[day].add(sid)
        sub = int(row.get("hits") and sum(int(v.get("n") or 0)
                                          for v in (row.get("hits") or {}).values()) or 0)
        if day:
            day_hits[day] += sub
        student_hits[sid] += sub
        for k, v in (row.get("hits") or {}).items():
            t = str(v.get("term") or k)
            cnt = int(v.get("n") or 1)
            hit_n[t] += cnt
            hit_students[t].add(sid)
            for ep in v.get("eps") or []:
                hit_eps[t].add(str(ep))
        for k, v in (row.get("missing") or {}).items():
            t = str(v.get("term") or k)
            miss_n[t] += int(v.get("n") or 1)
            miss_students[t].add(sid)

    # 术语表里有没有、什么级别
    levels = {}
    gp = os.path.join(HERE, "glossary.json")
    if os.path.exists(gp):
        with io.open(gp, encoding="utf-8") as f:
            g = json.load(f)
        for x in g.get("terms") or []:
            levels[x["term"]] = x.get("level", "")

    top = []
    for t, n in hit_n.most_common(50):
        top.append({
            "term": t,
            "n": n,
            "students": len(hit_students[t]),
            "level": levels.get(t, "未收录"),
            "eps": sorted(hit_eps[t])[:12],
        })

    missing = [{"term": t, "n": n, "students": len(miss_students[t])}
               for t, n in miss_n.most_common(50)]

    # 多人反复查 → 建议开课
    students_total = len(student_hits)
    need = 2 if students_total >= 2 else 1
    suggest = [t for t, n in hit_n.most_common(20)
               if len(hit_students[t]) >= need][:8]

    days = []
    for dd in sorted(day_students):
        days.append({
            "date": dd,
            "students": len(day_students[dd]),
            "hits": day_hits[dd],
        })

    # 按集分布：哪些集的术语被人查得多
    ep_n = Counter()
    for t, eps in hit_eps.items():
        for ep in eps:
            ep_n[ep] += hit_n.get(t, 0)
    eps_top = [{"ep": k, "n": v} for k, v in ep_n.most_common(15)]

    return {
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "totals": {
            "records": len(files),
            "students": students_total,
            "hits": sum(hit_n.values()),
            "terms": len(hit_n),
            "missing": len(miss_n),
            "days": len(day_students),
        },
        "days": days,
        "top": top,
        "missing": missing,
        "suggest": suggest,
        "eps": eps_top,
        "studentsTop": [{"sid": k, "hits": v}
                        for k, v in student_hits.most_common(20)],
    }


def main():
    ap = argparse.ArgumentParser(description="生成学情报表数据")
    ap.add_argument("--publish", action="store_true",
                    help="生成后打包上传网站")
    ap.add_argument("--no-pull", action="store_true", help="不重新拉 COS")
    ap.add_argument("--dry", action="store_true", help="只打印，不写文件")
    args = ap.parse_args()

    print()
    print("  " + "═" * 58)
    print("  学情报表")
    print("  " + "═" * 58)

    if not args.no_pull:
        try:
            total, got = pull()
            say(f"COS 里 {total} 条，新下载 {got} 条", "▸")
        except Exception as e:
            say(f"拉 COS 失败：{type(e).__name__}: {str(e)[:110]}", "!")
            say("用本地已有的记录继续", "▸")

    data = aggregate()
    if not data:
        say("本地没有可用的记录", "!")
        print()
        say("先让学员用一段时间，再跑这个", "▸")
        print()
        return 0

    t = data["totals"]
    print()
    say(f"{t['records']} 份记录，{t['students']} 个学员，"
        f"{t['hits']} 次查询，{t['terms']} 个词，跨 {t['days']} 天", "★")

    if data["top"]:
        print()
        print(f"    {'次数':>5}  {'人数':>4}  {'级别':<6}词")
        print("    " + "-" * 44)
        for x in data["top"][:10]:
            print(f"    {x['n']:>5}  {x['students']:>4}  {x['level']:<6}{x['term']}")

    if data["suggest"]:
        print()
        say("建议单独讲：" + "、".join(data["suggest"]), "★")

    if args.dry:
        print()
        say("只是看看，没写文件")
        print()
        return 0

    # 注意顺序：package.py 会清空 dist，
    # 所以必须先打包、再往里写 report_data.json、最后上传。
    out_dir = os.path.join(HERE, "dist")

    if args.publish:
        print()
        say("① 打包网站…", "▸")
        subprocess.run([sys.executable, "-u", "package.py"], cwd=HERE)

    os.makedirs(out_dir, exist_ok=True)
    p = os.path.join(out_dir, "report_data.json")
    with io.open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    say(f"② 写到 dist/report_data.json（{os.path.getsize(p)/1024:.1f} KB）", "✓")

    if args.publish:
        print()
        say("③ 上传…", "▸")
        subprocess.run([sys.executable, "-u", "cos_deploy.py", "--prune"], cwd=HERE)
        say("线上报表已更新：https://xuexi.bzfeicui.com/report", "★")

    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
