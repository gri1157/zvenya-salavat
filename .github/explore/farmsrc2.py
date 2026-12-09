import json, re, sys, time
from datetime import datetime
sys.path.insert(0, ".github/server")
import api

now = time.time()
# 1) протокол ВХЛ для сегодняшнего матча Звезда — Торос
team = api.fetch(api.TEAMS["toros"]["vhl"])
ids = list(dict.fromkeys(re.findall(r"idgame=(\d+)", team)))
print("vhl ids on team page", ids[:40])
TL = api.text_lines(team)
for i, s in enumerate(TL):
    if "ТРС" == s:
        print("  near ТРС:", " | ".join(TL[max(0, i - 8):i + 4])[:300])
for gid in ids:
    r = api.fetch(f"https://www.vhlru.ru/report/1430/?idgame={gid}")
    head = " ".join(api.text_lines(r)[:400])
    if "Звезда" in head and "Торос" in head:
        m = re.search(r"\d{2} [А-Яа-я]+ 2026", head)
        print("  game", gid, m.group(0) if m else "?", "goals", api.vhl_goals(r)[:8])
print("vhl_report", api.vhl_report("toros", "2026-12-09", {"o": "Звезда", "home": False}, now))

# 2) каналы клубов: посты последних дней
for ch in ("toros_hockeyclub", "hctolpar"):
    posts = api.tg_posts(api.fetch(f"https://t.me/s/{ch}"))
    print("== channel", ch, len(posts))
    for p in sorted(posts, key=lambda p: p["id"])[-30:]:
        print("  ", datetime.fromtimestamp(p["ts"], api.UFA).strftime("%d.%m %H:%M"), p["text"].replace("\n", " / ")[:230])

# 3) mhl.khl.ru без браузера
for u in ("https://mhl.khl.ru/calendar/1440/00/", "https://mhl.khl.ru/clubs/tolpar/", "https://mhl.khl.ru/"):
    try:
        pg = api.fetch(u)
        print("== mhl", u, len(pg), "game links", list(dict.fromkeys(re.findall(r"/game/\d+/\d+/[a-z]+/", pg)))[:10])
        L = api.text_lines(pg)
        for i, s in enumerate(L):
            if "Толпар" in s:
                print("   ", " | ".join(L[max(0, i - 6):i + 6])[:400])
                break
    except Exception as e:
        print("== mhl", u, "ERR", e)
