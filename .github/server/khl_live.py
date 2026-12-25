"""Официальный протокол матча «Салавата». Без отправок и без сохранения сетевых ответов."""
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from http.client import HTTPException

import day_scores as ds
import khl_penalties
import lineup_khl

_UFA = timezone(timedelta(hours=5))
_CODES = ("", "1st-period", "2st-period", "3st-period", "overtime", "bullet_series")
_BREAKS = ("", "break_first", "break_second", "break_third", "break_fourth")
_PERIODS = ("first_period", "second_period", "third_period", "overtime", "bullitt")
_FIELDS = {"Броски в створ": "sog", "Вбрасывания": "fo", "Блокированные броски": "blk",
           "Силовые приемы": "hit", "Штраф": "pim"}
_BAD_DATA = (ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError, OSError)


def _get(path):
    if path.startswith("event_v2.json?id="):
        return json.loads(ds.fetch(lineup_khl._MOBILE + path, timeout=2.5, limit=4 * 1024 * 1024, urgent=True))
    request = urllib.request.Request(lineup_khl._MOBILE + path, headers={"Cache-Control": "no-cache"})
    with urllib.request.urlopen(request, timeout=2.5) as response:
        return json.loads(response.read(4 * 1024 * 1024))


def _clubs(day, game):
    when = datetime.fromtimestamp(game["kickoff"], _UFA)
    other, sal = lineup_khl._club(game["o"]), lineup_khl._SAL
    if when.date().isoformat() != day or type(game["home"]) is not bool or not other or other == sal:
        raise ValueError("календарь")
    return (sal, other) if game["home"] else (other, sal)


def _ids(event):
    ids = event["id"], event["khl_id"], event["outer_stage_id"]
    if not all(type(n) is int and n > 0 for n in ids):
        raise ValueError("идентификаторы матча")
    return ids


@lru_cache(maxsize=16)
def _schedule(day, clubs, kickoff):
    # Кэшируем только однозначную привязку. Пустой ответ повторно проверим на следующем тике.
    start = int(datetime.fromisoformat(day).replace(tzinfo=_UFA).timestamp())
    query = urllib.parse.urlencode({"q[start_at_gt_time_from_unixtime]": start,
                                    "q[start_at_lt_time_from_unixtime]": start + 86400,
                                    "order_direction": "asc"})
    rows = _get("events_v2.json?" + query)
    matches = [r["event"] for r in rows if lineup_khl._matches(r["event"], clubs, kickoff)]
    if len(matches) != 1:
        raise ValueError("неоднозначный календарь КХЛ")
    return _ids(matches[0])


def read(day, game):
    """Одна свежая карточка на опрос. Сбой КХЛ не останавливает резервные источники."""
    try:
        clubs = _clubs(day, game)
        ref = lineup_khl.recent(clubs, game["kickoff"])
        ids = _ids(ref) if ref else _schedule(day, clubs, game["kickoff"])
        doc = _get("event_v2.json?id=%d" % ids[0])
        if _ids(doc["event"]) != ids:
            return None
        return parse(doc, day, game)
    except _BAD_DATA + (HTTPException,):
        return None


def _score(value):
    if not re.fullmatch(r"\d{1,2}:\d{1,2}", value):
        raise ValueError("счёт")
    return tuple(map(int, value.split(":")))


def _name(player):
    # В КХЛ встречается «Дадонов Евгений А.». Фамилию сохраняем в написании лиги.
    name = " ".join(player["name"].replace("\u0301", "").split())
    match = re.fullmatch(r"([А-ЯЁA-Z][А-Яа-яЁёA-Za-z’'-]+) ([А-ЯЁA-Z][А-Яа-яЁёA-Za-z’'-]+)(?: [А-ЯЁ]\.)?", name)
    if not match or len(name) > 100:
        raise ValueError("имя игрока")
    return match[2] + " " + match[1]


def _goals(event, sides, home):
    # В начале гол может прийти без автора и с временной секундой предыдущего
    # события + 1. Такой ответ не годится для замены уже известного протокола.
    rows = sorted(event["goals"], key=lambda g: sum(_score(g["score"])))
    points, goals, pp = [0, 0], [], [0, 0]
    advantages = {}
    last_period = 0
    for row in rows:
        t, p, who = row["time"], row["period"], row["author"]
        side = sides[who["team_id"]]
        shootout = t == 3900 and row.get("status_abbr") == "шб" and p in (None, 5)
        if shootout:
            p = 5
        if (type(t) is not int or type(p) is not int or not 1 <= p <= 5
                or (p <= 3 and not (p - 1) * 1200 < t <= p * 1200)
                or (p == 4 and not 3600 < t <= 3900) or (p == 5 and not shootout)
                or (p >= 4 and points[0] != points[1])
                or (goals and t <= goals[-1]["t"])):
            raise ValueError("время гола")
        points[side] += 1
        if tuple(points) != _score(row["score"]):
            raise ValueError("нарушен порядок счёта")
        assists = [_name(x) for x in row.get("assistants") or []]
        if len(assists) > 2 or len(set(assists)) != len(assists):
            raise ValueError("передачи")
        us, them = points if home else points[::-1]
        goals.append(dict(t=t, who=_name(who), mine=(side == 0) == home, a=assists, us=us, them=them))
        if not row.get("status_abbr"):
            pp = None
        if pp is not None and row.get("status_abbr") == "бол":
            pp[side] += 1
        advantages[p] = pp[:] if pp is not None else None
        last_period = p
    if tuple(points) != _score(event["score"]):
        raise ValueError("расхождение со счётом матча")
    return goals, last_period, advantages


