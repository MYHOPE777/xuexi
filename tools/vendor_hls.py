#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 hls.js 下载到 assets/ 里（本地自带，不依赖 CDN）。

为什么不用 CDN：
    学员的网络不一定能连外网 CDN，而且多一个外部依赖就多一个坏点。
    这个文件只有几百 KB，跟着站点一起发出去最稳。

用法：python tools/vendor_hls.py
"""
from __future__ import annotations

import hashlib
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
OUT = os.path.join(HERE, "assets", "hls.light.min.js")
URLS = [
    "https://cdn.jsdelivr.net/npm/hls.js@1/dist/hls.light.min.js",
    "https://unpkg.com/hls.js@1/dist/hls.light.min.js",
]


def main():
    for u in URLS:
        try:
            print(f"  试 {u}")
            with urllib.request.urlopen(u, timeout=60) as r:
                data = r.read()
            if len(data) < 50000:
                print(f"   太小（{len(data)} 字节），跳过")
                continue
            with open(OUT, "wb") as f:
                f.write(data)
            h = hashlib.sha256(data).hexdigest()[:16]
            print(f"  ✓ 已保存 assets/hls.light.min.js  {len(data)/1024:.0f} KB  sha256:{h}")
            head = data[:300].decode("utf-8", "replace")
            ver = ""
            for tok in head.replace('"', " ").replace("'", " ").split():
                if tok.startswith("1.") or (tok[:1].isdigit() and tok.count(".") == 2):
                    ver = tok
                    break
            if ver:
                print(f"  版本线索：{ver}")
            return 0
        except Exception as e:
            print(f"    失败：{str(e)[:120]}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
