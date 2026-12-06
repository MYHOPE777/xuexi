#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 data.json 里的课推成飞书文档。

每篇的结构：

    【运营视角】照着做 / 分段要点 / 易踩坑 / 自测
    【主播视角】同样四块
    【老师原话】
    【跨课对照】—— 同一件事别的课说法不一样的，摆出来
    【原文】—— 字幕全文，带时间戳
    ✍️ 我的补充 —— 程序永远不碰

只读 data.json，不重新识别、不重新总结，所以推多少次都是秒级。

用法：
    python feishu_push.py --limit 1          # 先推 1 篇看看
    python feishu_push.py                    # 全推
    python feishu_push.py --only 01,02       # 只推指定集
"""
from __future__ import annotations

import argparse
import io
import json
import os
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

import feishu_doc as FD  # noqa: E402

B_H1, B_H2, B_H3, B_TEXT, B_BULLET = FD.B_H1, FD.B_H2, FD.B_H3, FD.B_TEXT, FD.B_BULLET


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def ts(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def para(text, bold=False):
    b = FD.text_block(text, B_TEXT)
    if bold:
        b["text"]["elements"][0]["text_run"]["text_element_style"] = {"bold": True}
    return b


def build_blocks(ep, cross):
    """一集 → 飞书块列表。"""
    a = ep.get("ai") or {}
    views = a.get("views") or {}
    out = []

    out.append(FD.text_block(ep["title"], B_H1))

    dur = int(ep.get("duration") or 0)
    meta = f"时长 {dur//60} 分 {dur%60:02d} 秒 · 字幕 {len(ep.get('cues') or [])} 句"
    if ep.get("chapter"):
        meta = f"{ep['chapter']} · " + meta
    out.append(para(meta))

    for key, label in (("operator", "运营视角"), ("host", "主播视角")):
        v = views.get(key) or {}
        if not v:
            continue
        out.append(FD.text_block(f"{label}", B_H2))
        if v.get("oneLine"):
            out.append(para(v["oneLine"], bold=True))

        if v.get("playbook"):
            out.append(FD.text_block("照着做", B_H3))
            for i, step in enumerate(v["playbook"], 1):
                out.append(FD.text_block(f"{i}. {step}", B_BULLET))

        if v.get("sections"):
            out.append(FD.text_block("分段要点", B_H3))
            for sec in v["sections"]:
                head = f"[{ts(sec.get('t'))}] {sec.get('title', '')}".strip()
                out.append(FD.text_block(head, B_BULLET))
                for p in sec.get("points") or []:
                    if isinstance(p, dict):
                        out.append(FD.text_block(
                            f"[{ts(p.get('t'))}] {p.get('text', '')}", B_BULLET))
                    else:
                        out.append(FD.text_block(str(p), B_BULLET))

        if v.get("pitfalls"):
            out.append(FD.text_block("容易搞错的地方", B_H3))
            for p in v["pitfalls"]:
                out.append(FD.text_block(str(p), B_BULLET))

        if v.get("questions"):
            out.append(FD.text_block("自测", B_H3))
            for q in v["questions"]:
                out.append(para(f"问：{q.get('q', '')}"))
                out.append(para(f"答：{q.get('a', '')}"))

    if a.get("quotes"):
        out.append(FD.text_block("老师原话", B_H2))
        for q in a["quotes"]:
            out.append(FD.text_block(f"[{ts(q.get('t'))}] {q.get('text', '')}", B_BULLET))

    # ── 跨课对照：只列这一集涉及的 ──
    mine = []
    for t in (cross.get("topics") or []):
        hits = [c for c in t["claims"] if str(c["ep"]) == str(ep["id"])]
        if not hits:
            continue
        others = [c for c in t["claims"] if str(c["ep"]) != str(ep["id"])]
        if others:
            mine.append((t, hits, others))

    if mine:
        out.append(FD.text_block("跨课对照", B_H2))
        out.append(para("同一件事，别的课说法不一样的地方。不是判对错，是把两种都摆出来。"))
        for t, hits, others in mine:
            mark = {"一致": "✓", "部分一致": "~", "矛盾": "⚠"}.get(t["verdict"], "?")
            out.append(FD.text_block(f"{mark} {t['topic']}（{t['verdict']}）", B_H3))
            if t.get("note"):
                out.append(para(t["note"]))
            out.append(para("这一集说："))
            for c in hits:
                out.append(FD.text_block(f"[{ts(c['t'])}] {c['claim']}", B_BULLET))
            out.append(para("别的课说："))
            for c in others[:6]:
                out.append(FD.text_block(
                    f"《{c['title'][:16]}》[{ts(c['t'])}] {c['claim']}", B_BULLET))

    # ── 原文：按 15 句一段，省得几千个块 ──
    cues = ep.get("cues") or []
    if cues:
        out.append(FD.text_block("原文", B_H2))
        out.append(para("字幕全文，前面是时间戳。想听那段就按时间跳到视频里。"))
        for i in range(0, len(cues), 15):
            chunk = cues[i:i + 15]
            line = "  ".join(f"[{ts(c['s'])}] {c['text']}" for c in chunk)
            out.append(para(line))

    return out


def main():
    ap = argparse.ArgumentParser(description="推飞书")
    ap.add_argument("--data", default=os.path.join(HERE, "data.json"))
    ap.add_argument("--cross", default=os.path.join(HERE, "cross.json"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default="")
    ap.add_argument("--sleep", type=float, default=1.0, help="每篇之间歇几秒")
    args = ap.parse_args()

    with open(args.data, encoding="utf-8") as f:
        d = json.load(f)
    eps = [e for e in d.get("episodes") or [] if e.get("ai")]
    if args.only:
        want = {x.strip() for x in args.only.split(",")}
        eps = [e for e in eps if str(e["id"]) in want]
    if args.limit:
        eps = eps[:args.limit]

    cross = {"topics": []}
    if os.path.exists(args.cross):
        with open(args.cross, encoding="utf-8") as f:
            cross = json.load(f)

    env = {
        "app_id": os.environ.get("FEISHU_APP_ID", ""),
        "app_secret": os.environ.get("FEISHU_APP_SECRET", ""),
        "wiki": os.environ.get("FEISHU_WIKI_TOKEN", ""),
        "domain": os.environ.get("FEISHU_DOMAIN", ""),
    }
    if not env["app_id"] or not env["wiki"]:
        raise SystemExit("  keys.env 里缺 FEISHU_APP_ID / FEISHU_WIKI_TOKEN")

    fs = FD.Feishu(env["app_id"], env["app_secret"])
    node = fs.wiki_node(env["wiki"])
    course = d.get("course") or "课程"

    print()
    print("  " + "═" * 56)
    print(f"  推飞书：{len(eps)} 篇")
    print("  " + "═" * 56)
    ok = fail = 0
    for i, ep in enumerate(eps, 1):
        title = f"{ep['id']} {ep['title']}"
        print()
        say(f"[{i}/{len(eps)}] {title}", "★")
        try:
            blocks = build_blocks(ep, cross)
            key = f"{course}-{ep['id']}"
            doc, page_node, _ = fs.ensure_doc(key, title,
                                              node["space_id"], node["node_token"])
            # 旧页面改了名的话，把 wiki 上的标题也一起改掉，
            # 不然点进去内容换了、标题还是老的
            reg = FD.load_registry()
            if page_node and reg.get(key, {}).get("title") != title:
                if fs.rename_node(node["space_id"], page_node, title):
                    reg[key] = {**reg.get(key, {}), "title": title}
                    FD.save_registry(reg)
                    say("页面标题也改了", "▸")
            say(f"文档 {doc}，{len(blocks)} 个块", "▸")
            removed, kept = fs.replace_body(doc, blocks)
            say(f"清掉 {removed} 块，保住补充区 {kept} 块", "✓")
            ok += 1
        except Exception as e:
            say(f"失败：{type(e).__name__}: {str(e)[:160]}", "✗")
            fail += 1
        time.sleep(args.sleep)

    print()
    print("  " + "═" * 56)
    say(f"成功 {ok} 篇，失败 {fail} 篇", "★" if not fail else "!")
    if env["domain"]:
        say(f"打开 {env['domain']}/wiki/{node['node_token']} 看", "▸")
    print()
    return 0 if not fail else 1


if __name__ == "__main__":
    sys.exit(main())
