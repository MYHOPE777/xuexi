#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用真浏览器验页面能不能跑起来（单次运行、结果回传，不玩虚拟时间）。

为什么这么绕：
    · --dump-dom 在虚拟时间用完时立刻抓，解密（PBKDF2 25 万次）还没跑完 → 空页面
    · 分两次加载要共用 Chrome profile，进程被杀后 profile 被锁 → 第二次卡死
    所以：本地起一个能接 POST 的小服务器，页面自己把状态回传过来。

用法：
    python tools/browser_check.py --course weike --password-env SITE_PASSWORD
    python tools/browser_check.py --course sds --password-env SITE_PASSWORD --wait 25
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]

PROBE = r"""
<script>
(function () {
  var t0 = Date.now(), sent = false;
  function report(state) {
    if (sent) return;
    sent = true;
    var v = document.getElementById('video');
    var nv = document.getElementById('noVideo');
    var src = String((v && v.getAttribute('src')) || '');
    var out = {
      state: state,
      course: ((document.getElementById('courseName') || {}).textContent || '').trim(),
      episodes: document.querySelectorAll('#epList li').length,
      noVideoHidden: nv ? nv.hidden : null,
      signed: src.indexOf('q-signature') >= 0,
      srcHead: src.slice(0, 46),
      cueRows: document.querySelectorAll('#subsList li').length,
      err: v && v.error ? v.error.code : 0,
      hasSigner: !!window.__STUDY_LOG_URL__,
      srcLen: src.length,
      rateOpts: Array.prototype.map.call(
        document.querySelectorAll('#rate option'), function (o) { return o.value; }
      ).join(','),
      bodyHead: (document.body.innerText || '').replace(/\s+/g, ' ').slice(0, 100),
      ms: Date.now() - t0
    };
    try {
      fetch('/__probe', { method: 'POST', body: JSON.stringify(out),
                          headers: { 'Content-Type': 'application/json' } });
    } catch (e) {}
  }
  var t = setInterval(function () {
    if (document.querySelectorAll('#epList li').length > 0) {
      clearInterval(t);
      // 再等 3 秒：视频地址要等签名回来才赋值，早报会看到"没签名"
      setTimeout(function () { report('ok'); }, 3000);
    } else if (Date.now() - t0 > 40000) {
      clearInterval(t); report('timeout');
    }
  }, 400);

  // 直接问一次签名接口，把失败原因带回来
  setTimeout(function () {
    var base = window.__STUDY_LOG_URL__;
    var testKey = window.__TESTKEY__ || '';
    if (!base || !testKey) {
      try { fetch('/__probe', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ state: 'signtest', why: 'no base/key',
                               base: !!base, key: testKey.slice(0, 20) }) }); } catch (e) {}
      return;
    }
    fetch(base, { method: 'POST', headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ action: 'sign', keys: [testKey] }) })
      .then(function (r) { return r.text().then(function (t) {
        var out = { state: 'signtest', status: r.status, body: t.slice(0, 200) };
        try { var j = JSON.parse(t); out.gotUrl = !!(j.urls && j.urls[testKey]); } catch (e) {}
        fetch('/__probe', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify(out) });
      }); })
      .catch(function (e) {
        fetch('/__probe', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ state: 'signtest', status: 'ERR', body: String(e) }) });
      });
  }, 1500);
  window.addEventListener('error', function (e) {
    try {
      fetch('/__probe', { method: 'POST',
        body: JSON.stringify({ state: 'jserr', msg: String(e.message) }),
        headers: { 'Content-Type': 'application/json' } });
    } catch (x) {}
  });
})();
</script>
"""

CAPTURED = []
DONE = threading.Event()


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        if self.path != "/__probe":
            self.send_error(404)
            return
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n)
        try:
            CAPTURED.append(json.loads(raw.decode("utf-8")))
        except Exception:
            CAPTURED.append({"state": "unparsable", "raw": raw[:200].hex()})
        self.send_response(204)
        self.end_headers()
        if any(c.get("state") in ("ok", "timeout") for c in CAPTURED):
            DONE.set()


def pick_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def chrome_path():
    for c in CHROME_CANDIDATES:
        if c and os.path.isfile(c):
            return c
    return ""


