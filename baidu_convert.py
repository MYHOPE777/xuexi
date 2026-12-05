#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""百度网盘往返：下载 mov → 转 mp4 → 删 mov → mp4 传回原目录

本机硬盘小的用法：一次只处理一个，转完就把原始 mov 删掉，空间马上还回来。

    python baidu_convert.py --src /课程/微客千川2 --backend bypy
    python baidu_convert.py --src D:\\网盘下载 --backend local --dry

两种后端：
    local  就是一个普通文件夹（网盘客户端的下载目录、同步空间、移动硬盘）
    bypy   装 pip install bypy，先跑一次 bypy 登录，之后全自动
           注意：bypy 只能看到「我的应用数据 / bypy」这个目录

为什么要「先上传、后删本地 mov」：
    转出来的 mp4 万一坏了，原始 mov 还在。确认云端那份大小对得上，
    才动手删本地。真要省空间，加 --fast 让它转完立刻删。

安全线：
    · 空间不够就停，不会把磁盘塞满
    · mp4 校验不过（时长对不上 / 没有视频流）就保留 mov，报错退出
    · 同名 mp4 云端已存在就跳过，不会重复传
    · 进度记在 _往返进度.json，断了再跑会接着来
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# 转码参数直接复用 build.py，别在两处各写一套
import build as B  # noqa: E402

MOV_EXT = (".mov", ".MOV")
GB = 1024 ** 3


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def human(n):
    if n < 0:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def free_bytes(path):
    """离 path 最近的、已存在的那个盘还剩多少。"""
    p = os.path.abspath(path)
    while p and not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return shutil.disk_usage(p).free


def strip_ext(name):
    """'框架憋单1 .mov' → '框架憋单1'（顺手去掉 mov 前面那个多余空格）。"""
    base = os.path.splitext(name)[0]
    return base.rstrip(" .")


# ══════════════════════ 后端 ══════════════════════

class LocalBackend:
    """src 就是一个普通文件夹。"""

    kind = "local"

    def __init__(self, root):
        self.root = os.path.abspath(root)

    def describe(self):
        return f"本机文件夹  {self.root}"

    def list_files(self):
        out = []
        for n in os.listdir(self.root):
            p = os.path.join(self.root, n)
            if os.path.isfile(p):
                out.append({"name": n, "size": os.path.getsize(p)})
        return out

    def download(self, name, dst):
        src = os.path.join(self.root, name)
        shutil.copy2(src, dst)
        return True

    def upload(self, local, name):
        shutil.copy2(local, os.path.join(self.root, name))
        return True

    def delete(self, name):
        p = os.path.join(self.root, name)
        if os.path.exists(p):
            os.remove(p)
        return True

    def size_of(self, name):
        p = os.path.join(self.root, name)
        return os.path.getsize(p) if os.path.exists(p) else -1


class BypyBackend:
    """走 bypy 命令行。装一次、登录一次，之后全自动。"""

    kind = "bypy"

    def __init__(self, root):
        self.root = root or "/"

    def describe(self):
        return f"百度网盘（bypy）  {self.root}"

    def _run(self, args, timeout=6 * 3600):
        env = dict(os.environ)
        # 中文文件名要靠这个，不然 bypy 会按 GBK 处理，名字就乱了
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        cmd = [sys.executable, "-m", "bypy"] + args
        try:
            p = subprocess.run(cmd, capture_output=True, text=True,
                               encoding="utf-8", errors="replace",
                               env=env, timeout=timeout,
                               # 没登录时 bypy 会停下来等授权码。这里给它一个空输入，
                               # 让它立刻失败，而不是卡在那儿半天不动。
                               stdin=subprocess.DEVNULL)
        except FileNotFoundError:
            return 127, "", "没装 bypy"
        except subprocess.TimeoutExpired:
            return 124, "", "超时"
        return p.returncode, p.stdout or "", p.stderr or ""

    @staticmethod
    def _clean(text):
        """bypy 会往输出里塞一堆 <W> 警告，去掉。"""
        keep = []
        for line in (text or "").splitlines():
            s = line.rstrip()
            if not s or s.lstrip().startswith("<"):
                continue
            keep.append(s)
        return keep

    def check(self):
        """返回 (能用吗, 说明)。"""
        rc, out, err = self._run(["whoami"], timeout=180)
        if rc == 127:
            return False, "没装 bypy。先跑：pip install bypy"
        if rc != 0:
            return False, (
                "还没登录百度网盘。先在这个窗口里跑一次：\n"
                "      python -m bypy whoami\n"
                "    它会打印一个授权网址（或者自动打开浏览器），\n"
                "    登录同意后把授权码粘回来。登录一次就永久记住了。")
        return True, ""

    def list_files(self):
        rc, out, err = self._run(["list", self.root, "$t|$f|$s"], timeout=600)
        if rc != 0:
            msg = " ".join(self._clean(err) + self._clean(out))[:300]
            raise RuntimeError(f"列目录失败：{msg}")
        files = []
        for line in self._clean(out):
            parts = line.rsplit("|", 2)
            if len(parts) != 3:
                continue
            t, name, size = parts
            if t.strip() != "F":
                continue
            try:
                sz = int(size.strip())
            except ValueError:
                continue
            files.append({"name": name.strip(), "size": sz})
        return files

    def download(self, name, dst):
        remote = self.root.rstrip("/") + "/" + name
        rc, out, err = self._run(["downfile", remote, dst])
        return rc == 0 and os.path.exists(dst)

    def upload(self, local, name):
        rc, out, err = self._run(["upload", local, self.root])
        if rc != 0:
            msg = " ".join(self._clean(err) + self._clean(out))[:300]
            say(f"上传报错：{msg}", "!")
        return rc == 0

    def delete(self, name):
        remote = self.root.rstrip("/") + "/" + name
        rc, out, err = self._run(["delete", remote], timeout=600)
        return rc == 0

    def size_of(self, name):
        rc, out, err = self._run(["list", self.root, "$t|$f|$s"], timeout=600)
        if rc != 0:
            return -1
        for line in self._clean(out):
            parts = line.rsplit("|", 2)
            if len(parts) == 3 and parts[0].strip() == "F" \
                    and parts[1].strip() == name:
                try:
                    return int(parts[2].strip())
                except ValueError:
                    return -1
        return -1


