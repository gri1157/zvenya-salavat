"""Карточки фарм-клубов для Telegram. Только локальные шрифты и проверенные строки."""
import io
import sys
from functools import lru_cache

import lineup_card

WHITE, MUTED, LINE = "#f6f9ff", "#bacbdc", "#35495d"
ACCENT = {"toros": "#52f0c1", "tolpar": "#72caff"}
CLUB = {"toros": ("Торос", "ВХЛ"), "tolpar": ("Толпар", "МХЛ")}


def render(draw, caption, *args):
    """Если графика недоступна, у отправителя остаётся обычный текст."""
    try:
        image = draw(*args)
        w, h = image.size
        if w + h > 10000 or h > w * 20:
            return None
        out = io.BytesIO()
        image.save(out, "PNG")
        if out.tell() < 10_000_000:
            return {"photo": out.getvalue(), "caption": caption}
    except Exception as exc:
        print("Карточка фарм-клуба:", type(exc).__name__, file=sys.stderr)
    return None


class Card:
    def __init__(self, height, title, subtitle, label):
        from PIL import Image, ImageDraw
        self.image = Image.new("RGB", (1080, height), "#172839")
        self.d = d = ImageDraw.Draw(self.image)
        d.rectangle((0, 0, 1080, 280), fill="#076050")
        for x in range(720, 1080):
            d.line((x, 0, x, 280), (7, 96 + (x-720)//10, 80 + (x-720)//12))
        d.rounded_rectangle((790, -50, 1020, 270), 100, outline="#318d7a", width=3)
        d.ellipse((850, 85, 960, 195), outline="#318d7a", width=3)
        d.line((790, 140, 1020, 140), "#318d7a", 3)
        for j in range(3):
            d.line((703 + 37*j, 204 + j*14, 923, 132 + j*24), "#82deca", 5)
        d.rounded_rectangle((886, 95, 1016, 189), 44, fill="#092332", outline="#c3f6ea", width=5)
        d.ellipse((886, 82, 1016, 154), fill="#1c3e50", outline=WHITE, width=5)
        d.ellipse((911, 96, 992, 136), fill="#0c2838")
        self.put(42, 55, label, 32, 700, "#b5f6e3")
        self.put(40, 136, title, 60, 775)
        self.put(40, 211, subtitle, 60, 665)

    @staticmethod
    @lru_cache(maxsize=96)
    def font(size, bold):
        from PIL import ImageFont
        for family in ("DejaVuSans", "LiberationSans", "NotoSans"):
            try:
                return ImageFont.truetype(family + ("-Bold" if bold else "" if family == "DejaVuSans" else "-Regular") + ".ttf", size)
            except OSError:
                continue
        raise OSError("Нет шрифта с кириллицей")

    def put(self, x, y, s, size, width, color=WHITE, right=False, bold=True):
        for pts in range(size, 19, -1):
            face = self.font(pts, bold)
            if self.d.textlength(s, font=face) <= width:
                self.d.text((x, y), s, font=face, fill=color, anchor="rm" if right else "lm")
                return
        raise ValueError("Строка не помещается")

    def club(self, key, y, count):
        title, league = CLUB[key]
        self.put(38, y, title, 53, 223)
        self.d.rounded_rectangle((278, y-30, 389, y+30), 14, "#204953" if key == "toros" else "#213e56")
        self.put(298, y, league, 31, 79, ACCENT[key])
        self.put(1042, y, count, 34, 600, MUTED, True, False)

    def band(self, y, date, match):
        self.d.rounded_rectangle((24, y, 1056, y+86), 18, "#213b50")
        self.put(44, y+43, date, 36, 126, "#72caff")
        self.put(190, y+43, match, 36, 838)


def digest(clubs, season):
    # Последняя игра своя у каждого игрока. Порядок хозяев и гостей берём из календаря.
    height = 565 + sum(126 + 100*len(games) + 144*sum(len(rows) for _, _, rows in games)
                       for _, _, games in clubs)
    card = Card(height, "Игроки «Салавата»", "в фарм-клубах", "СЕЗОН  " + season)
    put = card.put
    for x, s in ((38, "ИГРОК"), (764, "МАТЧ"), (1042, "СЕЗОН")):
        put(x, 325, s, 31, 220, MUTED, x != 38)
    y = 369
    for key, count, games in clubs:
        card.d.line((0, y, 1080, y), LINE, 3)
        card.club(key, y+62, count)
        y += 126
        for date, match, rows in games:
            card.band(y, date, match)
            y += 100
            for name, proof, played in rows:
                gp, g, a, _, _, goals, assists, ice = proof
                put(38, y+72 if g is not None else y+46, name, 39, 577)
                if g is None:
                    put(38, y+98, "Вратарь", 34, 450, MUTED, bold=False)
                else:
                    put(764, y+46, f"{goals}+{assists}", 38, 140, ACCENT[key] if goals or assists else WHITE, True)
                    value = f"({g}+{a})"
                    put(1042, y+46, value, 34, 155, WHITE, True, False)
                    put(1028-card.d.textlength(value, font=card.font(34, False)), y+46, str(g+a), 40, 78, ACCENT[key], True)
                put(764, y+98, ice, 34, 145, MUTED, True, False)
                put(1042, y+98, played, 34, 250, MUTED, True, False)
                y += 144
                card.d.line((38, y, 1042, y), LINE, 2)
    put(38, y+56, "Матч — голы + передачи и время на льду", 36, 1004)
    put(38, y+109, "в последней игре хоккеиста за этот клуб.", 35, 1004, MUTED, bold=False)
    put(38, y+163, "Сезон — очки (голы + передачи) и матчи.", 35, 1004, MUTED, bold=False)
    return card.image


def formation(roster, feed, side):
    """Расставляем только по амплуа и пятёркам из протокола этой стороны."""
    units = feed.get("units", {}).get(side, {})
    roles = feed.get("roles", {}).get(side, {})
    reserve = feed.get("reserve", {}).get(side, [])
    keepers = [p for p in roster if roles.get(p) == "g"]
    keepers.sort(key=lambda p: p in reserve)
    lines, pairs = [], []
    for i in range(1, 5):
        row = [p for p in roster if units.get(p) == f"{i}-я пятёрка"]
        lines.append([p for p in row if roles.get(p) == "f"])
        pairs.append([p for p in row if roles.get(p) == "d"])
    if (len(keepers) == 2 and all(lines[:3]) and all(pairs[:3])
            and sorted(keepers + sum(lines + pairs, [])) == sorted(roster)):
        return keepers, lines, pairs
    return None


def lineup(key, kickoff, rec, roster, numbers, caps, groups):
    name, league = CLUB[key]
    header = dict(club=key, name=name, league=league, opp=rec["o"], home=rec["home"],
                  kickoff=kickoff, cap=caps)
    keepers, lines, pairs = groups or ([], [], [])
    return lineup_card.draw_lineup(header, keepers, lines, pairs, roster, numbers)
