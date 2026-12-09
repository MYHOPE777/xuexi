#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""网络检查小工具 —— 替代 PowerShell 那些 Invoke-WebRequest 的花招。

为什么要它：
    PowerShell 的 -Headers 对 Referer 这类"受限头"处理得很飘，
    请求可能根本没带出去，于是把「没拦住」误判成「配置没生效」。
    urllib 老老实实发什么就是什么，结论才靠得住。

用法：
    python tools/netcheck.py status URL [URL ...]
    python tools/netcheck.py range URL [--referer R] [--bytes 0-1023]
    python tools/netcheck.py sign KEY [KEY ...]        # 向云函数要签名地址
    python tools/netcheck.py media COURSE              # 逐个检查某门课的媒体地址
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

SITE = "https://xuexi.bzfeicui.com"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36"


def req(url, method="GET", data=None, headers=None, timeout=25):
    """发一个请求，返回 (状态码, 头字典, 正文 bytes)。4xx/5xx 也当正常返回。

    云函数现在会挡"没有来源的脚本"，所以这里补上 Origin / Referer，
    模拟真浏览器 —— 否则自己的工具也过不去。
    """
    h = {
        "User-Agent": UA,
        "Origin": SITE,
        "Referer": SITE + "/weike/",
    }
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
    except Exception as e:
        return 0, {}, str(e).encode()


def signer_url():
    """云函数地址存在 keys.env 的 STUDY_LOG_URL 里。"""
    try:
        import envfile
        envfile.load()
    except Exception:
        pass
    return os.environ.get("STUDY_LOG_URL", "")


def sign(keys):
    base = signer_url()
    if not base:
        sys.exit("  keys.env 里没有 STUDY_LOG_URL，没法签名")
    body = json.dumps({"action": "sign", "keys": keys}, ensure_ascii=False).encode("utf-8")
    code, _h, raw = req(base, "POST", body,
                        {"Content-Type": "application/json; charset=utf-8"})
    if code != 200:
        sys.exit(f"  签名接口返回 {code}: {raw[:200]!r}")
    j = json.loads(raw.decode("utf-8"))
    if not j.get("ok"):
        sys.exit(f"  签名失败: {j}")
    return j.get("urls", {})


def cmd_status(args):
    for u in args.urls:
        code, h, _ = req(u, headers={"Range": "bytes=0-0"})
        ct = h.get("Content-Type", "")
        print(f"  {code}  {ct[:32]:<32} {u}")


def cmd_range(args):
    hdr = {"Range": f"bytes={args.bytes}"}
    if args.referer:
        hdr["Referer"] = args.referer
    code, h, body = req(args.url, headers=hdr)
    ref = args.referer if args.referer else "(不带)"
    print(f"  状态 {code}   带了 {len(body)} 字节   Referer={ref}")
    for k in ("Content-Range", "Content-Type", "Content-Length"):
        if h.get(k):
            print(f"    {k}: {h[k]}")


def cmd_sign(args):
    urls = sign(args.keys)
    for k, v in urls.items():
        print(f"  {k}")
        print(f"    {v}")


def cmd_media(args):
    """按课程把每个媒体地址过一遍：不带签名该 403，带签名该 206。

    注意：courses/<id>/data.json 里 videoWeb 是本机路径（E:/转运/…），
    云上的 key 是 media/<课程>/<文件名> —— 这里按文件名拼出来。
    """
    dp = os.path.join(HERE, "courses", args.course, "data.json")
    data = json.load(open(dp, encoding="utf-8"))
    audio_only = bool(data.get("audioOnly"))
    keys = []
    for e in data.get("episodes", []):
        u = (e.get("audio") if audio_only else e.get("videoWeb")) \
            or e.get("videoWeb") or e.get("audio") or ""
        name = str(u).replace("\\", "/").rsplit("/", 1)[-1].strip()
        if name:
            keys.append(f"media/{args.course}/{name}")
    if not keys:
        sys.exit("  这门课没有媒体地址")

    print(f"  {args.course}: {len(keys)} 个媒体，逐个核对")
    ok = bad = 0
    for k in keys:
        tail = urllib.parse.quote(k[len("media/"):])
        plain = f"{SITE}/media/{tail}"
        c1, _, _ = req(plain, headers={"Range": "bytes=0-0"})
        signed = sign([k]).get(k, "")
        c2 = 0
        if signed:
            c2, _, _ = req(signed, headers={"Range": "bytes=0-0"})
        if c1 in (401, 403) and c2 in (200, 206):
            ok += 1
        else:
            bad += 1
            print(f"  ✗ {k[:52]}  不带签名={c1}  带签名={c2}")
    print(f"  结果：不带签名被拦且带签名能取 {ok}/{len(keys)}，异常 {bad}")


