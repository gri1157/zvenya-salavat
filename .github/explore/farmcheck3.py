import json, time, urllib.request
B = "https://72-56-92-163.sslip.io"
get = lambda p: json.loads(urllib.request.urlopen(B + p, timeout=25).read().decode())
s = get("/api/public/status")
print("version", s.get("version"), "| started", time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(s.get("started") or 0)))
for c in s.get("checks", []):
    if "остав" in c.get("name", ""):
        print("check", json.dumps(c, ensure_ascii=False)[:300])
try:
    l = get("/api/public/lineup")
    print("lineup", json.dumps({k: l.get(k) for k in ("date", "ok", "src", "error", "post")}, ensure_ascii=False))
except Exception as e:
    print("lineup ERR", e)
t = get("/api/public/teams")
for k in ("toros", "tolpar"):
    print(k, "from_sal", json.dumps((t.get(k) or {}).get("from_sal"), ensure_ascii=False)[:300], "| next", json.dumps((t.get(k) or {}).get("next"), ensure_ascii=False))
