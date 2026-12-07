#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""开 Referer 防盗链：只允许自己的域名引用桶里的文件。

它挡的是「别人把视频地址嵌到他的网页里白嫖你的流量」。
挡不住「直接拿地址下载」—— 那种靠对象私有 + 签名 URL 挡。

用法：
    python tools/set_referer.py --show                 # 看现在什么配置
    python tools/set_referer.py --domains xuexi.bzfeicui.com
    python tools/set_referer.py --off                  # 关掉

注意：空 Referer 必须放行（Allow），否则第一次打开网页就被挡住 ——
浏览器地址栏直接访问是不带 Referer 的。
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from cos_deploy import load_config, say   # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Referer 防盗链")
    ap.add_argument("--domains", nargs="*", default=[],
                    help="允许的域名，支持通配符，例如 *.bzfeicui.com")
    ap.add_argument("--show", action="store_true", help="只显示现在的配置")
    ap.add_argument("--off", action="store_true", help="关掉防盗链")
    args = ap.parse_args()

    try:
        from qcloud_cos import CosConfig, CosS3Client
    except ImportError:
        sys.exit("  缺少 cos-python-sdk-v5：pip install cos-python-sdk-v5")

    cfg = load_config(require_creds=True)
    bucket, region = cfg["bucket"], cfg["region"]
    client = CosS3Client(CosConfig(
        Region=region, SecretId=cfg["secret_id"],
        SecretKey=cfg["secret_key"], Scheme="https"))

    if args.show or (not args.domains and not args.off):
        try:
            r = client.get_bucket_referer(Bucket=bucket)
        except Exception as e:
            sys.exit(f"  读取失败：{str(e)[:200]}")
        c = (r or {}).get("RefererConfiguration") or {}
        say(f"状态      {c.get('Status', '?')}", "·")
        say(f"名单类型  {c.get('RefererType', '?')}", "·")
        say(f"域名      {c.get('DomainList') or '（空）'}", "·")
        say(f"空 Referer {c.get('EmptyReferConfiguration', '?')}", "·")
        return 0

    if args.off:
        conf = {"Status": "Disabled"}
    else:
        conf = {
            "Status": "Enabled",
            "RefererType": "White-List",
            "DomainList": args.domains,
            "EmptyReferConfiguration": "Allow",   # 地址栏直接开也要能开
        }
    try:
        client.put_bucket_referer(Bucket=bucket, RefererConfiguration=conf)
    except Exception as e:
        sys.exit(f"  设置失败：{str(e)[:200]}")

    say("已保存", "✓")
    r = client.get_bucket_referer(Bucket=bucket)
    c = (r or {}).get("RefererConfiguration") or {}
    say(f"状态 {c.get('Status')}　域名 {c.get('DomainList')}　"
        f"空 Referer {c.get('EmptyReferConfiguration')}", "★")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