def read_env_file(name):
    p = os.path.join(HERE, "keys.env")
    if not name or not os.path.isfile(p):
        return ""
    for line in open(p, encoding="utf-8-sig", errors="replace"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if k.strip() == name:
                return v.strip()
    return ""


def main():
    ap = argparse.ArgumentParser(description="无头浏览器验页面")
    ap.add_argument("--course", default="weike")
    ap.add_argument("--password-env", default="")
    ap.add_argument("--wait", type=int, default=40, help="最多等多少秒（拿到结果会提前结束）")
    ap.add_argument("--keep", action="store_true", help="保留临时目录，方便排查")
    args = ap.parse_args()

    src = os.path.join(HERE, "dist", args.course)
    if not os.path.isdir(src):
        sys.exit(f"  没有 {src}")
    chrome = chrome_path()
    if not chrome:
        sys.exit("  找不到 Chrome/Edge")

    tmp = os.path.join(HERE, f"_bcheck_{args.course}")
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src, tmp)
    for junk in ("gate.json",):
        p = os.path.join(tmp, junk)
        if os.path.isfile(p):
            os.remove(p)

    inject = ""
    signer = read_env_file("STUDY_LOG_URL")
    if signer:
        inject += f'<script>window.__STUDY_LOG_URL__="{signer}";</script>'
    # 拿这门课第一集的媒体 key（源数据里是本地路径，拼成云上的 key）
    try:
        import json as _json
        dp = os.path.join(HERE, "courses", args.course, "data.json")
        d = _json.load(open(dp, encoding="utf-8"))
        e0 = (d.get("episodes") or [{}])[0]
        u = (e0.get("audio") if d.get("audioOnly") else e0.get("videoWeb")) \
            or e0.get("videoWeb") or e0.get("audio") or ""
        name = str(u).replace("\\", "/").rsplit("/", 1)[-1].strip()
        key = f"media/{args.course}/{name}" if name else ""
        inject += f'<script>window.__TESTKEY__={_json.dumps(key, ensure_ascii=False)};</script>'
    except Exception as exc:
        print("  （拿不到测试 key：", exc, "）")
    pw = read_env_file(args.password_env)
    if pw:
        inject += ('<script>try{localStorage.setItem("cp.pw",'
                   + repr(pw).replace("'", '"') + ');}catch(e){}</script>')

    idx = os.path.join(tmp, "index.html")
    html = open(idx, encoding="utf-8").read()
    pos = html.find("<head>")
    html = (html[:pos + 6] + inject + html[pos + 6:]) if pos >= 0 else inject + html
    html = html.replace("</body>", PROBE + "</body>")
    open(idx, "w", encoding="utf-8").write(html)

    port = pick_port()
    os.chdir(tmp)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()

    base = f"http://127.0.0.1:{port}"
    prof = os.path.join(tmp, "_prof")
    chrome_proc = subprocess.Popen(
        [chrome, "--headless=new", "--disable-gpu", "--no-first-run",
         "--disable-web-security", "--autoplay-policy=no-user-gesture-required",
         "--user-data-dir=" + prof, "--window-size=1400,900",
         "--remote-debugging-port=" + str(pick_port()), base + "/"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        DONE.wait(timeout=args.wait)
    finally:
        chrome_proc.terminate()
        try:
            chrome_proc.wait(timeout=8)
        except Exception:
            chrome_proc.kill()
        httpd.shutdown()
        os.chdir(HERE)
        if args.keep:
            print(f"  （临时目录保留在 {tmp}）")
        else:
            shutil.rmtree(tmp, ignore_errors=True)

    if not CAPTURED:
        print(f"  {args.wait} 秒内没收到回传（页面可能根本没跑起来）")
        if args.keep:
            shown = open(os.path.join(tmp, "index.html"), encoding="utf-8").read()[:600]
            print("  index.html 开头：", shown.replace("\n", " ")[:500])
        return 1
    main_res = [c for c in CAPTURED if c.get("state") in ("ok", "timeout")]
    print("  页面状态:", json.dumps(main_res[0] if main_res else CAPTURED[-1],
                                  ensure_ascii=False))
    errs = [c for c in CAPTURED if c.get("state") == "jserr"]
    for e in errs[:3]:
        print("  页面报错:", e.get("msg"))
    sign = [c for c in CAPTURED if c.get("state") == "signtest"]
    for s in sign[:2]:
        print("  签名接口:", json.dumps(s, ensure_ascii=False)[:400])
    return 0


if __name__ == "__main__":
    sys.exit(main())
