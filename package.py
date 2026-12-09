#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
打包成可部署的静态站点

用法：
    python package.py                      # 生成 dist/（约 280 KB，不含视频）
    python package.py --with-video         # 连 mp4 一起打（4 GB）
    python package.py --single-file        # 生成能双击打开的 课程.html / 复盘.html
    python package.py --out D:\\deploy      # 指定输出目录

视频怎么办？
    默认不打视频。用户自己从网盘下载 mp4，用页面里的 📁 选本地文件。
    这样 dist/ 只有几百 KB，传哪都行，流量费 0。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys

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


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def inject_study_log(html_path):
    """给 html 插一行上报网址。已经插过就跳过，返回有没有动。"""
    tag = study_log_tag()
    if not tag:
        return False
    try:
        with open(html_path, encoding="utf-8") as f:
            h = f.read()
    except Exception:
        return False
    if "__BUILD__" in h or "</body>" not in h:
        return False
    h = h.replace("</body>", tag + "</body>", 1)
    try:
        with open(html_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(h)
        return True
    except Exception:
        return False


def study_log_tag():
    """把学习数据上报的网址 + 这次的构建号注进页面。

    网址在 keys.env 的 STUDY_LOG_URL 里（由云函数触发器给的）。
    没有就不注 —— 前端检测不到就不上报，功能不受影响。

    构建号（__BUILD__）用来判断"设备上跑的是不是最新版"：
    手机上如果还显示旧构建号，就是缓存或 Service Worker 没更新，
    而不是部署没生效。
    """
    url = os.environ.get("STUDY_LOG_URL", "").strip()
    import time as _t
    build = _t.strftime("%m%d-%H%M")
    parts = [f'window.__BUILD__="{build}";']
    if url:
        parts.insert(0, f"window.__STUDY_LOG_URL__={json.dumps(url)};")
    return "<script>" + "".join(parts) + "</script>\n"


# 要打包的文件（视频单独控制）
SHELL_FILES = ["index.html", "review.html", "report.html", "sw.js",
               "manifest.webmanifest", "data.json", "glossary.json"]
SHELL_DIRS = ["assets"]


def load_data(path=""):
    """读课程数据。path 为空就读项目根目录的 data.json。

    多课程的时候每门课一份：courses/<课程id>/data.json
    """
    p = path or os.path.join(HERE, "data.json")
    if not os.path.isabs(p):
        p = os.path.join(HERE, p)
    if not os.path.exists(p):
        sys.exit(f"  找不到课程数据：{p}")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def strip_video(data):
    """把服务器上的视频地址去掉 —— 强制走「用户选本地文件」这条路。"""
    n = 0
    for e in data.get("episodes", []):
        if e.pop("videoWeb", None):
            n += 1
        e.pop("video", None)
        e.pop("videoIpad", None)
        # audioWeb 是本机绝对路径，别传到公网上；
        # audio 是服务器地址，要留着
        e.pop("audioWeb", None)
    data["videoMode"] = "local"
    return n


def _basename(p):
    """从 'E:/转码完成/xx/01 流量.mp4' 里取出文件名。"""
    return str(p or "").replace("\\", "/").rsplit("/", 1)[-1].strip()


def link_media(data, prefix):
    """把视频 / 音频改成「站内相对地址」——给 NAS、自建服务器用。

    为什么需要：网页和视频放在同一台机器、同一个源，
    浏览器直接就能播，不用再让学员选文件夹（最初那个麻烦的根治办法）。

    中文名和空格要做 URL 编码，不然地址里带空格浏览器打不开。
    """
    from urllib.parse import quote
    pre = prefix.rstrip("/") + "/"
    audio_only = bool(data.get("audioOnly"))
    n = 0
    for e in data.get("episodes", []):
        b = _basename(e.get("videoWeb") or e.get("video"))
        for k in ("video", "videoIpad", "videoWeb"):
            e.pop(k, None)
        if b and not audio_only:
            e["videoWeb"] = pre + quote(b)
            n += 1

        # 纯音频课：本地那份 m4a 一起搬进站里，不再依赖云
        ab = _basename(e.get("audioWeb"))
        if ab:
            e["audio"] = pre + quote(ab)
        e.pop("audioWeb", None)
    data["videoMode"] = "server"
    return n


def link_hls(data, prefix):
    """给每集补一个 HLS 播放清单地址（切片目录 index.m3u8）。

    HLS 是"能看不能存"的关键：一个 mp4 右键就能另存，
    切成几百片之后浏览器里根本没有"另存为"这个选项了。

    注意：这一步要在 link_media 之后跑，那时 videoWeb 里已经是
    URL 编码过的文件名 —— 所以得先解码再编，否则会变成 %2520 这种二次编码。
    """
    from urllib.parse import quote, unquote
    pre = prefix.rstrip("/")
    audio_only = bool(data.get("audioOnly"))
    n = 0
    for e in data.get("episodes", []):
        e.pop("hls", None)
        # 视频课用 videoWeb，纯音频课用 audio（那时 audioWeb 已经被搬成 audio）
        src = (e.get("audio") or e.get("videoWeb")) if audio_only \
            else (e.get("videoWeb") or e.get("audio"))
        b = _basename(src)
        if b:
            stem = unquote(b).rsplit(".", 1)[0]
            e["hls"] = f"{pre}/{quote(stem)}/index.m3u8"
            n += 1
    return n


def encrypt_data(obj, password):
    """用密码把课程数据压缩 + 加密。浏览器端用相同参数解开。

    为什么要先压再加密：
        JSON 能压到 1/5，而**加密后的密文一点也压不动**（高熵）。
        课程数据 4 MB → gzip 后约 0.8 MB → 手机首次打开从 5.7 秒降到 1 秒多。
        压缩放在加密前，浏览器解开后先 inflate 再 JSON.parse。

    PBKDF2-SHA256 派生 256 位密钥 → AES-GCM 加密。
    没有密码的人只能拿到一堆乱码。
    """
    import base64
    import gzip
    import hashlib
    import os as _os

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    plain = gzip.compress(raw, 6)
    salt = _os.urandom(16)
    iv = _os.urandom(12)
    iters = 250000
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters, 32)
    ct = AESGCM(key).encrypt(iv, plain, None)

    b64 = lambda b: base64.b64encode(b).decode("ascii")
    return {
        "__encrypted": True,
        "v": 2,
        "gz": True,                 # 解出来后要先 gunzip
        "rawBytes": len(raw),
        "gzBytes": len(plain),
        "alg": "AES-GCM-256",
        "kdf": "PBKDF2-SHA256",
        "iter": iters,
        "salt": b64(salt),
        "iv": b64(iv),
        "ct": b64(ct),
    }


