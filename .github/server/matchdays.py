"""Общедоступное расписание. Только уже собранные данные, без сети и запуска рассылок."""
import hashlib
import json
import re
import threading
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import day_scores

LEAGUES = ("khl", "vhl", "mhl")
CLUBS = ("Салават Юлаев", "Торос", "Толпар")
ALIASES = {"Торпедо НН": "Торпедо", "Шанхай Дрэгонс": "Драконы", "Сочи": "ХК Сочи",
           "Динамо Минск": "Динамо Мн", "Динамо Москва": "Динамо М"}
PROTOCOLS = Path(__file__).resolve().parents[1] / "data" / "league-games.json"
UFA = timezone(timedelta(hours=5))
MSK = timezone(timedelta(hours=3))
_lock = threading.Lock()
_cache = {}
MAX_VIEWS = 8


def _club(name):
    return ALIASES.get(name, name)


def _pair(v):
    return isinstance(v, list) and len(v) == 2 and all(type(n) is int and 0 <= n < 1000 for n in v)


def result(game, day, home, away):
    """Результат хозяева/гости, тип окончания, периоды, броски, авторы, флаг прямого эфира."""
    if not isinstance(game, dict) or game.get("d") != day or not _pair(game.get("s")) or game["s"][0] == game["s"][1]:
        return None
    if [_club(game.get(k)) for k in ("h", "a")] != [_club(home), _club(away)]:
        return None
    extra = game.get("x") or ""
    per = (game.get("per") or [])[:4 if extra else 3]
    if not all(_pair(p) for p in per):
        per = []
    shots = game.get("sh") if _pair(game.get("sh")) else []
    goals = []
    for row in game.get("gl") or []:
        if not isinstance(row, list) or len(row) != 5:
            continue
        sec, side, scorer, assists, strength = row
        if (type(sec) is int and 0 <= sec <= 3900 and side in (0, 1) and isinstance(scorer, str)
                and isinstance(assists, list) and all(isinstance(n, str) for n in assists)):
            goals.append([sec, int(side), scorer, assists, strength])
    # Не приписываем промежуточный счёт неполной ленте авторов.
    counts = [sum(g[1] == side for g in goals) for side in (0, 1)]
    if extra == "Б":
        counts[int(game["s"][1] > game["s"][0])] += 1
    if counts != game["s"]:
        goals = []
    return [game["s"], extra, per, shots, goals, False]


def _fixture(raw, league, games, updates, feed, now):
    if not isinstance(raw, list) or len(raw) < 6:
        return
    day, clock, home, away, city, gid = raw[:6]
    if not all(isinstance(v, str) for v in raw[:5]) or not home or not away or home == away:
        return
    result_row = feed.get(day_scores.key(LEAGUES[league], raw))
    if result_row and result_row[4] and not 0 <= now-result_row[4] <= day_scores.FRESH:
        result_row = None
    if result_row and result_row[0]:
        clock = result_row[0]
    try:
        dt = datetime.strptime(day, "%Y-%m-%d")
        if clock and re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d", clock):
            hour, minute = map(int, clock.split(":"))
            dt = dt.replace(hour=hour, minute=minute, tzinfo=MSK).astimezone(UFA)
            clock = dt.strftime("%H:%M")
        else:
            clock = ""
    except ValueError:
        return
    score = result(games.get(str(gid)), day, home, away) if league == 0 else None
    protocol = score is not None
    break_stage = None
    club = CLUBS[league]
    if club in (home, away):
        # Только та же игра и сторона площадки. Завершённый протокол приоритетнее табло.
        first = home == club
        extra = updates.get((day, first, _club(away if first else home)), {})
        kickoff = extra.get("kickoff")
        if type(kickoff) in (int, float) and abs(kickoff - dt.replace(tzinfo=dt.tzinfo or MSK).timestamp()) < 86400:
            moment = datetime.fromtimestamp(kickoff, UFA)
            if moment.astimezone(MSK).date().isoformat() == day:
                dt, clock = moment, moment.strftime("%H:%M")
        pair = [extra.get("us"), extra.get("them")]
        if not score and _pair(pair) and not extra.get("cancelled"):
            live = bool(extra.get("on") and not extra.get("fin"))
            ts = extra.get("ts")
            recent = not ts or (type(ts) in (int, float) and -5 <= now-ts <= day_scores.FRESH)
            if extra.get("fin") or (live and recent and (extra.get("period") or extra.get("goals"))):
                orient = lambda v: (v if first else v[::-1]) if _pair(v) else []
                per = extra.get("per")
                part = per if isinstance(per, dict) else {}
                periods = [orient(p["sc"]) for p in part.get("ps", []) if isinstance(p, dict) and _pair(p.get("sc"))]
                shots = orient((part.get("now") or {}).get("sog"))
                if live and ts and extra.get("intermission") and extra.get("period") in (1, 2, 3, 4):
                    break_stage = "ОТ" if extra["period"] == 4 else str(extra["period"])
                score = [orient(pair), "П" if break_stage else extra.get("x") or "", periods[:4], shots, [], live]
    if result_row and not protocol:
        _, totals, kind, periods, stamp = result_row
        # Финал сохраняется при потере эфира. Статистику переносим только при том же счёте.
        if not score or score[5] or not stamp:
            same = score if score and score[0] == totals else None
            # Табло на время возвращает закончившийся период. Новый период и финал важнее паузы.
            if stamp and same and break_stage and kind in ("", break_stage):
                kind = "П"
            score = [totals, kind or (same[1] if same and not break_stage else ""), periods or (same[2] if same else []),
                     same[3] if same else [], same[4] if same else [], bool(stamp)]
    return dt.date().isoformat(), [clock, home, away, city, score]


