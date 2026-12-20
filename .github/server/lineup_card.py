"""Одна карточка на подтверждённую заявку. Рисуем до отправки, без внешних сервисов."""
import io
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

UFA = timezone(timedelta(hours=5))
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()


def _key(name):
    return name.lower().replace("ё", "е")


@lru_cache(maxsize=2)
def _numbers(page, stamp):
    # Номер в фарм-клубе может отличаться. Читаем только основную команду.
    body = page.read_text(encoding="utf-8")
    field, _ = json.JSONDecoder().raw_decode(body.split("\nconst RAW=", 1)[1])
    keepers = body.split("\nconst G=", 1)[1].split("];", 1)[0]
    nums = {_key(row[1]): row[0] for row in field if isinstance(row[0], int)}
    nums.update({_key(name): int(n) for n, name in re.findall(r'\{n:(\d+),name:"([^"]+)"', keepers)})
    return nums


def build(rec, page):
    """Нет полной заявки, шрифта или Pillow — до первого запроса перейдём на обычный текст."""
    try:
        src = rec if rec.get("f") else rec.get("units", {})
        names = rec.get("roster") or list(src.get("g", [])) + [
            p for group in ("f", "d") for line in src.get(group, []) for p in line]
        when = datetime.fromtimestamp(rec["kickoff"], UFA)
        if (not rec.get("ok") or when.date().isoformat() != rec["date"] or not 20 <= len(names) <= 22
                or len(set(map(_key, names))) != len(names)):
            return None
        path = Path(page)
        try:
            nums = _numbers(path, path.stat().st_mtime_ns)
        except (OSError, ValueError, IndexError, KeyError, TypeError):
            nums = {}
        count = Counter(nums.get(_key(n)) for n in names)
        shirts = {p: n for p in names for n in [nums.get(_key(p))] if n and count[n] == 1}
        fields = {k: rec.get(k) for k in ("opp", "home", "cap", "kickoff")}
        return _render(json.dumps([fields, src.get("g"), src.get("f"), src.get("d"), names, shirts],
                                  sort_keys=True, ensure_ascii=False))
    except Exception as exc:
        print("Карточка заявки недоступна:", type(exc).__name__)
        return None