ROBOTS = """User-agent: *
Disallow: /
"""


def inline_single(html_path, data, out_path):
    """把一个页面 + CSS + JS + 数据全部塞进一个 HTML 文件。
    这样双击就能打开，不用服务器、不用联网。"""
    with open(html_path, encoding="utf-8") as f:
        html = f.read()

    # 1. 内联 CSS
    def repl_css(m):
        href = m.group(1)
        p = os.path.join(HERE, href)
        if not os.path.exists(p):
            return m.group(0)
        with open(p, encoding="utf-8") as cf:
            return f"<style>\n{cf.read()}\n</style>"
    html = re.sub(r'<link[^>]+href="((?:assets/)[^"]+\.css)"[^>]*>', repl_css, html)

    # 2. 去掉 manifest / icon / sw 注册（file:// 下没用）
    html = re.sub(r'<link[^>]+rel="(?:manifest|icon|apple-touch-icon)"[^>]*>', "", html)
    html = re.sub(r'<meta[^>]+apple-mobile-web-app[^>]*>', "", html)
    html = re.sub(
        r"<script>\s*//?\s*离线缓存[\s\S]*?</script>", "", html, count=1)
    html = re.sub(
        r"<script>\s*if \('serviceWorker' in navigator\)[\s\S]*?</script>", "", html, count=1)

    # 3. 内联数据（只插一次，放在第一个业务脚本之前）
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    data_tag = f"<script>window.__COURSE_DATA__={payload};</script>"

    # 术语表也内联。双击打开时是 file://，fetch 拿不到本地文件。
    # 每门课可以有自己的术语表，没有就用公共的
    gpath = os.path.join(os.path.dirname(os.path.abspath(args.data or "x")),
                         "glossary.json") if args.data else \
        os.path.join(HERE, "glossary.json")
    if not os.path.exists(gpath):
        gpath = os.path.join(HERE, "glossary.json")
    if os.path.exists(gpath):
        try:
            with open(gpath, encoding="utf-8") as gf:
                gpayload = json.dumps(json.load(gf), ensure_ascii=False,
                                      separators=(",", ":"))
            data_tag += f"\n<script>window.__GLOSSARY__={gpayload};</script>"
        except Exception:
            pass
    state = {"done": False}

    # 4. 内联业务脚本
    def repl_js(m):
        src = m.group(1)
        p = os.path.join(HERE, src)
        if not os.path.exists(p):
            return m.group(0)
        with open(p, encoding="utf-8") as jf:
            js = jf.read()
        prefix = ""
        if not state["done"]:
            state["done"] = True
            prefix = data_tag + "\n"
        return prefix + f"<script>\n{js}\n</script>"
    html = re.sub(r'<script src="((?:assets/)[^"]+\.js)"></script>', repl_js, html)
    # 单文件模式下数据标签已经塞过了，这里再补上报网址
    tag = study_log_tag()
    if tag:
        html = html.replace("</body>", tag + "</body>", 1)

    # 万一没匹配到脚本标签，退一步把数据直接加在 </body> 前
    if not state["done"]:
        html = html.replace("</body>", data_tag + "\n</body>")

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return len(html.encode("utf-8"))


