#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给新手生成一份术语表：词 + 通俗解释 + 官方口径 + 在课里怎么用。

为什么离线生成：
    网页是纯静态的，没有后端。把 DeepSeek 的 key 放前端等于送人。
    所以一次性把 40 集里出现的专业词都查好，存成 glossary.json，
    前端只查表 —— 零延迟、零费用、不需要服务器。

用法：
    python build_glossary.py              # 全量生成
    python build_glossary.py --limit 10   # 先试 10 个
    python build_glossary.py --add "新词"  # 补一个
    python build_glossary.py --missing    # 看课里还有哪些词没收录

产出：
    glossary.json   前端加载这个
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

import build as B  # noqa: E402

OUT = os.path.join(HERE, "glossary.json")

# ── 种子词表：这门课一定会出现的 ──
# 分组只是为了好维护，生成时一起去重
SEEDS = {
    "平台与产品": [
        "千川", "巨量千川", "全域推广", "小店随心推", "巨量引擎",
        "抖音电商罗盘", "罗盘", "抖店", "自然流", "付费流量", "推荐流量",
        "搜索流量", "商城流量", "视频号", "直播间广场",
    ],
    "核心指标": [
        "千次", "千次展现成本", "eCPM", "ECPM", "ROI", "ROAS", "GPM",
        "曝光", "曝光进入率", "进入率", "停留", "平均停留时长",
        "点击率", "CTR", "转化率", "CVR", "成交密度", "UV价值",
        "订单量", "GMV", "客单价", "观看数", "在线人数", "流失率",
        "瞬间流失率", "流速", "推荐成交占比",
    ],
    "投放操作": [
        "出价", "预算", "计划", "账户", "跑量", "跑飞", "跑不动",
        "起号", "冷启动", "模型", "学习期", "标签", "人群标签",
        "人群包", "定向", "交集", "并集", "追投", "放量", "控成本",
        "拉新", "收割", "破层级", "层级", "黄线",
    ],
    "人群资产": [
        "A1", "A2", "A3", "A4", "A5", "5A人群", "人群资产",
        "福利人群", "性价比人群", "品质人群", "高潜人群",
    ],
    "直播话术": [
        "话术", "拉流", "洗流", "洗人群", "转化话术", "逼单", "人性逼单",
        "憋单", "封单", "卡库存", "上车", "上车话术", "点对点",
        "7-3", "5-5", "3-7", "钩子", "软钩子", "重钩子", "前三秒",
        "羊群效应", "福利", "保障话术", "待支付", "货损", "承接",
    ],
}


def llm_cfg():
    return {
        "key": os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY", ""),
        "base": os.environ.get("LLM_BASE_URL", "https://api.deepseek.com"),
        "model": os.environ.get("LLM_MODEL", "deepseek-chat"),
        "timeout": 300,
    }


SYS = (
    "你在给完全不懂抖音电商投放的新人写名词解释。"
    "说人话，别用行话解释行话。"
    "输出必须是纯 JSON，不要解释、不要 markdown 围栏。"
)

PROMPT = """下面是一批抖音千川投放 / 直播带货的专业名词。请为每个词写解释。

输出 JSON 数组，每个元素：

{{
  "term": "词本身，原样",
  "aliases": ["别的叫法", "简称"],
  "level": "基础 | 进阶",
  "short": "一句话说清是什么，20 字以内，大白话",
  "detail": "40~80 字展开说：怎么算的、看它有什么用、高低意味着什么",
  "official": "如果有官方定义就写公式或官方口径，没有就留空字符串",
  "inCourse": "这门课里一般怎么用这个词，20 字以内"
}}

规矩：
1. 说人话。比如「千次」不要写成「每千次展现成本指标」，
   要写成「广告被 1000 个人看到，要花多少钱」。
2. 有公式就把公式写出来（比如 eCPM = 花费 ÷ 展现 × 1000）。
3. official 只填你确实知道的官方口径，不确定就留空，**不要编**。
4. level 按新人理解难度分：一听就懂=基础，要先懂别的才懂=进阶。
5. 只输出 JSON 数组。

名词列表：
{terms}
"""


