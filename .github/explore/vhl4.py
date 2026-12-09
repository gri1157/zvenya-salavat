import re, sys
sys.path.insert(0, ".github/server")
import api

r = api.fetch("https://online.vhlru.ru/online/904444.html")
L = api.text_lines(r)
txt = " | ".join(L)
a = txt.find("Последние 2 мину")
b = txt.find("Добрый день")
feed = txt[a:b + 400]
print("FEED len", len(feed))
for i in range(0, len(feed), 2000):
    print("F", i, feed[i:i + 2000])
c = txt.find("пятерки")
print("LINES", txt[c - 1500:c + 3500])
# ссылки «Просмотр» в полоске матчей дня
print("view links", list(dict.fromkeys(re.findall(r'href="([^"]*online/\d+\.html)"', r)))[:20])
for u in ("https://online.vhlru.ru/online/", "https://online.vhlru.ru/"):
    try:
        g = api.fetch(u)
        print("LIST", u, len(g), " | ".join(api.text_lines(g))[:600])
        print("   ids", list(dict.fromkeys(re.findall(r'online/(\d+)\.html', g)))[:30])
    except Exception as e:
        print("LIST", u, "ERR", e)
