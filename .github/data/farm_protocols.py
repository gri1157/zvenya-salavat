"""Сверка сезонной таблицы с личными протоколами ВХЛ и МХЛ. Только при сборе, без Telegram."""
import html
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from datetime import datetime
from http.client import HTTPException
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER))
import day_mobile
import day_scores as ds


def name(text):
    return day_mobile._person({"name": re.sub(r"\s*\([АКAK]\)$", "", text.strip())}).lower().replace("ё", "е")


def vhl(page, row):
    """Зачёт участия по столбцу И. Само включение в заявку не даёт матча."""
    date = datetime.fromisoformat(row[0])
    teams = re.findall(r'<strong class="match-card__team-name">([^<]+)</strong>', page)
    number = re.search(r'class="match-card__number">№(\d+)<', page)
    when = re.search(r'class="match-card__date"[^>]*>\s*(\d+) (\w+) (\d{4})', page)
    if (teams != row[2:4] or not number or int(number[1]) != row[5] or not when
            or (int(when[1]), when[2][:3].lower(), int(when[3])) != (date.day, ds.MONTHS[date.month-1][:3], date.year)):
        raise ValueError("ВХЛ: другая игра")
    page = page.partition("Статистика игроков")[2]
    parts = re.split(r'<h4 class="table-wrap__team-name">([^<]+)</h4>', page)
    team, = [block for title, block in zip(parts[1::2], parts[2::2]) if title == "Торос"]
    players = {}
    for table in re.findall(r'<table\b.*?</table>', team, re.S):
        head = [re.sub('<[^>]*>', '', h).strip() for h in re.findall(r'<th\b[^>]*>(.*?)</th>', table, re.S)]
        if head[1:3] != ["Игрок", "И"]:
            continue
        goalie = head[3:6] == ["В", "П", "ИБ"]
        if not goalie and head[3:6] != ["Ш", "А", "О"]:
            raise ValueError("ВХЛ: изменились столбцы")
        for tr in re.findall(r'<tr\b[^>]*>(.*?)</tr>', table, re.S):
            cells = [' '.join(html.unescape(re.sub('<[^>]*>', '', c)).split())
                     for c in re.findall(r'<td\b[^>]*>(.*?)</td>', tr, re.S)]
            if not cells or not cells[0].isdigit() or cells[2] != "1":
                continue
            player = name(cells[1])
            g, a = (None, None) if goalie else (int(cells[3]), int(cells[4]))
            if player in players or (not goalie and g + a != int(cells[5])):
                raise ValueError("ВХЛ: повтор имени или неверная сумма очков")
            toi = cells[head.index("ВП" if goalie else "ВП/И")]
            if toi != "-" and not re.fullmatch(r"\d{1,3}:[0-5]\d", toi):
                raise ValueError("ВХЛ: неверное время на льду")
            players[player] = [g, a, toi]
    return players


def mhl(event):
    """В МХЛ время на льду отличает запасного. Передачи есть только в событиях гола."""
    if event["game_state_key"] != "finished":
        raise ValueError("МХЛ: матч не окончен")
    team, = [event[t] for t in ("team_a", "team_b") if event[t]["name"] == "Толпар"]
    players = {}
    for p in team["players"]:
        secs = round(60 * next(x["val"] for x in p["match_stats"] if x["id"] == "toi"))
        if secs <= 0:
            continue
        player = name(p["name"])
        if player in players:
            raise ValueError("МХЛ: повтор имени")
        points = [None, None] if p["role_key"] == "goaltender" else [0, 0]
        players[player] = points + ["%d:%02d" % divmod(secs, 60)]
    for goal in event["goals"] or []:
        if goal["period"] == 5 or goal.get("status_abbr") == "шб" or goal["author"]["team_id"] != team["id"]:
            continue
        for i, p in enumerate([goal["author"]] + (goal.get("assistants") or [])):
            stats = players[name(p["name"])]
            if stats[0] is not None:
                stats[min(i, 1)] += 1
    return players


