import os, re, sys, tempfile, json
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def get(u):
    try: return api.fetch(u)
    except Exception as e: print("ERR", u, e); return ""
found = {}
for d in ["04-12-2026","05-12-2026","06-12-2026","07-12-2026","09-12-2026","10-12-2026","11-12-2026","12-12-2026","13-12-2026"]:
    q = get(f"https://www.sport-express.net/live/hockey/{d}/")
    ids = list(dict.fromkeys(re.findall(r'matchcenter/(\d+)', q)))
    for mid in ids:
        p = get(f"{api.SE}/hockey/L/matchcenter/{mid}/")
        L = api.text_lines(p)
        t = L[0] if L else ""
        if re.search(r"Торос|Толпар|Россия", t):
            r = api.parse_se(p); st = api.se_state(p, mid)
            ko = re.search(r"\d{1,2} [а-я]+ \([а-я]{2}\) \d{4}, \d{1,2}:\d{2}", " ".join(L[:500]))
            print(d, mid, t[:150], "| KO:", ko.group(0) if ko else None, "| st:", st, "| per", r["period"], "| goals", len(r["goals"]), r["goals"][:2], "| pens", len(r["pens"]))
            found[mid] = (d, t)
            if st and st["code"] == "finished" and ("finished" + t[:40]) not in found:
                found["finished" + t[:40]] = 1
                open(f"/tmp/se_{mid}.html", "w").write(p)
    print("day", d, len(ids), "ids")
# ищем составы на странице сыгранного матча КХЛ
p = get(f"{api.SE}/hockey/L/matchcenter/129446/")
for k in ["lineup", "Составы", "Состав", "squad", "roster"]:
    i = p.find(k); print("KEY", k, i, re.sub(r"\s+", " ", p[i:i+300]) if i > 0 else "")
