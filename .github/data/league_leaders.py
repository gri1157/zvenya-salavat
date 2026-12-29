"""Лидеры КХЛ. python3 .github/data/league_leaders.py index.html
Только публичные GET. Не меняет данные при пропуске клуба, матча или игрока.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlencode
from urllib.request import urlopen

MOBILE = "https://khl.api.webcaster.pro/api/khl_mobile/"
GOALIES = "https://allhockey.ru/stat/khl/2027/335/player/keeper"
SEASON = 1436
SALAVAT = "Салават Юлаев"
CLUBS = {"ХК Сочи": "Сочи", "Торпедо": "Торпедо НН", "Драконы": "Шанхай Дрэгонс"}
ROLES = {"нападающий": "F", "защитник": "D", "вратарь": "G"}
BASE = Path(__file__).resolve().parent


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def club(name):
    return CLUBS.get(name, name)


def full_name(p):
    # Формат КХЛ — фамилия, имя, необязательные инициалы.
    parts = p["name"].split()
    surname = 2 if parts[:2] == ["Да", "Коста"] else 1
    return " ".join([parts[surname], *parts[:surname]])


def norm(s):
    return " ".join(s.lower().replace("ё", "е").split())


def payload(url):
    for attempt in range(2):
        try:
            with urlopen(url, timeout=15) as response:
                return response.read(4 * 1024 * 1024).decode("utf-8")
        except OSError:
            if attempt:
                raise
            time.sleep(2)


def mobile(path):
    return json.loads(payload(MOBILE + path))


def read_const(page, key):
    marker = "const " + key + "="
    return json.JSONDecoder().raw_decode(page, page.index(marker) + len(marker))[0]


def dump(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")


class Goalies(HTMLParser):
    """Запасной источник только для вратарей, отсутствующих в таблице клуба КХЛ."""
    def __init__(self):
        super().__init__()
        self.rows = []
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        if tag in ("td", "th"):
            self.cell = ""

    def handle_data(self, s):
        if self.cell is not None:
            self.cell += s

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join(self.cell.split()))
            self.cell = None
        if tag == "tr":
            self.rows.append(self.row)

    def get(self, p, team):
        header = ["Игрок", "Команда", "Ком", "И", "В", "%ОБ", "Кн", 'И"0"', "Вп", "Бр", "Пш"]
        require(any(r[1:12] == header for r in self.rows), "Таблица вратарей изменилась")
        matches = [r for r in self.rows if len(r) >= 12 and club(r[2]) == team
                   and norm(r[1]) == norm(full_name(p)) and r[4] == str(p["gp"])]
        require(len(matches) == 1, "Нет точного соответствия вратаря в двух источниках")
        row = matches[0]
        mins, secs = map(int, row[9].split(":"))
        return {"toi": mins * 60 + secs, "sog": int(row[10]), "ga": int(row[11]), "so": int(row[8])}


def club_leaders(t):
    data = mobile(f"team.json?id={t['id']}")["team"]
    require(data["name"] == t["name"] and data["stage"] == "regular", "Клуб или этап не совпал")
    return [r["player"] for pack in data["leaders_regular"].values() for r in pack if r["player"]["gp"]]


def signature(g):
    return [g["d"], g["h"], g["a"], *g["s"], *g["sh"], *g["hit"], *g["blk"]]


def game_row(game, teams):
    """Броски, силовые, блоки по идентификатору игрока КХЛ. Вратари сюда не входят."""
    require([club(t["name"]) for t in teams] == [game["h"], game["a"]], "Клубы не совпали")
    rows = []
    for team in teams:
        require(len(team["players"]) >= 16, "Неполный протокол")
        for p in team["players"]:
            if p.get("role_key") == "goaltender":
                continue
            stats = {s["id"]: s["val"] for s in p["match_stats"]}
            require(stats["toi"] >= 0, "Отрицательное игровое время")
            values = [stats[k] for k in ("shots", "hits", "bls")]
            require(all(type(x) is int and x >= 0 for x in values), "Некорректная статистика игрока")
            if any(values):
                rows.append([p["id"], *values])
    require(rows and len({r[0] for r in rows}) == len(rows), "Неполный протокол или дубль участника")
    return [signature(game), rows]


def game_events(games):
    day = games[0]["d"]
    start = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()) - 3 * 3600
    query = urlencode({"q[start_at_gt_time_from_unixtime]": start,
                       "q[start_at_lt_time_from_unixtime]": start + 86400, "order_direction": "asc"})
    events = [r["event"] for r in mobile("events_v2.json?" + query)]
    ids = {e["khl_id"]: e["id"] for e in events if e["outer_stage_id"] == SEASON}
    out = {}
    for game in games:
        event = mobile(f"event_v2.json?id={ids[game['id']]}")["event"]
        require(event["khl_id"] == game["id"] and event["outer_stage_id"] == SEASON
                and event["game_state_key"] == "finished" and event["score"] == "%d:%d" % tuple(game["s"]),
                f"Не подтверждён финал {day}")
        out[str(game["id"])] = game_row(game, [event["team_a"], event["team_b"]])
        time.sleep(0.25)
    return out


def actions(games, cache):
    result = {}
    missing = {}
    for key, game in games.items():
        if key in cache and cache[key][0] == signature(game):
            result[key] = cache[key]
        else:
            missing.setdefault(game["d"], []).append(game)
    with ThreadPoolExecutor(3) as pool:
        for batch in pool.map(game_events, missing.values()):
            result.update(batch)
    require(result.keys() == games.keys(), "В кэше нет всех игр лиги")
    return dict(sorted(result.items()))


def snapshot(html, teams, players, details, cache, goalie_table=None):
    league = read_const(html, "LTS")
    teams_by_id = {t["id"]: club(t["name"]) for t in teams}
    clubs = read_const(html, "LGT") + [SALAVAT]
    require(len(teams) == len(teams_by_id) == len(clubs) == 22 and set(teams_by_id.values()) == set(clubs),
            "Нет всех 22 клубов КХЛ")
    for t in teams:
        lts = league["t"][club(t["name"])]
        require(all(int(t[k]) == lts[k] for k in ("gp", "gf", "ga", "pts")), "Срез клубов КХЛ отстаёт от таблицы")
    gp = Counter()
    totals = {}
    for stamp, pack in cache.values():
        gp.update(stamp[1:3])
        require(pack and len(set(r[0] for r in pack)) == len(pack), "Дубль в протоколе")
        for pid, sh, hit, blk in pack:
            require(all(type(x) is int and x >= 0 for x in [sh, hit, blk]), "Повреждён кэш протоколов")
            totals[pid] = tuple(x + y for x, y in zip(totals.get(pid, (0, 0, 0)), (sh, hit, blk)))
    require(all(gp[team] == league["t"][team]["gp"] for team in clubs), "Кэш игр отстаёт от таблицы")
    for index, field in ((1, "hits"), (2, "blk")):
        require(sum(a[index] for a in totals.values()) == sum(t[field] for t in league["t"].values()),
                "Протоколы и таблица лиги расходятся по " + field)
    by_id = {p["id"]: p for p in details}
    require(len(by_id) == len(details), "Дубль участника в статистике клубов")
    active = [x for x in players if x.get("gp", 0) > 0]
    ids = {p["id"] for p in active}
    require(len(active) == len(ids) == len({x["khl_id"] for x in active}) and ids >= by_id.keys(),
            "Не совпала база игроков КХЛ")
    require(ids >= totals.keys(), "В протоколе есть неучтённый игрок")
    require(sum(x["g"] for x in active) == sum(t["gf"] - t["sow"] for t in league["t"].values()),
            "Сумма голов игроков расходится с таблицей без победных буллитов")
    out, goal, reserve = [], [], []
    for p in sorted(active, key=lambda x: x["khl_id"]):
        pos, pid, played = ROLES[p["role"]], p["id"], p["gp"]
        team, name = teams_by_id[p["team"]["id"]], full_name(p)
        info = by_id.get(pid)
        if info:
            require(all(info.get(k) == p.get(k) for k in ("khl_id", "gp", "g", "a", "pm", "toi_avg")),
                    "Данные игрока не совпадают в таблицах лиги и клуба")
        if pos == "G":
            if not info:
                if goalie_table is None:
                    goalie_table = Goalies()
                    goalie_table.feed(payload(GOALIES))
                info = goalie_table.get(p, team)
                reserve.append(name)
            require(0 <= info["ga"] <= info["sog"] and 0 < info["toi"] <= played * 3900
                    and 0 <= info["so"] <= played, "Некорректная статистика вратаря")
            goal.append([team, name, played, info["toi"], info["sog"], info["ga"], info["so"], p["khl_id"]])
            continue
        shots, hits, blocks = totals.get(pid, (0, 0, 0))
        if info:
            require(shots == info["sog"], "Сезонная сумма бросков не совпадает с протоколами")
        require(0 <= p["g"] <= shots and p["g"] + p["a"] == p["pts"] and 0 <= p["toi_avg"] <= 1920,
                "Некорректная статистика полевого игрока")
        out.append([clubs.index(team), name, pos, played, p["g"], p["a"], p["pm"], info.get("pim") if info else None,
                    shots, p["toi_avg"], hits, blocks, p["khl_id"]])
    require(len({r[0] for r in goal}) == len({r[0] for r in out}) == 22, "Не хватает клуба в рейтингах")
    for pos in ("F", "D"):
        require(sum(r[2] == pos for r in out) >= 20, "Не хватает игроков для рейтинга")
    meta = dict(d=max(stamp[0] for stamp, _ in cache.values()), games=len(cache), reserve=reserve, stage=SEASON, gp=dict(sorted(gp.items())))
    return {"LD_SNAPSHOT": meta, "LGS": out, "LGG": goal}


def update(html, result):
    previous = read_const(html, "LD_SNAPSHOT")
    if previous:
        require(result["LD_SNAPSHOT"]["d"] >= previous["d"], "Поступил более старый срез лидеров")
        old = {r[-1]: r[3] for r in read_const(html, "LGS")}
        old.update({r[-1]: r[2] for r in read_const(html, "LGG")})
        current = {r[-1]: r[3] for r in result["LGS"]}
        current.update({r[-1]: r[2] for r in result["LGG"]})
        require(all(current.get(pid, -1) >= n for pid, n in old.items()), "Пропал игрок или уменьшилось число игр")
    for name, data in result.items():
        line = "const " + name + "="
        html, count = re.subn("^" + line + ".*;$", lambda _: line + dump(data) + ";", html, flags=re.M)
        require(count == 1, "Нет однозначной точки обновления " + name)
    return html


def main(page):
    html = page.read_text()
    teams = [r["team"] for r in mobile("teams.json")]
    players = [r["player"] for r in mobile("players.json")]
    with ThreadPoolExecutor(3) as pool:
        details = [p for pack in pool.map(club_leaders, teams) for p in pack]
    cache = BASE / "league-leader-actions.json"
    games = json.loads((BASE / "league-games.json").read_text())["g"]
    require(all(int(key) == g["id"] for key, g in games.items()), "Повреждён список матчей")
    saved = json.loads(cache.read_text()) if cache.exists() else {}
    # Два последних игровых дня перечитываем на случай корректировок КХЛ.
    fresh = set(sorted({g["d"] for g in games.values()})[-2:])
    rows = actions(games, {k: row for k, row in saved.items() if row[0][0] not in fresh})
    data = snapshot(html, teams, players, details, rows)
    new = update(html, data)
    if new != html:
        page.write_text(new)
    cache.write_text(dump(rows) + "\n")
    print("КХЛ", data["LD_SNAPSHOT"]["d"], len(data["LGS"]), "полевых,", len(data["LGG"]), "вратарей")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