@lru_cache(maxsize=3)
def _render(data):
    from PIL import Image, ImageDraw, ImageFont
    rec, keepers, lines, pairs, names, nums = json.loads(data)
    when = datetime.fromtimestamp(rec["kickoff"], UFA)
    grouped = bool(keepers and lines and pairs and len(keepers) == 2 and len(lines) <= 4 and len(pairs) <= 4
                   and all(len(r) <= 3 for r in lines) and all(len(r) <= 2 for r in pairs)
                   and sorted(keepers + sum(lines + pairs, [])) == sorted(names))
    scale = 3
    image = Image.new("RGB", (360 * scale, 532 * scale), "#f5fdf9")
    draw = ImageDraw.Draw(image)
    ink, green, muted = "#0b2a22", "#00693a", "#537267"

    @lru_cache(maxsize=48)
    def font(size):
        for face in ("DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "NotoSans-Bold.ttf",
                     "DejaVuSans.ttf", "LiberationSans-Regular.ttf", "NotoSans-Regular.ttf"):
            try:
                return ImageFont.truetype(face, size)
            except OSError:
                continue
        raise OSError("Нет кириллического шрифта")

    def label(x, y, text, size, width, color=ink, left=False):
        text = str(text)
        pts = round(size * scale)
        while True:
            f = font(pts)
            box = f.getbbox(text) if hasattr(f, "getbbox") else (0, 0, *f.getsize(text))
            if box[2] - box[0] <= width * scale:
                break
            pts -= 1
            if pts < 8 * scale:
                raise ValueError("Длинная подпись")
        draw.text((round(x*scale - (box[0] if left else (box[0]+box[2])/2)),
                   round(y*scale - (box[1]+box[3])/2)), text, font=f, fill=color)

    def line(coords, color, width=1):
        draw.line([round(x*scale) for x in coords], fill=color, width=round(width*scale))

    def shape(coords, color):
        draw.polygon([round(x*scale) for x in coords], fill=color)

    def bar(top, bottom, first, last):
        for x in range(image.width):
            color = tuple(round(a+(b-a)*x/image.width) for a, b in zip(first, last))
            draw.line((x, top*scale, x, bottom*scale-1), color)

    bar(0, 98, (6, 45, 39), (0, 140, 75))
    shape((295, 0, 335, 0, 258, 96, 219, 96), "#148455")
    line((281, 0, 204, 96), "#2ba474", 4)
    for r in (52, 58):
        draw.ellipse(tuple(i*scale for i in (307-r, 50-r, 307+r, 50+r)), outline="#51b887", width=2)
    draw.rectangle((0, 98*scale, image.width, 110*scale), fill="#f5fdf9")
    line((0, 97, 360, 97), "#66e798", 3)
    shield = (307, 9, 340, 18, 340, 52, 337, 64, 329, 75, 318, 84, 307, 90,
              296, 84, 285, 75, 277, 64, 274, 52, 274, 18, 307, 9)
    shape(shield, "#0b6b4f")
    line(shield, "white", 2.6)
    line(tuple((307 if j%2 == 0 else 49)*.15 + x*.85 for j, x in enumerate(shield)), "#7fd1ad", 1)
    label(307, 35, "ЗС", 19, 38, "white")
    for k in (-1, 1):
        line((307+15*k, 48, 307-9*k, 71, 307-17*k, 71), "white", 3.6)
    draw.ellipse((900, 225, 942, 240), fill="#071916")
    label(14, 18, "КХЛ  ·  %d %s  ·  %s УФА" % (when.day, MONTHS[when.month-1].upper(),
          when.strftime("%H:%M")), 11, 245, "#9bf8cb", True)
    label(13, 46, "Состав на матч", 27, 250, "white", True)
    clubs = ["Салават Юлаев", rec["opp"]]
    label(14, 77, " — ".join(clubs if rec["home"] else clubs[::-1]), 14.5, 244, "white", True)

    def section(y, name, inverse=False):
        label(12, y, name, 11.5, 132, "#a3f4c6" if inverse else green, True)
        line((145, y, 347, y), "#41896f" if inverse else "#b5daca")

    def shirt(x, y, player, inverse=False):
        coords = (-7,-10, -4,-11, 0,-8, 4,-11, 7,-10, 14,-6, 12.5,4, 9,3, 9,10, -9,10, -9,3, -12.5,4, -14,-6)
        shape(tuple(z+(x if i%2 == 0 else y) for i,z in enumerate(coords)), "#d3ffe9" if inverse else "#007d40")
        for k in (-1, 1):
            line((x+k*13, y, x+k*9, y-1), "#76dbac", 1.6)
        label(x, y+1, nums.get(player, "—"), 11.5, 17, "#084432" if inverse else "white")

    same = Counter(_key(p.split(" ", 1)[-1]) for p in names)

    def surname(p):
        short = p.split(" ", 1)[-1]
        if same[_key(short)] > 1:
            short = p[0] + ". " + short
        tag = (rec["cap"] or {}).get(p)
        return short + ("  " + tag if tag in ("А", "К") else "")

    def pair(y, players, inverse=False):
        for x, p in zip((50, 212), players):
            shirt(x, y, p, inverse)
            label(x+19, y, surname(p), 13.4, 116, "white" if inverse else ink, True)

    if grouped:
        section(115, "НАПАДАЮЩИЕ")
        for i, row in enumerate(lines):
            y = 145+47*i
            label(15, y+9, i+1, 11, 14, muted)
            for x, p in zip((77, 186, 295), row):
                shirt(x, y, p)
                label(x, y+20, surname(p), 13, 103)
            if i < 3:
                line((12, y+32, 348, y+32), "#d7eae1", .7)
        draw.rectangle((0, 319*scale, image.width, 470*scale), fill="#e4f5ed")
        section(334, "ЗАЩИТНИКИ")
        for i, row in enumerate(pairs):
            label(15, 362+30*i, i+1, 11, 14, muted)
            pair(362+30*i, row)
        bar(470, 532, (5, 57, 45), (0, 104, 62))
        section(485, "ВРАТАРИ", True)
        pair(511, keepers, True)
    else:
        # Список из протокола не превращаем в вымышленные тройки.
        section(117, "ЗАЯВКА КЛУБА")
        for i in range(0, len(names), 2):
            pair(147+17*i, names[i:i+2])
        bar(505, 532, (5, 57, 45), (0, 104, 62))
        label(180, 518, "Без разбивки по звеньям", 12, 320, "white")
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()
