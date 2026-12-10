import sys, base64, os, tempfile
sys.path.insert(0, ".github/server")
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
import api
for ch, i in (("hctolpar", 14264), ("toros_hockeyclub", 17438), ("toros_hockeyclub", 17454)):
    ps = api.tg_posts(api.fetch("https://t.me/s/%s?before=%d" % (ch, i + 1)))
    p = {q["id"]: q for q in ps}.get(i)
    if not p:
        print("MISS", ch, i, [q["id"] for q in ps][:5]); continue
    print("TEXT", ch, i, len(p["photos"]), p["text"][:300])
    b = api.fetch_bytes(p["photos"][0])
    s = base64.b64encode(b).decode()
    print("IMG", ch, i, len(b))
    for j in range(0, len(s), 700):
        print("B64 %s %d %s" % (i, j // 700, s[j:j + 700]))
# канал «Толпара»: посты дней матчей за ноябрь — есть ли «состав» каждый раз
for ch in ("hctolpar", "toros_hockeyclub"):
    url, n = "https://t.me/s/" + ch, 0
    for k in range(10):
        got = api.tg_posts(api.fetch(url))
        if not got: break
        for q in got:
            if q["photos"] and api.re.search(r"состав|сочетани", q["text"], api.re.I):
                print("LU", ch, q["id"], api.datetime.fromtimestamp(q["ts"], api.UFA).strftime("%m-%d %H:%M"), len(q["photos"]), q["text"][:120])
        url = "https://t.me/s/%s?before=%d" % (ch, min(q["id"] for q in got))
