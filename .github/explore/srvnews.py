import json, urllib.request
r = json.load(urllib.request.urlopen("https://72-56-92-163.sslip.io/api/public/status", timeout=30))
print("version:", r.get("version"), r.get("commit", "")[:7] if isinstance(r.get("commit"), str) else r.get("commit"))
print("news:", json.dumps(r.get("news"), ensure_ascii=False))
