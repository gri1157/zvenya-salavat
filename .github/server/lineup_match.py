"""Заявка «Салавата» на конкретный матч. Состав на выезд и тренировки не являются заявкой."""
import hashlib
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, wait
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import sostav

CHANNELS = {"hcsu61": "hcsu61", "hockeyufa": "hockeyufa", "khl_tg": "khl_official_telegram",
            "greenmachine": "greenmachine_blog"}
# Добавляются только проверенные официальные каналы соперников.
RIVALS = {"Ак Барс": ("akbars", "hc_akbars")}
POST = re.compile(r"(?:состав\w*|заявк\w*)\s+(?:на\s+)?(?:\S+\s+){0,3}(?:матч|игр)|сочетани|"
                  r"стартов\w+ состав|состав «Салавата»|звенья|звен[оеа]\b|в воротах|в составе|наш состав", re.I)
EXCLUDE = re.compile(r"состав\w* на выезд|выездн\w+ состав|(?:на|в) (?:выезд|поездку|серию)|"
                     r"возможн\w+ состав|вероятн\w+ состав|предполагаем|прогноз состав|тренировк|"
                     r"раскатк|состав\w* на сезон|завтра|вчера|состав\w* болельщик", re.I)
SAL = re.compile(r"салават|юлаев|уфимц|хксю|hcsu61", re.I)
# Точный список протокола имеет приоритет. Порядок игроков в нём не задаёт сочетаний.
PRIMARY = ("khl", "hcsu61")
SECONDARY = ("se", "sports", "hockeyufa", "khl_tg", "akbars", "kazanskiysport", "greenmachine")
COORD = threading.Lock()
_GOALIES = "Вратари"
NAMES = {"мэттью маджио": "мэттью маджо"}


def key(name):
    s = " ".join(name.lower().replace("ё", "е").replace("‑", "-").split())
    return NAMES.get(s, s)


@lru_cache(maxsize=1)
def _dictionary(path, mtime):
    page = path.read_text(encoding="utf8")
    return {key(n): n for names in sostav.roster(page).values() for n, _, _ in names}


def players(rec):
    return rec.get("roster") or list(rec.get("g", [])) + [
        n for k in ("f", "d") for line in rec.get(k, []) for n in line]


def valid(rec, dictionary):
    """Никакой сортировки по ролям, подстановки с прошлой игры или неполных фамилий."""
    if not isinstance(rec, dict) or rec.get("src") not in PRIMARY + SECONDARY:
        return None

    def name(n):
        if not isinstance(n, str) or len(n) > 90 or not re.fullmatch(r"[А-Яа-яЁё'’\-‑]+(?: [А-Яа-яЁё'’\-‑]+){1,3}", n):
            raise ValueError("нет полного имени")
        return dictionary.get(key(n), n)

    try:
        out = {"src": rec["src"]}
        if rec.get("f"):
            if (len(rec["g"]) != 2 or len(rec["f"]) != 4 or not 3 <= len(rec["d"]) <= 4
                    or any(len(l) != 3 for l in rec["f"]) or any(not 1 <= len(l) <= 2 for l in rec["d"])
                    or sum(map(len, rec["d"])) < 6):
                return None
            out.update(g=[name(n) for n in rec["g"]], cap={})
            for role in ("f", "d"):
                out[role] = [[name(n) for n in line] for line in rec[role]]
            for n, tag in (rec.get("cap") or {}).items():
                if tag in ("К", "А") and name(n) in players(out):
                    out["cap"][name(n)] = tag
        else:
            out["roster"] = sorted(map(name, rec["roster"]), key=lambda n: key(n).split(" ", 1)[-1])
        names = players(out)
        if not 20 <= len(names) <= 22 or len(names) != len({key(n) for n in names}):
            return None
        if dictionary and sum(key(n) in dictionary for n in names) < 12:
            return None  # карточка другого клуба
        if rec.get("starters"):
            s = list(map(name, rec["starters"]))
            if len(s) == len(set(s)) == 6 and set(s).issubset(names):
                out["starters"] = s
        if rec.get("units") and out.get("roster"):
            groups = _units(dict(rec, roster=out["roster"]), dictionary)
            if groups:
                out["units"] = groups
        for field in ("post", "at"):
            if type(rec.get(field)) is int:
                out[field] = rec[field]
        return out
    except (TypeError, ValueError, AttributeError, KeyError):
        return None


def _team(text, opponent):
    # В подписи бывает падежная форма («Северстали», «Ак Барсом»).
    return opponent.lower().replace("ё", "е")[:6] in text.lower().replace("ё", "е")


