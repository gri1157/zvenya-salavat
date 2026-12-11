import json, urllib.request, datetime, time
B = "https://72-56-92-163.sslip.io"
UFA = datetime.timezone(datetime.timedelta(hours=5))
def get(p):
    for i in range(3):
        try:
            with urllib.request.urlopen(B + p, timeout=30) as r:
                return json.loads(r.read())
        except Exception as e:
            print("retry", p, e); time.sleep(5)
st = get("/api/public/status")
print("version", st.get("version"), "commit", st.get("commit"))
ch = get("/api/public/chats")
for k, x in (ch.get("tabs") or {}).items():
    if not x:
        print(k, None); continue
    print(k, x["room"], x["o"], "home" if x["home"] else "away", datetime.datetime.fromtimestamp(x["kickoff"], UFA).strftime("%d.%m %H:%M"),
          "ko0" if x.get("ko0") else "", "open" if x["open"] else "closed", "fin" if x["fin"] else "", "live" if x.get("live") else "", "msgs", x["total"])
print("def", ch.get("def"))
for t in ("auto", "toros", "tolpar"):
    j = get("/api/public/chat?t=" + t)
    print("t=" + t, "->", j.get("d"), j.get("k"), j.get("o"), "poll" in j, "lv" in j, j.get("t"))
old = get("/api/public/chat")
print("old app (no t) ->", old.get("d"), old.get("k"))