def _penalties(event, sides, home):
    pens = []
    seen = set()
    for row in khl_penalties.violations(event):
        if not isinstance(row, dict):
            continue
        t, minutes = row.get("time"), row.get("penalty_time")
        player = row.get("violator") or {}
        why = " ".join((row.get("penalty_reason") or "").split())
        if (type(t) is not int or not 0 <= t <= 3900 or type(minutes) is not int or not 0 < minutes <= 60
                or player.get("team_id") not in sides or len(why) > 160 or re.search(r"[<>&\x00-\x1f]", why)):
            continue
        try:
            who = _name(player)
        except _BAD_DATA:
            continue
        mine = (sides[player["team_id"]] == 0) == home
        key = (t, mine, who, minutes, why)
        if key not in seen:
            seen.add(key)
            pens.append(dict(t=t, who=who, mine=mine, why=why, min=minutes))
    return sorted(pens, key=lambda p: p["t"])


def _state(event, last_period, lines):
    # В перерыве period=10, после сирены period=-1. «Статистика матча»
    # бывает и в конце третьего периода перед овертаймом.
    scores = event.get("scores") or {}
    high = max([last_period] + [p for p, k in enumerate(_PERIODS, 1) if scores.get(k)])
    if event["game_state_key"] == "finished":
        h, a = _score(event["score"])
        if h == a:
            raise ValueError("ничья после сирены")
        return max(3, high), "finished"
    period = event.get("period")
    if period == 10:
        for line in lines:
            match = re.match(r"(?:Окончание|Статистика) ([1234])(?:-го)? периода", line)
            if match:
                high = max(high, int(match[1]))
            elif line.startswith(("Окончание овертайма", "Статистика овертайма")):
                high = max(high, 4)
        if 1 <= high <= 4:
            return high, _BREAKS[high]
    if type(period) is not int or not 1 <= period <= 5 or period < last_period:
        raise ValueError("период")
    return period, _CODES[period]


def _snapshots(lines, home, through, advantages):
    # Лента упорядочена от новых публикаций к старым. Уточнённые итоги приоритетнее.
    parts, totals = {}, {}
    at = through
    for line in lines:
        # Лига может озаглавить все промежуточные сводки «Статистика матча».
        # За границей периода такая сводка не должна затереть более свежую сумму.
        start = re.match(r"Начало ([234])(?:-го)? периода", line)
        if start:
            at = min(at, int(start[1]) - 1)
        elif line.startswith("Начало овертайма"):
            at = min(at, 3)
        kind = re.match(r"Статистика (матча|овертайма|[1234](?:-го)? периода|после [1234](?:-х)? периодов|за два периода):", line)
        if not kind:
            continue
        row = {}
        for label, key in _FIELDS.items():
            pair = re.search(label + r":\s*(\d{1,3})\s*[-–—]\s*(\d{1,3})", line)
            if pair:
                row[key] = [int(pair[1]), int(pair[2])]
        if "sog" not in row:
            continue
        if kind[1] == "матча":
            totals.setdefault(at, row)
        elif kind[1].startswith(("после", "за")):
            totals.setdefault(2 if kind[1].startswith("за") else int(kind[1].split()[1][0]), row)
        else:
            parts.setdefault(4 if kind[1] == "овертайма" else int(kind[1][0]), row)
    result, prev, pp = {}, {}, [0, 0]
    for p in range(1, through + 1):
        pp = advantages.get(p, pp)
        part = parts.get(p, {})
        row = {k: [a + b for a, b in zip(prev[k], part[k])] for k in prev.keys() & part.keys()} if p > 1 else part.copy()
        row.update(totals.get(p, {}))
        prev = row
        if "sog" in row:
            if pp is not None:
                row["pp"] = pp
            result[str(p)] = {k: v if home else v[::-1] for k, v in row.items()}
    return result


def parse(doc, day, game):
    """Чистая проверка события. Табло в порядке хозяева/гости, пары статистики — мы/они."""
    try:
        event = doc["event"]
        home = game["home"]
        if (event["game_state_key"] not in ("in_progress", "finished")
                or not lineup_khl._matches(event, _clubs(day, game), game["kickoff"])):
            return None
        ids = event["team_a"]["id"], event["team_b"]["id"]
        if ids[0] == ids[1] or not all(type(i) is int and i > 0 for i in ids):
            return None
        sides = {ids[0]: 0, ids[1]: 1}
        goals, last_period, pp = _goals(event, sides, home)
        lines = [r["text"].strip().replace("ё", "е") for r in event.get("text_events") or [] if r.get("text")]
        period, code = _state(event, last_period, lines)
        through = min(4, period if code == "finished" or code in _BREAKS else period - 1)
        snapshots = _snapshots(lines, home, through, pp)
        h, a = _score(event["score"])
        return dict(period=period, code=code, x={4: "ОТ", 5: "Б"}.get(period, ""), h=h, a=a,
                    goals=goals, pens=_penalties(event, sides, home), snapshots=snapshots,
                    stats=snapshots.get(str(min(period, 4))))
    except _BAD_DATA:
        return None
