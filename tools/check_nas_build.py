import json, os, sys
from urllib.parse import unquote

sys.stdout.reconfigure(encoding="utf-8")
ROOT = sys.argv[1] if len(sys.argv) > 1 else r"E:\学习站-nas"

for cid in sorted(os.listdir(ROOT)):
    d = os.path.join(ROOT, cid)
    dp = os.path.join(d, "data.json")
    if not os.path.isfile(dp):
        continue
    data = json.load(open(dp, encoding="utf-8"))
    eps = data.get("episodes", [])
    ok = miss = 0
    missing = []
    sample = None
    audio_only = bool(data.get("audioOnly"))
    for e in eps:
        url = (e.get("audio") if audio_only else e.get("videoWeb")) \
            or e.get("videoWeb") or e.get("audio") or ""
        if not url:
            continue
        if sample is None:
            sample = url
        rel = unquote(url)
        fp = os.path.join(d, rel.replace("/", os.sep))
        if os.path.isfile(fp):
            ok += 1
        else:
            miss += 1
            missing.append(rel)
    print(f"== {cid}  videoMode={data.get('videoMode')}  audioOnly={bool(data.get('audioOnly'))}")
    print(f"   集数 {len(eps)}  地址能对上文件 {ok}  对不上 {miss}")
    print(f"   示例 URL: {sample}")
    if missing:
        for m in missing[:3]:
            print("   ✗", m)