def totals(games):
    # Одна запись на игрока. Последняя личная игра может отличаться от последней игры клуба.
    result = {}
    for day, opp, players in sorted(games, key=lambda game: game[0]):
        if not players:
            raise ValueError("пустой протокол " + day)
        for player, (g, a, toi) in players.items():
            gp, goals, assists = result.get(player, [0, 0, 0])[:3]
            if gp and day == result[player][3]:
                raise ValueError("повтор игры " + day)
            result[player] = [gp + 1, None if g is None else goals + g, None if a is None else assists + a,
                              day, opp, g, a, toi]
    return result


def participants(event):
    """КХЛ фиксирует обоих вратарей, в том числе вышедшего на замену."""
    if event["game_state_key"] != "finished":
        raise ValueError("КХЛ: матч не окончен")
    team, = [event[t] for t in ("team_a", "team_b") if event[t]["name"] == "Салават Юлаев"]
    people = set()
    for p in team["players"]:
        minutes, = [x["val"] for x in p["match_stats"] if x["id"] == "toi"]
        if minutes == 0:
            continue
        player = name(p["name"])
        if not player or player in people or not 0 < minutes <= 180:
            raise ValueError("КХЛ: неоднозначное участие игрока")
        people.add(player)
    if not people:
        raise ValueError("КХЛ: пустой протокол")
    return people


def batches(calendar, rows):
    """В первой странице Webcaster бывает только 16 игр, включая другие клубы."""
    counts = Counter(row[0] for row in calendar)
    group = []
    for row in sorted(rows):
        if group and sum(n for d, n in counts.items() if group[0][0] <= d <= row[0]) > 15:
            yield group
            group = []
        group.append(row)
    if group:
        yield group


def collect(club, today, get):
    league, title = {"sal": ("khl", "Салават Юлаев"), "toros": ("vhl", "Торос"),
                     "tolpar": ("mhl", "Толпар")}[club]
    calendar = json.loads((SERVER / "season.json").read_text(encoding="utf8"))[league]
    ids = {v[0]: k for k, v in json.loads((SERVER / "vhl_scoreboard.json").read_text()).items()}

    def read(row, events=None):
        opponent = row[3] if row[2] == title else row[2]
        if league == "vhl":
            gid = ids[ds.key(league, row)]
            players = vhl(get("https://www.vhlru.ru/report/1430/?idgame=" + gid), row)
        else:
            event, _ = day_mobile._resolve(league, row, time.time(), get, events)
            players = participants(event) if league == "khl" else mhl(event)
        return row[0], opponent, players

    rows = [r for r in calendar if r[0] < today and title in r[2:4]]
    if not rows or len({r[0] for r in rows}) != len(rows):
        raise ValueError("Нет календаря или повтор дня " + title)

    def read_group(group):
        events = None
        if len(group) > 1:
            try:
                items = json.loads(get(ds.mobile_url(league, group[0][0], group[-1][0])))
                if isinstance(items, list) and len(items) < 16:
                    events = [item["event"] for item in items if isinstance(item, dict) and "event" in item]
            except (OSError, HTTPException, ValueError):
                pass  # Ниже остаётся прежняя сверка по каждой дате.
        return [read(row, events) for row in group]

    groups = ([r] for r in rows) if league == "vhl" else batches(calendar, rows)
    with ThreadPoolExecutor(3) as pool:
        games = (game for group in pool.map(read_group, groups) for game in group)
        if league == "khl":
            return dict(sorted(Counter(n for _, _, people in games for n in people).items()))
        return totals(games)


def fetch(url):
    if os.environ.get("ZV_QA_OFFLINE") == "1":
        raise RuntimeError("нет сетевых запросов в тестах")
    for attempt in range(3):
        try:
            return ds.fetch(url)
        except (OSError, ValueError):
            if attempt == 2:
                raise
            time.sleep(1 + attempt)


if __name__ == "__main__":
    print(json.dumps(collect(sys.argv[1], datetime.now(ds.MSK).date().isoformat(), fetch), ensure_ascii=False))
