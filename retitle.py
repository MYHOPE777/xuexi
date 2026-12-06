#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按内容重新命名每一集：先修顺序，再起名字。

为什么要先修顺序：
    文件是按文件名字节序排的，「第一段 第三段 第二段 第四段」这样的名字
    排出来是乱的。原来第 11~15 集就是这个毛病：
        11 第一段 / 12 第三段 / 13 第二段 / 14 第五段 / 15 第四段
    名字带着序号，顺序一乱，学员就看不懂先后了。

做法：
    ① 从标题里认出真正的序号（第一段=1、第二段=2、第03集=3、纯数字也算）
    ② 只对「标题里带序号」的章节内部重新排序，别的章节不动
    ③ 按新顺序重排整个数组、重编集号（01、02……）
    ④ 让模型看着每集的内容起一个名字（8~16 字，不能重复）
    ⑤ 顺手把 mp4 文件也改成「集号 名字.mp4」

用法：
    python retitle.py --dry        # 只看要改成什么，不动任何东西
    python retitle.py              # 真的改（会先备份 data.json）
    python retitle.py --no-files   # 只改标题，不动 mp4 文件名
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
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

# 中文数字
CN = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
      "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def cn2int(s):
    """'三' → 3，'十二' → 12，'二十三' → 23"""
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if s == "十":
        return 10
    if s.startswith("十"):
        return 10 + CN.get(s[1:], 0)
    if "十" in s:
        a, _, b = s.partition("十")
        return CN.get(a, 1) * 10 + (CN.get(b, 0) if b else 0)
    return CN.get(s)


def seq_of(title):
    """从标题里认出它原本是第几个。认不出返回 None。"""
    t = str(title or "")
    # 「第一段」「第 2 部分」「第三集」
    m = re.search(r"第\s*([零一二两三四五六七八九十\d]+)\s*[段集节part部]", t)
    if m:
        return cn2int(m.group(1))
    # 「第一讲」「上/中/下」
    m = re.search(r"([零一二两三四五六七八九十\d]+)\s*讲", t)
    if m:
        return cn2int(m.group(1))
    order = {"上": 1, "中": 2, "下": 3}
    for k, v in order.items():
        if t.endswith(k) or f"（{k}）" in t or f"({k})" in t:
            return v
    # 纯数字开头的文件名，像「01 上车逼单」
    m = re.match(r"^\s*(\d{1,3})\s*[\s\.\-_、]", t)
    if m:
        return int(m.group(1))
    return None


def fix_order(data):
    """只对带序号的章节内部重排，别的章节原样。返回 (新列表, 有没有动)。"""
    eps = data["episodes"]
    # 按章节分组，但保持章节第一次出现的顺序
    chapters, order = {}, []
    for e in eps:
        c = e.get("chapter") or ""
        if c not in chapters:
            chapters[c] = []
            order.append(c)
        chapters[c].append(e)

    out = []
    changed = []
    for c in order:
        group = chapters[c]
        seqs = [seq_of(e.get("title")) for e in group]
        named = [s for s in seqs if s is not None]
        # 只有「带序号的占多数」才认为这个章节是有顺序的
        if len(named) >= 2 and len(named) * 3 >= len(group) * 2:
            fixed = sorted(group, key=lambda e: (
                seq_of(e.get("title")) if seq_of(e.get("title")) is not None else 999,
                str(e.get("id"))))
            if [x.get("id") for x in fixed] != [x.get("id") for x in group]:
                changed.append(c)
            out.extend(fixed)
        else:
            out.extend(group)
    return out, changed


TITLE_PROMPT = """下面是一集课程的内容摘要。请给它起一个名字。

{{
  "title": "名字，8~16 个字"
}}

规矩：
1. 说清这集讲什么 —— 讲的是哪个环节、解决什么问题。
2. 不要用「第X段」「上集」「下集」「第一部分」这种占位词。
3. 不要书名号、不要引号、不要句号。
4. 不要跟下面这些已有的名字重复：
{used}
5. 用大白话，像跟同事说话那样，别用「深度解析」「全面拆解」这种套话。
6. 只输出 JSON。

这集的内容：
一句话：{one_line}
{keywords}
分段标题：{sections}
开头几分钟：{opening}
"""


def llm_cfg():
    return {
        "key": os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY", ""),
        "base": os.environ.get("LLM_BASE_URL", "https://api.deepseek.com"),
        "model": os.environ.get("LLM_MODEL", "deepseek-chat"),
        "timeout": 120,
    }


