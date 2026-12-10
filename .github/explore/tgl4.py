import sys, base64, os, tempfile
sys.path.insert(0, ".github/server")
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
import api
for ch, i in (("toros_hockeyclub", 17384), ("hctolpar", 14219), ("hctolpar", 14169), ("hctolpar", 14120)):
    ps = api.tg_posts(api.fetch("https://t.me/s/%s?before=%d" % (ch, i + 1)))
    p = {q["id"]: q for q in ps}.get(i)
    if not p:
        print("MISS", ch, i); continue
    print("TEXT", ch, i, len(p["photos"]), p["text"][:200])
    b = api.fetch_bytes(p["photos"][0])
    s = base64.b64encode(b).decode()
    print("IMG", ch, i, len(b))
    for j in range(0, len(s), 700):
        print("B64 %s %d %s" % (i, j // 700, s[j:j + 700]))