def load_glossary():
    if os.path.exists(OUT):
        try:
            with io.open(OUT, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {"terms": d}
        except Exception:
            pass
    return {"terms": []}


def save_glossary(g):
    tmp = OUT + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(g, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)


def collect_terms(data_path):
    """种子词 + data.json 里的 keywords，去重。"""
    want = []
    seen = set()

    for group in SEEDS.values():
        for t in group:
            k = t.lower()
            if k not in seen:
                seen.add(k)
                want.append(t)

    try:
        with io.open(data_path, encoding="utf-8") as f:
            d = json.load(f)
        # 关键词里混着识别错的词（「麻比」「AAA加B」这种），
        # 只留字幕里真的出现过 3 次以上的，噪音能滤掉大半
        full = "".join(c.get("text", "") for e in d.get("episodes") or []
                       for c in (e.get("cues") or []))
        for e in d.get("episodes") or []:
            for k in ((e.get("ai") or {}).get("keywords") or []):
                k = str(k).strip()
                if not k or k.lower() in seen:
                    continue
                if len(k) < 2:
                    continue
                if full.count(k) < 3:
                    continue
                seen.add(k.lower())
                want.append(k)
    except Exception:
        pass
    return want


def _parse_json_any(raw):
    """模型可能返回数组也可能返回对象，两种都认。

    B.extract_json 只找 {...}，遇到 [...] 会截错。所以这里单独兜一层。
    """
    t = (raw or "").strip()
    # 去掉 markdown 围栏
    t = re.sub(r"^\s*```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```\s*$", "", t).strip()
    for opener, closer in (("[", "]"), ("{", "}")):
        i, j = t.find(opener), t.rfind(closer)
        if i >= 0 and j > i:
            try:
                return json.loads(t[i:j + 1])
            except Exception:
                continue
    return B.extract_json(t)


def gen_batch(terms, cfg):
    body = PROMPT.format(terms="\n".join(f"- {t}" for t in terms))
    raw = B.llm_chat(SYS, body, cfg)
    j = _parse_json_any(raw)
    items = j if isinstance(j, list) else (j.get("terms") or [])
    out = []
    for x in items:
        if not isinstance(x, dict):
            continue
        t = str(x.get("term") or "").strip()
        if not t:
            continue
        out.append({
            "term": t,
            "aliases": [str(a).strip() for a in (x.get("aliases") or []) if str(a).strip()],
            "level": "进阶" if str(x.get("level")) == "进阶" else "基础",
            "short": str(x.get("short") or "").strip(),
            "detail": str(x.get("detail") or "").strip(),
            "official": str(x.get("official") or "").strip(),
            "inCourse": str(x.get("inCourse") or "").strip(),
        })
    return out


def main():
    ap = argparse.ArgumentParser(description="生成术语表")
    ap.add_argument("--data", default=os.path.join(HERE, "data.json"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--batch", type=int, default=10, help="每次问几个词")
    ap.add_argument("--add", default="", help="补一个词")
    ap.add_argument("--redo", action="store_true", help="已有的也重做")
    ap.add_argument("--missing", action="store_true", help="只报告缺哪些词")
    args = ap.parse_args()

    g = load_glossary()
    have = {x["term"].lower() for x in g["terms"]}
    for x in g["terms"]:
        for a in x.get("aliases") or []:
            have.add(a.lower())

    want = collect_terms(args.data)
    if args.add:
        want = [args.add.strip()]

    todo = [t for t in want if args.redo or t.lower() not in have]
    if args.limit:
        todo = todo[:args.limit]

    print()
    print("  " + "═" * 60)
    print("  术语表")
    print("  " + "═" * 60)
    say = lambda m, tg="·": print(f"  {tg} {m}", flush=True)
    say(f"已有 {len(g['terms'])} 个词")
    say(f"这次要做 {len(todo)} 个")

    if args.missing:
        print()
        for t in todo:
            print(f"    {t}")
        print()
        return 0

    if not todo:
        say("都做完了")
        print()
        return 0

    cfg = llm_cfg()
    t0 = time.time()
    ok = fail = 0
    for i in range(0, len(todo), args.batch):
        chunk = todo[i:i + args.batch]
        try:
            items = gen_batch(chunk, cfg)
        except Exception as e:
            say(f"[{i // args.batch + 1}] 失败：{str(e)[:80]}", "✗")
            fail += len(chunk)
            continue
        # 用原始词名对齐（模型可能改了大小写）
        merged = []
        for x in items:
            merged.append(x)
            ok += 1
        g["terms"] += merged
        # 去掉重复
        seen2, uniq = set(), []
        for x in g["terms"]:
            k = x["term"].lower()
            if k in seen2:
                continue
            seen2.add(k)
            uniq.append(x)
        g["terms"] = uniq
        save_glossary(g)
        say(f"[{i // args.batch + 1}/{(len(todo) + args.batch - 1) // args.batch}] "
            f"{len(chunk)} 个 → 现在共 {len(g['terms'])} 个")

    say(f"完成：成功 {ok}，失败 {fail}，用时 {time.time()-t0:.0f} 秒", "★")
    say(f"存到 {os.path.basename(OUT)}", "▸")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
