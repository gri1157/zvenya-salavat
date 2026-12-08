import os, re, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def get(u):
    try: return api.fetch(u)
    except Exception as e: print("ERR", u, e); return ""
c = get("https://www.sports.ru/hockey/tournament/kubok-pervogo-kanala/calendar/")
for m in re.finditer(r'href="([^"]+)"[^>]*>\s*(?:<[^>]+>\s*)*(Сборная России мужчины|Календарь Россия|Матч-центр)', c): print("HREF", m.group(2), m.group(1))
print("seasons:", sorted(set(re.findall(r'calendar/\?s=\d+|s=\d+[^"]{0,20}', c)))[:20])
for d in ["2026-12-06", "2026-12-12", "2026-12-13"]:
    q = get(f"https://www.sports.ru/hockey/match/{d}/")
    L = api.text_lines(q)
    print("== SR day", d, len(q), "ids:", list(dict.fromkeys(re.findall(r'/hockey/match/(\d+)/', q)))[:40])
    for i, x in enumerate(L):
        if re.search(r"Росси|Беларус|Казахстан|Кубок Первого|Салават", x) and len(x) < 160: print(f"  [{i}] {x}")
se = get("https://www.sport-express.net/hockey/L/matchcenter/129446/")
for m in re.finditer(r'href="([^"]+)"[^>]*>\s*(?:<[^>]+>\s*)*(Матч-центр|Результаты|LIVE)\s*<', se): print("SE HREF", m.group(2), m.group(1))
for u in ["https://www.sport-express.net/live/", "https://www.sport-express.net/hockey/live/", "https://www.sport-express.net/hockey/L/calendar/"]:
    q = get(u); print("==", u, len(q), list(dict.fromkeys(re.findall(r'matchcenter/(\d+)', q)))[:10])
