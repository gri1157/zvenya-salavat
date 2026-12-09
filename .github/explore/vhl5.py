import re, sys
sys.path.insert(0, ".github/server")
import api

g = api.fetch("https://online.vhlru.ru/online/")
i = g.find("Просмотр")
print("RAW list", re.sub(r"\s+", " ", g[i - 1500:i + 300]))
r = api.fetch("https://online.vhlru.ru/online/904444.html")
L = api.text_lines(r)
txt = " | ".join(L)
c = txt.find("Первые пятерки")
print("LINES", c, txt[c - 800:c + 3000])
d = txt.find("Вашему вниманию")
print("START", txt[d - 400:d + 200])
h = r.find("Первые пятерки")
print("RAW lines", re.sub(r"\s+", " ", r[h - 600:h + 900]))
