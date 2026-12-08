import os, re, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def get(u):
    try: return api.fetch(u)
    except Exception as e: print("ERR", u, e); return ""
T = "https://www.sports.ru/hockey/tournament/kubok-pervogo-kanala/"
q = get(T)
print("LINKS:", sorted(set(re.findall(r'(?:https://www\.sports\.ru)?(/hockey/(?:tournament/kubok-pervogo-kanala|club|match)/[^"\s\'<>]*)', q)))[:60])
for sub in ["calendar/", "table/"]:
    c = get(T + sub)
    print("==", sub, len(c), sorted(set(re.findall(r'(/hockey/match/[^"\s\'<>]+)', c)))[:30])
    L = api.text_lines(c)
    for i, x in enumerate(L):
        if re.search(r"Росси|Беларус|Казахстан|\d{2}\.12\.2026", x) and len(x) < 200: print(f"  [{i}] {x}")