def make_title(ep, used, cfg, B):
    a = ep.get("ai") or {}
    op = (a.get("views") or {}).get("operator") or {}
    one = op.get("oneLine") or a.get("oneLine") or ""
    secs = "、".join(s.get("title", "") for s in (op.get("sections") or [])[:8])
    kws = "、".join((a.get("keywords") or [])[:10])
    cues = ep.get("cues") or []
    opening = " ".join(c["text"] for c in cues[:30])[:600]

    body = TITLE_PROMPT.format(
        used="\n".join(f"   · {u}" for u in used) or "   （还没有）",
        one_line=one or "（没总结）",
        keywords=f"关键词：{kws}" if kws else "",
        sections=secs or "（没分段）",
        opening=opening or "（没字幕）",
    )
    raw = B.llm_chat(B.SYS_PROMPT, body, cfg)
    j = B.extract_json(raw)
    t = str(j.get("title") or "").strip().strip("《》「」\"'。.")
    # 模型偶尔会多打空格，文件名里两个空格很丑
    t = re.sub(r"\s+", " ", t).strip()
    return t


def safe_name(s):
    return re.sub(r'[\\/:*?"<>|]', "_", str(s or "")).strip()


def main():
    ap = argparse.ArgumentParser(description="按内容重新命名")
    ap.add_argument("--data", default=os.path.join(HERE, "data.json"))
    ap.add_argument("--dry", action="store_true", help="只看，不改")
    ap.add_argument("--no-files", action="store_true", help="不动 mp4 文件名")
    ap.add_argument("--keep-order", action="store_true", help="不修顺序，只改名")
    args = ap.parse_args()

    import build as B

    with io.open(args.data, encoding="utf-8") as f:
        data = json.load(f)

    print()
    print("  " + "═" * 62)
    print("  按内容重新命名")
    print("  " + "═" * 62)

    old_titles = {e["id"]: e.get("title") for e in data["episodes"]}

    # ── ① 修顺序 ──
    if not args.keep_order:
        eps, changed = fix_order(data)
        data["episodes"] = eps
        if changed:
            say(f"重排了 {len(changed)} 个章节：" + "、".join(changed), "▸")
        else:
            say("顺序本来就是对的")

    # ── ② 重编集号 ──
    for i, e in enumerate(data["episodes"], 1):
        e["_old_id"] = e.get("id")
        e["id"] = f"{i:02d}"

    # ── ③ 起名字 ──
    cfg = llm_cfg()
    used = []
    # 不属于「按内容改名」范围的先占位，避免撞名
    for e in data["episodes"]:
        if not e.get("cues"):
            used.append(e.get("title") or "")

    say(f"正在给 {len(data['episodes'])} 集起名字…", "▸")
    t0 = time.time()
    for e in data["episodes"]:
        old = e.get("title") or ""
        try:
            t = make_title(e, used, cfg, B)
        except Exception as ex:
            say(f"  {e['id']} 起名失败：{str(ex)[:60]}", "!")
            t = old
        if not t or t in used:
            t = f"{old}" if old and old not in used else f"未命名{e['id']}"
        e["titleResolved"] = t
        e["titleOriginal"] = old
        used.append(t)

    say(f"起完了，用了 {time.time()-t0:.0f} 秒")

    # ── ④ 预览 ──
    print()
    print(f"  {'集':<4}{'章节':<20}{'原名':<22}→  新名")
    print("  " + "-" * 76)
    for e in data["episodes"]:
        print(f"  {e['id']:<4}{(e.get('chapter') or '(无)')[:18]:<20}"
              f"{(e.get('titleOriginal') or '')[:20]:<22}→  {e['titleResolved']}")

    if args.dry:
        print()
        say("只是预览，什么都没改。确认没问题就去掉 --dry", "▸")
        return 0

    # ── ⑤ 备份 + 落盘 ──
    bak = os.path.join(HERE, f"_backup-retitle-{time.strftime('%m%d-%H%M')}.json")
    shutil.copy2(args.data, bak)
    say(f"备份到 {os.path.basename(bak)}", "▸")

    for e in data["episodes"]:
        e["title"] = e.pop("titleResolved")
        e.pop("titleOriginal", None)
        e.pop("_old_id", None)

    # ── ⑥ 改 mp4 文件名 ──
    if not args.no_files:
        print()
        moved = 0
        for e in data["episodes"]:
            v = (e.get("videoWeb") or "").replace("\\", "/")
            if not v or not os.path.exists(v):
                continue
            d = os.path.dirname(v)
            ext = os.path.splitext(v)[1] or ".mp4"
            new = os.path.join(d, safe_name(f"{e['id']} {e['title']}") + ext)
            if os.path.abspath(new) != os.path.abspath(v) and not os.path.exists(new):
                os.rename(v, new)
                e["videoWeb"] = new.replace("\\", "/")
                moved += 1
                print(f"  {os.path.basename(v)[:44]:<46} → {os.path.basename(new)[:40]}")
        say(f"改了 {moved} 个 mp4 文件名")

    tmp = args.data + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, args.data)
    say(f"{os.path.basename(args.data)} 保存了", "✓")

    print()
    say("接下来：python package.py && python cos_deploy.py --prune", "▸")
    mail = [e["id"] for e in data["episodes"]
            if old_titles.get(e["id"]) != e["title"]]
    say(f"有 {len(mail)} 集名字变了，飞书要重推就再跑 feishu_push.py", "▸")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