def candidates(posts, game, now, source):
    ko = game["kickoff"]
    for p in sorted(posts, key=lambda v: v["id"], reverse=True):
        text = p["text"]
        if not (ko - 3*3600 <= p["ts"] <= min(now + 60, ko + 2*3600)) or not p["photos"] or EXCLUDE.search(text):
            continue
        if not POST.search(text):
            continue
        advertised = re.search(r"(?:игр[уы]|матч|состав)\s+(?:против|с|со)\s+«([^»]+)»", text, re.I)
        if advertised and source == "hcsu61" and not _team(advertised[1], game["o"]):
            continue
        if source in ("akbars", "khl_tg", "kazanskiysport") and not SAL.search(text):
            continue
        if source == "khl_tg" and not _team(text, game["o"]):
            continue
        yield p


def _photo(url):
    u = urlsplit(url)
    return u.scheme == "https" and (u.hostname or "").endswith((".telesco.pe", ".telegram.org", ".t.me"))


def _telegram(api, src, posts, game, now, get_bytes, cache, dictionary):
    for p in candidates(posts, game, now, src):
        for url in p["photos"][:6]:
            try:
                if not _photo(url):
                    continue
                raw = get_bytes(url)
                if not raw or len(raw) > 8*1024*1024:
                    continue
                digest = hashlib.sha256(raw).hexdigest()
                if digest not in cache:
                    with open(api.PAGE, encoding="utf8") as f:
                        result = sostav.read(raw, f.read())
                    if result.get("error") in ("нет Pillow", "нет программы tesseract"):
                        return None
                    cache[digest] = result if not result.get("error") else {}
                if cache[digest]:
                    hit = valid(dict(cache[digest], src=src, post=p["id"], at=int(p["ts"])), dictionary)
                    if hit:
                        return hit
            except Exception as e:
                print("Фото заявки", src, type(e).__name__, file=sys.stderr)
        # Не возвращать исходный состав при появлении более новой карточки с неразборчивой правкой.
        if src == "hcsu61":
            break
    return None


def _names(r):
    return frozenset(key(n) for n in players(r))


def _group(r):
    if r.get("f"):
        return tuple(tuple(map(key, row)) for row in [r["g"]] + r["f"] + r["d"])
    if r.get("units"):
        u = r["units"]
        return tuple(tuple(sorted(map(key, row))) for row in [u["g"]] + u["f"] + u["d"])
    return ()


def fingerprint(r):
    return (_names(r), bool(r.get("f")), _group(r), sorted((key(n), v) for n, v in (r.get("cap") or {}).items()),
            sorted(map(key, r.get("starters") or [])) if not r.get("f") else [])


def choose(rows, old):
    """Доверяем записи КХЛ или официальной карточке клуба. Резервные списки должны совпасть."""
    if not rows:
        return None
    group = {s: _names(v) for s, v in rows.items()}
    if "khl" in rows:
        names = group["khl"]
    elif "hcsu61" in rows:
        names = group["hcsu61"]
    else:
        verified = [g for g in set(group.values()) if list(group.values()).count(g) >= 2
                    and any(group.get(k) == g for k in ("sports", "se"))]
        if len(verified) != 1:
            return None
        names = verified[0]
    if old and names != _names(old):
        if not any(k in rows for k in PRIMARY) and set(old["sources"]).intersection(PRIMARY):
            return None
        if "khl" in old["sources"] and "khl" not in rows:
            # Сбой КХЛ не должен возвращать старую клубную карточку после исправления протокола.
            fresh = rows.get("hcsu61", {}).get("at", 0) > old.get("at", 0)
            if not fresh and not any(group.get(s) == names for s in ("se", "sports")):
                return None
    agree = [k for k in PRIMARY + SECONDARY if group.get(k) == names]
    options = [rows[k] for k in agree]
    # Только официальное фото определяет порядок звеньев. Репост пригоден при сверке со списком.
    full = next((r for r in options if r.get("f") and r["src"] in PRIMARY), None)
    if not full and old and old.get("f") and names == _names(old):
        return None  # исчезновение фото или временный сбой источника не отменяет звенья
    result = dict(full or next((r for r in options if r.get("f")), options[0]))
    result["sources"] = agree
    if old and names == _names(old) and not result.get("f"):
        for k in ("starters", "units"):
            if old.get(k) and not result.get(k):
                result[k] = old[k]
    return result


def changes(old, new):
    if not old:
        return []
    result = []

    def row(label, names):
        if names:
            result.append(label + " — " + ", ".join(names))

    row("В заявке", [n for n in players(new) if key(n) not in _names(old)])
    row("Вне заявки", [n for n in players(old) if key(n) not in _names(new)])
    if new.get("units") and _group(old) != _group(new):
        result.append("Опубликованы звенья")
    elif bool(old.get("f")) != bool(new.get("f")):
        result.append("Опубликованы звенья" if new.get("f") else "Звенья уточняются")
    if new.get("f") and old.get("f"):
        if old["g"] != new["g"]:
            row(_GOALIES, new["g"])
        for k, suffix in (("f", "-е звено"), ("d", "-я пара")):
            for i, line in enumerate(new[k]):
                if i >= len(old[k]) or old[k][i] != line:
                    row(str(i+1) + suffix, line)
        for tag, label in (("К", "Капитан"), ("А", "Ассистенты")):
            def tagged(r):
                return sorted(n for n, v in r.get("cap", {}).items() if v == tag)
            if tagged(old) != tagged(new):
                row(label, tagged(new))
    if new.get("starters") and set(new["starters"]) != set(old.get("starters") or []):
        row("Стартовая пятёрка и вратарь", new["starters"])
    return result


