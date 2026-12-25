"""Заявка на конкретный матч КХЛ. Webcaster даёт игроков и стартующих,
раздел «Пятёрки» официального онлайна — группы, но не позиции внутри троек.
"""
import json
import re
import urllib.parse
import urllib.request
from collections import Counter, namedtuple
from datetime import datetime, timedelta, timezone
from http.client import HTTPException

import day_scores as ds


_MOBILE = "https://khl.api.webcaster.pro/api/khl_mobile/"
_KHL = "https://www.khl.ru"
_SAL = "Салават Юлаев"
_ALIAS = {"Торпедо": "Торпедо НН", "Драконы": "Шанхай Дрэгонс", "ХК Сочи": "Сочи"}
_MSK = timezone(timedelta(hours=3))
_MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
_ROLES = {"goaltender": "g", "forward": "f", "defensemen": "d",
          "Вратарь": "g", "Защитник": "d", "Нападающий": "f"}
_ERRORS = (OSError, HTTPException, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError)
_Player = namedtuple("_Player", "id number name role")


def _get(url):
    if url.startswith(_MOBILE + "event_v2.json?id="):
        return ds.fetch(url, timeout=4, limit=4 * 1024 * 1024, urgent=True)
    with urllib.request.urlopen(url, timeout=4) as response:
        return response.read(4 * 1024 * 1024).decode("utf-8")


def _club(name):
    return _ALIAS.get(name, name)


def _player(pid, number, name, role):
    # В КХЛ «Комаров Александр С.», в приложении «Александр Комаров».
    name = " ".join(name.replace("\u0301", "").split())
    m = re.fullmatch(r"([А-ЯЁ][А-Яа-яЁё’'-]+) ([А-ЯЁ][А-Яа-яЁё’'-]+)(?: [А-ЯЁ]\.)?(?: \([КА]\))?", name)
    if not m or type(pid) is not int or pid <= 0 or type(number) is not int or not 1 <= number <= 99:
        raise ValueError("игрок КХЛ")
    return _Player(pid, number, m[2] + " " + m[1], _ROLES[role])


def _complete(players):
    roles = Counter(p.role for p in players)
    n = len(players)
    return (20 <= n <= 22 and roles["g"] == 2 and 6 <= roles["d"] <= 8 and roles["f"] >= 12
            and len({p.id for p in players}) == len({p.number for p in players}) == n
            and len({p.name.casefold().replace("ё", "е") for p in players}) == n)


def _matches(event, clubs, kickoff):
    teams = event["team_a"], event["team_b"]
    return (event["start_at"] == kickoff * 1000
            and tuple(_club(t["name"]) for t in teams) == clubs
            and all((t["khl_id"] == 38) == (name == _SAL) for name, t in zip(clubs, teams))
            and event.get("game_state_key") not in ("cancelled", "canceled", "postponed"))


def recent(clubs, kickoff):
    day = datetime.fromtimestamp(kickoff, _MSK).date().isoformat()
    events = ds.board.recent("khl", day)
    try:
        matches = [e for e in events if _matches(e, clubs, kickoff)]
        if len(matches) == 1 and all(type(matches[0][k]) is int and matches[0][k] > 0
                                     for k in ("id", "khl_id", "outer_stage_id")):
            return matches[0]
    except _ERRORS:
        pass
    return None


def _schedule(day, clubs, kickoff):
    ref = recent(clubs, kickoff)
    if ref:
        return ref["outer_stage_id"], ref["khl_id"], ref["id"]
    start = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
    query = urllib.parse.urlencode({"q[start_at_gt_time_from_unixtime]": start,
                                    "q[start_at_lt_time_from_unixtime]": start + 86400,
                                    "order_direction": "asc"})
    rows = json.loads(_get(_MOBILE + "events_v2.json?" + query))
    if not rows:
        return _calendar(day, clubs)
    matches = [r["event"] for r in rows if _matches(r["event"], clubs, kickoff)]
    if len(matches) != 1:
        return None
    ref = matches[0]
    ids = ref["outer_stage_id"], ref["khl_id"], ref["id"]
    if all(type(i) is int and i > 0 for i in ids):
        return ids


def _calendar(day, clubs):
    """Если Webcaster недоступен, найти ссылку в текущем календаре КХЛ.
    Год и время проверяются повторно на самой странице матча.
    """
    page = _get(_KHL + "/calendar/")
    found = []
    for group in re.split(r'class="calendar__date"\s+data-date="', page)[1:]:
        if not group.startswith(day[5:] + '"'):
            continue
        for card in re.findall(r'<li class="calendar__card match-card">(.*?)</li>', group, re.S):
            teams = re.findall(r'class="match-card__name">([^<]+)', card)
            link = re.search(r'/game/(\d+)/(\d+)/', card)
            if link and tuple(_club(t.strip()) for t in teams) == clubs:
                found.append((int(link[1]), int(link[2]), None))
    return found[0] if len(found) == 1 else None


