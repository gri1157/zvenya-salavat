import json, time, urllib.request
B = "https://72-56-92-163.sslip.io"
get = lambda p: json.loads(urllib.request.urlopen(B + p, timeout=25).read().decode())
s = get("/api/public/status")
print("version", s.get("version"), "| started", time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(s.get("started") or 0)), "| commit", s.get("commit"))
print("ocr", json.dumps(s.get("ocr"), ensure_ascii=False))
print("farm_lineup", json.dumps(s.get("farm_lineup"), ensure_ascii=False))
print("teams", json.dumps(s.get("teams"), ensure_ascii=False)[:600])
for c in s.get("checks", []):
    if "остав" in c.get("name", "") or not c.get("ok"):
        print("check", json.dumps(c, ensure_ascii=False)[:300])
