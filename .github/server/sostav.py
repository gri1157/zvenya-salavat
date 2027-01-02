"""Состав на матч с картинки канала клуба @hcsu61.

Клуб примерно за час до игры выкладывает картинку: 4 ряда по 5 мест (3 нападающих на золотой полосе,
2 защитника на синей), под ними два вратаря на зелёной полосе. На каждом месте фото, крупный зелёный номер
и фамилия белыми буквами. Здесь картинка разбирается программой распознавания текста tesseract
(нужны пакеты tesseract-ocr и tesseract-ocr-rus) и Pillow, фамилии и номера сверяются со списками игроков
из приложения. Если хоть что-то не сходится, состав не выдаётся: лучше «ещё не объявлен», чем чужая фамилия.

Проверка на картинке: python3 sostav.py картинка.jpg [index.html]
"""
import difflib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from functools import wraps

LAT = str.maketrans("ABCEHKMOPTXYabcehkmoptxy0346", "АВСЕНКМОРТХУавсенкмортху0ЗЧБ")
_OCR = threading.Lock()


def serial_ocr(fn):
    """Один разбор для трёх клубов. Занимаем место до распаковки и увеличения картинки."""
    @wraps(fn)
    def run(*args, **kwargs):
        with _OCR:
            return fn(*args, **kwargs)
    return run


def norm(s):
    """Фамилия для сравнения: заглавные кириллицей, Ё как Е, без знаков; латиницу и цифры-двойники — в буквы."""
    s = s.translate(LAT).replace("0", "О").replace("5", "Б")
    s = s.upper().replace("Ё", "Е")
    return re.sub(r"[^А-Я]", "", s)


def roster(page):
    """Все игроки, которых может назвать картинка: основа, вратари, фарм, прошлый сезон. {фамилия: [(имя, номер, позиция)]}"""
    out = {}

    def add(name, n, pos):
        if not re.fullmatch(r"[А-ЯЁ][а-яё]+(-[А-ЯЁ][а-яё]+)? [А-ЯЁ][А-ЯЁа-яё\-]+", name):
            return
        key = norm(name.split(" ", 1)[1])
        lst = out.setdefault(key, [])
        for i, (nm, nn, pp) in enumerate(lst):
            if nm.replace("ё", "е") == name.replace("ё", "е"):
                lst[i] = (nm, nn if nn is not None else n, pp or pos)  # первая запись главнее (основа раньше фарма)
                return
        lst.append((name, n, pos))

    def arr(c):
        m = re.search(r"^const " + c + r"=(\[.*?\]);?\s*$", page, re.M | re.S)
        if not m:
            return []
        try:
            return json.loads(m.group(1))
        except ValueError:
            return []

    for r in arr("RAW"):
        add(r[1], r[0], r[2])
    for n, name in re.findall(r'\{n:(\d+),name:"([^"]+)"', page):
        add(name, int(n), "G")
    for r in arr("TOLPAR"):
        add(r[0], r[1], r[2])
    for c, pos in (("TOROS_F", "F"), ("TOROS_D", "D")):
        for r in arr(c):
            add(r[0], r[1] if isinstance(r[1], int) else None, pos)
    for r in arr("S25"):
        add(r[0], None, None)
    return out


def tesseract(args, timeout):
    return subprocess.run(["tesseract", *args], capture_output=True, text=True, timeout=timeout,
                          env=dict(os.environ, OMP_THREAD_LIMIT="1"))


def _tess(img, lang, psm, extra=(), timeout=30):
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        img.save(f.name)
        r = tesseract([f.name, "-", "-l", lang, "--psm", str(psm), *extra], timeout)
    return r.stdout.strip()


def _is(p, kind):
    r, g, b = p
    if kind == "F":
        return r > 150 and g > 100 and b < 80 and r - b > 90
    if kind == "D":
        return b > 140 and r < 70 and b - r > 90
    return g >= 128 and r < 60 and b < 80 and g - b > 80 and g - r > 100


def _runs(px, ys, W, kind):
    """Отрезки по горизонтали, где полоса покрашена в свой цвет (смотрим верхний и нижний край полосы, там нет букв)."""
    out, x0 = [], None
    for x in range(W + 1):
        on = x < W and any(_is(px[x, y], kind) for y in ys)
        if on and x0 is None:
            x0 = x
        elif not on and x0 is not None:
            if x - x0 >= 40:
                out.append([x0, x])
            x0 = None
    merged = []
    for a in out:
        if merged and a[0] - merged[-1][1] < 6:
            merged[-1][1] = a[1]
        else:
            merged.append(a)
    return merged


def _bands(px, W, H, test, y0=0):
    rows = [y for y in range(y0, H) if test(y)]
    out = []
    for y in rows:
        if out and y - out[-1][1] <= 2:
            out[-1][1] = y
        else:
            out.append([y, y])
    return [b for b in out if b[1] - b[0] >= 8]


