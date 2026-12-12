import os, sys, re, tempfile, time, json
os.environ["ZV_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, ".github/server")
import api
now = time.time()


def get(u, n=3):
    for i in range(n):
        try:
            return api.fetch(u)
        except Exception as e:
            print("  ERR", u, e)
            time.sleep(5)
    return ""


# 1. «Спорт-Экспресс»: тег «Толпара» — ближайшие матчи и матч-центр 13.12
pg = get(api.SE + api.TEAMS["tolpar"]["tag"])
L = api.text_lines(pg)
for i, s in enumerate(L):
    if re.fullmatch(r"1[2-9]\.12\.2026|2\d\.12\.2026", s):
        print("SE", " | ".join(L[i:i + 7])[:200])
mids = []
for part in pg.split("13.12.2026")[1:]:
    nxt = re.search(r"\d{2}\.\d{2}\.\d{4}", part)
    mids += re.findall(r"matchcenter/(\d+)", part[:nxt.start()] if nxt else part[:6000])
mids = list(dict.fromkeys(mids))
print("SE matchcenter 13.12:", mids)
for mid in mids:
    p = get(f"{api.SE}/hockey/L/matchcenter/{mid}/")
    t = re.search(r"<title>([^<]*)", p)
    print("  MC", mid, t.group(1)[:160] if t else "", "| SE_KO", [m.group(0)[-40:] for m in api.SE_KO.finditer(p)][:2],
          "| ko", api.se_kickoff(p))
print("team_next", api.team_next("tolpar", now))
# 2. Канал клуба: посты с «13 декабря», «Молот», «Пермь», временем
for ch in ("hctolpar",):
    posts = []
    url = f"https://t.me/s/{ch}"
    for _ in range(4):
        h = get(url)
        ps = api.tg_posts(h)
        if not ps:
            break
        posts += ps
        url = f"https://t.me/s/{ch}?before={min(p['id'] for p in ps)}"
    print("TG", ch, len(posts), "posts", time.strftime("%d.%m %H:%M", time.gmtime(min(p["ts"] for p in posts))) if posts else "")
    for p in sorted(posts, key=lambda p: p["id"]):
        t = p["text"]
        if re.search(r"Молот|Перм|13 декабр|13\.12|расписан|календар|анонс|следующ|начало|время|мск|МСК|\b\d{1,2}:\d{2}\b", t, re.I):
            print("  POST", p["id"], time.strftime("%d.%m %H:%M", time.gmtime(p["ts"] + 5 * 3600)), "photos", len(p["photos"]), "|", t[:330])
# 3. Текстовая трансляция МХЛ: список матчей
h = get("https://text.mhl.khl.ru/")
LL = api.text_lines(h)
for i, s in enumerate(LL):
    if "Толпар" in s or "Молот" in s:
        print("MHLTXT", " | ".join(LL[max(0, i - 4):i + 5])[:300])
print("MHLTXT head", " | ".join(LL[:60])[:900])
# 4. Сайт клуба
for u in ("https://hctolpar.ru/", "https://www.hctolpar.ru/", "https://tolpar.hcsalavat.ru/", "https://hcsalavat.ru/tolpar/"):
    h = get(u, 1)
    if h:
        LL = api.text_lines(h)
        print("SITE", u, len(h), " | ".join(s for s in LL if re.search(r"Молот|13 дек|13\.12|Перм", s))[:500])
