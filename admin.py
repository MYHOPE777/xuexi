#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
课程管理后台（网页版）

Windows / Mac / Linux 都能跑，只要有 Python 和 ffmpeg。

启动：
    python admin.py                # 打开 http://127.0.0.1:8800
    python admin.py --port 9000
    python admin.py --open         # 自动打开浏览器

能做什么：
    · 拖视频进来上传
    · 一键处理（转码 / 转写 / 总结），实时看进度
    · 在线编辑标题、字幕、总结、导图、卡片
    · 保存后直接打包部署

只监听 127.0.0.1，外网访问不到。
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))

# 读 keys.env（密钥集中在那一个文件里，换机器拷一份就够）
try:
    sys.path.insert(0, HERE)
    import envfile
    envfile.load()
except Exception:
    pass
DATA = os.path.join(HERE, "data.json")
COURSE_DIR = os.path.join(HERE, "课程")

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def log(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


# ══════════════════════ 后台任务 ══════════════════════

JOBS = {}          # job_id -> {state, percent, log[], cmd}
JOBS_LOCK = threading.Lock()


def new_job(cmd, label):
    jid = uuid.uuid4().hex[:12]
    with JOBS_LOCK:
        JOBS[jid] = {
            "id": jid,
            "label": label,
            "state": "running",
            "percent": 0,
            "log": [],
            "started": time.time(),
            "returncode": None,
        }
    return jid


def job_log(jid, line):
    with JOBS_LOCK:
        job = JOBS.get(jid)
        if not job:
            return
        job["log"].append(line)
        if len(job["log"]) > 500:
            job["log"] = job["log"][-500:]


def job_percent(jid, p):
    with JOBS_LOCK:
        job = JOBS.get(jid)
        if job:
            job["percent"] = max(0, min(100, p))


def job_done(jid, code):
    with JOBS_LOCK:
        job = JOBS.get(jid)
        if job:
            job["state"] = "done" if code == 0 else "error"
            job["percent"] = 100
            job["returncode"] = code


def run_build(cmd, label):
    """在后台跑 build.py，把输出逐行喂进 job。"""
    jid = new_job(cmd, label)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"

    def worker():
        job_log(jid, "  $ python " + " ".join(cmd))
        try:
            p = subprocess.Popen(
                [sys.executable, "-u", "build.py"] + cmd,
                cwd=HERE, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
            )
            total = 1
            for line in p.stdout:
                line = line.rstrip()
                job_log(jid, line)
                m = re.search(r"识别\s+(\d+)/(\d+)", line)
                if m:
                    total = int(m.group(2))
                    job_percent(jid, int(m.group(1)) * 100 // max(1, total))
                elif "✓" in line:
                    job_percent(jid, min(95, JOBS[jid]["percent"] + 5))
            p.wait()
            job_done(jid, p.returncode)
        except Exception:
            job_log(jid, traceback.format_exc())
            job_done(jid, 1)

    threading.Thread(target=worker, daemon=True).start()
    return jid


def run_deploy(label, args):
    jid = new_job(args, label)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"

    def worker():
        try:
            p = subprocess.Popen(
                [sys.executable, "-u", args[0]] + args[1:],
                cwd=HERE, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
            )
            for line in p.stdout:
                job_log(jid, line.rstrip())
            p.wait()
            job_done(jid, p.returncode)
        except Exception:
            job_log(jid, traceback.format_exc())
            job_done(jid, 1)

    threading.Thread(target=worker, daemon=True).start()
    return jid


# ══════════════════════ 数据读写 ══════════════════════

def load_data():
    if not os.path.exists(DATA):
        return {"course": "我的课程", "episodes": []}
    with open(DATA, encoding="utf-8") as f:
        return json.load(f)


def save_data(data):
    """原子写：先写临时文件再替换，避免写一半断电把数据弄坏。"""
    tmp = DATA + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DATA)


def list_videos():
    """列出 课程/ 目录里的视频文件。"""
    exts = {".mp4", ".mkv", ".mov", ".m4v", ".flv", ".avi", ".ts", ".wmv", ".webm"}
    out = []
    if not os.path.isdir(COURSE_DIR):
        return out
    for root, _dirs, files in os.walk(COURSE_DIR):
        for n in files:
            if os.path.splitext(n)[1].lower() in exts:
                p = os.path.join(root, n)
                out.append({
                    "name": n,
                    "rel": os.path.relpath(p, COURSE_DIR).replace("\\", "/"),
                    "size": os.path.getsize(p),
                })
    out.sort(key=lambda x: x["rel"])
    return out


# ══════════════════════ HTTP 服务 ══════════════════════

class Handler(BaseHTTPRequestHandler):
    server_version = "CourseAdmin/1.0"

    def log_message(self, fmt, *a):
        pass  # 不打印每条请求，太吵

    # ── 工具 ──
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass

    def _err(self, code, msg):
        self._send(code, {"ok": False, "error": msg})

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _json(self):
        raw = self._body()
        return json.loads(raw.decode("utf-8")) if raw else {}

    # ── 静态文件 ──
    def _file(self, path):
        p = os.path.join(HERE, path.replace("/", os.sep))
        if not os.path.abspath(p).startswith(HERE):
            return self._err(403, "越界")
        if not os.path.isfile(p):
            return self._err(404, "没有这个文件")
        ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
        if p.endswith(".js"):
            ctype = "application/javascript; charset=utf-8"
        elif p.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        elif p.endswith(".html"):
            ctype = "text/html; charset=utf-8"
        with open(p, "rb") as f:
            body = f.read()
        self._send(200, body, ctype)

    # ══════ GET ══════
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(u.path)

        if path in ("/", "/admin", "/admin.html"):
            return self._file("admin.html")
        if path.startswith("/assets/"):
            return self._file(path.lstrip("/"))

        if path == "/api/state":
            data = load_data()
            return self._send(200, {
                "ok": True,
                "course": data.get("course", ""),
                "episodes": data.get("episodes", []),
                "videos": list_videos(),
                "hasData": os.path.exists(DATA),
            })

        if path.startswith("/api/job/"):
            jid = path.rsplit("/", 1)[-1]
            with JOBS_LOCK:
                job = JOBS.get(jid)
                job = dict(job) if job else None
            if not job:
                return self._err(404, "没有这个任务")
            return self._send(200, job)

        if path == "/api/jobs":
            with JOBS_LOCK:
                lst = [{"id": j["id"], "label": j["label"], "state": j["state"],
                        "percent": j["percent"]} for j in JOBS.values()]
            return self._send(200, {"jobs": lst[-20:]})

        return self._err(404, "没有这个接口")

    # ══════ POST ══════
    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(u.path)
        q = urllib.parse.parse_qs(u.query)

        try:
            if path == "/api/save":
                return self.api_save()
            if path == "/api/upload":
                return self.api_upload(q)
            if path == "/api/process":
                return self.api_process()
            if path == "/api/package":
                return self.api_package()
            if path == "/api/setpass":
                return self.api_setpass()
            if path == "/api/deploy":
                return self.api_deploy()
            if path == "/api/course-name":
                return self.api_course_name()
            if path == "/api/delete-video":
                return self.api_delete_video()
            if path == "/api/delete-episode":
                return self.api_delete_episode()
        except Exception as e:
            traceback.print_exc()
            return self._err(500, f"{type(e).__name__}: {e}")

        return self._err(404, "没有这个接口")

    # ── 保存编辑 ──
    def api_save(self):
        body = self._json()
        data = load_data()
        course = body.get("course")
        if isinstance(course, str):
            data["course"] = course
        eps = body.get("episodes")
        if isinstance(eps, list):
            # 保留原有顺序和没在请求里出现的字段
            data["episodes"] = eps
        save_data(data)
        log(f"保存成功：{len(data['episodes'])} 集", "✓")
        return self._send(200, {"ok": True, "count": len(data["episodes"])})

    # ── 改课程名 ──
    def api_course_name(self):
        body = self._json()
        name = (body.get("course") or "").strip()
        data = load_data()
        data["course"] = name or "我的课程"
        save_data(data)
        return self._send(200, {"ok": True, "course": data["course"]})

    # ── 上传视频（原始 body + ?name=文件名）──
    def api_upload(self, q):
        name = (q.get("name") or [""])[0]
        sub = (q.get("dir") or [""])[0]
        if not name:
            return self._err(400, "缺少文件名")

        # 只允许安全字符
        safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip()
        if not safe:
            return self._err(400, "文件名不合法")

        target_dir = COURSE_DIR
        if sub:
            sub = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", sub).strip()
            target_dir = os.path.join(COURSE_DIR, sub)
        os.makedirs(target_dir, exist_ok=True)

        dst = os.path.join(target_dir, safe)
        if os.path.exists(dst):
            base, ext = os.path.splitext(safe)
            i = 2
            while os.path.exists(os.path.join(target_dir, f"{base}-{i}{ext}")):
                i += 1
            dst = os.path.join(target_dir, f"{base}-{i}{ext}")

        n = int(self.headers.get("Content-Length") or 0)
        got = 0
        with open(dst, "wb") as f:
            while got < n:
                chunk = self.rfile.read(min(1 << 20, n - got))
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)

        size_mb = os.path.getsize(dst) / 1048576
        log(f"上传完成：{os.path.basename(dst)}  {size_mb:.0f} MB", "✓")
        return self._send(200, {
            "ok": True,
            "saved": os.path.relpath(dst, HERE).replace("\\", "/"),
            "size": os.path.getsize(dst),
        })

    # ── 处理（转码 / 转写 / 总结）──
    def api_process(self):
        body = self._json()
        steps = body.get("steps") or []
        only = (body.get("only") or "").strip()

        cmd = []
        if "convert" in steps:
            cmd.append("--convert")
        else:
            cmd.append("--no-convert")
        if "transcribe" in steps:
            cmd.append("--transcribe")
            asr = body.get("asr") or "cloud"
            cmd += ["--asr", asr]
            tier = (body.get("tier") or "").strip()
            if tier in ("flash", "standard"):
                cmd += ["--asr-tier", tier]
            if body.get("overwrite"):
                cmd.append("--overwrite-srt")
        if "summarize" in steps:
            cmd += ["--summarize", "--force"]
        if "proofread" in steps:
            cmd.append("--proofread")
        if only:
            cmd += ["--only", only]

        label = " + ".join(steps) if steps else "处理"
        jid = run_build(cmd, label)
        return self._send(200, {"ok": True, "job": jid, "cmd": cmd})

    # ── 打包 ──
    def api_package(self):
        body = self._json()
        out = body.get("out") or "dist"
        gate = (body.get("password") or "").strip()   # 门口密码，平时用这个
        enc = (body.get("encrypt") or "").strip()     # 整块加密，少用
        args = ["package.py", "--out", out]
        if gate:
            args += ["--gate", gate]
        if enc:
            args += ["--password", enc]
        if body.get("single"):
            args.append("--single-file")
        jid = run_deploy("打包", args)
        return self._send(200, {"ok": True, "job": jid})

    # ── 改访问密码 ──
    def api_setpass(self):
        body = self._json()
        pw = (body.get("password") or "").strip()
        if body.get("off"):
            args = ["setpass.py", "--off"]
        elif pw:
            args = ["setpass.py", pw]
        else:
            return self._err(400, "密码不能为空")
        if body.get("push"):
            args.append("--push")
        jid = run_deploy("改访问密码", args)
        return self._send(200, {"ok": True, "job": jid})

    # ── 部署 ──
    def api_deploy(self):
        body = self._json()
        prune = bool(body.get("prune"))
        args = ["cos_deploy.py"] + (["--prune"] if prune else [])
        jid = run_deploy("部署到 COS", args)
        return self._send(200, {"ok": True, "job": jid})

    # ── 删视频文件 ──
    def api_delete_video(self):
        body = self._json()
        rel = (body.get("rel") or "").strip()
        p = os.path.abspath(os.path.join(COURSE_DIR, rel))
        if not p.startswith(os.path.abspath(COURSE_DIR)):
            return self._err(403, "越界")
        if os.path.isfile(p):
            os.remove(p)
            return self._send(200, {"ok": True})
        return self._err(404, "文件不存在")

    # ── 删某一集（数据里去掉）──
    def api_delete_episode(self):
        body = self._json()
        eid = str(body.get("id") or "")
        data = load_data()
        before = len(data["episodes"])
        data["episodes"] = [e for e in data["episodes"] if str(e.get("id")) != eid]
        save_data(data)
        return self._send(200, {"ok": True, "removed": before - len(data["episodes"])})


def main():
    ap = argparse.ArgumentParser(description="课程管理后台")
    ap.add_argument("--port", type=int, default=8800)
    ap.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    args = ap.parse_args()

    os.makedirs(COURSE_DIR, exist_ok=True)

    print()
    print("  " + "─" * 54)
    print("  课程管理后台")
    print("  " + "─" * 54)
    print(f"  项目目录   {HERE}")
    print(f"  视频目录   {COURSE_DIR}")

    has_ff = shutil.which("ffmpeg") is not None
    print(f"  ffmpeg     {'OK' if has_ff else '缺失 —— 转码和抽音频会失败'}")
    print(f"  数据文件   {'已有' if os.path.exists(DATA) else '还没有（第一次处理后生成）'}")
    print("  " + "─" * 54)
    print(f"  打开 http://127.0.0.1:{args.port}")
    print("  " + "─" * 54)
    print()

    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    if args.open:
        threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{args.port}")).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("  已停止")


if __name__ == "__main__":
    main()
