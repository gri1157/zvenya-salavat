import json, time, urllib.request
B = "https://72-56-92-163.sslip.io"


def get(p):
    with urllib.request.urlopen(B + p, timeout=25) as r:
        return json.loads(r.read().decode())


s = get("/api/public/status")
print("version", s.get("version"), "| started", time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(s.get("started") or 0)), "| now", time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()))
bad = [c for c in s.get("checks", []) if not c.get("ok")]
print("checks", len(s.get("checks", [])), "bad", json.dumps(bad, ensure_ascii=False)[:600])
t = get("/api/public/teams")
for k in ("toros", "tolpar"):
    v = t.get(k) or {}
    l = v.get("l") or {}
    print(k, "keys", sorted(v), "| on", v.get("on"), "| next", json.dumps(v.get("next"), ensure_ascii=False)[:200])
    print(k, "from_sal", json.dumps(v.get("from_sal"), ensure_ascii=False)[:700])
    if l:
        print(k, "live", json.dumps({x: l.get(x) for x in ("d", "o", "score", "fin", "per")}, ensure_ascii=False)[:300])
        for g in (l.get("feed") or [])[-12:]:
            print(k, "goal", json.dumps(g, ensure_ascii=False)[:300])
        for p in (l.get("pens") or [])[-12:]:
            print(k, "pen", json.dumps(p, ensure_ascii=False)[:300])
for b in (s.get("botlog") or s.get("log") or [])[-15:]:
    print("botlog", json.dumps(b, ensure_ascii=False)[:300])
