#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把课程文本推到飞书云文档。

用法：
    # 从 data.json 里挑一集，生成文档内容看看（不写）
    python feishu_doc.py --ep 1 --dry

    # 推到你那篇 wiki 文档末尾
    python feishu_doc.py --ep 1

    # 每集新建一篇，挂在 wiki 根节点下面
    python feishu_doc.py --ep 1 --new-wiki

    # 推任意 markdown 文件
    python feishu_doc.py --md 笔记.md

密钥在 keys.env 里：FEISHU_APP_ID / FEISHU_APP_SECRET / FEISHU_WIKI_TOKEN

前置条件（在飞书那边点几下）：
    1. https://open.feishu.cn/app 建自建应用，拿 App ID / Secret
    2. 权限里加：docx:document（读写云文档）、wiki:wiki（知识库）
    3. 把这个应用加成知识库「璇玑学习」的成员，至少「可编辑」
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))

# 读 keys.env（密钥集中在那一个文件里，换机器拷一份就够）
try:
    sys.path.insert(0, HERE)
    import envfile
    envfile.load()
except Exception:
    pass

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BASE = "https://open.feishu.cn/open-apis"

# 飞书文档的块类型
B_TEXT = 2
B_H1, B_H2, B_H3 = 3, 4, 5
B_BULLET = 12
B_ORDERED = 13
B_CODE = 14
B_QUOTE = 15