def main():
    ap = argparse.ArgumentParser(description="打包成可部署的静态站点")
    ap.add_argument("--out", default="dist", help="输出目录（默认 dist）")
    ap.add_argument("--data", default="", help="课程数据文件，默认项目根的 data.json")
    ap.add_argument("--with-video", action="store_true",
                    help="把 课程-通用/*.mp4 一起打进去（很大）")
    ap.add_argument("--single-file", action="store_true",
                    help="生成能双击打开的单个 HTML 文件")
    ap.add_argument("--password", default="",
                    help="把课程内容整个加密（更强，但改密码要重新加密整块数据）")
    ap.add_argument("--gate", default="",
                    help="只加一道门口密码，数据本身不加密（改密码只改一个小文件）")
    ap.add_argument("--media", default="",
                    help="视频放在站内这个子目录（例如 media）——给 NAS / 自建服务器用，"
                         "不留地址的话浏览器只能靠学员选文件夹")
    ap.add_argument("--hls", default="",
                    help="HLS 切片目录前缀，例如 https://站点/media/weike-hls"
                         " —— 填了每集就多一个播放清单地址，播放器会优先用它")
    args = ap.parse_args()

    # --gate：顺手把 gate.json 生成出来，省得再跑一次 setpass.py
    if args.gate:
        from setpass import make_gate
        with open(os.path.join(HERE, "gate.json"), "w", encoding="utf-8") as f:
            json.dump(make_gate(args.gate), f, ensure_ascii=False, indent=2)
        say("访问密码已更新（gate.json）", "✓")

    data = load_data(args.data)
    out = args.out if os.path.isabs(args.out) else os.path.join(HERE, args.out)

    print()
    print(f"  输出目录：{out}")
    print("  " + "─" * 52)

    # ── 单文件模式 ──
    if args.single_file:
        os.makedirs(out, exist_ok=True)
        n = strip_video(data)
        say(f"已移除 {n} 个服务器视频地址（改为选本地文件）", "▸")

        payload = encrypt_data(data, args.password) if args.password else data
        if args.password:
            say("课程数据已加密，打开要输密码 🔒", "✓")

        pairs = [("index.html", "课程.html"), ("review.html", "复盘.html")]
        for src, dst in pairs:
            p = os.path.join(HERE, src)
            if not os.path.exists(p):
                say(f"{src} 不存在，跳过", "!")
                continue
            size = inline_single(p, payload, os.path.join(out, dst))
            say(f"{dst}  {size/1024:.0f} KB", "✓")

        readme = os.path.join(out, "怎么用.txt")
        with open(readme, "w", encoding="utf-8") as f:
            f.write(
                "课程学习系统（单文件版）\n"
                "========================\n\n"
                "1. 双击 课程.html 用浏览器打开\n"
                "2. 点播放器下方的 📁 按钮\n"
                "3. 从电脑或手机里选这一集的视频（mp4）\n"
                "4. 右边就会自动出现字幕、可以点句子跳转\n\n"
                "注意：\n"
                "  · 视频要先自己下载好（网盘里下）\n"
                "  · 建议用 Chrome / Edge / Safari 打开\n"
                "  · 笔记存在这个浏览器里，换浏览器就看不到\n"
                "  · 想换设备就把整个文件夹拷过去\n"
            )
        say("怎么用.txt", "✓")
        print()
        print("  " + "─" * 52)
        say("双击 课程.html 就能用，不需要服务器", "★")
        print()
        return

    # ── 目录模式 ──
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)

    total = 0
    for f in SHELL_FILES:
        src = os.path.join(HERE, f)
        if not os.path.exists(src):
            say(f"{f} 不存在，跳过", "!")
            continue
        dst = os.path.join(out, f)
        if f == "data.json":
            if args.media:
                # NAS / 自建服务器：视频就在站里，填相对地址
                n = link_media(data, args.media)
                say(f"已把 {n} 集视频改成站内地址 {args.media}/…", "▸")
            elif not args.with_video:
                # 默认把服务器视频地址去掉，强制走本地文件
                n = strip_video(data)
                say(f"已移除 {n} 个服务器视频地址（改为选本地文件）", "▸")
            if args.hls:
                nh = link_hls(data, args.hls)
                say(f"已给 {nh} 集加上 HLS 播放清单", "▸")
            if args.password:
                # 加密：不写明文 data.json，只写 data.enc
                blob = encrypt_data(data, args.password)
                enc_path = os.path.join(out, "data.enc")
                with open(enc_path, "w", encoding="utf-8") as fp:
                    json.dump(blob, fp, ensure_ascii=False)
                sz = os.path.getsize(enc_path)
                total += sz
                say(f"{'data.enc':<24} {sz/1024:>7.1f} KB   已加密 🔒", "✓")
                continue
            with open(dst, "w", encoding="utf-8") as fp:
                json.dump(data, fp, ensure_ascii=False, indent=1)
        else:
            shutil.copy2(src, dst)
            # html 里要带上上报网址
            if f.endswith(".html") and inject_study_log(dst):
                say(f"{f:<24} 已注入上报网址", "▸")
        sz = os.path.getsize(dst)
        total += sz
        say(f"{f:<24} {sz/1024:>7.1f} KB", "✓")

    # robots.txt：告诉爬虫别来
    robots_path = os.path.join(out, "robots.txt")
    with open(robots_path, "w", encoding="utf-8") as fp:
        fp.write(ROBOTS)
    total += os.path.getsize(robots_path)
    say(f"{'robots.txt':<24} {os.path.getsize(robots_path)/1024:>7.1f} KB", "✓")

    # gate.json：门口密码（有就带上，没有就是谁都能看）
    # 用了 --password 整块加密的话就不带 —— 那种模式密码在密文里，两份一起会打架
    gate_src = os.path.join(HERE, "gate.json")
    if args.password:
        pass
    elif os.path.exists(gate_src):
        dst = os.path.join(out, "gate.json")
        shutil.copy2(gate_src, dst)
        total += os.path.getsize(dst)
        say(f"{'gate.json':<24} {os.path.getsize(dst)/1024:>7.1f} KB   "
            f"要输密码 🔑", "✓")
    else:
        say("没设访问密码（想知道怎么设：python setpass.py 你的密码）", "·")

    for d in SHELL_DIRS:
        src = os.path.join(HERE, d)
        if not os.path.isdir(src):
            say(f"{d}/ 不存在，跳过", "!")
            continue
        dst = os.path.join(out, d)
        shutil.copytree(src, dst,
                        ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
        sz = sum(os.path.getsize(os.path.join(r, x))
                 for r, _dd, ff in os.walk(dst) for x in ff)
        total += sz
        say(f"{d}/{'':<22} {sz/1024:>7.1f} KB", "✓")

    if args.with_video:
        src = os.path.join(HERE, "课程-通用")
        if os.path.isdir(src):
            say("复制视频中（可能要一会儿）…", "▸")
            dst = os.path.join(out, "课程-通用")
            shutil.copytree(src, dst)
            sz = sum(os.path.getsize(os.path.join(r, x))
                     for r, _dd, ff in os.walk(dst) for x in ff)
            total += sz
            say(f"课程-通用/{'':<18} {sz/(1<<20):>7.0f} MB", "✓")

    # 部署说明
    readme = os.path.join(out, "README.txt")
    with open(readme, "w", encoding="utf-8") as f:
        f.write(
            "课程学习系统 —— 静态站点\n"
            "==========================\n\n"
            "把这个文件夹整个传到任意静态托管即可：\n"
            "  · Nginx / Apache（内网机器）\n"
            "  · GitHub Pages\n"
            "  · Cloudflare Pages\n"
            "  · 阿里云 OSS / 腾讯云 COS 静态托管\n\n"
            "注意：\n"
            "  · 必须通过 http:// 或 https:// 访问，双击打开不行\n"
            "    （浏览器安全策略会拦掉 data.json 的读取）\n"
            "  · 想要双击可用，改用 python package.py --single-file\n"
            "  · 视频默认不包含在这个包里，用户自己下载后用页面上的 📁 选\n"
        )
    say("README.txt", "✓")

    print()
    print()
    print("  " + "─" * 52)

    # /report 这种不带扩展名的地址，只要桶里有同名对象就行。
    rp = os.path.join(out, "report.html")
    if os.path.exists(rp):
        import shutil as _sh
        _sh.copy2(rp, os.path.join(out, "report"))
        say("另外生成 report（不带扩展名），/report 也能直接打开", "▸")

    if total < 1024 * 1024:
        say(f"合计 {total/1024:.0f} KB —— 传哪儿都行", "★")
    else:
        say(f"合计 {total/(1<<20):.0f} MB", "★")
    print()


if __name__ == "__main__":
    main()