def build(season, games, clubs, feed=None, now=None):
    days = {}
    if now is None:
        now = time.time()
    feed = feed or {}
    for lg, key in enumerate(LEAGUES):
        updates = {}
        for x in clubs[lg]:
            if not isinstance(x, dict) or not x.get("d") or not x.get("o") or "home" not in x:
                continue
            k = (x["d"], bool(x["home"]), _club(x["o"]))
            if x.get("fin") or (x.get("on") and not updates.get(k, {}).get("fin") and (x.get("period") or x.get("goals"))):
                updates.setdefault(k, {}).update(x)
            elif x.get("kickoff") and not updates.get(k, {}).get("kickoff"):
                updates.setdefault(k, {})["kickoff"] = x["kickoff"]
        for raw in season.get(key) or []:
            row = _fixture(raw, lg, games, updates, feed, now)
            if row:
                d, match = row
                days.setdefault(d, [[], [], []])[lg].append(match)
    for leagues in days.values():
        for fixtures in leagues:
            fixtures.sort(key=lambda m: m[0] or "99:99")
    return days


def _snapshot(api):
    """Под _lock. Общий снимок для карточек, полного календаря и отдельных дней."""
    cal = api.season()
    feed = day_scores.board.rows
    try:
        stamp = PROTOCOLS.stat().st_mtime_ns
    except OSError:
        stamp = None
    now = time.monotonic()
    farm = ("toros", "tolpar")
    live = [dict(api.LIVE), *(dict(api.TL.get(k) or {}) for k in farm)]
    schedules = [api._t_games.get(k, ([], [])) for k in farm]
    # Протокол может изменить период или броски при прежнем счёте.
    state = [(tuple(row.get(k) for k in ("d", "o", "home", "on", "fin", "period", "intermission",
                                        "us", "them", "x", "ts", "kickoff", "cancelled")),
              bool(row.get("goals")), repr(row.get("per"))) for row in live]
    if (_cache.get("season") is cal and _cache.get("stamp") == stamp and _cache.get("state") == state
            and _cache.get("schedules") == schedules and _cache.get("feed") is feed and now < _cache["until"]):
        return _cache
    try:
        games = json.loads(PROTOCOLS.read_text(encoding="utf-8")).get("g", {})
    except (ValueError, OSError, AttributeError):
        games = {}
    clubs = [[live[0]]]
    for (upcoming, completed), active in zip(schedules, live[1:]):
        clubs.append([*upcoming, *(dict(row, fin=True) for row in completed), active])
    days = build(cal, games, clubs, feed)
    _cache.clear()
    if not days:
        return {"data": {"days": {}}}
    _cache.update(season=cal, stamp=stamp, feed=feed, state=state, schedules=schedules, until=now+12, data={"days": days},
                  counts={d: list(map(len, leagues)) for d, leagues in days.items()}, views=OrderedDict())
    return _cache


def public(api):
    with _lock:
        return _snapshot(api)["data"]


def encoded(api, day=None):
    """Готовые байты и слабая метка для GET. Запись в сокет только после выхода из блокировки."""
    with _lock:
        snapshot = _snapshot(api)
        data = snapshot["data"]
        days = data["days"]
        if not days:
            return None
        views = snapshot["views"]
        if day in views:
            views.move_to_end(day)
            return views[day]
        if day is not None:
            data = {"days": {day: days.get(day, [[], [], []])}, "counts": snapshot["counts"]}
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        tag = 'W/"' + hashlib.sha256(body).hexdigest() + '"'
        if len(views) >= MAX_VIEWS:
            views.popitem(last=False)
        views[day] = (body, tag)
        return views[day]
