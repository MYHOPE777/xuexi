#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
课程学习播放器 —— 本地/局域网服务器

为什么不用 python -m http.server ?
  因为那个不支持 Range 请求。视频一拖进度条就卡死、或者整段重新下载。
  这个版本实现了 HTTP Range，iPad / 电脑拖进度条都秒响应。

用法：
    python serve.py                 # 局域网可访问，端口 8000
    python serve.py --port 9000
    python serve.py --local         # 只给本机用（更安全）
"""
import argparse
import os
import re
import socket
import sys
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))

# Windows 控制台默认编码会把中文打成乱码
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def lan_ips():
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))          # 不会真的发包，只是问路由表
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                ips.add(ip)
    except Exception:
        pass
    return sorted(ips)


class Handler(SimpleHTTPRequestHandler):
    # 让浏览器认得出这些自定义后缀
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".mp4":  "video/mp4",
        ".m4v":  "video/mp4",
        ".webm": "video/webm",
        ".m3u8": "application/vnd.apple.mpegurl",
        ".srt":  "text/plain; charset=utf-8",
        ".vtt":  "text/vtt; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".webmanifest": "application/manifest+json; charset=utf-8",
    }

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def end_headers(self):
        self.send_header("Accept-Ranges", "bytes")
        # data.json 每次都要新的，视频缓存一下
        p = self.path.split("?")[0]
        if p.endswith((".json", ".html", ".js", ".css", ".webmanifest")):
            self.send_header("Cache-Control", "no-store")
        else:
            self.send_header("Cache-Control", "public, max-age=3600")
        super().end_headers()

    def log_message(self, fmt, *args):
        # 安静一点，只打错误
        if str(args[1] if len(args) > 1 else "").startswith(("4", "5")):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _range(self):
        """返回 (start, end, size)，或 None 表示按普通请求处理。"""
        hdr = self.headers.get("Range")
        if not hdr:
            return None
        m = re.match(r"bytes=(\d*)-(\d*)$", hdr.strip())
        if not m:
            return None
        path = self.translate_path(self.path.split("?")[0])
        if not os.path.isfile(path):
            return None
        size = os.path.getsize(path)
        a, b = m.group(1), m.group(2)
        if a == "":
            if b == "":
                return None
            length = int(b)
            start, end = max(0, size - length), size - 1
        else:
            start = int(a)
            end = int(b) if b else size - 1
        end = min(end, size - 1)
        return start, end, size

    def do_HEAD(self):
        rng = self._range()
        if not rng:
            return super().do_HEAD()
        start, end, size = rng
        path = self.translate_path(self.path.split("?")[0])
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()

    def do_GET(self):
        rng = self._range()
        if not rng:
            return super().do_GET()

        start, end, size = rng
        path = self.translate_path(self.path.split("?")[0])

        if start >= size or start > end:
            self.send_response(416)
            self.send_header("Content-Range", "bytes */%d" % size)
            self.end_headers()
            return

        length = end - start + 1
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.send_header("Content-Length", str(length))
        self.end_headers()

        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = length
                while left > 0:
                    chunk = f.read(min(262144, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return  # 用户拖了进度条/关页面，正常现象


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--local", action="store_true", help="只绑定 127.0.0.1，不对局域网开放")
    ap.add_argument("--open", action="store_true", help="顺便在电脑上打开浏览器")
    args = ap.parse_args()

    bind = "127.0.0.1" if args.local else "0.0.0.0"
    srv = ThreadingHTTPServer((bind, args.port), Handler)
    srv.daemon_threads = True

    print()
    print("  课程学习播放器已启动")
    print("  " + "─" * 46)
    print("  电脑打开：  http://127.0.0.1:%d" % args.port)
    if not args.local:
        ips = lan_ips()
        if ips:
            for ip in ips:
                print("  iPad 打开：  http://%s:%d" % (ip, args.port))
        else:
            print("  iPad 打开：  没检测到局域网 IP，用 ipconfig 查一下本机地址")
        print()
        print("  iPad 连不上？大概率是 Windows 防火墙挡住了：")
        print("    以管理员身份运行 PowerShell，执行一次：")
        print("    New-NetFirewallRule -DisplayName \"course-player\" -Direction Inbound "
              "-Protocol TCP -LocalPort %d -Action Allow" % args.port)
    print("  " + "─" * 46)
    print("  Ctrl+C 停止")
    print()

    if args.open:
        try:
            webbrowser.open("http://127.0.0.1:%d" % args.port)
        except Exception:
            pass

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n  已停止")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
