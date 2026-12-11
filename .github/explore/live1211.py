import json, time, urllib.request, datetime
B = "https://72-56-92-163.sslip.io"
UFA = datetime.timezone(datetime.timedelta(hours=5))
def get(p):
    for i in range(3):
        try:
            with urllib.request.urlopen(B + p, timeout=30) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            print("retry", p, e); time.sleep(5)
    return {}
hm = lambda t: datetime.datetime.fromtimestamp(t or 0, UFA).strftime("%d.%m %H:%M:%S")
s = get("/api/public/status")
print("version", s.get("version"), "| commit", s.get("commit"), "| started", hm(s.get("started")), "| now", hm(time.time()))
print("ocr", json.dumps(s.get("ocr"), ensure_ascii=False))
print("farm_lineup", json.dumps(s.get("farm_lineup"), ensure_ascii=False))
print("farm_img", json.dumps((s.get("farm_img") or [])[-6:], ensure_ascii=False)[:900])
for c in s.get("checks", []):
    if not c.get("ok"):
        print("BAD check", json.dumps(c, ensure_ascii=False)[:300])
for b in (s.get("sent") or [])[-40:]:
    if b.get("t", 0) > time.time() - 6 * 3600:
        print("sent", hm(b.get("t")), "ok", b.get("ok"), "fail", b.get("fail"), b.get("err") or "", "|", (b.get("text") or "").replace("\n", " / ")[:230])
t = get("/api/public/teams")
v = t.get("toros") or {}
print("toros keys", sorted(v))
print("toros", json.dumps({k: v.get(k) for k in ("d", "o", "home", "fin", "us", "them", "period", "x", "kept", "src", "on")}, ensure_ascii=False))
for g in v.get("goals") or []:
    print("goal", json.dumps(g, ensure_ascii=False)[:300])
for p in v.get("pens") or []:
    print("pen", json.dumps(p, ensure_ascii=False)[:300])
print("from_sal", json.dumps(v.get("from_sal"), ensure_ascii=False)[:900])
l = v.get("l") or {}
if l:
    print("l", json.dumps({k: l.get(k) for k in ("d", "o", "score", "fin", "per")}, ensure_ascii=False))
ch = get("/api/public/chats")
for k, x in (ch.get("tabs") or {}).items():
    if x:
        print("tab", k, x.get("room"), x.get("o"), hm(x.get("kickoff")), "ko0" if x.get("ko0") else "", "open" if x.get("open") else "closed", "fin" if x.get("fin") else "", "live" if x.get("live") else "", x.get("us"), x.get("them"), "msgs", x.get("total"), "now", x.get("now"))
print("def", ch.get("def"))
j = get("/api/public/chat?t=toros")
print("chat toros", j.get("d"), j.get("k"), j.get("t"), "lv", json.dumps(j.get("lv"), ensure_ascii=False)[:500])
print("chat toros msgs", len(j.get("m") or j.get("msgs") or []), sorted(j)[:40])
o = get("/api/public/chat")
print("old app", o.get("d"), o.get("k"))
