#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一条命令把云函数配好：传代码、加依赖、设环境变量、拿网址。

前提：密钥要有 QcloudSCFFullAccess 权限。
没有就去加：控制台 → 访问管理 → 用户 → 关联策略 → 搜 QcloudSCFFullAccess

用法：
    python setup_scf.py            # 全自动
    python setup_scf.py --check    # 只看现状，不改
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    import envfile
    envfile.load()
except Exception:
    pass

FUNC_DIR = os.path.join(HERE, "cloud", "collect")
ALLOW_ORIGIN = os.environ.get("COS_DOMAIN", "") or "*"
FUNC_NAME = "course-collect"


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def creds():
    sid = os.environ.get("COS_SECRET_ID", "").strip()
    skey = os.environ.get("COS_SECRET_KEY", "").strip()
    region = os.environ.get("COS_REGION", "ap-chengdu").strip()
    bucket = os.environ.get("COS_BUCKET", "").strip()
    domain = os.environ.get("COS_DOMAIN", "").strip()
    if not sid or not skey:
        raise SystemExit("  keys.env 里没有 COS_SECRET_ID / COS_SECRET_KEY")
    return sid, skey, region, bucket, domain


def make_client(region):
    try:
        from tencentcloud.common import credential
        from tencentcloud.scf.v20180416 import scf_client
        from tencentcloud.common.exception.tencent_cloud_sdk_exception import (
            TencentCloudSDKException)
    except ImportError:
        raise SystemExit(
            "  没装腾讯云 SDK：\n"
            "    pip install tencentcloud-sdk-python-common tencentcloud-sdk-python-scf")
    sid, skey, _r, _b, _d = creds()
    return (scf_client.ScfClient(credential.Credential(sid, skey), region),
            TencentCloudSDKException)


def build_zip():
    """把 index.js + node_modules 打成 zip。依赖一起带上，云端不用再装。"""
    out = os.path.join(HERE, "_scf_deploy.zip")
    nm = os.path.join(FUNC_DIR, "node_modules")
    if not os.path.isdir(nm):
        raise SystemExit(
            "  没装依赖。先跑：\n"
            "    cd cloud/collect && npm install cos-nodejs-sdk-v5")
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(FUNC_DIR, "index.js"), "index.js")
        for root, _dirs, files in os.walk(nm):
            for f in files:
                p = os.path.join(root, f)
                z.write(p, os.path.join("node_modules",
                                        os.path.relpath(p, nm)))
                n += 1
    return out, n


def get_function(cli, Exc):
    from tencentcloud.scf.v20180416 import models
    req = models.GetFunctionRequest()
    req.FunctionName = FUNC_NAME
    try:
        return json.loads(cli.GetFunction(req).to_json_string())
    except Exc as e:
        if "ResourceNotFound" in str(e.code):
            return None
        if "UnauthorizedOperation" in str(e.code):
            raise NoPerm()
        raise


class NoPerm(Exception):
    """密钥没云函数权限。"""


def hint_perm():
    print()
    say("密钥没有云函数权限。去加一下，2 分钟：", "✗")
    print()
    print("    ① 控制台搜「访问管理」→ 用户 → 用户列表")
    print("    ② 找到 SecretId 是 AKIDENJ2… 那个子用户")
    print("    ③ 右侧「关联策略」")
    print("    ④ 搜索框输入  QcloudSCFFullAccess  勾上 → 确定")
    print()
    say("加完等 1 分钟生效，再跑一次这条命令", "▸")
    print()