def _units(item, dictionary):
    """КХЛ группирует полевых по звеньям, но порядок фамилий внутри группы не задаёт позиции."""
    u = item.get("units")
    if not u:
        return None
    try:
        remap = lambda n: dictionary.get(key(n), n)
        obj = {"g": [remap(n) for n in u["g"]]}
        for k in ("f", "d"):
            if not 3 <= len(u[k]) <= 5 or any(not r or len(r) > (3 if k == "f" else 2) for r in u[k]):
                return None
            obj[k] = [[remap(n) for n in row] for row in u[k]]
        if len(obj["g"]) == 2 and len(players(obj)) == len(item["roster"]) and _names(obj) == _names(item):
            return obj
    except (AttributeError, TypeError, KeyError):
        pass
    return None


def _fetch_all(api, day, game, now, get, get_bytes, readers, dictionary):
    if readers is None:
        import lineup_khl
        import lineup_se
        import lineup_sports
        readers = {"khl": lineup_khl.read, "se": lineup_se.read, "sports": lineup_sports.read}
    channels = dict(CHANNELS)
    if game["o"] in RIVALS:
        channels.update([RIVALS[game["o"]]])
        channels["kazanskiysport"] = "kazanskiysport"
    # Один зависший сайт не задерживает остальные. Обработчик матчей и отправка голов независимы.
    pool = ThreadPoolExecutor(max_workers=len(channels) + len(readers))
    tasks = {pool.submit(read, api, day, game): src for src, read in readers.items()}
    for src, channel in channels.items():
        tasks[pool.submit(get, "https://t.me/s/" + channel)] = src
    done, pending = wait(tasks, timeout=24)
    for job in pending:
        job.cancel()
    pool.shutdown(wait=False)
    rows, pages = {}, {}
    for job in done:
        src = tasks[job]
        try:
            if src in channels:
                pages[src] = api.tg_posts(job.result())
            else:
                item = job.result()
                r = valid(item, dictionary)
                if r and r["src"] == src:
                    rows[src] = r
        except Exception as e:
            print("Заявка", src, type(e).__name__, file=sys.stderr)
    # Не распознаём копии после появления официальной карточки.
    if day not in _pictures:
        _pictures.clear()
    cache = _pictures.setdefault(day, {})
    for src in channels:
        if src not in pages:
            continue
        r = _telegram(api, src, pages[src], game, now, get_bytes, cache, dictionary)
        if r:
            rows[src] = r
            if src == "hcsu61":
                break
    return rows


_pictures = {}


def refresh(api, day, game, now, get, get_bytes, readers=None):
    """Отдельная версия при изменении заявки, те же фамилии в другом порядке версии не создают."""
    import lineup_notice
    page = Path(api.PAGE)
    dictionary = _dictionary(page, page.stat().st_mtime_ns)
    old = api.load("lineups").get(day) or {}
    if not old.get("ok") or old.get("opp") != game["o"] or old.get("home", game["home"]) != game["home"]:
        old = {}
    if old:
        old = dict(old, sources=old.get("sources") or [old["src"]])
    rows = _fetch_all(api, day, game, now, get, get_bytes, readers, dictionary)
    if api.LIVE.get("d") == day and (api.LIVE.get("fin") or api.LIVE.get("cancelled")):
        return False
    result = choose(rows, old)
    if not result:
        if old.get("revision") and api.TOKEN and day in api.load("lineup_notices"):
            lineup_notice.send(api, old, now)
        return False
    changed = not old or fingerprint(old) != fingerprint(result)
    if changed:
        rec = dict(result, date=day, opp=game["o"], home=game["home"], kickoff=int(game["kickoff"]),
                   at=int(now) if old else result.get("at", int(now)), ok=True, revision=old.get("revision", 1 if old else 0)+1,
                   changes=changes(old, result))
    else:
        # Не публикуем устаревшие данные из старых записей при обновлении сервера в день матча.
        rec = dict(old, sources=list(dict.fromkeys(old["sources"] + result["sources"])))
    if rec != old:
        with api.LOCK:
            api.load("lineups")[day] = rec
            api.save("lineups")
    if rec.get("revision") and api.TOKEN:
        lineup_notice.send(api, rec, now)
    return changed
