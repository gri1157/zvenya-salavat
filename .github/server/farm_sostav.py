"""Состав «Тороса» или «Толпара» на матч с картинки канала клуба (t.me/s/toros_hockeyclub, t.me/s/hctolpar).

Запасной путь для заявки: онлайн-трансляция лиги выкладывает её не всегда до начала, а клубы примерно за час до игры
публикуют картинку «Состав на матч» («В таких сочетаниях выйдем…», «Изучаем состав на матч…»). У «Тороса» фамилии белыми
буквами на тёмно-синих плашках, у «Толпара» — белыми буквами над фото. Картинку читает tesseract (пакеты tesseract-ocr,
tesseract-ocr-rus) и Pillow: вся картинка целиком и каждая синяя плашка отдельно. Найденные слова сверяются с фамилиями:
игроки клуба (TOROS_*, TOLPAR* из приложения) — с допуском на ошибки распознавания, остальные игроки «Салавата» — только
точное совпадение (чтобы не приписать клубу чужого). Однофамильцев не угадываем. Узнали меньше 12 фамилий — это не состав.

Проверка на картинке: python3 farm_sostav.py картинка.jpg [index.html toros|tolpar]
"""
import difflib
import io
import re
import subprocess
import sys
import tempfile

from sostav import norm

MIN_SEEN = 12
WL = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ-"


def _tess(img, psm, wl=False):
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        img.save(f.name)
        cmd = ["tesseract", f.name, "-", "-l", "rus", "--psm", str(psm)] + (["-c", "tessedit_char_whitelist=" + WL] if wl else [])
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    return r.stdout


def _mask(im, test):
    """Ч/б маска 0/255 по условию на (r, g, b) — через таблицы каналов, без цикла по пикселям."""
    from PIL import ImageChops
    out = None
    for ch, f in zip(im.split(), test):
        m = ch.point(lambda v, f=f: 255 if f(v) else 0)
        out = m if out is None else ImageChops.multiply(out, m)
    return out


def _labels(im):
    """Тёмно-синие плашки с фамилиями (карточка «Тороса»): прямоугольники (x0, y0, x1, y1)."""
    W, H = im.size
    navy = _mask(im, (lambda r: r < 40, lambda g: g < 75, lambda b: 80 < b < 165)).tobytes()
    rows = [navy[y * W:(y + 1) * W].count(255) for y in range(H)]
    bands, y0 = [], None
    for y, c in enumerate(rows + [0]):
        if c > 50 and y0 is None:
            y0 = y
        if c <= 50 and y0 is not None:
            if 8 <= y - y0 <= 40:
                bands.append((y0, y))
            y0 = None
    out = []
    for a, b in bands:
        edge = [navy[yy * W:(yy + 1) * W] for yy in (a + 1, a + 2, b - 2, b - 1)]
        xs = [x for x in range(W) if any(e[x] for e in edge)]
        s = prev = None
        for x in xs + [10 ** 9]:
            if s is None:
                s = prev = x
                continue
            if x - prev > 12:
                if 60 <= prev - s <= 260:
                    out.append((s, a, prev, b))
                s = x
            prev = x
    return out


# способы прочитать плашку: порог белого, отступ от краёв, увеличение, режим tesseract — от быстрого к запасным
VARIANTS = [(170, 9, 6, 4, 7), (140, 9, 6, 4, 8), (200, 9, 6, 4, 8), (170, 14, 10, 6, 8), (140, 14, 10, 6, 7), (200, 14, 10, 4, 7)]
WORD = re.compile(r"[А-ЯЁA-Z][А-ЯЁA-Z\-]{2,}")


def _key(s):
    return norm(s).replace("Й", "И")


def _keys(club, others):
    """Фамилия (нормализованная) → {"names": полные имена, "strict": только точное совпадение}."""
    keys = {}
    for n, strict in [(n, False) for n in club] + [(n, True) for n in others]:
        if " " not in n:
            continue
        e = keys.setdefault(_key(n.split(" ", 1)[1]), {"names": set(), "strict": True})
        e["names"].add(n)
        e["strict"] = e["strict"] and strict
    return keys


