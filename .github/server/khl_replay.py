"""Только бесплатный плеер КХЛ. Сервер не получает видео и не отдаёт ссылки на потоки."""
import html
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from collections import namedtuple
from datetime import date, datetime, timezone
from functools import lru_cache
from http.client import HTTPException
from pathlib import Path

import day_scores as ds

SAL = "Салават Юлаев"
MOBILE = "https://khl.api.webcaster.pro/api/khl_mobile/"
ALIASES = {"Торпедо": "Торпедо НН", "Драконы": "Шанхай Дрэгонс", "ХК Сочи": "Сочи"}
# Собственная блокировка. Загрузка с КХЛ не препятствует обработке запроса /live или рассылкам.
_guard = threading.Lock()
_workers = threading.BoundedSemaphore(3)
_loading = {}
_cache = {}
_Snapshot = namedtuple("_Snapshot", "source rows refresh expires")
_ERRORS = (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError, OverflowError, HTTPException)


def _author(official, local):
    """У КХЛ фамилия идёт первой. Разрешаем только известные варианты написания."""
    def words(value):
        return ["маджо" if w == "маджио" else w for w in value.lower().replace("ё", "е").split()]
    surname = words(official)
    return bool(surname and surname[0] in words(local))


def _get(path):
    if path.startswith("event_v2.json?id="):
        return json.loads(ds.fetch(MOBILE + path, timeout=6, limit=2 * 1024 * 1024))
    with urllib.request.urlopen(MOBILE + path, timeout=6) as response:
        return json.loads(response.read(2 * 1024 * 1024))


@lru_cache(maxsize=1)
def _league(content):
    # Два обновления подряд могут совпасть по времени и размеру, в том числе при правке автора.
    # Один снимок небольшого архива служит и ключом, и исходником для разбора.
    rows = json.loads(content)["g"]
    return {g["d"]: g for g in rows.values() if SAL in (g["h"], g["a"]) and g.get("gl")}


