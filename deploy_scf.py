#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""部署学习数据收集的云函数（可选工具）。

不部署也能用 —— 学员点「导出学习记录」把 json 发给你，
再跑 merge_study_log.py 合并就行。

这个脚本是给「想自动汇总」的人用的。前提：密钥要能操作 SCF。
现在 keys.env 里那把只能操作 COS，调 SCF 会报 UnauthorizedOperation，
得先去控制台给子用户加 QcloudSCFFullAccess。

用法：
    python deploy_scf.py --check     # 先看有没有权限
    python deploy_scf.py --deploy    # 打包上传
    python deploy_scf.py --info      # 看函数现在什么状态
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

FUNC_DIR = os.path.join(HERE, "cloud", "collect")
FUNC_NAME = "course-collect"


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def creds():
    import envfile
    envfile.load()
    sid = os.environ.get("COS_SECRET_ID", "")
    skey = os.environ.get("COS_SECRET_KEY", "")
    region = os.environ.get("COS_REGION", "ap-chengdu")
    bucket = os.environ.get("COS_BUCKET", "")
    return sid, skey, region, bucket


def client(region):
    try:
        from tencentcloud.common import credential
        from tencentcloud.scf.v20180416 import scf_client
    except ImportError:
        raise SystemExit(
            "  没装腾讯云 SDK：\n"
            "    pip install tencentcloud-sdk-python-common tencentcloud-sdk-python-scf")
    sid, skey, _r, _b = creds()
    if not sid or not skey:
        raise SystemExit("  keys.env 里没有 COS_SECRET_ID / COS_SECRET_KEY")
    return scf_client.ScfClient(credential.Credential(sid, skey), region)


def do_check():
    sid, skey, region, bucket = creds()
    print()
    say(f"地域 {region}  桶 {bucket}")
    cli = client(region)
    from tencentcloud.common.exception.tencent_cloud_sdk_exception import (
        TencentCloudSDKException)
    from tencentcloud.scf.v20180416 import models
    try:
        req = models.ListFunctionsRequest()
        req.Limit = 20
        resp = cli.ListFunctions(req)
        j = json.loads(resp.to_json_string())
        say(f"有权限，当前 {j.get('TotalCount', 0)} 个函数", "✓")
        for f in j.get("Functions") or []:
            print(f"      {f.get('FunctionName')}  {f.get('Runtime')}")
        print()
        say("可以跑 --deploy 了", "▸")
    except TencentCloudSDKException as e:
        print()
        say(f"{e.code}: {str(e.message)[:120]}", "✗")
        print()
        say("没有云函数权限。去控制台给这把密钥的子用户加策略：", "▸")
        say("  腾讯云 → 访问管理 → 用户 → 关联策略 → QcloudSCFFullAccess")
        print()
        say("或者不改权限，直接用控制台建函数，步骤见：", "▸")
        say("  cloud/collect/DEPLOY.md")
    print()
    return 0


def make_zip():
    """把 index.js 和 node_modules 打进一个 zip。

    cos-nodejs-sdk-v5 不小，所以先在本地装好再打包。
    没装也没关系 —— 控制台可以「在线安装依赖」。
    """
    out = os.path.join(HERE, "_scf.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for root, _dirs, files in os.walk(FUNC_DIR):
            for n in files:
                if n in ("DEPLOY.md",):
                    continue
                p = os.path.join(root, n)
                z.write(p, os.path.relpath(p, FUNC_DIR))
    return out


def do_deploy():
    sid, skey, region, bucket = creds()
    if not bucket:
        raise SystemExit("  keys.env 里没有 COS_BUCKET")
    zp = make_zip()
    size = os.path.getsize(zp)
    print()
    say(f"打包好了 {os.path.basename(zp)}  {size/1024:.0f} KB")

    cli = client(region)
    from tencentcloud.common.exception.tencent_cloud_sdk_exception import (
        TencentCloudSDKException)
    from tencentcloud.scf.v20180416 import models

    env_vars = {
        "COS_BUCKET": bucket,
        "COS_REGION": region,
        "LOG_PREFIX": "study-logs/",
        "ALLOW_ORIGIN": os.environ.get("COS_DOMAIN", "*"),
    }

    import base64
    with open(zp, "rb") as f:
        code_b64 = base64.b64encode(f.read()).decode()

    try:
        req = models.CreateFunctionRequest()
        req.FunctionName = FUNC_NAME
        req.Runtime = "Nodejs18.15"
        req.Handler = "index.main_handler"
        req.MemorySize = 128
        req.Timeout = 10
        req.Code = {"ZipFile": code_b64}
        req.Environment = {"Variables": env_vars}
        resp = cli.CreateFunction(req)
        say(f"建好了：{resp.FunctionName if hasattr(resp,'FunctionName') else FUNC_NAME}", "✓")
        print()
        say("还差两步（控制台做）：", "▸")
        say("  ① 函数配置 → 执行角色要给可写 COS 的权限")
        say("  ② 触发器 → 加「API 网关触发器」，请求方法 POST + OPTIONS")
    except TencentCloudSDKException as e:
        print()
        say(f"{e.code}: {str(e.message)[:140]}", "✗")
        if "Unauthorized" in str(e.code):
            say("没有权限，看 cloud/collect/DEPLOY.md 里的控制台建法", "▸")
    finally:
        try:
            os.remove(zp)
        except Exception:
            pass
    print()
    return 0


def do_info():
    sid, skey, region, _b = creds()
    cli = client(region)
    from tencentcloud.common.exception.tencent_cloud_sdk_exception import (
        TencentCloudSDKException)
    from tencentcloud.scf.v20180416 import models
    try:
        req = models.GetFunctionRequest()
        req.FunctionName = FUNC_NAME
        resp = cli.GetFunction(req)
        j = json.loads(resp.to_json_string())
        say(f"{FUNC_NAME} 存在", "✓")
        print(f"      运行环境 {j.get('Runtime')}  内存 {j.get('MemorySize')}MB")
        print(f"      环境变量 {list(((j.get('Environment') or {}).get('Variables') or {}).keys())}")
    except TencentCloudSDKException as e:
        say(f"{e.code}: {str(e.message)[:110]}", "✗")
    print()
    return 0


def main():
    ap = argparse.ArgumentParser(description="部署学习数据收集云函数")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="看有没有权限")
    g.add_argument("--deploy", action="store_true", help="部署")
    g.add_argument("--info", action="store_true", help="看函数状态")
    args = ap.parse_args()

    print()
    print("  " + "═" * 58)
    print("  学习数据收集 · 云函数")
    print("  " + "═" * 58)
    if args.check:
        return do_check()
    if args.deploy:
        return do_deploy()
    return do_info()


if __name__ == "__main__":
    sys.exit(main())
