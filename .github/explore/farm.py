import os, re, sys, tempfile, json, urllib.request
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def get(u, raw=False):
    try: return api.fetch(u)
    except Exception as e: print("ERR", u, repr(e)[:200]); return ""
p = get(f"{api.SE}/hockey/L/matchcenter/132580/")
L = api.text_lines(p)
print("SE Toros lines", len(L))
for i, x in enumerate(L):
    if re.search(r"^\d{1,2}:\d{2}$|Гол|гол|Штраф|штраф|Удален|период", x) and len(x) < 120: print(f"  [{i}] {x}")
for k in ['"events"', '"goals"', 'goal', 'protocol', '/api/', 'matchcenter-events', 'translation', 'online']:
    i = p.find(k); print("KEY", k, i, re.sub(r"\s+", " ", p[max(0,i-100):i+250]) if i >= 0 else "")
# Sports.ru: матч Тороса 07.12
q = get("https://www.sports.ru/hockey/match/2026-12-07/")
i = q.find("Торос"); print("SR day Toros at", i)
seg = q[max(0, i-3000):i+3000] if i > 0 else ""
print("SR links near:", re.findall(r'/hockey/match/([a-z0-9\-]+)/', seg)[:20])
for m in dict.fromkeys(re.findall(r'/hockey/match/([a-z0-9\-]+)/', seg)):
    if re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", m): continue
    r = get(f"https://www.sports.ru/hockey/match/{m}/")
    t = api.text_lines(r)[0] if r else ""
    if "Торос" in t:
        print("SR Toros match", m, t[:140]); print("  goals:", api.parse_goals(r))
        LL = api.text_lines(r)
        for j, x in enumerate(LL):
            if re.search(r"Торос|Химик", x) and len(x) < 80: print(f"   [{j}] {x}")
        break
q = get("https://www.sports.ru/hockey/match/2026-12-06/")
i = q.find("Толпар"); print("SR day Tolpar at", i)
seg = q[max(0, i-3000):i+3000] if i > 0 else ""
for m in dict.fromkeys(re.findall(r'/hockey/match/([a-z0-9\-]+)/', seg)):
    if re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", m): continue
    r = get(f"https://www.sports.ru/hockey/match/{m}/")
    t = api.text_lines(r)[0] if r else ""
    if "Толпар" in t:
        print("SR Tolpar match", m, t[:140]); print("  goals:", api.parse_goals(r)); break
for u in ["https://www.vhlru.ru/", "https://www.vhlru.ru/calendar/", "https://mhl.khl.ru/", "https://mhl.khl.ru/calendar/"]:
    r = get(u); print("==", u, len(r), r[:150].replace("\n", " ") if r else "")
a = get("https://www.sport-express.net/hockey/kubok-pervogo-kanala/news/obyavlen-sostav-sbornoy-rossiya-25-na-kubok-pervogo-kanala-v-dekabre-2026-2476130/")
LL = api.text_lines(a)
for j, x in enumerate(LL):
    if re.search(r"Вратари|Защитники|Нападающие|Салават", x) and len(x) < 900: print(f"  ROSTER[{j}] {x}")