def _hit(w, keys):
    """Слово → фамилия-ключ или None. Нечётко — только для игроков клуба, от 5 букв и без близкого второго варианта."""
    t = _key(w)
    if len(t) < 3:
        return None
    if t in keys:
        return t
    if len(t) < 5:
        return None
    sc = sorted(((difflib.SequenceMatcher(None, t, k).ratio(), k) for k in keys if abs(len(k) - len(t)) <= 3 and len(k) > 4), reverse=True)
    if not sc or sc[0][0] < 0.8 or (len(sc) > 1 and sc[1][0] > sc[0][0] - 0.08) or keys[sc[0][1]]["strict"]:
        return None
    return sc[0][1]


def words(img_bytes, keys=None):
    """Слова прописными, которые tesseract нашёл на картинке: вся картинка (серая и «только белые буквы») и каждая
    синяя плашка; плашку, где с первого раза не нашлась фамилия, читаем запасными способами (VARIANTS)."""
    from PIL import Image, ImageOps
    im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    if max(im.size) > 1400:
        im.thumbnail((1400, 1400))
    W, H = im.size
    big = im.resize((W * 2, H * 2), Image.LANCZOS)
    white = _mask(big, (lambda v: v > 215,) * 3).point(lambda v: 0 if v else 255)  # белые буквы → чёрные на белом
    out = [w for t in (_tess(ImageOps.grayscale(big), 11), _tess(white, 11)) for w in WORD.findall(t.upper())]
    for x0, y0, x1, y1 in _labels(im):
        for thr, pl, pr, sc, psm in VARIANTS:
            box = im.crop((x0 + pl, y0, x1 - pr, y1))
            bw = _mask(box, (lambda v, thr=thr: v > thr,) * 3).point(lambda v: 0 if v else 255)
            bw = ImageOps.expand(bw.resize((bw.size[0] * sc, bw.size[1] * sc), Image.LANCZOS), 20, 255)
            ws = WORD.findall(_tess(bw, psm, wl=True).upper())
            if keys is None or any(_hit(w, keys) for w in ws):
                out += ws
                break
    return out


def match(ws, club, others=(), keys=None):
    """Слова картинки → полные имена. club — игроки клуба (с допуском на ошибки), others — остальные (только точно)."""
    keys = keys or _keys(club, others)
    found = set()
    for w in ws:
        k = _hit(w, keys)
        if k and len(keys[k]["names"]) == 1:  # однофамильцы — не угадываем
            found |= keys[k]["names"]
    return sorted(found)


def read(img_bytes, club, others=()):
    """Картинка состава → {"names": [полные имена], "seen": N} или {"error": "…"}."""
    keys = _keys(club, others)
    try:
        ws = words(img_bytes, keys)
    except FileNotFoundError:
        return {"error": "нет программы tesseract"}
    except Exception as e:
        return {"error": f"картинка не прочиталась: {e}"}
    names = match(ws, club, others, keys)
    if len(names) < MIN_SEEN:
        return {"error": f"узнали только {len(names)} фамилий — это не похоже на состав"}
    return {"names": names, "seen": len(names)}


if __name__ == "__main__":
    import json
    page = open(sys.argv[2] if len(sys.argv) > 2 else "index.html", encoding="utf8").read()
    key = sys.argv[3] if len(sys.argv) > 3 else "toros"
    consts = {"toros": ("TOROS_F", "TOROS_D", "TOROS_G"), "tolpar": ("TOLPAR", "TOLPAR_G")}[key]
    club = []
    for c in consts:
        m = re.search(r"^const " + c + r"=(\[.*?\]);[ \t]*$", page, re.M)
        club += [r if isinstance(r, str) else r[0] for r in json.loads(m.group(1))] if m else []
    raw = re.search(r"^const RAW=(\[.*?\]);?\s*$", page, re.M | re.S)
    others = [r[1] for r in json.loads(raw.group(1))] if raw else []
    others += re.findall(r'\bname:"([^"]+)"', page[page.find("const G=["):page.find("\nconst ", page.find("const G=[") + 1)])
    print(json.dumps(read(open(sys.argv[1], "rb").read(), club, others), ensure_ascii=False))
