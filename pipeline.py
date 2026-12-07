#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一条命令跑完全程：视频 → mp4 → 识别 → DeepSeek 整理 → 飞书一集一篇 → 删原视频

    # 先看看要做什么
    python pipeline.py --src "D:\\微客千川2" --out "E:\\转码完成" --dry

    # 真跑（本地识别，不花识别费）
    python pipeline.py --src "D:\\微客千川2" --out "E:\\转码完成" \
        --hotword "话术 逼单 拉流 罗盘 千次 洗透 封单" --feishu

每一步都可以单独跳过：
    --no-asr        只转码，不识别
    --no-ai         不调 DeepSeek
    --no-feishu     不写飞书（默认就不写）
    --keep-video    转好的原视频不删

为什么默认删原视频：本机硬盘小，一个文件走完全程就不要了。
想留着以后重识别，加 --keep-video。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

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

import build as B                      # noqa: E402
import batch_convert as BC             # noqa: E402


def say(msg, tag="·"):
    print(f"  {tag} {msg}", flush=True)


def _hms(sec):
    sec = max(0, int(sec))
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


class LiveBar:
    """一行实时进度条。同时开几路也不打架。

    显示成：
      转码 [###########.......] 58%  已用 12:31  剩 09:03 │
           63分课 27% · 41分课 61%

    进度按「视频秒数」算，不是按文件个数 —— 12 个 4 分钟的短片
    和 1 个 63 分钟的长片，按个数算会差得离谱。
    """

    def __init__(self, label, total_sec=0.0, total_items=0):
        import threading
        self.label = label
        self.total_sec = float(total_sec or 0)
        self.total_items = int(total_items or 0)
        self.slots = {}          # slot -> {"name","dur","pos","done"}
        self.made = 0            # 已完成的项目数
        self.lock = threading.Lock()
        self.t0 = time.time()
        self.enabled = sys.stdout.isatty()
        self._stop = threading.Event()
        self._th = None
        self._last = 0.0

    # ── 供外部调用 ──
    def start(self):
        if not self.enabled:
            return self
        import threading
        self._th = threading.Thread(target=self._loop, daemon=True)
        self._th.start()
        return self

    def update(self, slot, name=None, dur=None, pos=None, done=False):
        with self.lock:
            st = self.slots.setdefault(slot, {"name": "", "dur": 0.0,
                                              "pos": 0.0, "done": False})
            if name is not None:
                st["name"] = name
            if dur is not None:
                st["dur"] = float(dur or 0)
            if pos is not None:
                st["pos"] = float(pos or 0)
            if done:
                st["done"] = True
                st["pos"] = st["dur"]
                self.made += 1

    def drop(self, slot):
        with self.lock:
            self.slots.pop(slot, None)

    def stop(self):
        self._stop.set()
        if self._th:
            self._th.join(timeout=2)
        if self.enabled:
            sys.stdout.write("\r" + " " * 100 + "\r")
            sys.stdout.flush()

    # ── 内部 ──
    def _progress(self):
        with self.lock:
            if self.total_sec > 0:
                got = sum(min(s["pos"], s["dur"]) if s["dur"] else s["pos"]
                          for s in self.slots.values())
                return max(0.0, min(1.0, got / self.total_sec))
            if self.total_items > 0:
                return max(0.0, min(1.0, self.made / self.total_items))
        return 0.0

    def _line(self):
        pr = self._progress()
        el = time.time() - self.t0
        eta = (el * (1 - pr) / pr) if pr > 0.02 else 0
        w = 24
        filled = int(pr * w)
        bar = "#" * filled + "." * (w - filled)
        head = (f"  {self.label} [{bar}] {pr*100:3.0f}%  "
                f"已用 {_hms(el)}")
        if pr > 0.02:
            head += f"  剩 {_hms(eta)}"
        with self.lock:
            parts = []
            for k in sorted(self.slots):
                s2 = self.slots[k]
                if s2["done"]:
                    continue
                d = s2["dur"]
                pct = int(s2["pos"] / d * 100) if d > 0 else 0
                nm = s2["name"][:14]
                parts.append(f"{nm} {pct}%")
        tail = (" │ " + " · ".join(parts)) if parts else ""
        return head + tail

    def _loop(self):
        while not self._stop.is_set():
            if time.time() - self._last >= 0.4:
                self._last = time.time()
                try:
                    sys.stdout.write("\r" + self._line()[:110].ljust(110))
                    sys.stdout.flush()
                except Exception:
                    pass
            time.sleep(0.1)


