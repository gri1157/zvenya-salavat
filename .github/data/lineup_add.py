"""Составы клуба в приложение: для последних сыгранных матчей берёт картинку состава из канала @hcsu61, разбирает её
(.github/server/sostav.py) и дописывает в константу COACH запись k<дата>. Протокольную оценку p<дата> на ту же дату заменяет,
составы Козлова, собранные вручную, не трогает.

Запуск на GitHub (там открывается t.me):  python3 .github/data/lineup_add.py index.html
Без сети, по сохранённой картинке:        python3 .github/data/lineup_add.py index.html --img 2026-12-04=картинка.jpg

Если что-то не сходится (картинка не распознана, игрока нет в заявке матча по протоколу) — запись не добавляется.
"""
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
import sostav  # noqa: E402

MON = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]


def const_json(h, name):
    m = re.search(r"^const " + name + r"=(\[.*?\]);?\s*$", h, re.M | re.S)
    return json.loads(m.group(1))


def coach_block(h):
    i = h.index("const COACH=[")
    j, dep = i + len("const COACH="), 0
    for k in range(j, len(h)):
        if h[k] == "[":
            dep += 1
        elif h[k] == "]":
            dep -= 1
            if dep == 0:
                return i, k + 1
    raise ValueError("нет конца COACH")


def entries(h):
    """Записи COACH: [(id, дата, текст записи)] в порядке массива."""
    i, k = coach_block(h)
    body = h[i + len("const COACH=["):k - 1]
    out, dep, st = [], 0, None
    for n, ch in enumerate(body):
        if ch == "{":
            if dep == 0:
                st = n
            dep += 1
        elif ch == "}":
            dep -= 1
            if dep == 0:
                t = body[st:n + 1]
                out.append((re.search(r'id:"([^"]+)"', t).group(1), re.search(r'date:"([^"]+)"', t).group(1), t))
    return out


def score(g):
    s = f"{g['gf']}:{g['ga']}"
    return s + (" ОТ" if g.get("x") == "ОТ" else " Б" if g.get("x") == "Б" else "")


def entry(d, g, r):
    day = f"{int(d[8:])} {MON[int(d[5:7]) - 1]}"
    o = {"id": "k" + d, "label": f"Клуб · {d[8:]}.{d[5:7]}", "date": d,
         "title": f"Состав клуба на матч с {g['o']} ({day}, {score(g)}): картинка канала @hcsu61",
         "src": "club", "g": r["g"], "f": r["f"], "d": r["d"]}
    if r.get("cap"):
        o["cap"] = r["cap"]
    js = lambda v: json.dumps(v, ensure_ascii=False)
    return "{" + ",".join(f"{k}:{js(v)}" for k, v in o.items()) + "}"


def check(r, g, raw):
    """Все полевые с картинки есть в составе на матч по протоколу (g.dr — номера строк RAW)."""
    idx = {row[1]: i for i, row in enumerate(raw)}
    names = [n for x in r["f"] + r["d"] for n in x]
    miss = [n for n in names if n not in idx or idx[n] not in g.get("dr", [])]
    return miss


def main():
    path = sys.argv[1]
    imgs = dict(a.split("=", 1) for a in sys.argv[2:] if "=" in a)
    h = open(path, encoding="utf8").read()
    games, raw = const_json(h, "GAMES"), const_json(h, "RAW")
    have = {d: i for i, d, _ in entries(h)}
    todo = [g for g in games[-5:] if not have.get(g["d"]) or have[g["d"]].startswith("p")]
    if imgs:
        todo = [g for g in games if g["d"] in imgs]
    if not todo:
        print("составы клуба на последние матчи уже есть")
        return 0
    posts = []
    if not imgs:
        os.environ.setdefault("ZV_PAGE", os.path.abspath(path))
        import api
        before, first = "", min(g["d"] for g in todo)
        for _ in range(25):  # листаем ленту назад до самого раннего нужного дня
            page = api.fetch(api.TG_CHANNEL + (f"?before={before}" if before else ""))
            got = api.tg_posts(page)
            if not got:
                break
            posts += got
            before = min(p["id"] for p in got)
            if api.datetime.fromtimestamp(min(p["ts"] for p in got), api.UFA).strftime("%Y-%m-%d") < first:
                break
    changed = 0
    for g in todo:
        d = g["d"]
        if imgs:
            img = open(imgs[d], "rb").read()
        else:
            post = api.lineup_post(posts, d)
            if not post:
                print(f"{d}: в канале нет картинки состава")
                continue
            img = api.fetch_bytes(post["photos"][0])
        r = sostav.read(img, h)
        if r.get("error"):
            print(f"{d}: картинка не распознана — {r['error']}")
            continue
        miss = check(r, g, raw)
        if miss:
            print(f"{d}: не в заявке матча по протоколу: {', '.join(miss)} — состав не вношу")
            continue
        new = entry(d, g, r)
        es = entries(h)
        i, k = coach_block(h)
        items = [t for (eid, ed, t) in es if not (ed == d and (eid.startswith("p") or eid.startswith("k")))]
        dates = [ed for (eid, ed, t) in es if not (ed == d and (eid.startswith("p") or eid.startswith("k")))]
        pos = next((n for n, ed in enumerate(dates) if ed < d), len(items))  # массив от свежих к старым
        items.insert(pos, new)
        h = h[:i] + "const COACH=[\n " + ",\n ".join(items) + "]" + h[k:]
        changed += 1
        print(f"{d}: состав клуба внесён ({g['o']})")
    if changed:
        open(path, "w", encoding="utf8").write(h)
    return 0


if __name__ == "__main__":
    sys.exit(main())
