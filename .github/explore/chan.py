import os, re, sys, tempfile
from datetime import datetime
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
os.environ["ZV_PAGE"] = os.path.abspath("index.html")
sys.path.insert(0, ".github/server")
import api
def history(ch, n=6):
    pages, before = [], ""
    for _ in range(n):
        pg = api.fetch(f"https://t.me/s/{ch}" + (f"?before={before}" if before else ""))
        ps = api.tg_posts(pg)
        if not ps: break
        pages.append(pg); before = min(p["id"] for p in ps)
    return "".join(pages)
real = api.page_cached
for key, d, ko in [("tolpar", "2026-12-06", datetime.fromisoformat("2026-12-06T13:00:00+05:00").timestamp()),
                   ("toros", "2026-12-07", datetime.fromisoformat("2026-12-07T20:30:00+05:00").timestamp())]:
    h = history(api.TEAMS[key]["tg"])
    api.page_cached = lambda url, ttl, h=h: h
    print(key, d, "имён в составе:", len(api.farm_names(key)))
    for sc, v in sorted(api.chan_goals(key, d, ko, ko + 4 * 3600).items(), key=lambda x: sum(map(int, x[0].split(":")))):
        print("  ", sc, v)
api.page_cached = real
print("live page now:", len(api.tg_posts(api.fetch("https://t.me/s/hctolpar"))), "posts")