def _source(api, day):
    """Идентификатор матча, стороны и неизменяемый снимок подтверждённых голов для ключа кэша."""
    live = api.LIVE.copy()
    current = live.get("on") and live.get("d") == day
    if current and live.get("cancelled"):
        return None
    path = Path(api.PAGE).parent / ".github" / "data" / "league-games.json"
    game = _league(path.read_bytes()).get(day) if path.is_file() else None
    goals = []
    if current and (not live.get("fin") or not game):
        home = live["home"]
        clubs = (SAL, live["o"]) if home else (live["o"], SAL)
        if type(home) is not bool:
            return None
        # Резервное табло сохраняет уже подтверждённые голы. Не строим новых из счёта.
        for g in live.get("goals", ()):
            if (type(g.get("mine")) is bool and g.get("who") and 0 < g["t"] < 3900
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
    matches = []
    if game_id:
        try:
            matches = [e for e in ds.board.recent("khl", day) if _matches(e, start, game_id, clubs)]
        except _ERRORS:
            pass
    if len(matches) != 1 or type(matches[0].get("id")) is not int:
        schedule = _get("events_v2.json?" + query)
        if not schedule:
            raise OSError("Пустой календарь КХЛ")
        matches = [row["event"] for row in schedule if _matches(row["event"], start, game_id, clubs)]
    if len(matches) != 1 or type(matches[0]["id"]) is not int:
        return []
    ref = matches[0]
    event = _get("event_v2.json?id=%d" % ref["id"])["event"]
    if (event["id"] != ref["id"] or not _matches(event, start, ref["khl_id"], clubs)
            or event.get("game_state_key") in ("cancelled", "canceled", "postponed")):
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
        if not _author(who, name):
            continue
        q = g.get("quote")
        src = _embed(q, ref["khl_id"])
        if src:
            item = dict(us=us, them=them, t=t, mine=mine, who=who, quote=q["id"], src=src)
            # Номер повтора может сохраниться при перемонтаже. Не отдаём адреса потоков.
            begin, end = q.get("start_ts"), q.get("finish_ts")
            if type(begin) is int and type(end) is int and 0 < begin < end:
                item["edit"] = [begin, end]
            number = author.get("shirt_number")
            if type(number) is int and 0 < number <= 99:
                item["number"] = number
            result.append(item)
    return result


def _visible(snapshot, source):
    """При изменении протокола оставляем только те повторы, которые ещё относятся к этим голам."""
    if not snapshot or not source or snapshot.expires <= time.monotonic():
        return []
    if snapshot.source == source:
        return snapshot.rows
    game_id, clubs, goals = source
    prior_id, prior_clubs, _ = snapshot.source
    if prior_clubs != clubs or (game_id and prior_id and game_id != prior_id):
        return []
    return [r for r in snapshot.rows
            if any((r["us"], r["them"], r["t"], r["mine"]) == goal[:4] and _author(r["who"], goal[4])
                   for goal in goals)]


def items(api, day):
    """Неподтверждённая привязка, ошибка или ожидание источника не перекрывают MP4 владельца."""
    try:
        if date.fromisoformat(day).isoformat() != day:
            return []
        source = _source(api, day)
        with _guard:
            if not source:
                _cache.pop(day, None)
                return []
            prior = _cache.get(day)
            if prior and prior.source == source and time.monotonic() < prior.refresh:
                return _visible(prior, source)
            pending = _loading.get(day)
            if not pending:
                if not _workers.acquire(False):
                    return _visible(prior, source)
                _loading[day] = threading.Event()
        if pending:
            # Другой запрос уже читает тот же матч. Не нагружаем КХЛ по числу зрителей.
            cached = _visible(prior, source)
            if cached:
                return cached
            pending.wait(12)
            current = _source(api, day)
            with _guard:
                return _visible(_cache.get(day), current)
        snapshot = None
        try:
            try:
                found = _fetch(day, source)
                now = time.monotonic()
                result = _Snapshot(source, found, now + (20 if found else 8), now + 180)
            except _ERRORS:
                # Сбой сети не равен отзыву ролика. Срок жизни старого адреса не продлеваем.
                now = time.monotonic()
                result = _Snapshot(source, _visible(prior, source), now + 8, prior.expires if prior else now)
            current = _source(api, day)
            rows = _visible(result, current)
            if current:
                # Во время запроса мог прийти следующий гол. Новый запрос по нему нужен сразу.
                snapshot = _Snapshot(current, rows, result.refresh if current == source else 0, result.expires)
            return rows
        finally:
            with _guard:
                _workers.release()
                _cache.pop(day, None)
                if snapshot and len(_cache) >= 64:
                    _cache.pop(next(iter(_cache)))
                if snapshot:
                    _cache[day] = snapshot
                _loading.pop(day).set()
    except _ERRORS:
        return []


def with_motion(api, day, rows):
    """Only augment matching edits, without changing the shared Lite cache."""
    if not rows:
        return rows
    try:
        path = Path(api.PAGE).parent / ".github" / "data" / "league-games.json"
        game = _league(path.read_bytes())[day]
        result = []
        for row in rows:
            score = (row["us"], row["them"])
            if game["a"] == SAL:
                score = score[::-1]
            found = [item["clip"] for item in game.get("ice", []) if item and item.get("clip")
                     and item["clock"] == row["t"] and item["score"] == "%d:%d" % score
                     and item["mine"] == row["mine"] and item["number"] == row.get("number")]
            if len(found) == 1:
                clip = found[0]
                if (clip["quote"] == row["quote"] and [clip["start"], clip["end"]] == row.get("edit")
                        and clip.get("motion") and clip.get("at")):
                    row = dict(row, motion=clip["motion"], at=clip["at"])
            result.append(row)
        return result
    except _ERRORS:
        return rows
