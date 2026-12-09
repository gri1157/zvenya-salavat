import json, urllib.request
from datetime import datetime, timezone, timedelta
r = json.load(urllib.request.urlopen("https://72-56-92-163.sslip.io/api/public/status", timeout=30))
print("version:", r.get("version"), r.get("commit"))
print("news:", json.dumps(r.get("news"), ensure_ascii=False))
U = timezone(timedelta(hours=5))
for x in r.get("sent") or []:
    if x["t"] >= 1797310800 - 3600:  # с 09:00 по Уфе 9 декабря
        print("sent:", datetime.fromtimestamp(x["t"], U).strftime("%d.%m %H:%M:%S"), "ok", x.get("ok"), "fail", x.get("fail"), x.get("err") or "", "|", x["text"][:70].replace("\n", " / "))
