import json, urllib.request
B = "https://72-56-92-163.sslip.io"
with urllib.request.urlopen(B + "/api/public/teams", timeout=25) as r:
    t = json.loads(r.read().decode())
v = t["toros"]
print("toros", json.dumps({k: v.get(k) for k in ("d", "o", "home", "fin", "us", "them", "period", "kept", "x")}, ensure_ascii=False))
for g in v.get("goals") or []:
    print("goal", json.dumps(g, ensure_ascii=False)[:300])
for p in v.get("pens") or []:
    print("pen", json.dumps(p, ensure_ascii=False)[:300])
with urllib.request.urlopen(B + "/api/public/status", timeout=25) as r:
    s = json.loads(r.read().decode())
print("status keys", sorted(s))
for b in (s.get("botlog") or [])[-8:]:
    print("botlog", json.dumps(b, ensure_ascii=False)[:250])
