import json, time, urllib.request
B = "https://72-56-92-163.sslip.io"


def get(p):
    with urllib.request.urlopen(B + p, timeout=25) as r:
        return json.loads(r.read().decode())


s = get("/api/public/status")
print("version", s.get("version"), "| started", s.get("started"), "| now", int(time.time()))
bad = [c for c in s.get("checks", []) if not c.get("ok")]
print("checks", len(s.get("checks", [])), "bad", json.dumps(bad, ensure_ascii=False)[:600])
c = get("/api/public/chat")
print("chat", json.dumps({k: c.get(k) for k in ("d", "o", "home", "open", "fin", "from", "to", "none")}, ensure_ascii=False))
if c.get("from") is not None:
    print("from UTC", time.strftime("%Y-%m-%d %H:%M", time.gmtime(c["from"])), "| to UTC", time.strftime("%Y-%m-%d %H:%M", time.gmtime(c.get("to") or 0)))
