import re, sys
sys.path.insert(0, ".github/server")
import api

r = api.fetch("https://online.vhlru.ru/online/904444.html")
L = api.text_lines(r)
txt = " | ".join(L)
print("ONLINE 904444", len(r), len(L))
for i in range(0, min(len(txt), 9000), 1500):
    print("O", i, txt[i:i + 1500])
print("links", sorted(set(re.findall(r'(?:href|src)="([^"]+)"', r)))[:60])
print("json-ish", sorted(set(re.findall(r'["\']([^"\']*\.(?:json|js|php)[^"\']*)["\']', r)))[:40])
# будущие матчи: 904445… — ищем 11.12 с «Торосом»
for gid in range(904445, 904470):
    try:
        g = api.fetch(f"https://online.vhlru.ru/online/{gid}.html")
    except Exception as e:
        print("  ", gid, "ERR", e)
        continue
    GL = api.text_lines(g)
    t2 = " | ".join(GL)
    if "Торос" in t2:
        print("FUTURE", gid, len(GL), t2[:2500])
        break
    else:
        print("  ", gid, len(GL), t2[:160])
