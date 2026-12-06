#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓巨量千川 / 巨量学的官方文档，存成本地文本，给「置信度核对」用。

为什么需要人工登录：
    这些站是登录态的 SPA，正文靠接口异步拉，匿名抓不到内容。
    所以走「你登录一次 → 浏览器把会话存下来 → 以后复用」的路子。

用法：
    # 第一次：打开浏览器，你手动登录，登录完按 Ctrl+C 结束，会话就存下来了
    python tools/fetch_official_docs.py --login

    # 以后每次同步：用存下来的会话抓清单里的页面
    python tools/fetch_official_docs.py --sync

    # 隔一段时间更新一次（比如每周）
    python tools/fetch_official_docs.py --sync --prune   # 顺便删掉已下线的页面

产出：
    官方文档/
      _清单.json        每个 URL 抓到了什么、什么时候抓的、正文的 hash
      千次展现成本.md    正文（纯文本，去掉了导航和广告）
      …

注意：
    · 会话保存在 _browser_profile/，里面有你的登录 Cookie，别传给别人
    · 抓取频率要克制，一次全量别超过 100 个页面，别开并发
    · 平台文档会改版，页面结构变了就抓不到正文，脚本会明确报出来，
      不会拿半截内容当真
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

PROFILE = os.path.join(ROOT, "_browser_profile")
OUT = os.path.join(ROOT, "官方文档")
LIST_FILE = os.path.join(OUT, "_清单.json")

# 要抓哪些页面。第一次先放几个试试，跑通再补。
DEFAULT_TARGETS = [
    {"name": "千次展现成本", "url": "https://support.oceanengine.com/support/?pageId=622&spaceId=491"},
    {"name": "巨量千川帮助中心", "url": "https://support.oceanengine.com/support/?spaceId=122"},
]


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def load_list():
    if os.path.exists(LIST_FILE):
        try:
            with open(LIST_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"targets": DEFAULT_TARGETS, "pages": {}}


def save_list(d):
    os.makedirs(OUT, exist_ok=True)
    tmp = LIST_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, LIST_FILE)


def text_of(page):
    """从页面里抠正文。先试几种常见的正文容器，都不行就取整个 body。"""
    for sel in ("article", "main", ".doc-content", ".article-content",
                ".markdown-body", ".content-wrap", "[class*=article]",
                "[class*=doc]"):
        try:
            el = page.query_selector(sel)
            if not el:
                continue
            t = el.inner_text().strip()
            if len(t) > 200:            # 太短的肯定是导航，不是正文
                return t
        except Exception:
            continue
    try:
        return page.inner_text("body").strip()
    except Exception:
        return ""


def clean(t):
    """去掉空行堆叠和多余空格。"""
    lines = [re.sub(r"[ \t]+", " ", ln).rstrip() for ln in t.splitlines()]
    out, blank = [], 0
    for ln in lines:
        if not ln:
            blank += 1
            if blank > 1:
                continue
        else:
            blank = 0
        out.append(ln)
    return "\n".join(out).strip()


def do_login():
    from playwright.sync_api import sync_playwright

    os.makedirs(PROFILE, exist_ok=True)
    print()
    say("打开浏览器。请手动登录，登录完关掉浏览器窗口（或按 Ctrl+C）", "▸")
    say(f"登录会话会存到 {PROFILE}", "▸")
    print()
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False,
            viewport={"width": 1400, "height": 900})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(DEFAULT_TARGETS[0]["url"], wait_until="domcontentloaded")
        try:
            input("  登录好了就按回车保存会话…")
        except (EOFError, KeyboardInterrupt):
            pass
        ctx.close()
    say("会话已保存", "✓")


def do_sync(prune):
    from playwright.sync_api import sync_playwright

    if not os.path.isdir(PROFILE):
        say("还没登录过。先跑：python tools/fetch_official_docs.py --login", "✗")
        return 1

    d = load_list()
    targets = d.get("targets") or []
    pages = d.get("pages") or {}
    os.makedirs(OUT, exist_ok=True)

    print()
    say(f"要抓 {len(targets)} 个页面", "▸")
    ok = fail = 0

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=True,
            viewport={"width": 1400, "height": 900})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        for i, t in enumerate(targets, 1):
            name, url = t["name"], t["url"]
            print()
            say(f"[{i}/{len(targets)}] {name}", "★")
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                time.sleep(3)          # 等 SPA 把正文渲染出来
                raw = text_of(page)
                body = clean(raw)

                if len(body) < 200:
                    say(f"抓到的正文只有 {len(body)} 字，多半是被拦了或者页面改版了", "✗")
                    pages[name] = {"url": url, "status": "empty",
                                   "at": time.strftime("%Y-%m-%d %H:%M")}
                    fail += 1
                    continue

                h = hashlib.sha1(body.encode("utf-8")).hexdigest()[:12]
                old = pages.get(name) or {}
                changed = old.get("hash") and old["hash"] != h

                with open(os.path.join(OUT, f"{name}.txt"), "w",
                          encoding="utf-8", newline="\n") as f:
                    f.write(body)

                pages[name] = {
                    "url": url, "status": "ok", "chars": len(body),
                    "hash": h, "changed": bool(changed),
                    "at": time.strftime("%Y-%m-%d %H:%M"),
                }
                say(f"{len(body)} 字" + ("，内容变过了" if changed else ""), "✓")
                ok += 1
            except Exception as e:
                say(f"失败：{type(e).__name__}: {str(e)[:120]}", "✗")
                pages[name] = {"url": url, "status": "error",
                               "err": str(e)[:200],
                               "at": time.strftime("%Y-%m-%d %H:%M")}
                fail += 1

        ctx.close()

    if prune:
        names = {t["name"] for t in targets}
        gone = [k for k in pages if k not in names]
        for k in gone:
            del pages[k]
            p = os.path.join(OUT, f"{k}.txt")
            if os.path.exists(p):
                os.remove(p)
        if gone:
            say(f"清掉 {len(gone)} 个已下线的页面", "▸")

    d["pages"] = pages
    save_list(d)

    print()
    say(f"抓到 {ok} 个，失败 {fail} 个", "★" if not fail else "!")
    say(f"存在 {OUT}", "▸")
    print()
    return 0 if not fail else 1


def main():
    ap = argparse.ArgumentParser(description="抓官方文档（需要人工登录一次）")
    ap.add_argument("--login", action="store_true", help="打开浏览器，人工登录")
    ap.add_argument("--sync", action="store_true", help="用已保存的会话抓文档")
    ap.add_argument("--prune", action="store_true", help="清掉清单里已删除的页面")
    args = ap.parse_args()

    if args.login:
        do_login()
        return 0
    if args.sync:
        return do_sync(args.prune)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
