#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""读 keys.env，塞进环境变量。

所有密钥集中在一个 keys.env 里，比散在 setx 好管理：
换机器拷一份就够，代码目录干干净净。

已经存在的环境变量优先，不会被文件里的值覆盖。
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
KEYS_FILE = os.path.join(HERE, "keys.env")


def load(path=None, override=False):
    """返回实际读进来的键值对个数。"""
    p = path or KEYS_FILE
    if not os.path.exists(p):
        return 0
    n = 0
    try:
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip()
                if not k:
                    continue
                if override or k not in os.environ:
                    os.environ[k] = v
                n += 1
    except OSError:
        return 0
    return n


if __name__ == "__main__":
    n = load()
    print(f"  keys.env 里读到 {n} 项")
    for k in ("ASR_PROVIDER", "ASR_API_KEY", "ASR_TIER",
              "OSS_ACCESS_KEY_ID", "OSS_ACCESS_KEY_SECRET",
              "OSS_BUCKET", "OSS_ENDPOINT", "LLM_API_KEY"):
        v = os.environ.get(k, "")
        if "SECRET" in k or "KEY" in k.upper():
            v = (v[:6] + "…") if v else "(空)"
        print(f"    {k:<24} {v or '(空)'}")