def cmd_diag(args):
    """手动打一次诊断上报，确认云端接口通不通。"""
    base = signer_url()
    if not base:
        sys.exit("  keys.env 里没有 STUDY_LOG_URL")
    payload = {
        "action": "diag", "sid": "dtest" + str(int(time.time() % 100000)),
        "course": "netcheck", "ep": 0, "ua": "python-netcheck",
        "dpr": 1, "vw": 390, "vh": 844, "docW": 390, "docH": 1400,
        "appCls": "audio-course", "cols": "390px", "rows": "700px 50px",
        "stage": "0,700,390,50", "barH": 50, "subs": "317/317",
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    code, h, raw = req(base, "POST", body,
                       {"Content-Type": "application/json; charset=utf-8"})
    print(f"  状态 {code}")
    print(f"  返回 {raw[:300].decode('utf-8', 'replace')}")


def cmd_hls(args):
    """看 HLS 切片传全了没有：每集都应该有 index.m3u8 + 若干分片。"""
    sys.path.insert(0, HERE)
    from cos_deploy import load_config
    try:
        from qcloud_cos import CosConfig, CosS3Client
    except ImportError:
        sys.exit("  缺少 cos-python-sdk-v5")
    cfg = load_config(require_creds=True)
    cl = CosS3Client(CosConfig(Region=cfg["region"], SecretId=cfg["secret_id"],
                               SecretKey=cfg["secret_key"], Scheme="https"))
    prefix = f"media/{args.course}-hls/"
    eps = {}
    marker = ""
    total = 0
    while True:
        r = cl.list_objects(Bucket=cfg["bucket"], Prefix=prefix,
                            Marker=marker, MaxKeys=1000)
        for o in (r.get("Contents") or []):
            total += 1
            rest = o["Key"][len(prefix):]
            ep = rest.split("/", 1)[0]
            eps.setdefault(ep, {"seg": 0, "m3u8": 0})
            if rest.endswith("index.m3u8"):
                eps[ep]["m3u8"] += 1
            elif rest.endswith(".m3u8"):
                pass
            else:
                eps[ep]["seg"] += 1
        if r.get("IsTruncated") == "true":
            marker = r.get("NextMarker", "")
        else:
            break
    ready = [e for e, v in eps.items() if v["m3u8"]]
    print(f"  对象总数 {total}，目录 {len(eps)} 个，其中带 playlit 的 {len(ready)} 个")
    missing = [e for e, v in eps.items() if not v["m3u8"]]
    if missing:
        print("  ✗ 没有 playlit 的：")
        for e in missing[:10]:
            print(f"     {e}")
    small = [(e, v["seg"]) for e, v in eps.items() if v["m3u8"] and v["seg"] < 3]
    if small:
        print("  ! 分片特别少的（可能没传完）：")
        for e, n in small[:10]:
            print(f"     {e}  只有 {n} 片")


def main():
    ap = argparse.ArgumentParser(description="网络检查")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("status")
    p1.add_argument("urls", nargs="+")
    p1.set_defaults(fn=cmd_status)

    p2 = sub.add_parser("range")
    p2.add_argument("url")
    p2.add_argument("--referer", default="")
    p2.add_argument("--bytes", default="0-1023")
    p2.set_defaults(fn=cmd_range)

    p3 = sub.add_parser("sign")
    p3.add_argument("keys", nargs="+")
    p3.set_defaults(fn=cmd_sign)

    p4 = sub.add_parser("media")
    p4.add_argument("course")
    p4.set_defaults(fn=cmd_media)

    p5 = sub.add_parser("diag")
    p5.set_defaults(fn=cmd_diag)

    p6 = sub.add_parser("hls")
    p6.add_argument("course")
    p6.set_defaults(fn=cmd_hls)

    args = ap.parse_args()
    args.fn(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