def make_backend(kind, root):
    if kind == "local":
        return LocalBackend(root)
    if kind == "bypy":
        be = BypyBackend(root)
        ok, why = be.check()
        if not ok:
            print()
            say(why, "✗")
            sys.exit(1)
        return be
    raise SystemExit(f"  不认识的后端：{kind}")


# ══════════════════════ 进度记录 ══════════════════════

def load_state(work):
    p = os.path.join(work, "_往返进度.json")
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_state(work, state):
    p = os.path.join(work, "_往返进度.json")
    os.makedirs(work, exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


# ══════════════════════ 转码 ══════════════════════

def transcode(src, dst, height, crf, enc):
    """mov → 网页能播的 mp4。返回 (成功吗, 说明)。"""
    info = B.probe(src)
    dur = info.get("duration", 0) or 0
    v = info.get("vcodec", "")
    h = info.get("height", 0) or 0

    cmd = (["ffmpeg", "-y", "-nostdin", "-loglevel", "error",
            "-progress", "pipe:2", "-nostats", "-i", src,
            "-map", "0:v:0", "-map", "0:a:0?"]      # mov 里那些奇怪的数据轨全丢掉
           + B.video_args(enc, crf)
           + ["-vf", f"scale=-2:'min({height},ih)'",
              "-fps_mode", "passthrough",
              "-c:a", "aac", "-b:a", "128k", "-ac", "2",
              "-movflags", "+faststart", dst])

    who = "显卡" if enc == "nvenc" else "CPU"
    say(f"转码中（{who}）：{v or '?'} {h}p → H.264 {min(height, h) if h else height}p",
        "▸")
    t0 = time.time()
    ok, tail = B._run_ffmpeg(cmd, dur)
    if not ok or not os.path.exists(dst):
        return False, (tail or "ffmpeg 报错")[-300:]
    return True, f"用了 {time.time() - t0:.0f} 秒"


def verify_mp4(src_dur, path):
    """转出来的东西到底能不能用。返回 (合格吗, 说明)。"""
    if not os.path.exists(path):
        return False, "文件没生成"
    size = os.path.getsize(path)
    if size < 1024 * 512:
        return False, f"太小了（{human(size)}），大概是失败了"
    info = B.probe(path)
    if not info.get("vcodec"):
        return False, "读不出视频流"
    if info.get("vcodec") != "h264":
        return False, f"编码不对：{info.get('vcodec')}"
    dur = info.get("duration", 0) or 0
    if src_dur > 5:
        diff = abs(dur - src_dur)
        if diff > max(2.0, src_dur * 0.005):
            return False, f"时长对不上：原 {src_dur:.0f} 秒，新的 {dur:.0f} 秒"
    return True, f"{human(size)}，{dur:.0f} 秒，{info.get('height', 0)}p"


# ══════════════════════ 单个文件的全流程 ══════════════════════

def process_one(be, work, item, args, enc, state):
    name = item["name"]
    base = strip_ext(name)
    out_name = base + ".mp4"

    rec = state.get(name) or {}
    local_mov = os.path.join(work, name)
    local_mp4 = os.path.join(work, out_name)

    print()
    print("  " + "─" * 58)
    say(f"{name}   {human(item['size'])}", "★")

    # ① 云端已经有 mp4 了 → 跳过
    have = be.size_of(out_name)
    if have >= 0:
        say(f"云端已经有 {out_name}（{human(have)}），跳过", "✓")
        if rec.get("step") != "done":
            rec["step"] = "done"
            rec["note"] = "云端已有 mp4"
            state[name] = rec
            save_state(work, state)
        return "skip"

    # ② 空间够不够
    need = item["size"] * 2 + 200 * 1024 * 1024
    free = free_bytes(work)
    if free < need:
        say(f"空间不够：要 {human(need)}，只剩 {human(free)}", "✗")
        say("把这个文件挪走，或者换个盘做临时目录（--work）", "▸")
        return "nospace"

    if args.dry:
        say(f"要下 {human(item['size'])}，转成 {out_name}，"
            f"空间够（剩 {human(free)}）", "·")
        return "dry"

    # ③ 下载（上次下了一半就接着用）
    src_dur = 0
    if os.path.exists(local_mov) and os.path.getsize(local_mov) == item["size"]:
        say("本地已有这份 mov，不用重下", "✓")
    else:
        say(f"下载到 {local_mov}", "▸")
        t0 = time.time()
        if not be.download(name, local_mov):
            say("下载失败", "✗")
            return "fail"
        got = os.path.getsize(local_mov) if os.path.exists(local_mov) else 0
        if got != item["size"]:
            say(f"下载不完整：{human(got)} / {human(item['size'])}", "✗")
            return "fail"
        say(f"下好了，用了 {time.time() - t0:.0f} 秒", "✓")

    src_dur = B.probe(local_mov).get("duration", 0) or 0

    # ④ 转码（已经有合格的 mp4 就跳过 —— 上次可能卡在上传）
    reuse = os.path.exists(local_mp4) and verify_mp4(src_dur, local_mp4)[0]
    if reuse:
        say("本地已有合格的 mp4，直接拿来传", "✓")
    else:
        ok, note = transcode(local_mov, local_mp4, args.height, args.crf, enc)
        if not ok:
            say(f"转码失败：{note}", "✗")
            return "fail"

    # ⑤ 校验
    good, note = verify_mp4(src_dur, local_mp4)
    if not good:
        say(f"转出来的 mp4 不合格：{note}", "✗")
        say("原始 mov 没动，还在", "▸")
        return "fail"
    say(f"校验通过：{note}", "✓")

    # ⑥ --fast：立刻删本地 mov，不等上传（更省空间，代价是原片早点没了）
    if args.fast and not args.keep_mov:
        try:
            os.remove(local_mov)
            say(f"--fast：本地 mov 已删，空间还回来 {human(item['size'])}", "✓")
        except Exception as e:
            say(f"本地 mov 没删掉：{e}", "!")

    # ⑦ 上传
    say(f"上传 {out_name} 到 {be.root}", "▸")
    t0 = time.time()
    if not be.upload(local_mp4, out_name):
        say("上传失败。mp4 留在本地，下次重跑会直接拿它再传", "✗")
        rec.update({"step": "upload_failed", "mp4": out_name})
        state[name] = rec
        save_state(work, state)
        return "fail"

    # ⑧ 云端核对大小
    got = -1
    for _ in range(6):
        got = be.size_of(out_name)
        if got == os.path.getsize(local_mp4):
            break
        time.sleep(5)
    if got != os.path.getsize(local_mp4):
        say(f"云端大小对不上：本地 {human(os.path.getsize(local_mp4))}，"
            f"云端 {human(got) if got >= 0 else '查不到'}", "✗")
        say("原始 mov 没动，先别删。检查一下网盘里有没有传完整", "▸")
        rec.update({"step": "verify_failed", "mp4": out_name})
        state[name] = rec
        save_state(work, state)
        return "fail"
    say(f"云端确认好了，用了 {time.time() - t0:.0f} 秒", "✓")

    # ⑨ 云端那份 mov 要不要删
    if args.delete_cloud_mov:
        if be.delete(name):
            say("云端原始 mov 已删除", "✓")
        else:
            say("云端 mov 删除失败（不影响其它）", "!")

    # ⑩ 删本地 mov —— 空间还回来
    if not args.keep_mov and os.path.exists(local_mov):
        try:
            os.remove(local_mov)
            say(f"本地 mov 已删除，空间还回来 {human(item['size'])}", "✓")
        except Exception as e:
            say(f"本地 mov 没删掉：{e}", "!")

    # ⑪ 本地 mp4 要不要留着
    mp4_size = os.path.getsize(local_mp4)
    if not args.keep_mp4:
        try:
            os.remove(local_mp4)
        except Exception:
            pass
    else:
        say(f"mp4 留在 {local_mp4}", "▸")

    rec.update({"step": "done", "mp4": out_name, "mp4_size": mp4_size})
    state[name] = rec
    save_state(work, state)
    return "ok"


# ══════════════════════ 主流程 ══════════════════════

def main():
    ap = argparse.ArgumentParser(
        description="百度网盘往返：mov 转 mp4 再传回去，转完删掉本地 mov")

    ap.add_argument("--src", required=True,
                    help="云盘目录（bypy 用 /apps/bypy 下的路径；local 用本机目录）")
    ap.add_argument("--work", default=os.path.join(HERE, "_转码临时"),
                    help="本地临时目录，默认 .\\_转码临时（最好放在空间大的盘）")
    ap.add_argument("--backend", choices=["local", "bypy"], default="local",
                    help="local=普通文件夹（默认）  bypy=百度网盘")

    ap.add_argument("--height", type=int, default=1080,
                    help="最高多少 p，默认 1080。想更小用 720")
    ap.add_argument("--crf", type=int, default=23,
                    help="画质，越小越清晰越大，默认 23。课程录屏 23~26 合适")
    ap.add_argument("--cpu", action="store_true", help="强制用 CPU 转，不用显卡")

    ap.add_argument("--delete-cloud-mov", action="store_true",
                    help="云端那份 mov 也删掉（默认只删本地的）")
    ap.add_argument("--keep-mov", action="store_true", help="本地 mov 不删（调试用）")
    ap.add_argument("--keep-mp4", action="store_true", help="本地 mp4 留着")
    ap.add_argument("--fast", action="store_true",
                    help="转完立刻删 mov，不等上传（更省空间，但原片早点没了）")

    ap.add_argument("--limit", type=int, default=0, help="最多处理几个，0=全都要")
    ap.add_argument("--match", default="", help="只处理文件名含这几个字的")
    ap.add_argument("--dry", action="store_true", help="只看看要做什么，不动手")

    args = ap.parse_args()

    if not B.have("ffmpeg") or not B.have("ffprobe"):
        print()
        say("没装 ffmpeg。Windows：winget install ffmpeg   Mac：brew install ffmpeg", "✗")
        sys.exit(1)

    be = make_backend(args.backend, args.src)
    os.makedirs(args.work, exist_ok=True)
    state = load_state(args.work)
    enc = B.pick_encoder(args.cpu)

    print()
    print("  " + "═" * 58)
    print("  mov → mp4 往返")
    print("  " + "═" * 58)
    say(be.describe())
    say(f"临时目录  {args.work}（剩 {human(free_bytes(args.work))}）")
    say(f"转码      {args.height}p  crf {args.crf}  "
        f"{'显卡' if enc == 'nvenc' else 'CPU 编码'}")
    if args.dry:
        say("现在是 --dry 模式：只检查，不下载不转码不删", "★")

    # 收集要处理的
    try:
        files = be.list_files()
    except Exception as e:
        print()
        say(f"列目录失败：{e}", "✗")
        sys.exit(1)

    movs = [f for f in files if f["name"].endswith(MOV_EXT)]
    mp4s = {f["name"] for f in files if f["name"].lower().endswith(".mp4")}

    if args.match:
        movs = [f for f in movs if args.match in f["name"]]

    todo = []
    for m in movs:
        if strip_ext(m["name"]) + ".mp4" in mp4s:
            continue
        todo.append(m)

    print()
    say(f"目录里 {len(files)} 个文件：{len(movs)} 个 mov，"
        f"其中 {len(movs) - len(todo)} 个已经有 mp4", "▸")
    if not todo:
        print()
        say("没有要处理的，收工", "✓")
        print()
        return

    total = sum(f["size"] for f in todo)
    say(f"要处理 {len(todo)} 个，合计 {human(total)}", "▸")
    for f in todo:
        say(f"    {f['name']}   {human(f['size'])}")
    print()

    if args.limit:
        todo = todo[:args.limit]

    done = {"ok": 0, "skip": 0, "fail": 0, "nospace": 0, "dry": 0}
    stopped = False
    t_all = time.time()

    for item in todo:
        r = process_one(be, args.work, item, args, enc, state)
        done[r] = done.get(r, 0) + 1
        if r == "nospace":
            stopped = True
            break

    print()
    print("  " + "═" * 58)
    print(f"  完成 {done.get('ok', 0)}   跳过 {done.get('skip', 0)}   "
          f"失败 {done.get('fail', 0)}   "
          + (f"空间不足中断 " if stopped else "")
          + f"总共用了 {(time.time() - t_all) / 60:.0f} 分钟")
    if done.get("fail"):
        say("失败的再跑一次就行，已经做过的不会重复做", "▸")
    print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print()
        print("  手动停下了。进度都记着，下次接着来。")
        print()