HEAD_KEYS = {B_H1: "heading1", B_H2: "heading2", B_H3: "heading3"}
BODY_KEYS = {B_TEXT: "text", B_BULLET: "bullet", B_ORDERED: "ordered",
             B_CODE: "code", B_QUOTE: "quote"}


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def load_env():
    out = {}
    p = os.path.join(HERE, "keys.env")
    if not os.path.exists(p):
        return out
    with open(p, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


# ══════════════════════ 飞书接口 ══════════════════════

class Feishu:
    def __init__(self, app_id, app_secret):
        self.app_id = app_id
        self.app_secret = app_secret
        self.token = ""
        self.got_at = 0.0

    def _auth(self):
        # token 两小时有效，快过期就换新的
        if self.token and time.time() - self.got_at < 7000:
            return
        r = requests.post(f"{BASE}/auth/v3/tenant_access_token/internal",
                          json={"app_id": self.app_id,
                                "app_secret": self.app_secret}, timeout=20)
        j = r.json()
        if j.get("code") != 0:
            raise SystemExit(f"  拿 token 失败：{j.get('code')} {j.get('msg')}")
        self.token = j["tenant_access_token"]
        self.got_at = time.time()

    def call(self, method, path, **kw):
        self._auth()
        h = {"Authorization": "Bearer " + self.token}
        h.update(kw.pop("headers", {}))
        r = requests.request(method, BASE + path, headers=h, timeout=60, **kw)
        try:
            return r.json()
        except Exception:
            return {"code": -1, "msg": r.text[:300]}

    def wiki_node(self, token):
        j = self.call("GET", "/wiki/v2/spaces/get_node",
                      params={"token": token, "obj_type": "wiki"})
        if j.get("code") != 0:
            raise SystemExit(f"  解析 wiki 失败：{j.get('code')} {j.get('msg')}")
        return j["data"]["node"]

    def blocks(self, doc):
        items, token, pages = [], None, 0
        while True:
            p = {"page_size": 500}
            if token:
                p["page_token"] = token
            j = self.call("GET", f"/docx/v1/documents/{doc}/blocks", params=p)
            if j.get("code") != 0:
                raise SystemExit(f"  读文档失败：{j.get('code')} {j.get('msg')}")
            d = j.get("data") or {}
            items += d.get("items") or []
            token = d.get("page_token")
            pages += 1
            if not d.get("has_more") or pages > 200:
                break
        return items

    def append(self, doc, children, index=-1):
        """往文档里塞块。飞书一次最多 50 个，自动切。"""
        total = 0
        for i in range(0, len(children), 50):
            chunk = children[i:i + 50]
            j = self.call("POST",
                          f"/docx/v1/documents/{doc}/blocks/{doc}/children",
                          params={"document_revision_id": -1},
                          json={"children": chunk, "index": index})
            if j.get("code") != 0:
                raise SystemExit(f"  写入失败：{j.get('code')} {j.get('msg')}")
            total += len(chunk)
            print(f"\r    写进去 {total}/{len(children)} 块", end="", flush=True)
        print()
        return total

    # 块类型 -> 改内容时用的字段名
    PATCH_KEY = {2: "update_text_elements", 3: "update_heading1_elements",
                 4: "update_heading2_elements", 5: "update_heading3_elements",
                 12: "update_bullet_elements", 13: "update_ordered_elements",
                 14: "update_code_elements", 15: "update_quote_elements"}

    def _patch_elements(self, doc, block, elements):
        key = self.PATCH_KEY.get(block.get("block_type"))
        if not key:
            return False
        j = self.call("PATCH",
                      f"/docx/v1/documents/{doc}/blocks/{block['block_id']}",
                      params={"document_revision_id": -1},
                      json={key: {"elements": elements}})
        return j.get("code") == 0

    # 各种块里放文字的字段名
    TEXT_KEYS = ("text", "heading1", "heading2", "heading3", "heading4",
                 "heading5", "bullet", "ordered", "code", "quote")

    @classmethod
    def block_text(cls, b):
        """从块里把纯文字抠出来。"""
        for k in cls.TEXT_KEYS:
            v = b.get(k)
            if isinstance(v, dict):
                els = v.get("elements") or []
                return "".join((e.get("text_run") or {}).get("content", "")
                               for e in els)
        return ""

    # 能把文字原样重建的块类型
    CLONE_KEYS = {2: "text", 3: "heading1", 4: "heading2", 5: "heading3",
                  12: "bullet", 13: "ordered", 14: "code", 15: "quote"}

    def clone_block(self, b):
        """把一块转成可以重新创建的规格。不认识的类型返回 None。"""
        bt = b.get("block_type")
        key = self.CLONE_KEYS.get(bt)
        if not key:
            return None
        return text_block(self.block_text(b), bt)

    def replace_body(self, doc, blocks):
        """把正文换成 blocks，但保留文档里的「我的补充」区。

        做法：先把「我的补充」及之后的块取出来，正文全删、重写，
        再把取出来的块追加到末尾。这样不依赖按位置插入 ——
        飞书对 index 校验很严，实测 index=1 会报 1770001。

        返回 (删了几个, 保住了几个)。
        """
        items = self.blocks(doc)
        page = next((b for b in items if b.get("block_type") == 1), None)
        kids = (page or {}).get("children") or []
        by_id = {b["block_id"]: b for b in items}

        # ① 找「我的补充」，它和它后面的都算学员自己的
        marker_at = None
        for i, k in enumerate(kids):
            if "我的补充" in self.block_text(by_id.get(k, {})):
                marker_at = i
                break

        # 新建的文档子块是 0 个。直接写正文的话，我们的第一个标题会成为
        # 文档的第一块 —— 而飞书的标题块改不了也删不掉，以后永远脏着。
        # 所以先塞一个零宽占位，正文从第二块开始。
        if not kids:
            self.append(doc, [text_block("\u200b")])
            items = self.blocks(doc)
            page = next((b for b in items if b.get("block_type") == 1), None)
            kids = (page or {}).get("children") or []
            by_id = {b["block_id"]: b for b in items}

        kept = []
        if marker_at is not None:
            for k in kids[marker_at:]:
                c = self.clone_block(by_id.get(k, {}))
                if c:
                    kept.append(c)

        # ② 正文全删（留第一个块做锚点）
        removed = 0
        if len(kids) > 1:
            j = self.call(
                "DELETE",
                f"/docx/v1/documents/{doc}/blocks/{doc}/children/batch_delete",
                params={"document_revision_id": -1},
                json={"start_index": 1, "end_index": len(kids)})
            if j.get("code") != 0:
                raise SystemExit(f"  清空失败：{j.get('code')} {j.get('msg')}")
            removed = len(kids) - 1

        # ③ 第一个块放一个零宽字符当占位。
        #    飞书的两条限制逼出来的写法：
        #      · 不允许把文档删空，最后一个块删不掉
        #      · 标题块（heading）根本改不了，PATCH 一律 1770001
        #    所以第一个块永远只当占位，正文从第二块开始，重建时它不用动。
        #    用零宽空格而不是空字符串，是防止飞书把空段落自动清掉。
        if kids:
            first = by_id.get(kids[0]) or {}
            if first.get("block_type") == 2:
                self._patch_elements(
                    doc, first, [{"text_run": {"content": "\u200b"}}])
        self.append(doc, blocks)

        # ④ 补充区放回最后；没有就建一个
        if kept:
            self.append(doc, kept)
        else:
            self.append(doc, [
                text_block("✍️ 我的补充", B_H2),
                text_block("上面这些是程序生成的，重建时会覆盖；"
                           "这一行以下随便写，程序永远不动。"),
            ])
        return removed, len(kept)

    def clear(self, doc):
        """兼容老调用：把正文清空到一个空段落。"""
        n, _ = self.replace_body(doc, [text_block("")])
        return n

    # ── 登记表：一集一篇，记住写过的，下次更新同一篇而不是新建 ──
    def ensure_doc(self, key, title, space_id, parent_token):
        reg = load_registry()
        hit = reg.get(key)
        if hit and hit.get("doc"):
            return hit["doc"], hit.get("node", ""), False
        doc, node = self.create_wiki_doc(space_id, parent_token, title)
        reg[key] = {"doc": doc, "node": node, "title": title,
                    "at": time.strftime("%Y-%m-%d %H:%M")}
        save_registry(reg)
        return doc, node, True

    def rename_node(self, space_id, node_token, title):
        """改 wiki 页面的标题。ensure_doc 只会建不会改，改名字得单独叫这个。"""
        if not node_token:
            return False
        j = self.call(
            "POST",
            f"/wiki/v2/spaces/{space_id}/nodes/{node_token}/update_title",
            json={"title": str(title)[:200]})
        return j.get("code") == 0

    def create_wiki_doc(self, space_id, parent_token, title):
        j = self.call("POST", f"/wiki/v2/spaces/{space_id}/nodes",
                      json={"obj_type": "docx", "node_type": "origin",
                            "title": title,
                            "parent_node_token": parent_token})
        if j.get("code") != 0:
            raise SystemExit(
                f"  新建 wiki 页面失败：{j.get('code')} {j.get('msg')}\n"
                f"    多半是缺 wiki:wiki 写权限，或者应用不是这个知识库的管理员")
        node = j["data"]["node"]
        return node["obj_token"], node["node_token"]


# ══════════════════════ 登记表（一集一篇，别重复建） ══════════════════════

REGISTRY = os.path.join(HERE, "_飞书文档.json")


def load_registry():
    if not os.path.exists(REGISTRY):
        return {}
    try:
        with open(REGISTRY, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_registry(reg):
    tmp = REGISTRY + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REGISTRY)


# ══════════════════════ markdown → 块 ══════════════════════

def text_block(s, kind=B_TEXT):
    key = HEAD_KEYS.get(kind) or BODY_KEYS.get(kind) or "text"
    return {"block_type": kind, key: {
        "elements": [{"text_run": {"content": s}}] if s else [],
        "style": {}}}


def clean_inline(s):
    """飞书块里没有 markdown，把 **粗体** `代码` 之类的记号去掉，只留文字。"""
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"\1", s)
    s = re.sub(r"`(.+?)`", r"\1", s)
    s = re.sub(r"\[(.+?)\]\((.+?)\)", r"\1", s)
    return s