def _mobile(ids, clubs, kickoff):
    event = json.loads(_get(_MOBILE + "event_v2.json?id=%d" % ids[2]))["event"]
    if not _matches(event, clubs, kickoff) or (event["outer_stage_id"], event["khl_id"], event["id"]) != ids:
        return [], []
    team = event["team_a" if clubs[0] == _SAL else "team_b"]

    def players(key):
        return [_player(p["khl_id"], p["shirt_number"], p["name"], p["role_key"]) for p in team[key]]

    roster = players("players")
    if not _complete(roster):
        return [], []
    try:
        first = players("start_fives")
        if (len(set(first)) == 6 and set(first).issubset(roster)
                and Counter(p.role for p in first) == {"g": 1, "d": 2, "f": 3}):
            return roster, [p.name for p in first]
    except _ERRORS:
        pass
    return roster, []


def _units(section, roster, side):
    # Номер строки определяется заголовком КХЛ. На сайте игроки внутри
    # каждой группы отсортированы по номеру на майке, а не по позиции.
    headers = re.findall(r'class="match-center__teams-after-title">\s*([^<]+)</h4>\s*'
                         r'<article class="match-center__teams-after">(.*?)</article>', section, re.S)
    if len(headers) != 4:
        return None
    players = {p.id: p for p in roster}
    units = {"g": [], "f": [], "d": []}
    used = set()
    marker = 'class="match-center__teams-after-content-%s-item"' % side
    for expected, (title, body) in zip(("первые", "вторые", "третьи", "четвертые"), headers):
        if title.lower().replace("ё", "е").split() != [expected, "пятерки"]:
            return None
        line = {"f": [], "d": []}
        for part in body.split(marker)[1:]:
            fields, role = part.split('-item-info-role">', 1)
            link = re.search(r'/players/(\d+)/"[^>]*>([^<]+)</a>', fields)
            number = int(re.search(r'-item-info-number-value">(\d+)<', fields)[1])
            player = _player(int(link[1]), number, link[2], role.split("<", 1)[0].strip())
            if player.id in used or players.get(player.id) != player:
                return None
            used.add(player.id)
            if player.role == "g":
                units["g"].append(player.name)
            else:
                line[player.role].append(player.name)
        if len(line["f"]) != 3 or len(line["d"]) not in (1, 2):
            return None
        for role in line:
            units[role].append(line[role])
    if len(units["g"]) != 1 or any(p.role != "g" and p.id not in used for p in roster):
        return None
    units["g"].extend(p.name for p in roster if p.role == "g" and p.id not in used)
    return units


def _text(ids, clubs, when):
    # /teams/ до матча перечисляет весь клуб, а не заявленных хоккеистов.
    stage, mid, _ = ids
    page = _get(_KHL + "/game/%d/%d/text/" % (stage, mid))
    date_ru = "%02d %s %d" % (when.day, _MONTHS[when.month - 1], when.year)
    labels = re.findall(r'class="poster__title">\s*([^<]+?)\s*</p>', page)
    section = page.split('data-content="roster"', 1)[1]
    protocol = "/pdf/%d/%d/game-%d-start-ru.pdf" % (stage, mid, mid)
    if labels[:2] != [date_ru, when.strftime("%H:%M")] or protocol not in section:
        return [], None
    columns = section.split('class="match-center__teams-column"')[1:]
    names = [re.search(r'class="match-center__teams-club-name">([^<]+)', c)[1].strip() for c in columns]
    if tuple(map(_club, names)) != clubs:
        return [], None
    roster = []
    for row in re.findall(r'<article class="match-center__teams-player">(.*?)</article>', columns[clubs.index(_SAL)], re.S):
        player = re.search(r'/players/(\d+)/"[^>]*>([^<]+)</a>', row)
        role = re.search(r'class="match-center__teams-player-position">([^|]+)\|\s*№(\d+)', row)
        roster.append(_player(int(player[1]), int(role[2]), player[2], role[1].strip()))
    if not _complete(roster):
        return [], None
    try:
        return roster, _units(section, roster, "left" if clubs[0] == _SAL else "right")
    except _ERRORS:
        return roster, None


def read(api, day, game):
    """Заявка КХЛ и необязательные стартовая шестёрка и группы игроков."""
    try:
        kickoff, home, opp = game["kickoff"], game["home"], _club(game["o"])
        when = datetime.fromtimestamp(kickoff, _MSK)
        if (when.date().isoformat() != day or type(home) is not bool or not opp or opp == _SAL):
            return None
        clubs = (_SAL, opp) if home else (opp, _SAL)
        try:
            ids = _schedule(day, clubs, kickoff)
        except _ERRORS:
            ids = _calendar(day, clubs)
        if not ids:
            return None
        roster, starters = [], []
        if ids[2]:
            try:
                roster, starters = _mobile(ids, clubs, kickoff)
            except _ERRORS:
                pass
        try:
            listed, units = _text(ids, clubs, when)
        except _ERRORS:
            listed, units = [], None
        roster = roster or listed
        if not roster:
            return None
        out = {"src": "khl", "roster": [p.name for p in roster], "starters": starters}
        if units and set(listed) == set(roster):
            out["units"] = units
        return out
    except _ERRORS:
        return None
