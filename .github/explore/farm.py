import os, re, sys, tempfile, json
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def get(u):
    try: return api.fetch(u)
    except Exception as e: print("ERR", u, repr(e)[:200]); return ""
def obj(p, key):
    i = p.find(key)
    if i < 0: return None
    s = p.find("{", i); d = 0; q = False; j = s
    while j < len(p):
        c = p[j]
        if q:
            if c == "\\": j += 1
            elif c == '"': q = False
        elif c == '"': q = True
        elif c == "{": d += 1
        elif c == "}":
            d -= 1
            if d == 0: break
        j += 1
    return json.loads(p[s:j+1])
def strip(o):
    if isinstance(o, dict): return {k: strip(v) for k, v in o.items() if k not in ("logo", "tag", "photo", "image", "__meta", "avatar")}
    if isinstance(o, list): return [strip(x) for x in o]
    return o
for mid in ["132580", "131626", "129446"]:
    p = get(f"{api.SE}/hockey/L/matchcenter/{mid}/")
    g = obj(p, '"goalsAndPenalties":')
    s = json.dumps(strip(g), ensure_ascii=False)
    print("== GP", mid, len(s)); print(s[:2500])
    t = obj(p, '"matchTimeline":'); print("TIMELINE", json.dumps(strip(t), ensure_ascii=False)[:600])
    for k in ['"lineups"', '"composition"', '"teamsComposition"', '"players":[']:
        i = p.find(k); print("KEY", k, i, re.sub(r"\s+", " ", p[i:i+300]) if i >= 0 else "")
a = get("https://www.sport-express.net/hockey/kubok-pervogo-kanala/news/obyavlen-sostav-sbornoy-rossiya-25-na-kubok-pervogo-kanala-v-dekabre-2026-2476130/")
LL = api.text_lines(a)
for j, x in enumerate(LL):
    if re.search(r"^Нападающие", x): print("FWD", LL[j+1])
n = get("https://www.sport-express.net/hockey/kubok-pervogo-kanala/news/")
for m in re.finditer(r'href="(/hockey/kubok-pervogo-kanala/news/[^"]+)"[^>]*>([^<]{10,200})<', n):
    if re.search(r"Дронов|Юдин|замен|состав|травм|вместо", m.group(2), re.I): print("NEWS", m.group(2), m.group(1))
v = get("https://www.vhlru.ru/calendar/")
i = v.find("Торос")
print("VHL links:", sorted(set(re.findall(r'href="(/[^"]*game[^"]*|/[^"]*match[^"]*)"', v)))[:15])
