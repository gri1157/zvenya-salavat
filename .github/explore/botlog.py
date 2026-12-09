import json, time, urllib.request
from datetime import datetime, timezone, timedelta

UFA = timezone(timedelta(hours=5))
with urllib.request.urlopen("https://72-56-92-163.sslip.io/api/public/status", timeout=25) as r:
    s = json.loads(r.read().decode())
for row in s.get("sent", []):
    t = row.get("ts") or row.get("t") or 0
    txt = (row.get("text") or "").replace("\n", " / ")
    if "Торос" in txt or "Толпар" in txt or "Звезда" in txt:
        print(datetime.fromtimestamp(t, UFA).strftime("%d.%m %H:%M:%S") if t else "?", row.get("ok"), row.get("fail"), txt[:260])
print("keys of row", sorted((s.get("sent") or [{}])[-1].keys()))