def _name(im, x0, x1, y0, y1):
    """Фамилия на полосе: несколько вариантов чтения (серое с растяжкой контраста, светлое, белое по всем каналам)."""
    from PIL import Image, ImageOps
    c0 = im.crop((x0 + 2, y0 - 3, x1 - 2, y1 + 4))
    out = []
    for sc in (4, 6):
        c = c0.resize((c0.width * sc, c0.height * sc), Image.LANCZOS)
        g = ImageOps.autocontrast(c.convert("L"))
        m = c.convert("L").point(lambda v: 0 if v > 175 else 255)
        w = Image.merge("RGB", c.split()).point(lambda v: 255 if v > 150 else 0).convert("L").point(lambda v: 0 if v == 255 else 255)
        for v in (g, m, w):
            for psm in (7, 8):
                t = _tess(v, "rus", psm).replace("\n", " ").strip()
                if t and t not in out:
                    out.append(t)
    return out


def _num(im, x0, x1, y_top, y_band):
    """Номер справа вверху места: варианты чтения цифр."""
    from PIL import Image, ImageOps
    c = im.crop((x0 + int((x1 - x0) * 0.45), y_top, x1 - 1, y_top + int((y_band - y_top) * 0.7)))
    c = c.resize((c.width * 5, c.height * 5), Image.LANCZOS)
    g = ImageOps.autocontrast(c.convert("L"))
    out = []
    for v in (ImageOps.invert(g), g):
        for psm in (8, 7):
            t = re.sub(r"\D", "", _tess(v, "eng", psm, ("-c", "tessedit_char_whitelist=0123456789")))
            if t and len(t) <= 2 and int(t) not in out:
                out.append(int(t))
    return out