def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def upsert_episode(data_path, ep, course=""):
    """把一集写进 data.json。已有同 id 的替换，没有就追加。"""
    d = load_json(data_path, {"course": "", "episodes": []})
    if not d.get("episodes"):
        d["episodes"] = []
    if course and not d.get("course"):
        d["course"] = course
    eps = d["episodes"]
    for i, e in enumerate(eps):
        if str(e.get("id")) == str(ep.get("id")):
            eps[i] = ep
            break
    else:
        eps.append(ep)
    eps.sort(key=lambda e: str(e.get("id", "")))
    # 写字幕很长的东西用紧凑格式，省体积
    tmp = data_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, data_path)
    return len(eps)


def free_gb(path):
    p = os.path.abspath(path)
    while p and not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    import shutil
    return shutil.disk_usage(p).free / (1024 ** 3)


# ══════════════════════ 每一步 ══════════════════════

SOURCE_LOG = os.path.join(HERE, "_源文件清单.json")


def _note_source(path, size):
    """删源文件之前记一笔，以后要重下能照着找。"""
    try:
        d = load_json(SOURCE_LOG, {"files": []})
        d.setdefault("files", []).append({
            "name": os.path.basename(path),
            "dir": os.path.dirname(path),
            "MB": round(size / 1048576),
            "at": time.strftime("%Y-%m-%d %H:%M"),
        })
        tmp = SOURCE_LOG + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, SOURCE_LOG)
    except Exception:
        pass


RECORD = "上面这批用什么参数转的"


def check_params(data_path, height, crf, enc):
    """跟上一批的参数比一比。不一样就提醒，跑之前能反悔。"""
    d = load_json(data_path, {})
    eps = [e for e in (d.get("episodes") or []) if e.get("transcode")]
    if not eps:
        return
    last = eps[-1]["transcode"]
    same = (last.get("height") == height
            and last.get("crf") == crf
            and last.get("enc") == enc)
    if same:
        say(f"参数跟上一批一致（{height}p crf {crf} {enc}）")
        return
    say(f"⚠ 参数跟上一批不一样：", "!")
    say(f"    上一批  {last.get('height')}p  crf {last.get('crf')}  {last.get('enc')}", "  ")
    say(f"    这一批  {height}p  crf {crf}  {enc}", "  ")
    say(f"    如果只是想统一，忽略这句就行", "  ")


def drop_source(path, size, args, tag="✓"):
    """转码成功后立刻删源文件，把空间腾出来。

    --keep-video 时不删。删不掉的（被占用之类）只提醒，不当失败。
    """
    if args.keep_video:
        return 0
    try:
        if os.path.exists(path):
            # 删之前把「文件名 + 大小 + 当时在哪」记一笔，
            # 以后参数不对要重下，照着清单从网盘找回来就行。
            _note_source(path, size)
            os.remove(path)
            return size
    except Exception as e:
        say(f"源文件没删掉（{os.path.basename(path)}）：{e}", "!")
    return 0


