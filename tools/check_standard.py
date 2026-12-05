#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查标准版 + OSS 的配置状态。"""
import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import asr_cloud as A  # noqa: E402
import envfile  # noqa: E402

envfile.load()


def show(env, label):
    for k in ("ASR_TIER", "ASR_RESOURCE_ID"):
        os.environ.pop(k, None)
    os.environ.update(env)
    importlib.reload(A)
    c = A.asr_config()
    tier = c["tier"]
    rid = c["resource_id"]
    print(f"  {label:<26} tier={tier:<10} resource={rid}")


print()
print("═" * 60)
print("  ① 版本选择")
print("═" * 60)
show({}, "什么都没设")
show({"ASR_TIER": "flash"}, "ASR_TIER=flash")
show({"ASR_TIER": "standard"}, "ASR_TIER=standard")
show({"ASR_RESOURCE_ID": "volc.bigasr.auc"}, "只设 RESOURCE_ID=标准版")
show({"ASR_TIER": "flash",
      "ASR_RESOURCE_ID": "volc.bigasr.auc"}, "两个都设，RESOURCE 优先")

print()
print("═" * 60)
print("  ② OSS 配置")
print("═" * 60)

o = A.oss_config()
for k, label, secret in (
    ("key_id", "OSS_ACCESS_KEY_ID", True),
    ("key_secret", "OSS_ACCESS_KEY_SECRET", True),
    ("bucket", "OSS_BUCKET", False),
    ("endpoint", "OSS_ENDPOINT", False),
    ("prefix", "OSS_PREFIX", False),
):
    v = o[k]
    if secret and v:
        v = v[:6] + "…"
    mark = "✓" if (v and v != "oss-cn-hangzhou.aliyuncs.com") or k == "endpoint" else "✗"
    print(f"  {label:<24} {v or '(未设)'}")

print()
ok, why = A.oss_ready()
if ok:
    print("  ✓ OSS 配置齐全，可以用标准版")
else:
    print(f"  ✗ 还不能用标准版：{why}")
    print()
    print("  配法（阿里云控制台 → 对象存储 OSS）：")
    print("    1. 建一个 Bucket，读写权限选「私有」（签名链接照样能读）")
    print("    2. 右上角头像 → AccessKey 管理 → 创建 AccessKey")
    print("    3. 把四个值填进 keys.env：")
    print("         OSS_ACCESS_KEY_ID=LTAI...")
    print("         OSS_ACCESS_KEY_SECRET=...")
    print("         OSS_BUCKET=你的bucket名")
    print("         OSS_ENDPOINT=oss-cn-chengdu.aliyuncs.com")
    print("       再把 ASR_TIER 改成 standard")
    print("    4. 重跑一次本脚本确认")

print()
print("═" * 60)
print()
