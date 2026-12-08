import os, re, sys, tempfile, json, urllib.request
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def get(u):
    try: return api.fetch(u)
    except Exception as e: print("ERR", u, repr(e)[:200]); return ""
p = get(f"{api.SE}/hockey/L/matchcenter/129446/")
print("SE KO 129446:", re.findall(r'"code":"date","title":"Время, дата:","value":"([^"]+)"', p))
v = get("https://www.vhlru.ru/calendar/")
for m in re.finditer(r"Торос", v):
    seg = v[max(0, m.start()-4000):m.start()+4000]
    if "07.12" in seg or "07 дек" in seg or "7 декабря" in seg:
        gids = re.findall(r"idgame=(\d+)", seg)
        print("cand gids", gids[:10], " | ".join(api.text_lines(seg))[:600]); break
for u in ["https://www.vhlru.ru/teams/15531/calendar/", "https://www.vhlru.ru/teams/15531/"]:
    r = get(u); print("==", u, len(r), list(dict.fromkeys(re.findall(r"idgame=(\d+)", r)))[:10])
# возьмём завершённые игры и найдём Химик — Торос
for gid in range(903996, 904400, 1):
    pass
gids = list(dict.fromkeys(re.findall(r"idgame=(\d+)", v)))
print("total gids", len(gids), gids[:3], gids[-3:])
hit = None
for gid in gids:
    i = v.find(f"idgame={gid}")
    s2 = v[max(0, i-6000):i]
    if s2.rfind("Химик") > s2.rfind("idgame=") and s2.rfind("Торос") > s2.rfind("idgame="):
        hit = gid; break
print("hit", hit)
if hit:
    r = get(f"https://www.vhlru.ru/report/1430/?idgame={hit}")
    L = api.text_lines(r)
    print("REPORT", len(L), " | ".join(L[:40])[:800])
    for j, x in enumerate(L):
        if re.search(r"Гол|Взятие|Штраф|Удал|^\d{1,2}:\d{2}$", x) and len(x) < 120: print(f"   [{j}] {x}")
