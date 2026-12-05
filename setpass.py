#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""改访问密码。

用法：
    python setpass.py mypass              # 把密码设成 mypass
    python setpass.py mypass --push       # 设好 + 重新打包 + 传到服务器（一条龙）
    python setpass.py --off               # 不要密码了，谁点开都能看

改完之后要重新打包上传才生效：
    python package.py
    python cos_deploy.py --prune

这个密码只是"门口的门禁"：
  · 挡住随手点进来的人、挡住搜索引擎和爬虫
  · 挡不住铁了心的人 —— 他直接下载 data.json 就绕过去了
  真需要挡住那种人，用 python package.py --password "密码" 把内容整个加密。

密码不存明文。存的是 PBKDF2 算出来的指纹，看源码也看不出密码是啥。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# 读 keys.env（密钥集中在那一个文件里，换机器拷一份就够）
try:
    sys.path.insert(0, HERE)
    import envfile
    envfile.load()
except Exception:
    pass
GATE_FILE = os.path.join(HERE, "gate.json")
DIST_GATE = os.path.join(HERE, "dist", "gate.json")

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ITERS = 100_000


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def make_gate(password):
    """把密码变成一段指纹。盐是随机的，同一个密码每次算出来都不一样。"""
    salt = os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERS, 32)
    b64 = lambda b: base64.b64encode(b).decode("ascii")
    return {
        "v": 1,
        "alg": "PBKDF2-SHA256",
        "iter": ITERS,
        "salt": b64(salt),
        "hash": b64(key),
    }


def sha_of(password):
    """给用户看个短指纹，方便确认线上是不是同一个密码。"""
    return hashlib.sha256(password.encode("utf-8")).hexdigest()[:12]


def main():
    argv = [a for a in sys.argv[1:]]
    push = "--push" in argv
    argv = [a for a in argv if a != "--push"]

    off = "--off" in argv
    argv = [a for a in argv if a != "--off"]

    print()

    if off:
        if os.path.exists(GATE_FILE):
            os.remove(GATE_FILE)
            say("已删掉 gate.json —— 站点不再要密码", "✓")
        else:
            say("本来就没设密码", "▸")
        if os.path.exists(DIST_GATE):
            os.remove(DIST_GATE)
            say("dist/gate.json 也删了", "✓")

    elif argv:
        pw = argv[0].strip()
        if not pw:
            sys.exit("  密码不能是空的")
        gate = make_gate(pw)
        with open(GATE_FILE, "w", encoding="utf-8") as f:
            json.dump(gate, f, ensure_ascii=False, indent=2)
        say(f"密码已设为：{pw}", "✓")
        say(f"指纹（确认用的是哪个密码）：{sha_of(pw)}", "▸")
        say(f"已写入 {os.path.basename(GATE_FILE)}", "▸")

        # dist 已经存在的话，先把门锁文件同步过去，省得还得等打包
        if os.path.isdir(os.path.join(HERE, "dist")):
            with open(DIST_GATE, "w", encoding="utf-8") as f:
                json.dump(gate, f, ensure_ascii=False, indent=2)
            say("dist/gate.json 已同步", "✓")

    else:
        print("  用法：")
        print("    python setpass.py 新密码          # 改密码")
        print("    python setpass.py 新密码 --push   # 改完顺便打包上传")
        print("    python setpass.py --off           # 取消密码")
        print()
        if os.path.exists(GATE_FILE):
            with open(GATE_FILE, encoding="utf-8") as f:
                g = json.load(f)
            say(f"当前设了密码：{g.get('alg')} {g.get('iter')} 次迭代", "▸")
            say(f"指纹（前 12 位）：{g.get('hash', '')[:12]}", "▸")
            say("密码本身不在文件里，看不出是啥；要换就直接把新密码写上去", "▸")
        else:
            say("当前没设密码", "▸")
        print()
        return

    if push:
        print()
        say("重新打包 …", "▸")
        rc = subprocess.call([sys.executable, "package.py"], cwd=HERE)
        if rc != 0:
            sys.exit("  打包失败，先看看上面的报错")
        if os.path.exists(os.path.join(HERE, "cos.json")):
            say("传到服务器 …", "▸")
            subprocess.call([sys.executable, "cos_deploy.py", "--prune"], cwd=HERE)
        else:
            say("没有 cos.json，跳过上传。把 dist/ 自己传上去就行", "▸")
        print()
        return

    print()
    say("还要执行这两步才生效：", "★")
    print("      python package.py")
    print("      python cos_deploy.py --prune")
    print()
    say("或者下次直接加 --push，一条命令搞定", "▸")
    print()


if __name__ == "__main__":
    main()
