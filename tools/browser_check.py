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
  var t0 = Date.now(), sent = false, firstSrc = 0;
  // 记录"视频/音频源第一次就位"的时间：临时切片要签上千个分片，慢不慢全看这个数
  var watch = setInterval(function () {
    var v = document.getElementById('video');
    if (v && v.getAttribute('src') && !firstSrc) firstSrc = Date.now() - t0;
    if (firstSrc) clearInterval(watch);
  }, 100);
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
      isBlob: src.indexOf('blob:') === 0,
      mse: !!window.MediaSource,
      hlsLoaded: !!window.Hls,
      hlsOk: !!(window.Hls && window.Hls.isSupported()),
      srcHead: src.slice(0, 46),
      cueRows: document.querySelectorAll('#subsList li').length,
      err: v && v.error ? v.error.code : 0,
      hasSigner: !!window.__STUDY_LOG_URL__,
      srcLen: src.length,
      rateOpts: Array.prototype.map.call(
        document.querySelectorAll('#rate option'), function (o) { return o.value; }
      ).join(','),
      // —— 布局体检（手机上出问题全靠这几个数定位）——
      vw: window.innerWidth,
      vh: window.innerHeight,
      docW: document.documentElement.scrollWidth,
      appCls: (document.getElementById('app') || {}).className || '',
      appCols: (function () {
        var a = document.getElementById('app');
        return a ? getComputedStyle(a).gridTemplateColumns : '';
      })(),
      appRows: (function () {
        var a = document.getElementById('app');
        return a ? getComputedStyle(a).gridTemplateRows : '';
      })(),
      stage: (function () {
        var s = document.getElementById('stage');
        if (!s) return null;
        var r = s.getBoundingClientRect();
        return [Math.round(r.left), Math.round(r.top),
                Math.round(r.width), Math.round(r.height)].join('/');
      })(),
      panel: (function () {
        var p = document.getElementById('panel');
        if (!p) return null;
        var r = p.getBoundingClientRect();
        return [Math.round(r.left), Math.round(r.top),
                Math.round(r.width), Math.round(r.height)].join('/');
      })(),
      barH: (function () {
        var b = document.querySelector('#stage .video-bar');
        return b ? Math.round(b.getBoundingClientRect().height) : -1;
      })(),
      subsClip: (function () {
        var li = document.querySelector('#subsList li');
        if (!li) return '';
        var tx = li.querySelector('.tx') || li;
        return tx.scrollWidth + '/' + tx.clientWidth;
      })(),
      segReqs: (function () {
        try {
          return performance.getEntriesByType('resource')
            .filter(function (e) { return /\.(m4s|m3u8|mp4)(\?|$)/.test(e.name); })
            .slice(0, 5)
            .map(function (e) {
              return e.name.split('/').pop().slice(0, 24)
                + (e.name.indexOf('q-sign') >= 0 ? '✔' : '✗')
                + Math.round(e.duration) + 'ms';
            }).join(' ; ');
        } catch (e) { return ''; }
      })(),
      hlsErr: (function () {
        try { return (window.__hlsErr || []).slice(-2).join(' | '); }
        catch (e) { return ''; }
      })(),
      buffered: (function () {
        var v = document.getElementById('video');
        try {
          return v && v.buffered.length ? Math.round(v.buffered.end(0)) : 0;
        } catch (e) { return 0; }
      })(),
      bodyHead: (document.body.innerText || '').replace(/\s+/g, ' ').slice(0, 100),
      firstSrcMs: firstSrc,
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
      // 再等一会儿：视频地址要等签名回来才赋值，早报会看到"没签名"
      // 音频课一集上千个分片，签名要几秒 —— 用 --settle 调大
      setTimeout(function () { report('ok'); }, window.__SETTLE__ || 3000);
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

  // 专门验"视频折叠时有没有能点的展开条"
  if (window.__TEST_FOLD__) {
    setTimeout(function () {
      var app = document.getElementById('app');
      var tip = document.getElementById('foldTip');
      var before = app ? app.className : '';
      var tipVisible = tip ? (tip.offsetHeight > 0 && !tip.hidden) : false;
      if (tip) tip.click();
      setTimeout(function () {
        fetch('/__probe', { method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            state: 'foldfix', beforeFold: before,
            tipVisible: tipVisible,
            afterFold: app ? app.className : '',
            tipText: tip ? tip.textContent.trim() : '',
          }) });
      }, 500);
    }, 1500);
  }
  // 模拟"点一下播放"，量到真正出声要多久（用户说的"几十秒"就是这段）
  if (window.__TEST_PLAY__) {
    setTimeout(function () {
      var v = document.getElementById('video');
      if (!v) return;
      var t0 = Date.now(), done = false;
      function post(ok, extra) {
        if (done) return;
        done = true;
        fetch('/__probe', { method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(Object.assign({
            state: 'play', ms: Date.now() - t0, ok: ok,
          }, extra || {})) });
      }
      v.addEventListener('playing', function () { post(true); });
      v.addEventListener('error', function () {
        post(false, { err: v.error ? v.error.code : -1 });
      });
      setTimeout(function () { post(false, { why: 'timeout-12s' }); }, 12000);
      try { v.play(); } catch (e) { post(false, { why: String(e).slice(0, 60) }); }
    }, 2000);
  }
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
    ap.add_argument("--viewport", default="1400x900", help="视口，例如 390x844")
    ap.add_argument("--iframe", default="", help="用 iframe 模拟窄屏，例如 390x844（无头窗口最小 500 宽）")
    ap.add_argument("--mobile-ua", action="store_true", help="用 iPhone 的 UA")
    ap.add_argument("--query", default="", help="给页面加的查询串，例如 ?diag=1")
    ap.add_argument("--hold", type=int, default=0,
                    help="拿到结果后再让浏览器多跑几秒（测 ?diag=1 自动上报时要给）")
    ap.add_argument("--settle", type=int, default=3000,
                    help="页面列表出来后等多久再读数，默认 3000ms（音频课要调大）")
    ap.add_argument("--seed-fold", action="store_true",
                    help="强插\"视频折叠\"状态，验展开提示条好不好用")
    ap.add_argument("--test-play", action="store_true",
                    help="自动调用 play()，量从点击到出声的耗时")
    ap.add_argument("--force-signall", action="store_true",
                    help="强制走\"先签全部\"的老路（对照实验用）")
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
    inject += f'<script>window.__SETTLE__={int(args.settle)};</script>'
    if args.seed_fold:
        # 把"折叠"状态强行塞进去，模拟用户之前误触过
        import json as _json
        try:
            cj = _json.load(open(os.path.join(HERE, "courses", args.course,
                                              "course.json"), encoding="utf-8"))
            cname = cj.get("course") or cj.get("name") or ""
        except Exception:
            cname = ""
        if cname:
            inject += ('<script>try{localStorage.setItem('
                       + _json.dumps(f"cp.{cname}.foldv2", ensure_ascii=False)
                       + ',"1");window.__TEST_FOLD__=1;}catch(e){}</script>')
    if args.test_play:
        inject += '<script>window.__TEST_PLAY__=1;</script>'
    if args.force_signall:
        inject += '<script>window.__FORCE_SIGNALL__=1;</script>'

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
    vw, vh = (args.viewport or "1400x900").lower().split("x")
    chrome_args = [
        chrome, "--headless=new", "--disable-gpu", "--no-first-run",
        "--disable-web-security", "--autoplay-policy=no-user-gesture-required",
        "--user-data-dir=" + prof,
        f"--window-size={vw},{vh}",
        "--force-device-scale-factor=1",
        "--remote-debugging-port=" + str(pick_port()),
    ]
    if args.mobile_ua:
        chrome_args.append(
            "--user-agent=Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
    chrome_args.append(base + "/" + (args.query or ""))
    if args.iframe:
        # 无头 Chrome 的窗口最小 500 宽，量不到 iPhone 的 390。
        # 用 iframe 套一层：里面的页面 innerWidth 就是 iframe 宽度，媒体查询按它算。
        iw, ih = args.iframe.lower().split("x")
        wrap = os.path.join(tmp, "wrap.html")
        open(wrap, "w", encoding="utf-8").write(
            "<!doctype html><meta charset=utf-8>"
            "<style>html,body{margin:0;padding:0}</style>"
            f'<iframe src="/index.html{args.query or ""}" style="width:{iw}px;height:{ih}px;'
            'border:0;display:block"></iframe>')
        chrome_args[-1] = base + "/wrap.html"
    chrome_proc = subprocess.Popen(chrome_args, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
    try:
        DONE.wait(timeout=args.wait)
        if args.hold:
            time.sleep(args.hold)     # 让页面自己把诊断传上去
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
    fold = [c for c in CAPTURED if c.get("state") == "foldfix"]
    for f in fold[:1]:
        print("  折叠修复:", json.dumps(f, ensure_ascii=False))
    pl = [c for c in CAPTURED if c.get("state") == "play"]
    for p in pl[:1]:
        print("  起播耗时:", json.dumps(p, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
