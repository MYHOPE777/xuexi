#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""改 keys.env 里的一个值（不打印原值，避免把密钥打到屏幕上）。

用法：
    python tools/set_env_value.py STUDY_LOG_URL https://xxx.tencentscf.com
    python tools/set_env_value.py SITE_PASSWORD xuanji
    python tools/set_env_value.py --show STUDY_LOG_URL
"""
from __future__ import annotations

import io
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

KP = os.path.join(HERE, "keys.env")


def main():
    argv = [a for a in sys.argv[1:]]
    show = False
    if argv and argv[0] == "--show":
        show = True
        argv = argv[1:]
    if not argv:
        sys.exit("用法: python tools/set_env_value.py [--show] KEY [VALUE]")

    key = argv[0]
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
        sys.exit(f"  变量名不合法：{key}")
    if not os.path.isfile(KP):
        sys.exit(f"  找不到 {KP}")

    txt = io.open(KP, encoding="utf-8").read()

    if show:
        m = re.search(rf"(?m)^{re.escape(key)}=(.*)$", txt)
        if not m:
            print(f"  {key} 不存在")
            return 1
        v = m.group(1)
        print(f"  {key} 长度 {len(v)}：{v[:60]}{'…' if len(v) > 60 else ''}")
        return 0

    if len(argv) < 2:
        sys.exit("  缺少要设置的值")
    val = argv[1]

    if re.search(rf"(?m)^{re.escape(key)}=", txt):
        txt = re.sub(rf"(?m)^{re.escape(key)}=.*$", f"{key}={val}", txt)
        action = "已更新"
    else:
        txt = txt.rstrip() + f"\n{key}={val}\n"
        action = "已追加"
    io.open(KP, "w", encoding="utf-8", newline="\n").write(txt)
    print(f"  {key} {action}（长度 {len(val)}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
