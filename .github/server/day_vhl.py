"""Карточка отдельного матча ВХЛ. Текстовый протокол лиги, без обращений к боту."""
import html
import re
from datetime import datetime, timedelta, timezone
from http.client import HTTPException

from day_scores import MONTHS, MSK, ONLINE, fields

_UFA = timezone(timedelta(hours=5))
_LABELS = {"Броски": "shots", "Броски в створ": "sog", "Вбрасывания": "fo",
           "Блокированные броски": "blocks", "Силовые приемы": "hits", "Штраф": "pim"}
_COLUMNS = {"Ш": "goals", "БВ": "sog", "Штр": "pim", "ВВбр": "fo", "БлБ": "blocks", "СПр": "hits"}
_ITEM = re.compile(r'<div class="game-event-item game-event-item--(\w+)[^"]*">')


def _text(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def _header(page, date, number, teams):
    # До начала сайт может вернуть общую страницу или соседнюю трансляцию с тем же HTTP 200.
    ident = re.search(r'class="game__num">\s*№\s*(\d{1,5})\s*</div>\s*(\d{1,2})\s+([а-я]+)\.?\s+(\d{4})', page)
    if (not ident or int(ident[1]) != number or int(ident[2]) != date.day
            or ident[3][:3] != MONTHS[date.month-1][:3] or int(ident[4]) != date.year
            or fields(page, "game__team-name") != teams):
        return
    status = " ".join(fields(page, "game__status")).lower().replace("ё", "е")
    match = re.fullmatch(r"(\d{1,2})\s*:\s*(\d{1,2})\s*(ОТ|Б)?", " ".join(fields(page, "game__score")))
    if not match or re.search(r"перенес|отмен|не начал|начало матча|ожида|до начала", status):
        return
    score = [int(match[1]), int(match[2])]
    if re.search(r"завершен|окончен", status) and not re.search(r"период|перерыв", status):
        if score[0] == score[1]:
            return
        # В ряде трансляций буквы у счёта исчезают после финальной сирены.
        extra = match[3] or ""
        if not extra:
            if re.search(r"Окончание серии (?:буллитов|бросков)", page):
                extra = "Б"
            elif re.search(r"(?:Окончание|Статистика) овертайма", page):
                extra = "ОТ"
        return score, "", extra
    p = re.search(r"([1-3])(?:-й)?\s*пер", status)
    if "перерыв" in status or ("период" in status and ("окончен" in status or "завершен" in status)):
        stage = "П"
    elif re.search(r"буллит|серия бросков|^б\b", status):
        stage = "Б"
    elif re.search(r"овертайм|^от\b", status):
        stage = "ОТ"
    elif p:
        stage = p[1]
    else:
        return
    return score, stage, ""


def _players(block):
    names = []
    for tag in re.findall(r'<a [^>]*href="[^"]*/players/\d+/?"[^>]*>(.*?)</a>', block, re.S):
        name = re.fullmatch(r"(\d{1,3})\.\s*(\S+)\s+(\S+)(?:\s+\S+)?", _text(tag))
        if name:
            names.append((int(name[1]), name[3] + " " + name[2]))
    return names


def _events(page, teams):
    # Сайт выдаёт события в обратном порядке. Время начала периода в ленте местное,
    # а отметки голов и штрафов — от начала игры. На границе важен порядок событий.
    goals, pens, summaries = {}, [], {}
    period = 0
    ended = set()
    series = None
    parts = _ITEM.split(page)
    for kind, block in reversed(list(zip(parts[1::2], parts[2::2]))):
        if kind not in ("ga", "go", "pn", "co", "bu"):
            continue
        block = block[:4000]
        line = _text(block).replace("счёта", "счета")
        if kind == "bu":
            # Последний бросок содержит счёт всей серии. Пятая пара в шапке
            # показывает лишь победителя, а повторы строк нельзя суммировать.
            tally = re.match(r"(\d{1,2})\s*[-–—]\s*(\d{1,2})\s*Послематчевый буллит:", line)
            series = list(map(int, tally.groups())) if tally else None
            continue
        if kind == "ga":
            start = re.search(r"Начало (?:([123]) периода|овертайма)", line)
            if start:
                period = int(start[1] or 4)
            end = re.search(r"Окончание ([123]) периода\b", line)
            if end:
                ended.add(int(end[1]))
            continue
        if kind == "co":
            # «40 мин Статистика 2-го периода» бывает после сирены. Внутри
            # периода встречается тот же заголовок с промежуточными цифрами.
            stat = re.match(r"(?:(20|40|60) мин )?Статистика (?:матча|([123])(?:-го)? периода|(овертайма)):", line)
            if stat:
                n = 4 if stat[3] else int(stat[2] or 0)
                if stat[1] and (n not in ended or int(stat[1]) != 20 * n):
                    continue
                summaries[n] = line.replace("ё", "е")
            continue
        tick = re.match(r"(\d{2}):([0-5]\d)", line)
        team = re.search(r"(?:Изменение счета:|Удаление\.)\s*([^.]+)\.", line)
        if not tick or not team or team[1].strip() not in teams:
            continue
        sec = int(tick[1])*60 + int(tick[2])
        if sec > 3900:
            continue
        p = period if period and sec == period*1200 else min(4, sec//1200 + 1)
        ev = dict(time=tick[0], side=teams.index(team[1].strip()), period=p)
        if kind == "go":
            # Без автора первая ссылка списка ассистентов не является автором гола.
            before, _, after = block.partition("ассистенты:")
            names = _players(before)
            if not names:
                continue
            names += _players(after)
            sc = re.search(r"(\d{1,2})\s*[-–—]\s*(\d{1,2})\s*(\w*)\s*Изменение счета:", line)
            if not sc or sc[3].upper() == "БУЛ":
                continue
            strength = sc[3].upper()
            if strength == "ШБ" or (not strength and re.search(r"\bШтрафной бросок\b", line, re.I)):
                ev["penaltyShot"] = True
            elif sec == 3900:
                continue
            ev.update(num=names[0][0], who=names[0][1], assists=[x[1] for x in names[1:3]],
                      assistNums=[x[0] for x in names[1:3]], strength=strength)
            goals[int(sc[1]), int(sc[2])] = ev
        elif kind == "pn":
            penalty = re.search(r"(\d{1,2})\s*мин\.?\s*([^.]*)", line)
            before, _, after = block.partition("Отбывал:")
            names = _players(before)
            bench = "Командный штраф" in line
            if not penalty or not (bench or names) or not 0 < int(penalty[1]) <= 60:
                continue
            ev.update(min=int(penalty[1]), reason=penalty[2].strip())
            if bench:
                ev["who"] = "Командный штраф"
            else:
                ev["num"], ev["who"] = names[0]
            served = _players(after)
            if served:
                ev["servedNum"], ev["servedBy"] = served[0]
            pens.append(ev)
    return goals, pens, period, summaries, series


def _tables(page, teams):
    # Итоговые таблицы арбитров могут уточнять данные, напечатанные в перерыве.
    tables = re.findall(r'class="table__container game-stats-teams__table"[^>]*>(.*?)</table>', page, re.S)
    for i, table in enumerate(tables[:5]):
        headers = [_text(t) for t in re.findall(r'<th\b[^>]*>(.*?)</th>', table, re.S)]
        rows = [[_text(t) for t in re.findall(r'<td\b[^>]*>(.*?)</td>', row, re.S)]
                for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>', table, re.S) if "<td" in row]
        if len(rows) != 2 or min(map(len, rows)) < 3 or [r[1] for r in rows] != teams:
            continue
        result = {}
        for label, a, b in zip(headers, *rows):
            if label in _COLUMNS and all(re.fullmatch(r"\d{0,3}", n) for n in (a, b)):
                result[_COLUMNS[label]] = [int(a or 0), int(b or 0)]
        yield i, result


def _stats(page, teams, summaries, periods, goals, live, complete, play):
    rows = [{} for _ in range(1 + len(periods))]
    # Вторая пауза иногда подписана «Статистика матча». В игре не выдавать
    # статистику за два периода за живой итог по всему матчу.
    scores = [play] + periods
    for i, text in summaries.items():
        if i >= len(rows) or (live and not i):
            continue
        sc = re.search(r"Голы:\s*(\d{1,2})\s*[-–—]\s*(\d{1,2})", text)
        if not sc or list(map(int, sc.groups())) != scores[i]:
            continue
        for label, key in _LABELS.items():
            pair = re.search(label + r":\s*(\d{1,3})\s*[-–—]\s*(\d{1,3})", text)
            if pair:
                rows[i][key] = [int(pair[1]), int(pair[2])]
    for i, numbers in _tables(page, teams):
        if i < len(rows) and numbers.pop("goals", None) == scores[i]:
            rows[i].update(numbers)
    for i, stats in enumerate(rows):
        stats["goals"] = scores[i]
        if "sog" in stats and any(a < b for a, b in zip(stats["sog"], scores[i])):
            del stats["sog"]
        if complete and all(g["strength"] for g in goals):
            for key, kind in (("pp", "БОЛ"), ("sh", "МЕН")):
                stats[key] = [sum(g["side"] == side and g["strength"] == kind
                                  and (not i or g["period"] == i) for g in goals) for side in (0, 1)]
    # Если в протоколе исправлен только итог, детализацию спорного поля не показываем.
    if periods:
        for key, pair in rows[0].items():
            if all(key in r for r in rows[1:]) and [sum(t) for t in zip(*(r[key] for r in rows[1:]))] != pair:
                for r in rows[1:]:
                    r.pop(key, None)
    return rows[0], rows[1:]


def load(row, gid, now, get):
    """Номер из сопоставления официального календаря. День и порядок команд по Москве."""
    if not isinstance(gid, str) or not re.fullmatch(r"[0-9]{5,9}", gid):
        return
    if not isinstance(row, (tuple, list)) or len(row) < 6 or not all(isinstance(x, str) for x in row[:5]):
        return
    day, clock, home, away, city, number = row[:6]
    if home == away or not home or not away or type(number) is not int or number <= 0:
        return
    try:
        start = datetime.fromisoformat(day+"T"+(clock or "00:00").zfill(5)).replace(tzinfo=MSK)
        if start.timestamp() > now:
            return
        url = ONLINE + gid + ".html"
        page = get(url)
    except (ValueError, TypeError, OSError, HTTPException, OverflowError):
        return
    teams = [home, away]
    hdr = _header(page, start, number, teams) if isinstance(page, str) else None
    if not hdr:
        return
    score, stage, extra = hdr
    live = bool(stage)
    goals, pens, current, summaries, series = _events(page, teams)
    timeline = " ".join(fields(page, "game__timeline"))
    periods = [[int(a), int(b)] for a, b in re.findall(r"(\d{1,2})\s*:\s*(\d{1,2})", timeline)][:4]
    if not live:
        count = 4 if extra else 3
    elif stage.isdigit():
        count = int(stage)
    elif stage == "П":
        count = current or len(periods)
    else:
        count = 4
    periods = periods[:count]
    play = score[:]
    if extra == "Б" or (stage == "Б" and score[0] != score[1]):
        if abs(score[1] - score[0]) != 1:
            return
        play[int(score[1] > score[0])] -= 1
    ordered = sorted(goals.values(), key=lambda g: g["time"])
    total = [0, 0]
    by_period = [[0, 0] for _ in range(count)]
    for goal in ordered:
        side, p = goal["side"], goal["period"]
        total[side] += 1
        if p > count or goals.get(tuple(total)) != goal:
            ordered = []
            break
        by_period[p-1][side] += 1
    complete = bool(count and total == play and len(ordered) == sum(play))
    if not complete:
        ordered = []
    if len(periods) != count or [sum(p[i] for p in periods) for i in (0, 1)] != play:
        periods = by_period if complete else []
    elif complete and periods != by_period:
        ordered, complete = [], False
    pens = sorted((pen for pen in pens if pen["period"] <= count), key=lambda pen: pen["time"])
    stats, period_stats = _stats(page, teams, summaries, periods, ordered, live, complete, play)
    booked = [sum(p["min"] for p in pens if p["side"] == side) for side in (0, 1)]
    partial = not complete or not periods or "sog" not in stats or stats.get("pim") != booked
    logos = re.findall(r'class="game__team-logo">\s*<img src="(?:https:)?(//img\.khl\.ru/teams/ru/1430/\d+/\d+\.png)"', page)
    result = dict(league="ВХЛ", home=home, away=away, city=city,
                time=start.astimezone(_UFA).strftime("%H:%M") if clock else "",
                score=score, extra=extra, periods=periods, goals=ordered, pens=pens,
                stats=stats, periodStats=period_stats, live=live, stage=stage,
                logoUrls=["https:"+s for s in logos] if len(logos) == 2 else [],
                source="https://www.vhlru.ru/report/1430/?idgame=" + gid, liveSource=url,
                partial=partial)
    if series is not None and (stage == "Б" or extra == "Б"):
        # В конце серии шапка и лента иногда обновляются в разное время.
        winner = int(score[1] > score[0])
        if score[0] == score[1] or series[winner] > series[1-winner]:
            result["shootout"] = series
    return result
