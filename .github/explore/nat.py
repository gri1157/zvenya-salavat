import os, re, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def get(u):
    try: return api.fetch(u)
    except Exception as e: print("ERR", u, e); return ""
for d in ["2026-12-12", "2026-12-13"]:
    q = get(f"https://www.sports.ru/hockey/match/{d}/")
    L = api.text_lines(q)
    print("== SR day", d, " | ".join(L[655:700]))
    i = q.find("Кубок Первого канала")
    print("   HTML near:", re.sub(r"\s+", " ", q[i:i+3000])[:1800])
for mid in ["1968226", "1986915", "1987798", "1987796", "1968183"]:
    q = get(f"https://www.sports.ru/hockey/match/{mid}/")
    L = api.text_lines(q)
    print("== SR match", mid, L[0][:150] if L else "", "| page_match:", api.page_match(q)[:2], "| goals:", api.parse_goals(q)[:3])
for u in ["https://www.sport-express.net/live/hockey/", "https://www.sport-express.net/live/hockey/?date=2026-12-12", "https://www.sport-express.net/live/hockey/12-12-2026/", "https://www.sport-express.net/live/12-12-2026/"]:
    q = get(u)
    if not q: continue
    i = q.find("Кубок Первого")
    print("==", u, len(q), "ids", list(dict.fromkeys(re.findall(r'matchcenter/(\d+)', q)))[:12], "| kubok at", i)
    if i > 0: print("   ", " | ".join(api.text_lines(q[i:i+6000]))[:800]); print("   ids near:", re.findall(r'matchcenter/(\d+)', q[i:i+8000])[:8])
    print("   date links:", sorted(set(re.findall(r'/live/hockey/[^"\s]+', q)))[:8])