def main():
    global FUNC_NAME
    ap = argparse.ArgumentParser(description="一条命令配好云函数")
    ap.add_argument("--check", action="store_true", help="只看现状")
    ap.add_argument("--name", default=FUNC_NAME)
    args = ap.parse_args()

    FUNC_NAME = args.name

    sid, skey, region, bucket, domain = creds()
    cli, Exc = make_client(region)

    print()
    print("  " + "═" * 60)
    print("  配置学习数据收集云函数")
    print("  " + "═" * 60)
    say(f"地域 {region}   桶 {bucket}")

    # ── ① 看函数在不在 ──
    try:
        fn = get_function(cli, Exc)
    except NoPerm:
        hint_perm()
        return 1
    if not fn:
        say(f"找不到函数 {FUNC_NAME}", "✗")
        say("先去控制台建一个：函数服务 → 新建 → 从头开始 → Web 函数", "▸")
        print()
        return 1
    say(f"函数存在，运行环境 {fn.get('Runtime')}，"
        f"内存 {fn.get('MemorySize')}MB，超时 {fn.get('Timeout')}秒", "✓")

    if args.check:
        env = ((fn.get("Environment") or {}).get("Variables") or {})
        say(f"环境变量：{list(env.keys()) or '（空）'}")
        say(f"运行角色：{fn.get('Role') or '（无）'}")
        url = (fn.get("FunctionUrl") or {}) if isinstance(fn.get("FunctionUrl"), dict) else {}
        say(f"函数 URL：{url.get('Url') or '（看「函数 URL」页面）'}")
        print()
        return 0

    # ── ② 打包并上传代码 ──
    print()
    zp, n = build_zip()
    size = os.path.getsize(zp)
    say(f"打包 {os.path.basename(zp)}  {size/1024:.0f} KB，{n} 个文件", "▸")

    from tencentcloud.scf.v20180416 import models
    with open(zp, "rb") as f:
        code_b64 = base64.b64encode(f.read()).decode()
    try:
        req = models.UpdateFunctionCodeRequest()
        req.FunctionName = FUNC_NAME
        req.Handler = "index.main_handler"
        req.ZipFile = code_b64
        cli.UpdateFunctionCode(req)
        say("代码已上传（含 node_modules）", "✓")
    except Exc as e:
        say(f"上传失败 {e.code}: {str(e.message)[:120]}", "✗")
        os.remove(zp)
        return 1
    finally:
        try:
            os.remove(zp)
        except Exception:
            pass

    # ── ③ 环境变量 ──
    env_vars = {
        "COS_BUCKET": bucket,
        "COS_REGION": region,
        "LOG_PREFIX": "study-logs/",
        "ALLOW_ORIGIN": domain or "*",
        # 媒体签名：media/ 下是私有对象，浏览器要带签名才播得了
        "MEDIA_DOMAIN": (domain or "").replace("https://", "").replace("http://", ""),
        "SIGN_EXPIRE": "21600",          # 签名有效期 6 小时
        # 没有运行角色的时候，靠这两个长期密钥访问 COS。
        # 配了角色的话代码会优先用运行时注入的临时密钥，这两个就不生效。
        "COS_SECRET_ID": sid,
        "COS_SECRET_KEY": skey,
    }
    # 刚上传完代码，函数是 Updating 状态，这时候改配置会被拒。
    # 等一会儿重试几次。
    ok_env = False
    for attempt in range(6):
        try:
            req = models.UpdateFunctionConfigurationRequest()
            req.FunctionName = FUNC_NAME
            req.MemorySize = 128
            req.Timeout = 20
            # SDK 这里要的是对象数组，不是字典
            req.Environment = {
                "Variables": [{"Key": k, "Value": str(v)}
                              for k, v in env_vars.items()]
            }
            cli.UpdateFunctionConfiguration(req)
            ok_env = True
            break
        except Exc as e:
            msg = str(e.message)
            if "Updating" in msg or "请稍后重试" in msg:
                say(f"函数还在更新，等 10 秒再试（第 {attempt + 1} 次）", "  ")
                time.sleep(10)
                continue
            say(f"环境变量没设上 {e.code}: {msg[:110]}", "✗")
            break
    if ok_env:
        say(f"环境变量设好了：{list(env_vars.keys())}", "✓")

    # ── ④ 等生效 ──
    say("等配置生效…", "▸")
    for _ in range(20):
        time.sleep(3)
        fn2 = get_function(cli, Exc)
        st = (fn2 or {}).get("Status")
        if st == "Active":
            break
    say("函数状态 Active", "✓")

    # ── ④.5 开外网访问 + 跨域 ──
    # 默认建出来的 URL 只有内网地址，浏览器够不着。
    # 顺带把 CORS 打开，不然网页 POST 会被挡。
    try:
        from tencentcloud.scf.v20180416 import models as M
        req = M.UpdateFunctionUrlRequest()
        req.FunctionName = FUNC_NAME
        req.Enable = "TRUE"
        req.EnableExtranet = True
        req.AuthType = "NONE"
        cfg = M.CORSConfig()
        cfg.Enable = True
        cfg.Origins = [ALLOW_ORIGIN]
        cfg.Methods = ["POST", "OPTIONS"]
        cfg.Headers = ["Content-Type"]
        cfg.MaxAge = 86400
        req.CorsConfig = cfg
        req.EnableSimpleMode = False
        cli.UpdateFunctionUrl(req)
        say("外网访问和跨域都打开了", "✓")
        time.sleep(5)
    except Exception as e:
        e2 = str(e)
        if "has no attribute" in e2:
            say("这个 Python SDK 还没有 FunctionUrl 接口（腾讯云没发布）", "!")
        else:
            say(f"开外网失败：{e2[:110]}", "!")
        say("需要你在控制台点一下：「函数 URL」→ 勾「启用公网访问」→ 保存", "▸")

    # ── ⑤ 拿网址 ──
    # 坑：ListTriggers 拿到的 TriggerDesc 是一整段 JSON 字符串，
    # 里面才藏着真正的域名。以前直接把这段 JSON 写进了 keys.env，
    # 结果网页里的上报网址变成一坨 JSON，签名和学习上报全失效。
    def pick_url(raw):
        s = str(raw or "").strip()
        if not s:
            return ""
        if s.startswith("{"):
            try:
                j = json.loads(s)
            except Exception:
                j = {}
            for nk in ("netConfig", "NetConfig"):
                nc = j.get(nk) or {}
                for uk in ("extranetUrl", "ExtranetUrl",
                           "extranetHTTPUrl", "ExtranetHTTPUrl"):
                    if nc.get(uk):
                        return nc[uk]
        import re as _re
        m = _re.search(r"https?://[A-Za-z0-9._-]+", s)
        return m.group(0) if m else ""

    url = None
    try:
        from tencentcloud.scf.v20180416 import models as M
        c2 = get_function(cli, Exc)
        fu = c2.get("FunctionUrl") if isinstance(c2.get("FunctionUrl"), dict) else {}
        nc = fu.get("NetConfig") or {}
        url = pick_url(nc.get("ExtranetUrl") or nc.get("ExtranetHTTPUrl")
                       or fu.get("Url") or "")
    except Exception:
        pass
    if not url:
        # Web 函数的地址挂在触发器上，也可能是独立的 FunctionUrl 接口
        for attempt in ("GetFunctionUrl", "ListTriggers"):
            try:
                from tencentcloud.scf.v20180416 import models as M
                if attempt == "GetFunctionUrl":
                    req = M.GetFunctionUrlRequest()
                    req.FunctionName = FUNC_NAME
                    j = json.loads(cli.GetFunctionUrl(req).to_json_string())
                    nc2 = j.get("NetConfig") or {}
                    url = pick_url(nc2.get("ExtranetUrl") or nc2.get("ExtranetHTTPUrl")
                                   or j.get("Url") or "")
                else:
                    req = M.ListTriggersRequest()
                    req.FunctionName = FUNC_NAME
                    j = json.loads(cli.ListTriggers(req).to_json_string())
                    for t in j.get("Triggers") or []:
                        cand = t.get("TriggerDesc") or t.get("CustomArgument") or ""
                        got = pick_url(cand)
                        if got:
                            url = got
                            break
                if url:
                    break
            except Exception as e2:
                say(f"{attempt} 拿不到（{str(e2)[:50]}）", "  ")

    print()
    print("  " + "═" * 60)
    if url:
        say(f"函数 URL：{url}", "★")
        # 直接写进 keys.env
        kp = os.path.join(HERE, "keys.env")
        if os.path.exists(kp):
            txt = io.open(kp, encoding="utf-8").read()
            if "STUDY_LOG_URL=" in txt:
                import re
                txt = re.sub(r"(?m)^STUDY_LOG_URL=.*$", f"STUDY_LOG_URL={url}", txt)
            else:
                txt = txt.rstrip() + f"\n\n# 学习数据收集（云函数）\nSTUDY_LOG_URL={url}\n"
            io.open(kp, "w", encoding="utf-8", newline="\n").write(txt)
            say("已写进 keys.env 的 STUDY_LOG_URL", "✓")
    else:
        say("没拿到 URL，去控制台左侧「函数 URL」看一眼", "!")

    print()
    say("接下来：python package.py && python cos_deploy.py --prune", "▸")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
