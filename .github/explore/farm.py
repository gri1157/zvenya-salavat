import os, re, sys, tempfile, json, time
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
for mid in ["129446", "132580", "131626"]:
    f = api.se_feed(api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/"), mid)
    print("FEED", mid, {k: f[k] for k in ("code", "period", "h", "a", "x", "ko")}, "goals", len(f["goals"]), f["goals"][:2], "pens", len(f["pens"]), f["pens"][:1])
now = time.time()
for k in ("toros", "tolpar", "nat"):
    print("NEXT", k, api.team_next(k, now))
for k, d in (("toros", "2026-12-07"), ("tolpar", "2026-12-06"), ("toros", "2026-12-09"), ("tolpar", "2026-12-13")):
    api._t_try.clear()
    print("MATCH", k, d, api.team_match(k, d, now))
rec = api.load("tids").get("toros|2026-12-07")
t0 = time.time()
print("VHL", api.vhl_report("toros", "2026-12-07", rec, now), round(time.time() - t0), "s")