def step_convert(src, dst, info, args, enc, quiet=False, on_progress=None):
    """① 变成能播的 mp4。返回 (成功吗, 说明, 是不是白拷的)."""
    action = BC.choose_action(info, "full")     # Web 版只认 full
    if args.shrink and (info.get("height") or 0) > args.height:
        action = "encode"
    if (info.get("vcodec") or "").lower() not in ("h264", "hevc"):
        action = "encode"

    ok, note = BC.transcode(src, dst, args.height, args.crf, enc, info,
                            action, quiet=quiet, on_progress=on_progress)
    if not ok:
        return False, note, False

    expect = (info.get("vcodec") or "").lower() if action == "remux" else "h264"
    good, vnote = BC.verify(info.get("duration", 0) or 0, dst, expect)
    if not good:
        return False, vnote, False
    return True, vnote, action == "remux"


def step_asr(mp4, args):
    """② 语音识别。按 keys.env 里的 ASR_PROVIDER 走，默认云端 Qwen。"""
    import asr_cloud as A
    cfg = A.asr_config()
    if args.hotword and not cfg.get("hotword"):
        cfg["hotword"] = args.hotword
    if cfg.get("native") in ("qwen", "volc") or cfg.get("provider") != "local":
        cues = A.transcribe_cloud(mp4, cfg)
        return cues, f"{cfg.get('label', '')} / {cfg.get('model', '')}"
    import asr_funasr as AF
    cues, note = AF.transcribe_funasr(
        mp4, device=args.device, verbose=True, hotword=args.hotword)
    return cues, note


def step_ai(cues, title, args):
    """③ DeepSeek 整理：运营视角 + 主播视角 + 共用的原话/关键词/导图。"""
    cfg = {
        "key": os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY", ""),
        "base": os.environ.get("LLM_BASE_URL", "https://api.deepseek.com"),
        "model": os.environ.get("LLM_MODEL", "deepseek-chat"),
        "timeout": int(os.environ.get("LLM_TIMEOUT", "300")),
    }
    if not cfg["key"]:
        raise RuntimeError("keys.env 里没有 LLM_API_KEY")
    return B.make_ai(cues, title, cfg)


def _course_dir(f, course):
    """输出子目录：源目录里有子文件夹就照搬，没有就用课程名。

    这样每门课在输出目录里各占一个文件夹，
    不会所有课的 mp4 都堆在根目录分不清。
    """
    return f["rel_dir"] or course


def _paths_of(f, out_root, course):
    """一个源文件 → (相对路径, 目标 mp4 路径)"""
    rel = os.path.join(f["rel_dir"], f["name"]) if f["rel_dir"] else f["name"]
    dst = os.path.join(out_root, _course_dir(f, course), f["stem"] + ".mp4")
    return rel, dst


