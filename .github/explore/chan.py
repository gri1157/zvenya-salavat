import os, re, sys, tempfile, urllib.request
from datetime import datetime, timezone, timedelta
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
UFA = timezone(timedelta(hours=5))
for ch, days in [("hctolpar", ("2026-12-06", "2026-12-05", "2026-12-07")), ("toros_hockeyclub", ("2026-12-07", "2026-12-05", "2026-12-08"))]:
    posts, before = [], ""
    for _ in range(12):
        try:
            pg = api.fetch(f"https://t.me/s/{ch}" + (f"?before={before}" if before else ""))
        except Exception as e:
            print("ERR", ch, e); break
        ps = api.tg_posts(pg)
        if not ps: break
        posts += ps
        before = min(p["id"] for p in ps)
        if min(datetime.fromtimestamp(p["ts"], UFA).strftime("%Y-%m-%d") for p in ps) < min(days): break
    print("=====", ch, len(posts), "posts")
    for p in sorted({p["id"]: p for p in posts}.values(), key=lambda p: p["id"]):
        d = datetime.fromtimestamp(p["ts"], UFA)
        if d.strftime("%Y-%m-%d") in days:
            print(d.strftime("%m-%d %H:%M"), p["id"], "ph" if p["photos"] else "  ", p["text"][:230])
