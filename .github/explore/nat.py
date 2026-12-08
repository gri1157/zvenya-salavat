import os, re, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
p = api.fetch(f"{api.SE}/hockey/L/matchcenter/129454/")
hrefs = set()
for m in re.finditer(r'href="([^"]+)"[^>]*>\s*(?:<[^>]+>\s*)*(Кубок Первого канала|Еврохоккейтур|МЧМ по хоккею 2027)', p):
    hrefs.add((m.group(2), m.group(1)))
print("MENU:", hrefs)
seen = set()
def scan(u, depth=0):
    if u in seen or depth > 1: return
    seen.add(u)
    try: q = api.fetch(u if u.startswith("http") else api.SE + u)
    except Exception as e: print("ERR", u, e); return
    ids = list(dict.fromkeys(re.findall(r'matchcenter/(\d+)', q)))
    sub = sorted(set(re.findall(r'href="(/hockey/L/(?:kubok|eht|euro|channel)[^"]*)"', q)))
    print("==", u, "ids:", ids[:30], "sub:", sub[:20])
    for s in sub:
        if any(k in s for k in ("calendar", "schedule", "results")): scan(s, depth+1)
    return ids
allids = []
for name, h in hrefs:
    allids += scan(h) or []
for mid in list(dict.fromkeys(allids))[:12]:
    try: q = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
    except Exception as e: print(mid, "ERR", e); continue
    t = api.text_lines(q)[0][:140]
    print(mid, t, "| state:", api.se_state(q, mid))
