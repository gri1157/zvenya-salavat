"""Проба: откуда и как приходит состав на матч (канал @hcsu61, Спорт-Экспресс). Результаты кладёт в out/."""
import gzip, json, os, re, sys, tempfile, urllib.request
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
os.makedirs("out", exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}

def raw(url, binary=False):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        b = r.read()
        return b if binary else b.decode("utf8", "replace")

# 1. Telegram
try:
    h = raw("https://t.me/s/hcsu61")
    open("out/tg.html.gz", "wb").write(gzip.compress(h.encode()))
    posts = re.findall(r'(?s)<div class="tgme_widget_message_wrap.*?(?=<div class="tgme_widget_message_wrap|\Z)', h)
    print("TG постов на странице:", len(posts))
    for p in posts:
        pid = re.search(r'data-post="([^"]+)"', p)
        tm = re.search(r'<time[^>]*datetime="([^"]+)"[^>]*>([^<]*)</time>', p)
        txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", (re.search(r'(?s)tgme_widget_message_text[^>]*>(.*?)</div>', p) or [0, ""])[1]))
        ph = re.findall(r"background-image:url\('([^']+)'\)", p)
        vid = "video" in p and "tgme_widget_message_video" in p
        print("POST", pid and pid[1], tm and tm.groups(), "| фото:", len(ph), "| видео:", vid, "|", txt.strip()[:110])
        if re.search(r"состав", txt, re.I) and ph:
            for k, u in enumerate(ph):
                fn = f"out/tg-{pid[1].split('/')[-1]}-{k}.jpg"
                open(fn, "wb").write(raw(u, True)); print("  сохранено", fn, os.path.getsize(fn))
except Exception as e:
    print("TG ошибка:", e)

# 2. Спорт-Экспресс
try:
    mid = api.se_match_id("2026-12-06", "Северсталь")
    print("SE id:", mid)
    pg = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
    open("out/se.html.gz", "wb").write(gzip.compress(pg.encode()))
    print("SE страница, байт:", len(pg), "| state:", api.se_state(pg, mid))
    L = api.text_lines(pg)
    for i, x in enumerate(L):
        if re.search(r"состав|звен|вратар|лайнап|lineup", x, re.I):
            print("  SE строка", i, ":", " | ".join(L[max(0, i - 1):i + 6])[:300])
    print("SE записей игроков:", len(re.findall(r'"player":\{"id":', pg)))
    for m in list(re.finditer(r'"(lineup|squad|composition|roster)[A-Za-z]*"', pg))[:8]:
        print("  SE ключ:", pg[m.start():m.start() + 200].replace("\n", " "))
except Exception as e:
    print("SE ошибка:", e)
