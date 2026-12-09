import re, sys
sys.path.insert(0, ".github/server")
import api

r = api.fetch("https://www.vhlru.ru/report/1430/?idgame=904444")
L = api.text_lines(r)
txt = " | ".join(L)
i = txt.find("О матче | ТАМ")
j = txt.find("Заброшенные шайбы")
k = txt.find("Штраф")
print("HEAD", txt[j - 1800:j + 60])
print("PEN", txt[k - 100:k + 1400])
print("online links", sorted(set(re.findall(r'(?:href|src)="([^"]*(?:online|text|live|translation|json|ajax)[^"]*)"', r, re.I)))[:30])
print("scripts inline", [m[:200] for m in re.findall(r"<script[^>]*>([^<]{40,})</script>", r)][:8])
# будущий матч ДСП — ТРС 11.12: что на странице до игры
team = api.fetch(api.TEAMS["toros"]["vhl"])
ids = list(dict.fromkeys(re.findall(r"idgame=(\d+)", team)))
for gid in ids:
    g = api.fetch(f"https://www.vhlru.ru/report/1430/?idgame={gid}")
    GL = api.text_lines(g)
    head = " ".join(GL[:400])
    if "11 Декабрь 2026" in head and "Торос" in head:
        t2 = " | ".join(GL)
        a = t2.find("11 Декабрь 2026")
        print("FUTURE", gid, len(GL), t2[a - 600:a + 2500])
        break
else:
    print("future not found; ids", ids)
    for m in re.finditer(r'href="([^"]+)"[^>]*>\s*О матче', team):
        print("  about", m.group(1))