def prewarm(files, args, out_root, enc, cache_path, cache, course=""):
    """先并发把重的活干完：转码 → 识别 → 整理。

    为什么这么排：
        转码吃显卡、识别和整理只是等云端，两个阶段互不抢资源。
        先全转完（同时 2 路），再全识别（同时 4 路），
        总时间从「一个个排队」变成「取最慢的那批」。
    结果写进 _识别缓存.json，主循环直接拿来用，不用重算。
    """
    import threading
    from concurrent.futures import ThreadPoolExecutor, as_completed

    lock = threading.Lock()

    def flush_cache():
        tmp = cache_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cache, fh, ensure_ascii=False)
        os.replace(tmp, cache_path)

    # ── 阶段 A：并发转码 ──
    todo = []
    for f in files:
        rel, dst = _paths_of(f, out_root, course)
        if (os.path.exists(dst) and os.path.getsize(dst) > 1024 * 512
                and not args.force):
            continue
        todo.append((rel, f, dst))

    if todo:
        print()
        say(f"① 并发转码 {len(todo)} 个（{args.jobs} 路，{args.height}p "
            f"crf {args.crf}）…", "▸")

        # 先把每集的时长探出来，进度条才能按「视频秒数」算
        durs = {}
        for rel, f, _dst in todo:
            try:
                durs[rel] = float(BC.probe_v(f["path"]).get("duration") or 0)
            except Exception:
                durs[rel] = 0.0
        total_sec = sum(durs.values())
        bar = LiveBar("转码", total_sec=total_sec).start()

        slot_pool = list(range(max(1, args.jobs)))
        slot_lock = threading.Lock()

        def take_slot():
            with slot_lock:
                return slot_pool.pop(0) if slot_pool else 0

        def give_back(sl):
            with slot_lock:
                if sl not in slot_pool:
                    slot_pool.append(sl)

        def conv(rel, f, dst):
            sl = take_slot()
            base = os.path.basename(rel)
            bar.update(sl, name=base[:14], dur=durs.get(rel, 0.0), pos=0.0)
            try:
                info = BC.probe_v(f["path"])
                os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
                tmp = dst + ".part"
                ok, note, _ = step_convert(
                    f["path"], tmp, info, args, enc, quiet=True,
                    on_progress=lambda t: bar.update(sl, pos=t))
                if not ok:
                    try:
                        os.remove(tmp)
                    except Exception:
                        pass
                    bar.drop(sl)
                    return rel, False, note
                os.replace(tmp, dst)
                # 转好了就删源文件，边转边腾空间
                freed = drop_source(f["path"], f["size"], args)
                bar.update(sl, done=True)
                bar.drop(sl)
                return rel, True, note + (f"｜已删源 {freed/1048576:.0f} MB" if freed else "")
            finally:
                give_back(sl)

        t0 = time.time()
        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
            futs = {ex.submit(conv, *x): x for x in todo}
            for n, fu in enumerate(as_completed(futs), 1):
                rel, ok, note = fu.result()
                mark = "✓" if ok else "✗"
                print()
                say(f"[{n}/{len(todo)}] {os.path.basename(rel)[:30]:<32} {note}", mark)
        bar.stop()
        say(f"① 转码完成，{time.time()-t0:.0f} 秒"
            f"（{total_sec/60:.0f} 分钟的视频，"
            f"{total_sec/max(1, time.time()-t0):.1f} 倍速）", "✓")

    # ── 阶段 B：并发识别 + 整理 ──
    if args.no_asr:
        return
    todo = []
    for f in files:
        rel, dst = _paths_of(f, out_root, course)
        if rel in cache and cache[rel].get("cues"):
            continue
        if not os.path.exists(dst):
            continue
        todo.append((rel, f, dst))

    if not todo:
        return
    print()
    say(f"② 并发识别 {len(todo)} 个（{args.asr_jobs} 路）…", "▸")
    t0 = time.time()

    def asr_ai(rel, f, dst):
        try:
            cues, note = step_asr(dst, args)
        except Exception as e:
            return rel, 0, f"识别失败 {e}"
        ai = {}
        if cues and not args.no_ai:
            try:
                ai = step_ai(cues, f["stem"], args)
            except Exception as e:
                note += f"／整理失败 {e}"
        with lock:
            cache[rel] = {"cues": cues, "ai": ai, "at": time.strftime("%m-%d %H:%M")}
        flush_cache()
        return rel, len(cues), note

    bar2 = LiveBar("识别", total_items=len(todo)).start()
    slot_lock2 = threading.Lock()
    pool2 = list(range(max(1, args.asr_jobs)))

    def take2():
        with slot_lock2:
            return pool2.pop(0) if pool2 else 0

    def back2(sl):
        with slot_lock2:
            if sl not in pool2:
                pool2.append(sl)

    def asr_ai_slot(rel, f, dst):
        sl = take2()
        bar2.update(sl, name=os.path.basename(rel)[:14])
        try:
            r = asr_ai(rel, f, dst)
        finally:
            bar2.update(sl, done=True)
            bar2.drop(sl)
            back2(sl)
        return r

    with ThreadPoolExecutor(max_workers=max(1, args.asr_jobs)) as ex:
        futs = {ex.submit(asr_ai_slot, *x): x for x in todo}
        for n, fu in enumerate(as_completed(futs), 1):
            rel, n_cues, note = fu.result()
            mark = "✓" if n_cues else "✗"
            print()
            say(f"[{n}/{len(todo)}] {os.path.basename(rel)[:30]:<32} {n_cues} 句", mark)
    bar2.stop()
    say(f"② 识别完成，{time.time()-t0:.0f} 秒", "✓")


