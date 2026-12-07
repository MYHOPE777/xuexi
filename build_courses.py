#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把多门课一起打成网站。

为什么要有这个：
    一门课一份 data.json，各自放在 courses/<课程id>/ 下。
    以前只有一份 data.json，导新课就把老课覆盖了 —— 就是这么混的。

产出：

    dist/
      index.html        ← 课程选择页
      report.html       ← 学情报表（跨课程）
      weike/            ← 微客千川，完整一个站点
        index.html data.json assets/ ...
      sds/              ← 千川扫地僧，完整一个站点
        index.html data.json assets/ ...

用法：
    python build_courses.py            # 全部重新打
    python build_courses.py weike      # 只打一门
    python build_courses.py --list     # 看有哪些课
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

COURSES = os.path.join(HERE, "courses")
DIST = os.path.join(HERE, "dist")

# 把 keys.env 读进环境变量 —— 这样 --password env:SITE_PASSWORD 不依赖外面 shell 先设好
try:
    import envfile
    envfile.load()
except Exception:
    pass


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def scan():
    """扫 courses/ 下所有课程，读它们的 data.json 拿基本信息。"""
    if not os.path.isdir(COURSES):
        return []
    out = []
    for cid in sorted(os.listdir(COURSES)):
        d = os.path.join(COURSES, cid)
        dp = os.path.join(d, "data.json")
        if not os.path.isfile(dp):
            continue
        try:
            with io.open(dp, encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            say(f"{cid}/data.json 读不了：{e}", "!")
            continue
        eps = data.get("episodes") or []
        meta = {}
        mp = os.path.join(d, "course.json")
        if os.path.exists(mp):
            try:
                with io.open(mp, encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                pass
        # 章节列表，选择页上显示
        chapters, seen = [], set()
        for e in eps:
            c = str(e.get("chapter") or "")
            if c and c not in seen:
                seen.add(c)
                chapters.append(c)
        out.append({
            "id": cid,
            "name": meta.get("name") or data.get("course") or cid,
            "teacher": meta.get("teacher") or "",
            "desc": meta.get("desc") or "",
            "count": len(eps),
            "chapters": chapters,
        })
    return out


def ensure_glossary(cid):
    """每门课都放一份术语表。没有就从公共的复制。"""
    d = os.path.join(COURSES, cid)
    own = os.path.join(d, "glossary.json")
    if os.path.exists(own):
        return
    pub = os.path.join(HERE, "glossary.json")
    if os.path.exists(pub):
        shutil.copy2(pub, own)


CHOOSER = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>璇玑学习</title>
<meta name="theme-color" content="#0b0f16">
<style>
:root{--bg:#0b0f16;--bg2:#111823;--bg3:#161f2e;--line:#1f2a3a;
  --fg:#e6edf3;--dim:#8b98ab;--blue:#8ab4ff;--amber:#ffc45c}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
  font-family:system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
  -webkit-font-smoothing:antialiased;padding:0 0 48px}
.wrap{max-width:820px;margin:0 auto;padding:0 18px}
header{padding:44px 0 26px}
h1{margin:0 0 8px;font-size:25px;font-weight:680;letter-spacing:-.3px}
.sub{font-size:13px;color:var(--dim)}
a.card{display:block;text-decoration:none;color:inherit;
  background:var(--bg2);border:1px solid var(--line);border-radius:14px;
  padding:20px 22px;margin-bottom:13px;transition:.16s;
  position:relative;overflow:hidden}
a.card:hover{border-color:#33415c;background:var(--bg3);transform:translateY(-1px)}
a.card:active{transform:translateY(0)}
.card .top{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
.card .name{font-size:17px;font-weight:650}
.card .who{font-size:12px;color:var(--amber);
  background:#2e2616;border-radius:20px;padding:2px 9px}
.card .cnt{margin-left:auto;font-size:12px;color:var(--dim);
  font-variant-numeric:tabular-nums}
.card .desc{font-size:12.5px;color:var(--dim);margin-top:8px;line-height:1.7}
.card .ch{margin-top:11px;display:flex;flex-wrap:wrap;gap:6px}
.card .ch span{font-size:11px;color:#96a3b8;background:var(--bg3);
  border-radius:5px;padding:2px 8px}
footer{margin-top:34px;padding-top:18px;border-top:1px solid var(--line);
  font-size:12px;color:var(--dim);display:flex;gap:18px;flex-wrap:wrap}
footer a{color:var(--blue);text-decoration:none}
footer a:hover{text-decoration:underline}
@media(max-width:520px){
  header{padding:30px 0 20px}
  h1{font-size:21px}
  a.card{padding:16px 17px}
  .card .cnt{margin-left:0;width:100%}
}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>璇玑学习</h1>
    <div class="sub">__TOTAL__ · 选一门进去</div>
  </header>
  <div id="list">__CARDS__</div>
  <footer>
    <a href="report.html">学情报表</a>
    <span style="color:#4a5568">复习卡片在各门课里，进去就有</span>
  </footer>
</div>
</body>
</html>
"""

CARD = """  <a class="card" href="__ID__/">
    <div class="top">
      <span class="name">__NAME__</span>
      __WHO__
      <span class="cnt">__COUNT__ 集</span>
    </div>
    __DESC__
    __CH__
  </a>"""


def write_chooser(courses, root=None):
    """根目录放一个选择页。"""
    root = root or DIST
    cards, total = [], 0
    for c in courses:
        total += c["count"]
        who = (f'<span class="who">{c["teacher"]}</span>'
               if c["teacher"] else "")
        desc = (f'<div class="desc">{c["desc"]}</div>'
                if c["desc"] else "")
        chs = c["chapters"][:6]
        ch = ('<div class="ch">'
              + "".join(f"<span>{x[:16]}</span>" for x in chs)
              + ('<span>…</span>' if len(c["chapters"]) > 6 else "")
              + "</div>") if chs and len(c["chapters"]) > 1 else ""
        cards.append(
            CARD.replace("__ID__", c["id"])
                .replace("__NAME__", c["name"])
                .replace("__WHO__", who)
                .replace("__COUNT__", str(c["count"]))
                .replace("__DESC__", desc)
                .replace("__CH__", ch))

    html = (CHOOSER
            .replace("__TOTAL__", f"{len(courses)} 门课，共 {total} 集")
            .replace("__CARDS__", "\n".join(cards)))
    p = os.path.join(root, "index.html")
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    shutil.copy2(p, os.path.join(root, "index"))
    return p


def copy_materials(cid, root=None):
    """把处理好的课件图片搬到站点目录里。

    build_materials.py 产出在 courses/<id>/materials/，
    package.py 只认固定的 SHELL_FILES，所以这里单独搬一次。
    """
    root = root or DIST
    src = os.path.join(COURSES, cid, "materials")
    if not os.path.isdir(src):
        return 0
    dst = os.path.join(root, cid, "materials")
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    n = sum(len(fs) for _r, _d, fs in os.walk(dst))
    return n


def _src_of(p):
    """data.json 里的地址可能写成 E:/xx/yy.mp4（正斜杠），转成本机路径。"""
    s = str(p or "").strip()
    if not s:
        return ""
    if len(s) > 1 and s[1] == ":":
        return s.replace("/", os.sep)
    return ""


def link_media_files(cid, out_dir, copy=False):
    """把视频 / 音频真的放进 <课>/media/ —— 给 NAS 用。

    同一块盘上用硬链接：一个字节都不多占，建完就能整套拷走。
    跨盘或者硬链接不支持时才真复制（copy=True 才允许，几十 GB 得等）。
    """
    dp = os.path.join(COURSES, cid, "data.json")
    with io.open(dp, encoding="utf-8") as f:
        data = json.load(f)
    audio_only = bool(data.get("audioOnly"))
    media_dir = os.path.join(out_dir, "media")
    os.makedirs(media_dir, exist_ok=True)

    linked = copied = missing = 0
    total_bytes = 0
    for e in data.get("episodes", []):
        cand = []
        if not audio_only:
            cand.append(e.get("videoWeb") or e.get("video"))
        a = e.get("audioWeb")
        if a:
            cand.append(a)
        for raw in cand:
            src = _src_of(raw)
            if not src:
                continue
            name = os.path.basename(src)
            if not name or not os.path.isfile(src):
                missing += 1
                continue
            dst = os.path.join(media_dir, name)
            if os.path.exists(dst):
                continue
            try:
                os.link(src, dst)
                linked += 1
            except OSError:
                if not copy:
                    missing += 1
                    continue
                shutil.copy2(src, dst)
                copied += 1
            total_bytes += os.path.getsize(src)

    if linked:
        say(f"硬链接 {linked} 个媒体文件（不占额外空间）", "✓")
    if copied:
        say(f"真复制 {copied} 个媒体文件，{total_bytes/1024**3:.1f} GB", "✓")
    if missing:
        say(f"{missing} 个找不到（源文件不在了，或跨盘不能硬链接）", "!")
    return linked + copied


def build_one(c, root=None, media=None, password="", hls=None):
    """打一门课到 <root>/<id>/"""
    root = root or DIST
    out = os.path.join(root, c["id"])
    where = "NAS 版" if media else "网站"
    say(f"打包 {c['name']}（{c['count']} 集）→ {where} {out}", "▸")
    cmd = [sys.executable, "-u", os.path.join(HERE, "package.py"),
           "--data", os.path.join("courses", c["id"], "data.json"),
           "--out", out]
    if media:
        cmd += ["--media", media]
    if password:
        cmd += ["--password", password]
    if hls:
        cmd += ["--hls", hls]
    r = subprocess.run(cmd, cwd=HERE)
    if r.returncode == 0:
        n = copy_materials(c["id"], root)
        if n:
            say(f"课件 {n} 个文件也搬过去了", "▸")
    return r.returncode == 0


def main():
    ap = argparse.ArgumentParser(description="打包多门课程")
    ap.add_argument("only", nargs="*", help="只打这几门（默认全部）")
    ap.add_argument("--list", action="store_true", help="列出有哪些课")
    ap.add_argument("--nas", default="",
                    help="另外打一份 NAS / 自建服务器用的到指定目录："
                         "视频填站内相对地址，并把媒体文件链接进 <课>/media/")
    ap.add_argument("--copy-media", action="store_true",
                    help="配合 --nas：跨盘不能硬链接时，改成真复制（几十 GB，慢）")
    ap.add_argument("--media-url", default="",
                    help="视频/音频放云上时填站点地址，例如 https://xuexi.bzfeicui.com"
                         " —— 会把每集地址改成 <这个>/media/<课程>/文件名")
    ap.add_argument("--password", default="",
                    help="把课程数据整块加密（写 data.enc，不再生成明文 data.json）。"
                         "填密码，或者写 env:变量名 从 keys.env 取")
    ap.add_argument("--hls-url", default="",
                    help="HLS 切片放在哪，例如 https://xuexi.bzfeicui.com/media/weike-hls"
                         " —— 填了每集就多一个播放清单，播放器优先用它（能看不能存）")
    args = ap.parse_args()

    pw = args.password
    if pw.startswith("env:"):
        import os
        pw = os.environ.get(pw[4:], "")

    courses = scan()
    if not courses:
        sys.exit("  courses/ 下没有课程。先建 courses/<id>/data.json")

    if args.list:
        print()
        for c in courses:
            print(f"  {c['id']:<10} {c['name']:<26} {c['count']:>3} 集  "
                  f"{len(c['chapters'])} 个章节")
        print()
        return 0

    todo = [c for c in courses if not args.only or c["id"] in args.only]
    if not todo:
        sys.exit(f"  没有匹配的课程：{args.only}")

    print()
    print("  " + "═" * 60)
    print("  多课程打包")
    print("  " + "═" * 60)
    for c in courses:
        say(f"{c['id']:<10} {c['name']}  {c['count']} 集")
    print()

    os.makedirs(DIST, exist_ok=True)
    # 只打指定的课时，别把别的课的目录删了
    ok = True
    base = args.media_url.rstrip("/")
    hls_base = args.hls_url.rstrip("/")
    for c in todo:
        ensure_glossary(c["id"])
        prefix = f"{base}/media/{c['id']}" if base else None
        hls_prefix = f"{hls_base}/{c['id']}-hls" if hls_base else None
        if not build_one(c, media=prefix, password=pw, hls=hls_prefix):
            ok = False

    # 根目录只放选择页和报表。以前单课程时代留下的
    # data.json / review.html / assets/ 会是旧的，清掉免得混淆。
    for junk in ("data.json", "review.html", "sw.js",
                 "manifest.webmanifest", "gate.json", "glossary.json",
                 "README.txt", "data.enc", "data.demo.json"):
        fp = os.path.join(DIST, junk)
        if os.path.exists(fp):
            os.remove(fp)
            say(f"清掉根目录旧的 {junk}", "−")
    ad = os.path.join(DIST, "assets")
    if os.path.isdir(ad):
        shutil.rmtree(ad)
        say("清掉根目录旧的 assets/", "−")

    p = write_chooser(courses)
    say(f"课程选择页 dist/index.html（{os.path.getsize(p)/1024:.1f} KB）", "✓")

    print()
    say("各门课地址：", "▸")
    for c in courses:
        print(f"    https://xuexi.bzfeicui.com/{c['id']}/")
    print(f"    https://xuexi.bzfeicui.com/          ← 选择页")
    print()

    # ── 顺手再打一份 NAS 版 ──
    if args.nas:
        print()
        print("  " + "═" * 60)
        print("  NAS 版（视频填站内地址，浏览器不用选文件夹）")
        print("  " + "═" * 60)
        root = args.nas if os.path.isabs(args.nas) else os.path.join(HERE, args.nas)
        os.makedirs(root, exist_ok=True)
        for c in todo:
            if not build_one(c, root=root, media="media", password=pw):
                ok = False
                continue
            got = link_media_files(c["id"], os.path.join(root, c["id"]),
                                   copy=args.copy_media)
            if not got:
                say("这一门没有可链接的媒体文件", "!")
        pn = write_chooser(courses, root)
        say(f"选择页 {pn}", "✓")
        # 报表：能一起带上就带上
        for f in ("report.html", "report_data.json"):
            src = os.path.join(DIST, f)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(root, f))
                say(f"{f} 也带上了", "▸")
        repo = os.path.join(root, "report")
        if os.path.isfile(os.path.join(root, "report.html")):
            shutil.copy2(os.path.join(root, "report.html"), repo)

        gb = 0
        for _r, _d, fs in os.walk(root):
            for f in fs:
                try:
                    gb += os.path.getsize(os.path.join(_r, f))
                except OSError:
                    pass
        print()
        say(f"NAS 版输出：{root}", "★")
        say(f"合计 {gb/1024**3:.1f} GB（其中视频是大头）", "·")
        say("把整个文件夹拷到 NAS，再用 deploy/nas 里的 nginx 配置起服务", "·")
        print()

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
