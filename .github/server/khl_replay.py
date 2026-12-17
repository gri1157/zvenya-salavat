"""Только бесплатный плеер КХЛ. Сервер не получает видео и не отдаёт ссылки на потоки."""
import html
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from functools import lru_cache
from http.client import HTTPException
from pathlib import Path

SAL = "Салават Юлаев"
MOBILE = "https://khl.api.webcaster.pro/api/khl_mobile/"
ALIASES = {"Торпедо": "Торпедо НН", "Драконы": "Шанхай Дрэгонс", "ХК Сочи": "Сочи"}
# Собственная блокировка. Загрузка с КХЛ не препятствует обработке запроса /live или рассылкам.
_guard = threading.Lock()
_workers = threading.BoundedSemaphore(3)
_loading = {}
_cache = {}


def _get(path):
    with urllib.request.urlopen(MOBILE + path, timeout=6) as response:
        return json.loads(response.read(2 * 1024 * 1024))


@lru_cache(maxsize=1)
def _league(path, mtime):
    with path.open(encoding="utf-8") as file:
        rows = json.load(file)["g"]
    return {g["d"]: g for g in rows.values() if SAL in (g["h"], g["a"]) and g.get("gl")}


def _source(api, day):
    """Идентификатор матча, стороны и неизменяемый снимок подтверждённых голов для ключа кэша."""
    live = api.LIVE.copy()
    current = live.get("on") and live.get("d") == day
    path = Path(api.PAGE).parent / ".github" / "data" / "league-games.json"
    game = _league(path, path.stat().st_mtime_ns).get(day) if path.is_file() else None
    goals = []
    if current and (not live.get("fin") or not game):
        home = live["home"]
        clubs = (SAL, live["o"]) if home else (live["o"], SAL)
        if type(home) is not bool or live.get("score_only") or live.get("cancelled"):
            return None
        for g in live.get("goals", ()):
            if (type(g.get("mine")) is bool and g.get("who") and 0 <= g["t"] < 3900
                    and g["us"] <= live["us"] and g["them"] <= live["them"]):
                goals.append((g["us"], g["them"], g["t"], g["mine"], g["who"]))
        return (game["id"] if game else None, clubs, tuple(goals)) if goals else None
    if not game:
        return None
    home = game["h"] == SAL
    score = [0, 0]
    for s, side, name, *_ in game["gl"]:
        if 0 <= s < 3900 and side in (0, 1):
            mine = (side == 0) == home
            score[0 if mine else 1] += 1
            if name:
                goals.append((*score, s, mine, name))
    return game["id"], (game["h"], game["a"]), tuple(goals)


def _matches(event, start, game_id, clubs):
    teams = event["team_a"], event["team_b"]
    return (start <= event["start_at"] / 1000 < start + 86400
            and (not game_id or event["khl_id"] == game_id)
            and teams[clubs.index(SAL)]["khl_id"] == 38
            and all(ALIASES.get(t["name"], t["name"]) == ALIASES.get(n, n) for t, n in zip(teams, clubs)))


def _embed(q, game_id):
    """Используем только src официального встраивания, без скриптов и передачи адреса Mini App."""
    if not q or q.get("free") is not True or str(q.get("match_id")) != str(game_id):
        return None
    number = q.get("id")
    if type(number) is not int or number < 1:
        return None
    m = re.search(r'\bsrc="([^"]+)"', q.get("iframe_code") or "")
    if not m:
        return None
    src = html.unescape(m[1])
    link = q.get("iframe_url") or ""
    path = r"(?:https:)?//api-video\.khl\.ru/iframe/feed/start/free_[\w-]+/q%d/[\w-]+/[0-9]+" % number
    if (not re.fullmatch(path + r"\?[\w&%=.-]+", src, re.ASCII)
            or src.split("?")[0] != link.split("?")[0]):
        return None
    return "https:" + src if src.startswith("//") else src


def _fetch(day, source):
    game_id, clubs, goals = source
    start = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
    query = urllib.parse.urlencode({"q[start_at_gt_time_from_unixtime]": start,
                                    "q[start_at_lt_time_from_unixtime]": start + 86400,
                                    "order_direction": "asc"})
    schedule = _get("events_v2.json?" + query)
    matches = [row["event"] for row in schedule if _matches(row["event"], start, game_id, clubs)]
    if len(matches) != 1 or type(matches[0]["id"]) is not int:
        return []
    ref = matches[0]
    event = _get("event_v2.json?id=%d" % ref["id"])["event"]
    if event["id"] != ref["id"] or not _matches(event, start, ref["khl_id"], clubs):
        return []
    home = clubs[0] == SAL
    result = []
    for us, them, t, mine, name in goals:
        score = "%d:%d" % ((us, them) if home else (them, us))
        rows = [r for r in event["goals"] if r.get("score") == score]
        if len(rows) != 1:
            continue
        g = rows[0]
        author = g.get("author") or {}
        team = event["team_a" if mine == home else "team_b"]
        if (g.get("time") != t or g.get("period") not in (1, 2, 3, 4)
                or author.get("team_id") != team["id"]):
            continue
        who = author.get("name") or ""
        if not who.strip() or len(who) > 100 or re.search(r"[<>&\x00-\x1f]", who):
            continue
        if who.lower().replace("ё", "е").split()[0] not in name.lower().replace("ё", "е").split():
            continue
        q = g.get("quote")
        src = _embed(q, ref["khl_id"])
        if src:
            result.append(dict(us=us, them=them, t=t, mine=mine, who=who, quote=q["id"], src=src))
    return result


def items(api, day):
    """Неподтверждённая привязка, ошибка или ожидание источника не перекрывают MP4 владельца."""
    try:
        if date.fromisoformat(day).isoformat() != day:
            return []
        source = _source(api, day)
        if not source:
            return []
        key = (day, source)
        with _guard:
            until, cached = _cache.get(key, (0, []))
            if time.monotonic() < until:
                return cached
            pending = _loading.get(key)
            if not pending:
                if not _workers.acquire(False):
                    return []
                _loading[key] = threading.Event()
        if pending:
            # Другой запрос уже читает тот же матч. Не нагружаем КХЛ по числу зрителей.
            if not pending.wait(12) or _source(api, day) != source:
                return []
            with _guard:
                return _cache.get(key, (0, []))[1]
        rows = []
        try:
            found = _fetch(day, source)
            # За время ответа могли отменить гол или исправить фамилию.
            if _source(api, day) == source:
                rows = found
            return rows
        finally:
            with _guard:
                _workers.release()
                if len(_cache) >= 64:
                    _cache.pop(next(iter(_cache)))
                _cache[key] = (time.monotonic() + (20 if rows else 8), rows)
                _loading.pop(key).set()
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError, OverflowError, HTTPException):
        return []
