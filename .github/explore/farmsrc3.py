import re, sys
from datetime import datetime
sys.path.insert(0, ".github/server")
import api

r = api.fetch("https://www.vhlru.ru/report/1430/?idgame=904444")
L = api.text_lines(r)
print("VHL lines", len(L))
txt = " | ".join(L)
for i in range(0, min(len(txt), 16000), 1500):
    print("V", i, txt[i:i + 1500])
print("links", list(dict.fromkeys(re.findall(r'(?:href|src)="([^"]+)"', r)))[:80])

# канал «Толпара»: посты прошлых матчей (есть ли удаления, голы соперника)
pg = api.fetch("https://t.me/s/hctolpar")
ids = sorted(int(x) for x in re.findall(r'data-post="hctolpar/(\d+)"', pg))
print("tolpar ids", ids[:3], ids[-3:])
if ids:
    for before in (ids[0], ids[0] - 20, ids[0] - 40):
        posts = api.tg_posts(api.fetch(f"https://t.me/s/hctolpar?before={before}"))
        for p in sorted(posts, key=lambda p: p["id"]):
            print("  T", p["id"], datetime.fromtimestamp(p["ts"], api.UFA).strftime("%d.%m %H:%M"), p["text"].replace("\n", " / ")[:200])