def md_to_blocks(md):
    """把 markdown 拆成飞书块。够用就行，不做完整解析。"""
    out = []
    in_code = False
    code_buf = []
    for raw in md.splitlines():
        line = raw.rstrip()

        if line.strip().startswith("```"):
            if in_code:
                out.append(text_block("\n".join(code_buf), B_CODE))
                code_buf = []
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_buf.append(line)
            continue

        if not line.strip():
            continue
        if re.fullmatch(r"-{3,}|\*{3,}", line.strip()):
            continue

        m = re.match(r"^(#{1,3})\s+(.*)$", line)
        if m:
            lvl = len(m.group(1))
            out.append(text_block(clean_inline(m.group(2)),
                                  {1: B_H1, 2: B_H2, 3: B_H3}[lvl]))
            continue

        m = re.match(r"^\s*[-*+]\s+(.*)$", line)
        if m:
            out.append(text_block(clean_inline(m.group(1)), B_BULLET))
            continue

        m = re.match(r"^\s*\d+[.)]\s+(.*)$", line)
        if m:
            out.append(text_block(clean_inline(m.group(1)), B_ORDERED))
            continue

        m = re.match(r"^\s*>\s?(.*)$", line)
        if m:
            out.append(text_block(clean_inline(m.group(1)), B_QUOTE))
            continue

        out.append(text_block(clean_inline(line), B_TEXT))

    if code_buf:
        out.append(text_block("\n".join(code_buf), B_CODE))
    return out


