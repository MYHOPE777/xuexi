#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端验证站点密码：本地起服务器 + 真浏览器，输错一次、输对一次。

用法：
    python tools/e2e_password.py <正确密码> [错误密码]

默认测本地 dist/（会自己起一个 http.server）。
想测线上，加环境变量 E2E_BASE：

    E2E_BASE=https://xuexi.bzfeicui.com python tools/e2e_password.py <密码> [旧密码]

为什么要真浏览器跑一遍：
  · 加密算法在浏览器里跑（WebCrypto），跟 Python 那边是两套实现
  · 密码框、记住密码、解密失败的提示，都只有真浏览器才测得到

需要 playwright + 本机装了 Chrome：
    pip install playwright
    （用 channel="chrome"，不用另外下 Chromium）

截图会存到 _shots/ 下。
"""
import os
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from _site import say  # noqa: E402

DIST = os.path.join(ROOT, "dist")
PORT = 8899
BASE = f"http://127.0.0.1:{PORT}"
SHOTS = os.path.join(ROOT, "_shots")


def main():
    if len(sys.argv) < 2:
        print()
        print("  用法：python tools/e2e_password.py <正确密码> [错误密码]")
        print("  密码不写进代码（仓库公开），每次都要传。")
        print()
        return 1

    good = sys.argv[1]
    bad = sys.argv[2] if len(sys.argv) > 2 else ""
    expect_eps = int(os.environ.get("E2E_EPS", "0"))  # 0 = 不检查集数
    remote = (os.environ.get("E2E_BASE") or "").strip().rstrip("/")

    srv = None
    if remote:
        base = remote
        say(f"测线上站点：{base}", "▸")
    else:
        if not os.path.isdir(DIST):
            say("没有 dist/，先跑 python package.py --password <密码>", "✗")
            return 1
        if not os.path.exists(os.path.join(DIST, "data.enc")) \
                and not os.path.exists(os.path.join(DIST, "gate.json")):
            say("dist/ 里既没有 data.enc 也没有 gate.json —— 这说明没设密码，"
                "先跑 python setpass.py <密码>", "✗")
            return 1
        base = BASE
        srv = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(PORT), "--bind", "127.0.0.1"],
            cwd=DIST, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.5)

    os.makedirs(SHOTS, exist_ok=True)

    ok = True

    def step(name, passed, extra=""):
        nonlocal ok
        if not passed:
            ok = False
        print(f"  {'✓' if passed else '✗'} {name}" + (f"   {extra}" if extra else ""))

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            ctx = browser.new_context(viewport={"width": 1180, "height": 820},
                                      locale="zh-CN")
            page = ctx.new_page()
            errs, bad404 = [], []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("response", lambda r: bad404.append(f"{r.status} {r.url}")
                    if r.status >= 400 else None)

            print()
            print(f"  打开 {base}/index.html …")
            page.goto(base + "/index.html", wait_until="domcontentloaded")

            page.wait_for_selector("#cpLock", state="visible", timeout=15000)
            step("密码框出现", True)
            page.screenshot(path=os.path.join(SHOTS, "pw1-lock.png"))

            if bad:
                page.fill("#cpLockInput", bad)
                page.click("#cpLockBtn")
                page.wait_for_function(
                    "() => (document.getElementById('cpLockErr')||{}).textContent"
                    "      && document.getElementById('cpLockErr').textContent"
                    "         .includes('不对')", timeout=15000)
                step("错误密码被拒绝", page.is_visible("#cpLock"),
                     f'提示="{page.inner_text("#cpLockErr")}"')
                page.screenshot(path=os.path.join(SHOTS, "pw2-wrong.png"))

            page.fill("#cpLockInput", good)
            page.click("#cpLockBtn")
            page.wait_for_selector("#cpLock", state="hidden", timeout=20000)
            step("正确密码解开锁", True)

            page.wait_for_function(
                "() => document.querySelectorAll('#epList li').length > 0",
                timeout=15000)
            n = page.eval_on_selector_all("#epList li", "els => els.length")
            course = page.inner_text("#courseName")
            step("课程列表渲染", expect_eps in (0, n),
                 f"{n} 集  课程名={course}")
            for t in page.eval_on_selector_all(
                    "#epList li",
                    "els => els.map(e => e.innerText.replace(/\\s+/g,' ').trim())"):
                print(f"      {t}")

            page.wait_for_function(
                "() => document.querySelectorAll('#subsList li').length > 0",
                timeout=15000)
            cues = page.eval_on_selector_all("#subsList li", "els => els.length")
            step("第一集字幕渲染", cues > 0, f"{cues} 句")

            page.screenshot(path=os.path.join(SHOTS, "pw3-unlocked.png"))
            step("浏览器无 JS 报错", not errs, "" if not errs else str(errs[:2]))
            if bad404:
                print("      有 4xx 资源：")
                for u in dict.fromkeys(bad404):
                    print(f"        {u}")
                say("按需检查（404 的 data.json 属于正常，加密发布本来就没有它）", "▸")

            ctx.close()
            browser.close()
    except Exception as e:
        ok = False
        print(f"  ✗ 异常：{type(e).__name__}: {e}")
    finally:
        if srv:
            srv.terminate()
            try:
                srv.wait(timeout=5)
            except Exception:
                srv.kill()

    print()
    print("  " + ("══ 全部通过 ══" if ok else "── 有失败 ──"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
