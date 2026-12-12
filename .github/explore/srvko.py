import json, urllib.request, datetime, time
B = "https://72-56-92-163.sslip.io"
UFA = datetime.timezone(datetime.timedelta(hours=5))
hm = lambda t: datetime.datetime.fromtimestamp(t, UFA).strftime("%d.%m %H:%M") if t else "—"
def get(p):
    for i in range(3):
        try:
            with urllib.request.urlopen(B + p, timeout=30) as r:
                return json.loads(r.read())
        except Exception as e:
            print("retry", p, e); time.sleep(5)
    return {}
for _ in range(12):
    s = get("/api/public/status")
    if s.get("version") == "1.115.172" and "farm_ko" in s:
        break
    print("ждём перезапуск бота, сейчас", s.get("version"), "farm_ko" in s, "started", s.get("started")); time.sleep(60)
print("version", s.get("version"), "| commit", (s.get("commit") or "")[:60])
print("farm_ko", json.dumps(s.get("farm_ko"), ensure_ascii=False)[:600])
t = get("/api/public/teams").get("tolpar") or {}
print("next", json.dumps(t.get("next"), ensure_ascii=False), "→", hm((t.get("next") or {}).get("kickoff")))
for g in (t.get("sched") or [])[:5]:
    print("sched", g.get("d"), g.get("o"), hm(g.get("kickoff")))
ch = get("/api/public/chats")
x = (ch.get("tabs") or {}).get("tolpar") or {}
print("tab tolpar", x.get("room"), x.get("o"), hm(x.get("kickoff")), "ko0" if x.get("ko0") else "known time", "open" if x.get("open") else "closed", "| def", ch.get("def"))