# ══════════════════════ 从 data.json 生成 markdown ══════════════════════

def ts(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def ts_of(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def episode_markdown(ep, course=""):
    ai = ep.get("ai") or {}
    L = []
    raw_title = str(ep.get("title") or "").strip()
    # data.json 里的 title 常常已经带了「第01集 · 」，别叠成两层
    head = raw_title if re.match(r"^第\s*\d+\s*集", raw_title) \
        else f"第{ep.get('id')}集 · {raw_title}"
    L.append(f"# {head}")
    L.append("")
    meta = []
    if course:
        meta.append(f"课程：{course}")
    if ep.get("chapter"):
        meta.append(f"章节：{ep['chapter']}")
    dur = ep.get("duration") or 0
    if dur:
        meta.append(f"时长：{ts(dur)}")
    cues = ep.get("cues") or []
    if cues:
        meta.append(f"字幕：{len(cues)} 句")
    if meta:
        L.append("> " + "　|　".join(meta))
        L.append("")

    if ai.get("oneLine"):
        L.append("## 一句话总结")
        L.append(ai["oneLine"])
        L.append("")

    if ai.get("keywords"):
        L.append("## 关键词")
        L.append("、".join(ai["keywords"]))
        L.append("")

    for sec in ai.get("sections") or []:
        L.append(f"## {sec.get('title', '')}")
        for p in sec.get("points") or []:
            if isinstance(p, dict):
                ts = ts_of(p.get("t", 0))
                L.append(f"- [{ts}] {p.get('text', '')}")
            else:
                L.append(f"- {p}")
        L.append("")

    if ai.get("questions"):
        L.append("## 问答卡片")
        for i, q in enumerate(ai["questions"], 1):
            qs = q.get("q") or q.get("question") or ""
            ans = q.get("a") or q.get("answer") or ""
            L.append(f"{i}. {qs}")
            if ans:
                L.append(f"   {ans}")
        L.append("")

    if ai.get("pitfalls"):
        L.append("## 容易踩的坑")
        for p in ai["pitfalls"]:
            L.append(f"- {p if isinstance(p, str) else p.get('text', '')}")
        L.append("")

    if cues:
        L.append("## 字幕全文")
        L.append("")
        for c in cues:
            L.append(f"- [{ts(c.get('s'))}] {c.get('text', '')}")
        L.append("")

    return "\n".join(L)


# ══════════════════════ 主流程 ══════════════════════

def main():
    ap = argparse.ArgumentParser(description="把课程文本推到飞书云文档")
    ap.add_argument("--md", help="要推的 markdown 文件")
    ap.add_argument("--ep", help="从 data.json 里挑一集（集号或标题片段）")
    ap.add_argument("--data", default=os.path.join(HERE, "data.json"))
    ap.add_argument("--doc", help="目标文档 token（默认用 keys.env 里那篇 wiki）")
    ap.add_argument("--new-wiki", action="store_true",
                    help="新建一篇 wiki 页面来装，不写进原来那篇")
    ap.add_argument("--title", help="新建页面时的标题")
    ap.add_argument("--key", help="登记表的键（默认用标题）。同键只建一篇")
    ap.add_argument("--replace", action="store_true",
                    help="先把目标文档清空再写（小心，不可撤销）")
    ap.add_argument("--dry", action="store_true", help="只生成本地 md，不推")
    ap.add_argument("--save-md", help="顺便把生成的 markdown 存到这个路径")
    args = ap.parse_args()

    # ① 内容从哪来
    if args.md:
        with open(args.md, encoding="utf-8") as f:
            md = f.read()
        default_title = os.path.splitext(os.path.basename(args.md))[0]
    elif args.ep:
        if not os.path.exists(args.data):
            say(f"没有 {args.data}", "✗")
            return 1
        with open(args.data, encoding="utf-8") as f:
            data = json.load(f)
        eps = data.get("episodes") or []
        hit = None
        for e in eps:
            if str(e.get("id")) == str(args.ep) or str(args.ep) in str(e.get("title", "")):
                hit = e
                break
        if not hit:
            say(f"data.json 里没有第 {args.ep} 集", "✗")
            say("有的集：" + "、".join(f"{e.get('id')} {e.get('title')}" for e in eps), "▸")
            return 1
        md = episode_markdown(hit, data.get("course", ""))
        default_title = f"第{hit.get('id')}集 {hit.get('title', '')}"
        say(f"生成内容：{default_title}", "▸")
    else:
        ap.error("要么 --md，要么 --ep")

    if args.save_md:
        with open(args.save_md, "w", encoding="utf-8", newline="\n") as f:
            f.write(md)
        say(f"markdown 存到 {args.save_md}", "✓")

    blocks = md_to_blocks(md)
    say(f"转成 {len(blocks)} 个飞书块", "▸")

    if args.dry:
        print()
        print(md[:1200])
        print("  …" if len(md) > 1200 else "")
        print()
        say("--dry：只生成，没往飞书推", "★")
        return 0

    # ② 连飞书
    env = load_env()
    app_id = env.get("FEISHU_APP_ID", "")
    app_secret = env.get("FEISHU_APP_SECRET", "")
    if not app_id or not app_secret:
        say("keys.env 里没有 FEISHU_APP_ID / FEISHU_APP_SECRET", "✗")
        return 1

    fs = Feishu(app_id, app_secret)

    # ③ 决定写到哪
    if args.new_wiki:
        node = fs.wiki_node(env.get("FEISHU_WIKI_TOKEN", ""))
        title = args.title or default_title
        key = args.key or title
        doc, node_token, created = fs.ensure_doc(
            key, title, node["space_id"], node["node_token"])
        if created:
            say(f"新建 wiki 页面：{title}", "✓")
        else:
            say(f"这篇以前建过，更新它：{title}", "▸")
        say(f"  {env.get('FEISHU_DOMAIN', '')}/wiki/{node_token}", "▸")
        # 重建内容：先清空再写，免得重复叠加
        n = fs.clear(doc)
        if n:
            say(f"清掉旧的 {n} 个块", "▸")
    else:
        target = args.doc or env.get("FEISHU_DOC_TOKEN", "")
        if not target:
            node = fs.wiki_node(env.get("FEISHU_WIKI_TOKEN", ""))
            target = node["obj_token"]
        doc = target
        info = fs.call("GET", f"/docx/v1/documents/{doc}")
        title = ((info.get("data") or {}).get("document") or {}).get("title", "")
        say(f"目标文档：{title}", "▸")

        if args.replace:
            n = fs.clear(doc)
            say(f"清空了 {n} 个块", "✓")

    # ④ 写
    say(f"往 {doc} 写 {len(blocks)} 个块", "▸")
    n = fs.append(doc, blocks)
    say(f"写完了，{n} 个块", "✓")
    print()
    say(f"去看看：{env.get('FEISHU_DOMAIN', '')}/wiki/"
        f"{env.get('FEISHU_WIKI_TOKEN', '')}", "★")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
