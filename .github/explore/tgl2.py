import sys, base64, os, tempfile
sys.path.insert(0, ".github/server")
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
import api
want = {"toros_hockeyclub": [17454, 17490, 17438], "hctolpar": [14264]}
for ch, ids in want.items():
    ps = []
    url = "https://t.me/s/" + ch
    for k in range(3):
        got = api.tg_posts(api.fetch(url))
        if not got: break
        ps += got
        url = "https://t.me/s/%s?before=%d" % (ch, min(p["id"] for p in got))
    by = {p["id"]: p for p in ps}
    for i in ids:
        p = by.get(i)
        if not p:
            print("MISS", ch, i); continue
        print("TEXT", ch, i, p["text"][:600])
        b = api.fetch_bytes(p["photos"][0])
        s = base64.b64encode(b).decode()
        print("IMG", ch, i, len(b))
        for j in range(0, len(s), 700):
            print("B64 %s %d %s" % (i, j // 700, s[j:j + 700]))
