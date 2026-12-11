import os, sys, tempfile, time
os.environ["ZV_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, ".github/server")
import api
now = time.time()
D = "2026-12-11"
gid = api.online_id("toros", D, now)
print("online id", gid)
if gid:
    pg = api.fetch(api.ONLINE["toros"] + gid + ".html")
    L = api.text_lines(pg)
    for i, s in enumerate(L):
        if "Хворов" in s or s in ("35:40", "15:40"):
            print("ON", i, " | ".join(L[max(0, i - 4):i + 6])[:400])
    try:
        f = api.online_parse(pg) if hasattr(api, "online_parse") else None
        print("parse", str(f)[:600])
    except Exception as e:
        print("parse err", e)
for g in api.vhl_report("toros", D, {"o": "Динамо СПб"}, now):
    print("PROTO", g)
