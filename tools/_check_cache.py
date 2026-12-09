import os, sys
sys.stdout.reconfigure(encoding="utf-8")
p = os.path.join("dist", "weike", "assets", "lock.js")
d = open(p, encoding="utf-8").read()
print("lock.js 里还有 no-store 吗:", "cache: 'no-store'" in d)
print("还有 ?_= 时间戳吗:", "?_=" in d)
s = open(os.path.join("dist", "weike", "sw.js"), encoding="utf-8").read()
print("sw.js 跳过 .enc 吗:", "|enc)" in s)
print("sw.js 缓存版本:", [l for l in s.splitlines() if "course-shell" in l][:1])
