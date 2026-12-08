import sys, os, re
sys.path.insert(0, ".github/server"); import api
for k in ("toros", "tolpar"):
    page = api.fetch(api.SE + api.TEAMS[k]["tag"])
    L = api.text_lines(page)
    print("SCHED", k, len(page), len(L))
    n = 0
    for i in range(len(L) - 6):
        if re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", L[i]):
            print(" | ".join(L[i:i + 7])); n += 1
            if n > 30: break
    # ссылки на матчи
    print("LINKS", re.findall(r'href="(/hockey/[^"]*?/match/[^"]*)"', page)[:5])
