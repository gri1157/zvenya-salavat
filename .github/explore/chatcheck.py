import json, urllib.request
B = "https://72-56-92-163.sslip.io"


def get(p):
    with urllib.request.urlopen(B + p, timeout=25) as r:
        return json.loads(r.read().decode())


s = get("/api/public/status")
print("keys", sorted(s.keys()))
print("version", s.get("version"), "| commit", s.get("commit"))
print("news", json.dumps([n for n in s.get("news", []) if "chat" in str(n.get("id", ""))], ensure_ascii=False))
bad = [c for c in s.get("checks", []) if not c.get("ok")]
print("checks", len(s.get("checks", [])), "bad", json.dumps(bad, ensure_ascii=False)[:600])
for q in ("/api/public/chat?d=2026-12-16", "/api/public/chat"):
    try:
        c = get(q)
        print(q, json.dumps({k: c.get(k) for k in ("d", "o", "home", "open", "fin", "from", "to", "total", "now", "none")}, ensure_ascii=False))
        print("  msgs", len(c.get("msgs", [])), "poll", "poll" in c, "pin", c.get("pin"))
    except Exception as e:
        print(q, "ERR", e)
# запуск 2026-12-09T18:06:58Z
