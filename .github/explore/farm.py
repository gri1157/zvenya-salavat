import os, re, sys, tempfile, json, urllib.request
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def get(u):
    try:
        req = urllib.request.Request(u, headers=api.UA)
        with urllib.request.urlopen(req, timeout=60) as r: return r.read().decode("utf8", "replace")
    except Exception as e: print("ERR", u, repr(e)[:200]); return ""
t = get("https://www.vhlru.ru/teams/15531/")
L = api.text_lines(t)
for j, x in enumerate(L):
    if re.search(r"Химик|07\.12|7 дек", x) and len(x) < 120: print(f" T[{j}] {x}")
i = t.find("Химик")
print("near Химик ids:", re.findall(r"idgame=(\d+)|/report/1430/\?idgame=(\d+)|game[s]?/(\d+)", t[max(0,i-3000):i+3000])[:10])
for gid in re.findall(r"idgame=(\d+)", t)[:3] + ["904420", "904400"]:
    r = get(f"https://www.vhlru.ru/report/1430/?idgame={gid}")
    LL = api.text_lines(r)
    print("== REPORT", gid, len(LL), " | ".join(LL[:25])[:500])
    for j, x in enumerate(LL):
        if re.search(r"^Гол|Взятие ворот|Голы|Штраф|^\d{1,2}:\d{2}$", x) and len(x) < 120: print(f"   [{j}] {x} || {' / '.join(LL[j+1:j+5])[:200]}")
