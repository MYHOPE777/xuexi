#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""线上站点小工具共用的配置读取。

cos.json 在项目根目录，里面有桶信息、地域和绑定的域名。
这个文件本身被 .gitignore 排除，不会进公开仓库。
"""
import json
import os
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(ROOT, "cos.json")


def say(msg, mark="▸"):
    print(f"  {mark} {msg}")


def load(need_domain=True):
    """读 cos.json。缺文件就提示一次然后退出。"""
    if not os.path.exists(CONFIG_FILE):
        say(f"找不到 {CONFIG_FILE}", "✗")
        say("先复制 cos.json 模板：python cos_deploy.py", "▸")
        sys.exit(1)

    with open(CONFIG_FILE, encoding="utf-8") as f:
        cfg = json.load(f)

    if need_domain and not str(cfg.get("domain", "")).strip():
        say("cos.json 里的 domain 还没填（站点域名）", "✗")
        sys.exit(1)

    return cfg


def base_url(cfg):
    """站点根地址。有自定义域名用域名，没有就拼 COS 默认域名。"""
    domain = (cfg.get("domain") or "").strip().rstrip("/")
    if domain:
        if not domain.startswith("http"):
            domain = "https://" + domain
        return domain

    bucket = cfg.get("bucket", "").strip()
    region = cfg.get("region", "").strip()
    if not bucket or not region:
        say("cos.json 里 bucket / region 没填，也拿不到域名", "✗")
        sys.exit(1)

    # 默认域名：bucket-appid.cos.region.myqcloud.com
    host = f"{bucket}.cos-website.{region}.myqcloud.com" \
        if os.environ.get("COS_WEBSITE") else \
        f"{bucket}.cos.{region}.myqcloud.com"
    return "https://" + host


def join(base, path):
    """拼 URL，路径里的中文/空格做百分号编码。"""
    return base + "/" + urllib.parse.quote(path.lstrip("/"))
