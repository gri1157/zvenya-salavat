import sys, re, time
from datetime import datetime, timedelta, timezone
sys.path.insert(0, ".github/server")
import os, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
import api
UFA = timezone(timedelta(hours=5))
for ch in ("toros_hockeyclub", "hctolpar"):
    url = "https://t.me/s/" + ch
    seen = []
    for k in range(4):
        try:
            ps = api.tg_posts(api.fetch(url))
        except Exception as e:
            print(ch, "ERR", e); break
        if not ps: break
        seen += ps
        url = "https://t.me/s/%s?before=%d" % (ch, min(p["id"] for p in ps))
    seen = sorted({p["id"]: p for p in seen}.values(), key=lambda p: p["id"])
    print("==", ch, len(seen), "posts")
    for p in seen:
        t = datetime.fromtimestamp(p["ts"], UFA).strftime("%m-%d %H:%M")
        tx = p["text"][:110].replace("\n", " ")
        if p["photos"] or re.search(r"состав|сочетан|звень|пятёр|пятер|заявк", p["text"], re.I):
            print(ch, p["id"], t, "ph=%d" % len(p["photos"]), tx)
