import json, time, urllib.request
from datetime import datetime, timezone, timedelta
B = "https://72-56-92-163.sslip.io"
UFA = timezone(timedelta(hours=5))


def get(p, h=None):
    req = urllib.request.Request(B + p, headers=h or {})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read().decode())


s = get("/api/public/status")
f = lambda t: datetime.fromtimestamp(t, UFA).strftime("%d.%m %H:%M:%S") if t else None
print("version", s.get("version"), "| now", f(s.get("now")), "| started", f(s.get("started")))
print("teams", json.dumps(s.get("teams"), ensure_ascii=False)[:700])
print("next", json.dumps(s.get("next"), ensure_ascii=False)[:300])
t = get("/api/public/teams")
for k, v in t.items():
    if isinstance(v, dict):
        l = v.get("l") or {}
        print(k, "on", v.get("on"), "| l:", {x: l.get(x) for x in ("on", "fin", "period", "us", "them", "o", "d")})
try:
    c = get("/api/public/chat?d=2026-12-16")
    print("chat OK", {k: c.get(k) for k in ("d", "o", "open", "from", "to", "total")})
except Exception as e:
    print("chat ERR", e)
# запуск 2026-12-09T18:06:26Z
