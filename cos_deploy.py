#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
一键上传到腾讯云 COS

准备：在同目录建 cos.json（第一次运行会自动生成模板）

用法：
    python cos_deploy.py --check      # 只检查配置和连通性
    python cos_deploy.py              # 上传 dist/ 全部文件
    python cos_deploy.py --dir dist-single   # 上传别的目录

会自动做的事：
    · 按扩展名设对 Content-Type
    · 给 sw.js / data.json / *.html 设 no-cache（不然更新不生效）
    · assets/ 设 1 小时缓存
    · 上传完打印访问地址
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# 读 keys.env（密钥集中在那一个文件里，换机器拷一份就够）
try:
    sys.path.insert(0, HERE)
    import envfile
    envfile.load()
except Exception:
    pass
CONFIG_FILE = os.path.join(HERE, "cos.json")

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


# 扩展名 → MIME（补充 Python 自带的不足）
MIME_FIX = {
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".mp4": "video/mp4",
    ".srt": "text/plain; charset=utf-8",
}

# 这些文件内容会变，必须让浏览器每次问服务器
# 注意：assets/*.js 也算在内 —— 不设的话改了代码用户一小时才看到
NO_CACHE_EXT = {".html", ".js", ".css", ".json", ".webmanifest", ".txt", ".md", ".enc"}
NO_CACHE = {"sw.js", "data.json", "index.html", "review.html",
            "manifest.webmanifest", "data.demo.json"}

TEMPLATE = {
    "secret_id": "",
    "secret_key": "",
    "bucket": "your-bucket-1250000000",
    "region": "ap-guangzhou",
    "domain": "https://course.example.com",
    "_说明": "secret_id / secret_key 在 https://console.cloud.tencent.com/cam/capi 生成",
    "_region": "地域看你的存储桶，如 ap-guangzhou / ap-beijing / ap-chengdu",
    "_domain": "绑定的自定义域名，没有就留空",
}


ENV_FIELDS = {
    "secret_id": "COS_SECRET_ID",
    "secret_key": "COS_SECRET_KEY",
    "bucket": "COS_BUCKET",
    "region": "COS_REGION",
    "domain": "COS_DOMAIN",
}


def load_config(require_creds=True):
    """读 cos.json；某几项空着就用环境变量补上。

    这样可以把密钥全放在一个 keys.env 里，不用再往代码目录塞一份。
    环境变量只补空位，不会覆盖 cos.json 里填好的值。
    """
    exists = os.path.exists(CONFIG_FILE)
    cfg = {}
    if exists:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            cfg = json.load(f)

    for field, env_name in ENV_FIELDS.items():
        if not str(cfg.get(field, "")).strip():
            v = os.environ.get(env_name, "").strip()
            if v:
                cfg[field] = v

    if not exists and not str(cfg.get("secret_id", "")).strip():
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(TEMPLATE, f, ensure_ascii=False, indent=2)
        print()
        say(f"已生成配置模板：{CONFIG_FILE}", "★")
        say("去 https://console.cloud.tencent.com/cam/capi 拿 SecretId / SecretKey 填进去", "▸")
        say("或者设环境变量 COS_SECRET_ID / COS_SECRET_KEY / COS_BUCKET / COS_REGION", "▸")
        say("然后重新运行本脚本", "▸")
        print()
        sys.exit(0)

    need = ("secret_id", "secret_key", "bucket", "region") if require_creds \
        else ("bucket", "region")
    for k in need:
        if not str(cfg.get(k, "")).strip():
            say(f"cos.json 里 {k} 还没填（环境变量 {ENV_FIELDS[k]} 也没设）", "✗")
            if k in ("secret_id", "secret_key"):
                say("去 https://console.cloud.tencent.com/cam/capi 生成", "▸")
            sys.exit(1)
    return cfg


# 没有扩展名、但要按 html 处理的文件
NO_EXT_HTML = {"report"}


def mime_of(path):
    # 先看是不是这种「没扩展名但其实是网页」的
    if os.path.basename(path) in NO_EXT_HTML:
        return "text/html; charset=utf-8"
    ext = os.path.splitext(path)[1].lower()
    if ext in MIME_FIX:
        return MIME_FIX[ext]
    guess, _ = mimetypes.guess_type(path)
    return guess or "application/octet-stream"


def cache_of(key):
    name = os.path.basename(key)
    ext = os.path.splitext(key)[1].lower()
    # 代码和内容类：每次都问服务器（没变的话返回 304，很省）
    if name in NO_CACHE or name in NO_EXT_HTML or ext in NO_CACHE_EXT:
        return "no-cache, must-revalidate"
    # 图片：缓存一天
    return "public, max-age=86400"


def collect(dist):
    out = []
    for root, _dirs, files in os.walk(dist):
        for n in files:
            if n in ("__pycache__", ".DS_Store", "Thumbs.db"):
                continue
            p = os.path.join(root, n)
            key = os.path.relpath(p, dist).replace("\\", "/")
            out.append((key, p))
    out.sort(key=lambda x: x[0])
    return out


