#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证线上站点的内容和密码。

用法：
    python tools/verify_content.py 你的密码

两种模式都认：
  · 门口密码（gate.json + 明文 data.json）—— 验指纹对不对
  · 整块加密（data.enc）—— 真的解密出来看内容

密码从命令行传，不写死在代码里（仓库是公开的）。
"""
import base64
import hashlib
import json
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _site import base_url, join, load  # noqa: E402

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


if len(sys.argv) < 2:
    print()
    print("  用法：python tools/verify_content.py <站点密码>")
    print("  密码不会存进代码，每次都要传。")
    print()
    sys.exit(1)

PW = sys.argv[1]
U = base_url(load())
UA = {"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache"}


def get_json(name):
    """取一个文件，取不到返回 (None, 状态码)。用时间戳绕开缓存。"""
    url = join(U, name) + "?v=" + str(int(__import__("time").time()))
    r = requests.get(url, timeout=20, headers=UA)
    if not r.ok:
        return None, r.status_code
    try:
        return r.json(), r.status_code
    except Exception:
        return None, r.status_code


def show(d, mode):
    print(f"  解密成功 ✓（{mode}）")
    print()
    print(f"  课程：{d.get('course')}")
    for e in d["episodes"]:
        ai = e.get("ai") or {}
        print(f"  第{e['id']}集  {len(e.get('cues') or [])} 句   "
              f"总结 {len(ai.get('sections') or [])} 段   "
              f"卡片 {len(ai.get('questions') or [])} 张")

    if len(d["episodes"]) > 1:
        print()
        print("  抽查第02集 55~76 秒：")
        for c in d["episodes"][1].get("cues") or []:
            if 55 <= c.get("s", 0) <= 76:
                m, sec = divmod(int(c["s"]), 60)
                print(f"    [{m:02d}:{sec:02d}] {c['text']}")

    print()
    bad = ["叫罢了", "没洗洞", "麻痺", "硬浮力", "吸流", "喜流"]
    allt = "".join(c["text"] for e in d["episodes"] for c in (e.get("cues") or []))
    print("  旧版错误词残留检查：")
    for w in bad:
        n = allt.count(w)
        print(f"    {w:<6} {n} 次  {'✓' if n == 0 else '✗'}")
    print()


print()
print(f"  站点：{U}")

# ── 模式一：门口密码 ──
gate, _ = get_json("gate.json")
if gate and gate.get("hash"):
    print("  模式：门口密码（gate.json + 明文 data.json）")
    salt = base64.b64decode(gate["salt"])
    key = hashlib.pbkdf2_hmac("sha256", PW.encode("utf-8"),
                              salt, gate.get("iter", 100000), 32)
    got = base64.b64encode(key).decode("ascii")
    if got != gate["hash"]:
        print()
        print("  ✗ 密码不对（指纹对不上）")
        print(f"    线上指纹：{gate['hash'][:16]}…")
        print(f"    你输的算出来：{got[:16]}…")
        print()
        sys.exit(1)
    print("  密码指纹对上了 ✓")
    data, code = get_json("data.json")
    if not data:
        print(f"  ✗ 取不到 data.json（HTTP {code}）")
        sys.exit(1)
    show(data, "明文 + 门口密码")
    sys.exit(0)

# ── 模式二：整块加密 ──
blob, code = get_json("data.enc")
if blob and blob.get("ct"):
    print("  模式：整块加密（data.enc）")
    try:
        key = hashlib.pbkdf2_hmac("sha256", PW.encode("utf-8"),
                                  base64.b64decode(blob["salt"]),
                                  blob["iter"], 32)
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        plain = AESGCM(key).decrypt(base64.b64decode(blob["iv"]),
                                    base64.b64decode(blob["ct"]), None)
    except Exception as e:
        print()
        print(f"  ✗ 解密失败：{type(e).__name__}（密码不对，或者线上还是旧包）")
        print()
        sys.exit(1)
    show(json.loads(plain), "AES-GCM 解密")
    sys.exit(0)

print()
print("  ✗ 既没有 gate.json 也没有 data.enc —— 这个站点没设密码，谁都能看")
print()
sys.exit(1)
