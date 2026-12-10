import json, urllib.request
s = json.loads(urllib.request.urlopen("https://72-56-92-163.sslip.io/api/public/status", timeout=25).read().decode())
for c in s.get("checks", []):
    print("check", json.dumps(c, ensure_ascii=False)[:250])
print("n", len(s.get("checks", [])), "last_game", s.get("last_game"))