def main():
    ap = argparse.ArgumentParser(description="上传到腾讯云 COS")
    ap.add_argument("--dir", default="dist", help="要上传的目录（默认 dist）")
    ap.add_argument("--check", action="store_true", help="只检查配置，不上传")
    ap.add_argument("--dry", action="store_true", help="只列出要传的文件")
    ap.add_argument("--prune", action="store_true",
                    help="删掉云端本地没有的文件（换加密版时必须加，不然旧明文还在）")
    args = ap.parse_args()

    cfg = load_config(require_creds=not args.dry)

    try:
        from qcloud_cos import CosConfig, CosS3Client
    except ImportError:
        sys.exit("  缺少 cos-python-sdk-v5：pip install cos-python-sdk-v5")

    dist = args.dir if os.path.isabs(args.dir) else os.path.join(HERE, args.dir)
    if not os.path.isdir(dist):
        sys.exit(f"  目录不存在：{dist}\n  先跑 python package.py")

    files = collect(dist)
    if not files:
        sys.exit("  目录是空的")

    bucket = cfg["bucket"]
    region = cfg["region"]
    domain = (cfg.get("domain") or "").rstrip("/")

    print()
    print(f"  存储桶 : {bucket}  ({region})")
    print(f"  本地上传: {dist}")
    print(f"  文件数 : {len(files)}")
    if domain:
        print(f"  访问地址: {domain}")
    print("  " + "─" * 56)

    if args.dry:
        for key, p in files:
            print(f"  {key:<30} {os.path.getsize(p)/1024:>7.1f} KB   "
                  f"cache={cache_of(key).split(',')[0]}")
        print()
        return

    try:
        client = CosS3Client(CosConfig(
            Region=region,
            SecretId=cfg["secret_id"],
            SecretKey=cfg["secret_key"],
            Scheme="https",
        ))
    except Exception as e:
        sys.exit(f"  客户端初始化失败：{e}")

    if args.check:
        try:
            # 用 list_objects 探测权限（HeadBucket 不在 QcloudCOSDataFullControl 里）
            client.list_objects(Bucket=bucket, MaxKeys=1)
            say("连接正常 ✓", "✓")
        except Exception as e:
            say(f"连接失败：{str(e)[:200]}", "✗")
            sys.exit(1)
        say("配置没问题，可以上传了", "★")
        return

    ok = fail = 0
    for i, (key, p) in enumerate(files, 1):
        try:
            with open(p, "rb") as f:
                client.put_object(
                    Bucket=bucket,
                    Body=f,
                    Key=key,
                    ContentType=mime_of(p),
                    CacheControl=cache_of(key),
                )
            ok += 1
            sys.stdout.write(f"\r      上传 {i}/{len(files)}  {key:<28}")
            sys.stdout.flush()
        except Exception as e:
            fail += 1
            print()
            say(f"{key} 失败：{e}", "✗")
    print()

    # 清掉旧版本残留？不做——风险大，宁可留着

    # 这些前缀是「数据」，不是「网站文件」，--prune 绝对不能碰。
    # 踩过一次：--prune 把 study-logs/ 里学员上报的记录全删了。
    # media/ 是课程音视频（比如扫地僧那门的 m4a），
    # 不在 dist 里但要留着，--prune 绝对不能删
    PROTECTED = ("study-logs/", "scf/", "backup/", "logs/", "media/")

    # 清掉云端多出来的文件（比如换成加密版后，旧的明文 data.json）
    if args.prune:
        print()
        say("检查云端多余文件…", "▸")
        try:
            local_keys = {k for k, _ in files}
            remote, marker = [], ""
            while True:
                r = client.list_objects(Bucket=bucket, MaxKeys=1000,
                                        Marker=marker) if marker \
                    else client.list_objects(Bucket=bucket, MaxKeys=1000)
                batch = r.get("Contents") or []
                remote.extend(o["Key"] for o in batch)
                if not r.get("IsTruncated") == "true" or not batch:
                    break
                marker = batch[-1]["Key"]

            keep = [k for k in remote
                    if k not in local_keys
                    and any(k.startswith(p) for p in PROTECTED)]
            if keep:
                say(f"跳过 {len(keep)} 个数据文件（study-logs 之类）", "▸")
            extra = [k for k in remote
                     if k not in local_keys
                     and not any(k.startswith(p) for p in PROTECTED)]
            if not extra:
                say("云端没有多余文件", "✓")
            else:
                for k in extra:
                    client.delete_object(Bucket=bucket, Key=k)
                    say(f"已删除 {k}", "−")
                say(f"共清理 {len(extra)} 个", "✓")
        except Exception as e:
            say(f"清理失败：{str(e)[:160]}", "!")

    print()
    print("  " + "─" * 56)
    say(f"上传完成：成功 {ok}，失败 {fail}", "★" if not fail else "!")

    if domain:
        print()
        say("现在可以访问：", "▸")
        print(f"    {domain}/")
        print(f"    {domain}/review.html")
        print()

    # 提示常见问题
    print("  如果是第一次部署，可能还要做两件事：")
    print("    ① DNS 加 CNAME 记录，指向 cos-website 域名（不是普通域名）")
    print("    ② COS 里把自定义域名的源站类型改成「静态网站源站」")

    if fail:
        sys.exit(1)


if __name__ == "__main__":
    main()