@serial_ocr
def cells(img_bytes):
    """Места на картинке: [{"row": 0..3 или "G", "kind": "F"/"D"/"G", "text": [варианты фамилии], "num": [варианты номера]}].

    Сетка: 5 столбцов одинаковой ширины; 3 левых — нападающие (золотая полоса), 2 правых — защитники (синяя).
    Ширину столбца берём по золотой полосе: она идёт без разрывов через три места.
    """
    from PIL import Image
    im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    W, H = im.size
    px = im.load()

    def fd(y):
        n = sum(1 for x in range(0, W, 2) if _is(px[x, y], "F") or _is(px[x, y], "D"))
        return n >= W * 0.33 / 2

    bands = _bands(px, W, H, fd)
    if not 3 <= len(bands) <= 6:
        return None
    edges = lambda y0, y1: (y0, y0 + 1, y1 - 1, y1)
    starts, ends = [], []
    for y0, y1 in bands:
        xs = [x for x in range(W) if any(_is(px[x, y], "F") for y in edges(y0, y1))]
        if xs:
            starts.append(xs[0])
            ends.append(xs[-1] + 1)
    if len(starts) < 3:
        return None
    starts.sort()
    ends.sort()
    a, bF = starts[len(starts) // 2], ends[len(ends) // 2]
    cw = (bF - a) / 3
    if cw < 40 or a + 5 * cw > W + 4:
        return None
    pitch = (bands[-1][0] - bands[0][0]) / max(1, len(bands) - 1)

    def present(xa, xb, y0, y1, kind):
        pts = [(x, y) for x in range(xa + 4, xb - 4, 3) for y in edges(y0, y1)]
        return pts and sum(_is(px[x, y], kind) for x, y in pts) >= len(pts) * 0.4

    out = []
    for i, (y0, y1) in enumerate(bands):
        top = int(y0 - pitch + y1 - y0 + 4)
        for j in range(5):
            kind = "F" if j < 3 else "D"
            xa, xb = int(a + cw * j), int(a + cw * (j + 1))
            if present(xa, xb, y0, y1, kind):
                out.append({"row": i, "kind": kind, "text": _name(im, xa, xb, y0, y1), "num": _num(im, xa, xb, top, y0)})
    # вратари: ряд ниже последнего, во 2-м и 3-м столбцах (слева логотип КХЛ, справа дата и арена)
    y0, y1 = int(bands[-1][0] + pitch), int(bands[-1][1] + pitch)
    if y1 < H:
        top = int(y0 - pitch + y1 - y0 + 4)
        for j in (1, 2):
            xa, xb = int(a + cw * j), int(a + cw * (j + 1))
            if present(xa, xb, y0, y1, "G"):
                out.append({"row": "G", "kind": "G", "text": _name(im, xa, xb, y0, y1), "num": _num(im, xa, xb, top, y0)})
    return out


def _cap(text):
    m = re.search(r"\(\s*([КKАA])\s*\)|\s([КKАA])\)", text)
    if not m:
        return None, text
    c = (m.group(1) or m.group(2)).translate(LAT).upper()
    return c, text[:m.start()]


def _partial_cap(cell):
    """Если правая скобка пропала, требуем два разных чтения с точной фамилией и одной буквой."""
    surname = norm(cell["name"].split(" ", 1)[-1])
    tags = []
    for text in set(cell["text"] or []):
        m = re.search(r"\(\s*([КKАA])[\s_|—-]*$", text)
        if m and norm(text[:m.start()]) == surname:
            tags.append(m.group(1).translate(LAT))
    if len(tags) >= 2 and len(set(tags)) == 1:
        return tags[0]


def match(cs, ros):
    """Сверяет прочитанные места со списком игроков.

    Игрок встаёт на место, если его фамилия почти совпала с прочитанной (0,8 и выше), или похожа (0,6) и сильно
    ближе всех остальных, или похожа наполовину и совпал номер. Иначе место остаётся нераспознанным.
    """
    flat = [(key, nm, n, pos) for key, lst in ros.items() for nm, n, pos in lst]
    res = []
    for c in cs:
        cap, sims = None, {}
        for text in c["text"] or [""]:
            cp, t = _cap(text)
            cap = cap or cp
            t = norm(t)
            if len(t) < 2:
                continue
            for key, nm, n, pos in flat:
                if pos and pos != c["kind"]:
                    continue
                sim = difflib.SequenceMatcher(None, t, key).ratio()
                if sim > sims.get(nm, (0, n))[0]:
                    sims[nm] = (sim, n)
        if not sims:
            for key, nm, n, pos in flat:  # фамилия не прочиталась совсем: только номер
                if (not pos or pos == c["kind"]) and n is not None:
                    sims[nm] = (0.0, n)
        rank = sorted(((sim + (0.35 if n is not None and n in c["num"] else 0), sim, nm, n) for nm, (sim, n) in sims.items()), reverse=True)
        best, sc = None, 0.0
        if rank:
            s1, sim, nm, n = rank[0]
            s2 = rank[1][0] if len(rank) > 1 else 0
            hit = n is not None and n in c["num"]
            if sim >= 0.8 or (sim >= 0.6 and s1 - s2 >= 0.2) or (sim >= 0.45 and hit):
                best, sc = nm, s1
        res.append(dict(c, name=best, cap=cap, score=round(sc, 2)))
    # один игрок не может стоять на двух местах: оставляем более уверенное
    for c in res:
        if c["name"] and any(o is not c and o["name"] == c["name"] and o["score"] >= c["score"] for o in res):
            c["name"] = None
    # Полная отметка приоритетнее. При конкуренции за одну роль никого не выбираем.
    inferred = [(c, _partial_cap(c)) for c in res if c["name"] and not c["cap"] and c["kind"] != "G"]
    for tag, limit in (("К", 1), ("А", 2)):
        candidates = [c for c, mark in inferred if mark == tag]
        if len(candidates) + sum(c["cap"] == tag for c in res) <= limit:
            for c in candidates:
                c["cap"] = tag
    return res, [c for c in res if not c["name"]]


def read(img_bytes, page):
    """Состав с картинки: {"g": [...], "f": [[...]], "d": [[...]], "cap": {имя: "К"/"А"}} или {"error": почему нет}."""
    try:
        cs = cells(img_bytes)
    except FileNotFoundError:
        return {"error": "нет программы tesseract"}
    except ImportError:
        return {"error": "нет Pillow"}
    if not cs:
        return {"error": "на картинке не нашлись ряды состава"}
    res, bad = match(cs, roster(page))
    rows = sorted({c["row"] for c in res if c["row"] != "G"})
    f = [[c["name"] for c in res if c["row"] == r and c["kind"] == "F"] for r in rows]
    d = [[c["name"] for c in res if c["row"] == r and c["kind"] == "D"] for r in rows]
    g = [c["name"] for c in res if c["row"] == "G"]
    nf, nd = sum(len(x) for x in f), sum(len(x) for x in d)
    if bad:
        return {"error": "не распознаны: " + "; ".join(f"{'/'.join(c['text']) or '?'} №{'/'.join(map(str, c['num'])) or '?'}" for c in bad), "f": f, "d": d, "g": g}
    if nf < 12 or nd < 6 or len(g) != 2 or any(len(x) != 3 for x in f):
        return {"error": f"состав неполный: нападающих {nf}, защитников {nd}, вратарей {len(g)}", "f": f, "d": d, "g": g}
    cap = {c["name"]: c["cap"] for c in res if c["cap"]}
    return {"g": g, "f": f, "d": [x for x in d if x], "cap": cap}


if __name__ == "__main__":
    page = open(sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), "..", "..", "index.html"), encoding="utf8").read()
    b = open(sys.argv[1], "rb").read()
    if "-v" in sys.argv:
        for c in cells(b) or []:
            print(c)
    print(json.dumps(read(b, page), ensure_ascii=False, indent=1))
