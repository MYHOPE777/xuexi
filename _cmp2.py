import difflib, io, json, os, sys
for s in (sys.stdout, sys.stderr):
    try: s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
HERE = os.path.dirname(os.path.abspath(__file__))
data = json.load(io.open(os.path.join(HERE,"data.json"), encoding="utf-8"))
ep = next(e for e in data["episodes"] if "框架憋单2" in str(e.get("title")))
volc = ep["cues"]

def load(fn):
    p = os.path.join(HERE, fn)
    if not os.path.exists(p): return None
    return json.load(io.open(p, encoding="utf-8"))["cues"]

rows = [("火山豆包（付费）", volc)]
for fn, name in [("_cmp_siliconflow.json","硅基流 SenseVoice"),
                 ("_cmp_funasr.json","本地 FunASR"),
                 ("_cmp_funasr_hw.json","本地 FunASR + 热词")]:
    c = load(fn)
    if c: rows.append((name, c))

tv = "".join(c["text"] for c in volc)
print()
print(f"  {'方案':<22}{'句数':>6}{'相似度':>9}")
print("  " + "-"*40)
for name, cs in rows:
    ts = "".join(c["text"] for c in cs)
    r = difflib.SequenceMatcher(None, tv, ts).ratio()
    print(f"  {name:<22}{len(cs):>6}{r*100:>8.1f}%")

words = ["话术","逼单","上车","千次","罗盘","洗透","封单","曝光","福利","待支付"]
print()
print(f"  {'关键词':<8}" + "".join(f"{n:>18}" for n,_ in rows))
print("  " + "-"*(8+18*len(rows)))
for w in words:
    line = f"  {w:<8}"
    for _, cs in rows:
        line += f"{''.join(c['text'] for c in cs).count(w):>18}"
    print(line)