def step_feishu(ep, md, args, env):
    """④ 写飞书，一集一篇。返回页面链接。"""
    import feishu_doc as FD

    fs = FD.Feishu(env["FEISHU_APP_ID"], env["FEISHU_APP_SECRET"])
    node = fs.wiki_node(env.get("FEISHU_WIKI_TOKEN", ""))
    key = f"ep-{ep['id']}-{ep['stem']}"
    title = ep["title"]

    doc, node_token, created = fs.ensure_doc(
        key, title, node["space_id"], node["node_token"])
    blocks = FD.md_to_blocks(md)
    fs.replace_body(doc, blocks)
    return f"{env.get('FEISHU_DOMAIN', '')}/wiki/{node_token}", created


# ══════════════════════ 主流程 ══════════════════════

def main():
    ap = argparse.ArgumentParser(
        description="视频 → mp4 → 识别 → 整理 → 飞书，一条命令跑完")
    ap.add_argument("--src", required=True, help="视频目录（会钻进子目录）")
    ap.add_argument("--out", default=os.path.join(HERE, "转码完成"),
                    help="转好的 mp4 放哪（默认 .\\转码完成）")

    ap.add_argument("--height", type=int, default=720,
                    help="输出高度，默认 720（课程视频够看，还快 2 倍）")
    ap.add_argument("--crf", type=int, default=26,
                    help="画质，数字越小越好越大，默认 26")
    ap.add_argument("--shrink", action="store_true",
                    help="顺便压到 --height（省空间）")
    ap.add_argument("--cpu", action="store_true", help="强制 CPU 转码")

    ap.add_argument("--no-asr", action="store_true", help="不识别")
    ap.add_argument("--no-ai", action="store_true", help="不调 DeepSeek")
    ap.add_argument("--feishu", action="store_true", help="写飞书（一集一篇）")
    ap.add_argument("--device", default="cpu", help="识别用 cpu 还是 cuda")
    ap.add_argument("--hotword", default="",
                    help="识别热词，空格分隔")

    ap.add_argument("--data", default=os.path.join(HERE, "data.json"),
                    help="课程数据写哪个文件（默认 data.json）")
    ap.add_argument("--keep-video", action="store_true", help="原视频不删")
    ap.add_argument("--keep-mp4", action="store_true", help="转好的 mp4 也不留着")
    ap.add_argument("--force", action="store_true", help="做过的也重做")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--match", default="")
    ap.add_argument("--jobs", type=int, default=2,
                    help="同时转几个（默认 2）。显卡编码器能扛 2~3 个")
    ap.add_argument("--asr-jobs", type=int, default=4,
                    help="同时识别几个（默认 4）。识别是等云端，可以开多")
    ap.add_argument("--dry", action="store_true", help="只看计划")

    args = ap.parse_args()

    if not B.have("ffmpeg") or not B.have("ffprobe"):
        raise SystemExit("  没装 ffmpeg")

    env = {}
    if args.feishu:
        try:
            import envfile as EF
            EF.load()
        except Exception:
            pass
        env = {
            "FEISHU_APP_ID": os.environ.get("FEISHU_APP_ID", ""),
            "FEISHU_APP_SECRET": os.environ.get("FEISHU_APP_SECRET", ""),
            "FEISHU_WIKI_TOKEN": os.environ.get("FEISHU_WIKI_TOKEN", ""),
            "FEISHU_DOMAIN": os.environ.get("FEISHU_DOMAIN", ""),
        }
        if not env["FEISHU_APP_ID"] or not env["FEISHU_APP_SECRET"]:
            raise SystemExit("  keys.env 里没有 FEISHU_APP_ID / FEISHU_APP_SECRET")

    if not args.no_asr:
        try:
            import asr_funasr  # noqa: F401
        except ImportError as e:
            raise SystemExit(f"  本地识别装不上：{e}\n"
                             f"    pip install funasr modelscope kaldi-native-fbank")

    out_root = os.path.abspath(args.out)
    os.makedirs(out_root, exist_ok=True)
    state_path = os.path.join(out_root, "_流水线进度.json")
    state = load_json(state_path, {})
    enc = B.pick_encoder(args.cpu)

    files = BC.scan(args.src, {os.path.basename(out_root)})
    if args.match:
        files = [f for f in files
                 if args.match in os.path.join(f["rel_dir"], f["name"])]
    # --force 的意思是「做过的也重做」，不是「什么都不做」。
    # 原来写成 not args.force and ... 反了，加了 --force 反而一个文件都不处理。
    files = [f for f in files
             if args.force
             or state.get(os.path.join(f["rel_dir"], f["name"]), {}).get("done") is not True]
    if args.limit:
        files = files[:args.limit]

    print()
    print("  " + "═" * 62)
    print("  一条龙：转码 → 识别 → 整理 → 飞书")
    print("  " + "═" * 62)
    say(f"来源      {os.path.abspath(args.src)}")
    say(f"输出      {out_root}（剩 {free_gb(out_root):.1f} GB）")
    say(f"转码      {args.height}p crf {args.crf}"
        f"{'（--shrink 会压）' if args.shrink else ''}"
        f"  {'显卡' if enc == 'nvenc' else 'CPU'}")
    say(f"识别      {'跳过（--no-asr）' if args.no_asr else f'本地 FunASR（{args.device}）'}")
    say(f"整理      {'跳过（--no-ai）' if args.no_ai else 'DeepSeek'}")
    say(f"飞书      {'写，一集一篇' if args.feishu else '跳过'}")
    say(f"原视频    {'留着' if args.keep_video else '每转完一个就删（省空间）'}")

    if not files:
        print()
        say("没有要处理的，收工", "✓")
        print()
        return 0

    total = sum(f["size"] for f in files)
    print()
    say(f"要处理 {len(files)} 个，合计 {total/(1024**3):.1f} GB", "▸")
    for f in files:
        info = BC.probe_v(f["path"])
        act = "换壳" if BC.choose_action(info, "full") == "remux" else "重编码"
        print(f"      {os.path.join(f['rel_dir'], f['name'])}")
        print(f"        {BC.describe_codec(info)} {info.get('height', 0)}p "
              f"→ {act}")

    if args.dry:
        print()
        say("--dry：到此为止，没动手", "★")
        print()
        return 0

    # 集号接着已有的往下排，不然会把 01/02/03 覆盖掉
    _d = load_json(args.data, {"episodes": []})
    _ids = []
    for _e in (_d.get("episodes") or []):
        try:
            _ids.append(int(str(_e.get("id", "0")).lstrip("0") or 0))
        except ValueError:
            pass
    id_base = max(_ids) if _ids else 0
    if id_base:
        say(f"data.json 里已有 {len(_d.get('episodes') or [])} 集，"
            f"新的从第 {id_base + 1} 集开始编号", "▸")

    course_name = os.path.basename(os.path.abspath(args.src))
    check_params(args.data, args.height, args.crf, enc)

    stats = {"ok": 0, "fail": 0, "skip": 0}
    t_all = time.time()

    # 先把重的活并发干完，主循环只负责写数据
    cache_path = os.path.join(out_root, "_识别缓存.json")
    cache = load_json(cache_path, {})
    prewarmed = False
    if args.jobs > 1 or args.asr_jobs > 1:
        prewarm(files, args, out_root, enc, cache_path, cache, course_name)
        cache = load_json(cache_path, {})
        prewarmed = True

    for i, f in enumerate(files, 1):
        rel = os.path.join(f["rel_dir"], f["name"]) if f["rel_dir"] else f["name"]
        stem = f["stem"]
        dst = os.path.join(out_root, _course_dir(f, course_name), stem + ".mp4")
        os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)

        print()
        print("  " + "─" * 62)
        say(f"[{i}/{len(files)}]  {rel}   {f['size']/(1024**2):.0f} MB", "★")

        # 并发阶段可能已经把源文件删了，那就探测转好的 mp4 来拿时长
        probe_at = f["path"] if os.path.exists(f["path"]) else dst
        info = BC.probe_v(probe_at) if os.path.exists(probe_at) else {}

        # 同一个视频在两个盘各有一份：时长精确到 0.1 秒都一样，就当成重复
        _dur = round(info.get("duration", 0), 1)
        if _dur > 0:
            _eps = load_json(args.data, {}).get("episodes") or []
            _dup = next((e for e in _eps
                         if abs(float(e.get("duration") or 0) - _dur) < 0.6), None)
            if _dup and not args.force:
                say(f"跳过：时长跟「{_dup.get('title')}」一样（{_dur/60:.1f} 分钟），"
                    f"同一个视频", "✓")
                stats["skip"] = stats.get("skip", 0) + 1
                continue

        need = f["size"] * 2 / (1024 ** 3) + 1
        if free_gb(out_root) < need:
            say(f"空间不够：要 {need:.1f} GB，只剩 {free_gb(out_root):.1f} GB", "✗")
            break

        rec = state.get(rel) or {}

        # ── ① 转码 ──
        # 并发阶段刚转过的话，就别再转一遍了（--force 也已经在那里生效过了）
        if (os.path.exists(dst) and os.path.getsize(dst) > 1024 * 512
                and (prewarmed or not args.force)):
            say("mp4 已经在输出目录，跳过转码", "✓")
        else:
            tmp = dst + ".part"
            ok, note, was_remux = step_convert(f["path"], tmp, info, args, enc)
            if not ok:
                say(f"转码失败：{note}", "✗")
                try:
                    os.remove(tmp)
                except Exception:
                    pass
                stats["fail"] += 1
                continue
            os.replace(tmp, dst)
            say(f"{'换壳' if was_remux else '转码'}完成  {note}", "✓")
            # 顺序模式下也一样，转完就删
            _freed = drop_source(f["path"], f["size"], args)
            if _freed:
                say(f"源文件已删，腾出 {_freed/1048576:.0f} MB", "✓")
        rec["mp4"] = dst
        save_json(state_path, state)

        # ── ② 识别 ──
        cues = []
        _hit = cache.get(rel) or {}
        if not args.no_asr:
            if _hit.get("cues"):
                cues = _hit["cues"]
                say(f"识别 {len(cues)} 句（用的是并发阶段的缓存）", "✓")
                rec["cues"] = True
            else:
                try:
                    cues, note = step_asr(dst, args)
                    say(f"识别 {len(cues)} 句，{note}", "✓")
                    rec["cues"] = True
                except Exception as e:
                    say(f"识别失败：{e}", "✗")
                    stats["fail"] += 1
                    continue
        save_json(state_path, state)

        # ── ③ 整理 ──
        ai = {}
        if cues and not args.no_ai and _hit.get("ai"):
            ai = _hit["ai"]
            say(f"整理已在缓存里：{ai.get('oneLine', '')[:28]}", "✓")
            rec["ai"] = True
        elif cues and not args.no_ai:
            try:
                say("DeepSeek 整理中…", "▸")
                ai = step_ai(cues, stem, args)
                say(f"整理完成：{ai.get('oneLine', '')[:30]}", "✓")
                rec["ai"] = True
            except Exception as e:
                say(f"整理失败：{e}", "!")
        save_json(state_path, state)

        # ── ④ 飞书 ──
        if args.feishu and cues:
            ep = {"id": f"{i:02d}", "stem": stem, "title": stem,
                  # 文件在源目录根下时用源目录名当章节，
                # 不然「第一段」「第二段」这种名字会跟别的课撞
                "chapter": (f["rel_dir"].split(os.sep)[0] if f["rel_dir"]
                            else os.path.basename(os.path.abspath(args.src))),
                  "duration": info.get("duration", 0), "cues": cues, "ai": ai}
            try:
                import feishu_doc as FD
                md = FD.episode_markdown(ep, os.path.basename(os.path.abspath(args.src)))
                url, created = step_feishu(ep, md, args, env)
                say(f"{'新建' if created else '更新'}飞书文档  {url}", "✓")
                rec["feishu"] = url
            except Exception as e:
                say(f"写飞书失败：{e}", "!")
            save_json(state_path, state)

        # ── ⑤ 写进 data.json（不然字幕和总结算完就没了）──
        if cues:
            eid = f"{id_base + i:02d}"
            rel_src = os.path.join(f["rel_dir"], f["name"]) if f["rel_dir"] else f["name"]
            ep_j = {
                "id": eid,
                "title": stem,
                "chapter": (f["rel_dir"].split(os.sep)[0] if f["rel_dir"]
                            else os.path.basename(os.path.abspath(args.src))),
                "video": rel_src,
                "duration": round(info.get("duration", 0), 1),
                # 记下这集是怎么转出来的。万一参数选错了，
                # 至少知道要重下哪个源文件、当时用的什么参数。
                "transcode": {
                    "height": args.height,
                    "crf": args.crf,
                    "enc": enc,
                    "at": time.strftime("%Y-%m-%d %H:%M"),
                    "source": f["name"],
                    "sourceRel": rel_src,
                    "sourceMB": round(f["size"] / 1048576),
                },
                # relpath 跨盘符会抛 ValueError（C: 和 E: 不算同一个盘）
                "videoWeb": dst.replace("\\", "/"),
                "cues": cues,
                "ai": ai or {},
            }
            try:
                n = upsert_episode(args.data, ep_j,
                                   os.path.basename(os.path.abspath(args.src)))
                say(f"写进 data.json（现在 {n} 集）", "✓")
                rec["in_data"] = True
            except Exception as e:
                say(f"写 data.json 失败：{e}", "!")

        # ── ⑥ 删原视频（并发/顺序阶段基本都删过了，这里只是兜底）──
        if not args.keep_video and os.path.exists(f["path"]):
            _freed = drop_source(f["path"], f["size"], args)
            if _freed:
                say(f"原视频已删，省下 {_freed/1048576:.0f} MB", "✓")

        if not args.keep_mp4 and (rec.get("feishu") or args.no_asr):
            # 已经上了飞书（或者根本没要文本），本地 mp4 也可以不要了
            try:
                os.remove(dst)
                say("本地 mp4 也删了", "✓")
            except Exception:
                pass

        rec["done"] = True
        state[rel] = rec
        save_json(state_path, state)
        stats["ok"] += 1

    print()
    print("  " + "═" * 62)
    print(f"  完成 {stats['ok']}   跳过 {stats['skip']}   失败 {stats['fail']}   "
          f"用了 {(time.time() - t_all)/60:.0f} 分钟")
    print()

    # 顺手写一份汇总，方便看哪些没上飞书
    done = {k: v for k, v in state.items() if v.get("done")}
    if done:
        rows = []
        for k, v in done.items():
            rows.append({"文件": k, "飞书": v.get("feishu", ""),
                         "有字幕": bool(v.get("cues")), "有总结": bool(v.get("ai"))})
        p = os.path.join(out_root, "_汇总.json")
        save_json(p, rows)
        say(f"汇总在 {p}", "▸")
    print()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
        print("  手动停下了。进度记着，下次接着来。")
        print()
