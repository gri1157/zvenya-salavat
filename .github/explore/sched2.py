import json, urllib.request, time
from datetime import datetime, timezone, timedelta
U = timezone(timedelta(hours=5))
B = "https://72-56-92-163.sslip.io"
t = json.loads(urllib.request.urlopen(B + "/api/public/teams", timeout=25).read().decode())
for k in ("toros", "tolpar"):
    v = t.get(k) or {}
    print(k, "next", json.dumps(v.get("next"), ensure_ascii=False))
    for g in (v.get("sched") or [])[:14]:
        ko = g.get("kickoff") or 0
        print(" ", k, json.dumps(g, ensure_ascii=False)[:160], "|", datetime.fromtimestamp(ko, U).strftime("%d.%m %H:%M") if ko else "-")
