"""Карточки КХЛ и МХЛ. Только публичное чтение через переданный get."""
import html
import json
import re
import threading
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from http.client import HTTPException

import day_scores as ds
import khl_penalties

_UFA = timezone(timedelta(hours=5))
_PHASES = {1: "1", 2: "2", 3: "3", 4: "ОТ", 5: "Б", 10: "П"}
_TEAMS = {"shots": "sog", "shots_all": "shots", "vbr": "fo", "bls": "blocks", "hits": "hits",
          "ppg": "pp", "shg": "sh", "pim": "pim", "ppc": "ppc"}
_LABELS = {"Броски": "shots", "Броски в створ": "sog", "Голы": "goals", "Вбрасывания": "fo",
           "Блокированные броски": "blocks", "Силовые приемы": "hits", "Отборы": "takeaways",
           "Потери": "giveaways", "Перехваты": "interceptions", "Время в атаке": "attack", "Штраф": "pim"}
_BAD = (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError, OSError, HTTPException)
_DAYS = OrderedDict()
_LOCK = threading.Lock()


def _positive(n):
    return type(n) is int and n > 0


def _identity(e, lg, day):
    start = datetime.fromtimestamp(e["start_at"] / 1000, ds.MSK)
    a, b = e["team_a"], e["team_b"]
    ids = (e["id"], e["khl_id"], a["id"], b["id"])
    if (e["outer_stage_id"] != ds.STAGE[lg] or start.date().isoformat() != day
            or not all(map(_positive, ids)) or ids[2] == ids[3]):
        raise ValueError("другая игра")
    return (a["name"].strip(), b["name"].strip()), ids


def _index(lg, day, events):
    mapping = {}
    for event in events:
        try:
            clubs, ids = _identity(event, lg, day)
        except _BAD:
            continue
        mapping.setdefault(clubs, set()).add(ids)
    return mapping


def lookup(lg, row, events):
    day, _, home, away, _, gid = row[:6]
    ids = _index(lg, day, events).get((home, away), ())
    choices = [ref for ref in ids if lg == "mhl" or gid == ref[1]]
    return choices[0] if len(choices) == 1 else None


def _resolve(lg, row, now, get, events=None):
    refs = ds.board.recent(lg, row[0], now) if events is None else events
    ids = lookup(lg, row, refs) if refs else None
    if ids:
        # Сводный календарь — подсказка. При переносе заново читаем исходный день.
        try:
            result = _event(lg, row, ids, get)
            if result:
                return result
        except _BAD:
            pass
        with _LOCK:
            _DAYS.pop((lg, row[0]), None)
    day, _, home, away, _, gid = row[:6]
    key = (lg, day)
    with _LOCK:
        at, mapping = _DAYS.get(key, (0, {}))
    # В МХЛ номер в расписании — порядковый, в мобильном API используется khl_id.
    # На обеих страницах должны совпасть лига, дата, стороны и все четыре ID.
    if not mapping or not 0 <= now - at < 1800:
        items = json.loads(get(ds.mobile_url(lg, day)))
        mapping = _index(lg, day, (item.get("event") for item in items if isinstance(item, dict)))
        if mapping:
            with _LOCK:
                _DAYS[key] = now, mapping
                _DAYS.move_to_end(key)
                if len(_DAYS) > 32:
                    _DAYS.popitem(last=False)
    choices = [ref for ref in mapping.get((home, away), ()) if lg == "mhl" or gid == ref[1]]
    if len(choices) != 1 or choices[0] == ids:
        return None
    return _event(lg, row, choices[0], get)


def _event(lg, row, ids, get):
    day, _, home, away = row[:4]
    source = "https://khl.api.webcaster.pro/api/%s_mobile/event_v2.json?id=%d" % (lg, ids[0])
    e = json.loads(get(source))["event"]
    if _identity(e, lg, day) != ((home, away), ids):
        with _LOCK:
            _DAYS.pop((lg, day), None)
        return None
    return e, source


def _text(value, limit=120):
    if not isinstance(value, str) or re.search(r"[<>\x00-\x1f]", value) or len(value) > limit:
        return ""
    return " ".join(value.replace("\u0301", "").split())


def _person(player):
    # Лига пишет фамилию до имени и иногда дополняет имя инициалами отчества.
    words = _text(player.get("name")).split()
    if len(words) == 3 and re.fullmatch(r"[А-ЯЁ][а-яё]?\.", words[2]):
        words.pop()
    return " ".join(words[::-1] if len(words) == 2 else words)


def _number(player):
    n = player.get("shirt_number")
    return n if _positive(n) and n <= 99 else None


def _stamp(g):
    p, t = g["period"], g["time"]
    if (type(t) is not int or type(p) is not int or not 1 <= p <= 4
            or not (p - 1) * 1200 <= t <= min(p * 1200, 3900)):
        raise ValueError("время события")
    return "%02d:%02d" % divmod(t, 60)


def _goals(e, sides, target, periods, limit):
    # В серии победный бросок тоже бывает «шб», но без игрового периода.
    result, points = [], [0, 0]
    for g in sorted(e.get("goals") or [], key=lambda v: v.get("time") or 0):
        status = _text(g.get("status")).lower().rstrip(".")
        strength = _text(g.get("status_abbr"), 8).upper()
        if g.get("period") == 5 or status == "буллит" or (strength == "ШБ" and g.get("period") not in (1, 2, 3, 4)):
            continue
        stamp = _stamp(g)
        if g["period"] > limit or (result and stamp == result[-1]["time"]):
            return []
        who = g.get("author") or {}
        step = ds.pair(g.get("score"))
        if not step:
            return []
        diff = [a-b for a, b in zip(step, points)]
        if diff not in ([1, 0], [0, 1]):
            return []
        side = diff.index(1)
        if who.get("team_id") is not None and sides.get(who["team_id"]) != side:
            return []
        points = step
        assists = g.get("assistants") or []
        if len(assists) > 2:
            assists = []
        assists = [a for a in assists if _person(a) and (not a.get("team_id") or sides.get(a["team_id"]) == side)]
        if len(set(_person(a) for a in assists)) != len(assists):
            assists = []
        result.append(dict(time=stamp, period=g["period"], side=side, who=_person(who), num=_number(who),
                           assists=[_person(a) for a in assists], assistNums=[_number(a) for a in assists],
                           strength=strength, score=step, empty="пустые ворота" in status))
        # Способ взятия ворот не заполняет неизвестный численный состав для _statistics.
        if status == "штрафной бросок" or strength == "ШБ":
            result[-1]["penaltyShot"] = True
    if points != target:
        return []
    for p, pair in enumerate(periods, 1):
        if pair != [sum(g["side"] == s and g["period"] == p for g in result) for s in (0, 1)]:
            return []
    return result


def _penalties(e, sides, teams, limit):
    result = []
    for v in reversed(khl_penalties.violations(e)):
        try:
            minute, why = v["penalty_time"], _text(v.get("penalty_reason"), 160)
            person = v.get("violator")
            if not _positive(minute) or minute > 60 or v["period"] > limit:
                continue
            if person:
                side, name = sides[person["team_id"]], _person(person)
            else:
                # Командный штраф публикуется без игрока. Сторону берём только из той же записи.
                lines = [x["text"] for x in e.get("text_events") or [] if x.get("seconds") == v["time"]
                         and x.get("type") == "violation" and why and why in x.get("text", "")]
                found = [i for i, team in enumerate(teams)
                         if any("Командный штраф (%s)" % team in line for line in lines)]
                if len(found) != 1:
                    continue
                side, name = found[0], "Командный штраф"
            if name:
                result.append(dict(time=_stamp(v), period=v["period"], side=side, who=name,
                                   num=_number(person or {}), min=minute, reason=why))
        except _BAD:
            continue
    return sorted(result, key=lambda x: x["time"])


def _minor_reason(row, team, league, event):
    """Описание привязано к конкретному игроку и событию, не ко всей минуте."""
    person = row["violator"]
    desc = _text((row.get("quote") or {}).get("description"), 360)
    prefix = f'Удаление. {person["name"]} ({team["name"]})'
    if not desc.startswith((prefix + ". ", prefix + " ")):
        return None
    body = desc[len(prefix):].lstrip(". ")
    reason = row["penalty_reason"]
    if body == f"4 мин. {reason}.":
        return reason
    label = r"[А-ЯЁа-яё][А-ЯЁа-яё -]{1,66}"
    pair = re.fullmatch(rf"2 мин\. ({label})(?: и |\. )2 мин\. ({label})\.", body)
    if pair and reason in pair.groups():
        first, second = pair.groups()
    elif league == "mhl" and reason == "Оскорбление судей и неспортивное поведение":
        # В МХЛ запись проступка может содержать описание предшествующего малого.
        original = re.fullmatch(rf"2 мин\. ({label})\.", body)
        text = f'Удаление. {_number(person)}.{person["name"]} ({team["name"]}). 2 мин. {reason}.'
        if not original or original[1] == reason or not any(
                line.get("seconds") == row["time"] and line.get("type") == "violation" and line.get("text") == text
                for line in event.get("text_events") or []):
            return None
        first, second = original[1], reason
    else:
        return None
    return f"{first} (2 мин) + {second} (2 мин)"


def _reconcile_minutes(lg, event, pens, totals, parts):
    """Уточняем только недостающие минуты, подтверждённые и игроком, и периодом."""
    balance = []
    if not totals:
        return balance
    for side, team in enumerate((event["team_a"], event["team_b"])):
        own = [p for p in pens if p["side"] == side]
        if totals[side] - sum(p["min"] for p in own) != 2:
            continue
        try:
            gaps = [part["pim"][side] - sum(p["min"] for p in own if p["period"] == n)
                    for n, part in enumerate(parts, 1)]
            if (sum(part["pim"][side] for part in parts) != totals[side]
                    or gaps.count(2) != 1 or any(n not in (0, 2) for n in gaps)):
                continue
            period = gaps.index(2) + 1
            players = []
            for player in team["players"]:
                num, name = _number(player), _person(player)
                if not num or not name:
                    continue
                personal = [p for p in own if (p["num"], p["who"]) == (num, name)]
                values = [m["val"] for m in player.get("match_stats") or [] if m["id"] == "pim"]
                if values == [sum(p["min"] for p in personal) + 2]:
                    players.append((player, personal))
            (player, personal), = players
            candidates = []
            for row in event["violations"]:
                who = row.get("violator") or {}
                if (row["period"] != period or row["penalty_time"] != 2 or who.get("team_id") != team["id"]
                        or _number(who) != _number(player) or _person(who) != _person(player)):
                    continue
                at = _stamp(row)
                matches = [p for p in personal if p["period"] == period and p["time"] == at]
                if len(matches) != 1 or matches[0]["min"] != 2 or not matches[0]["reason"]:
                    continue
                reason = _minor_reason(row, team, lg, event)
                if reason:
                    candidates.append((matches[0], reason))
            if len(candidates) == 1:
                target, reason = candidates[0]
                target.update(min=4, reason=reason)
            else:
                # Итоги подтверждают игрока и период, но не секунду второго штрафа.
                balance.append(dict(side=side, period=period, min=2, who=_person(player), num=_number(player)))
        except _BAD:
            continue
    return balance


def _khl_combined_minor(e, teams, pens, totals, parts):
    """Одна цитата для 4+20 и встречных 2 минут. Только итоговая карточка."""
    if not totals or not any(p["min"] == 20 for p in pens):
        return
    raw = e.get("violations") or []
    candidates = []
    for minor in raw:
        try:
            if minor["penalty_time"] != 2:
                continue
            person, quote = minor["violator"], minor["quote"]
            side, = [i for i, team in enumerate(teams) if team["id"] == person["team_id"]]
            team, opponent = teams[side], teams[1-side]
            at, period = _stamp(minor), minor["period"]
            same = [v for v in raw if v["time"] == minor["time"] and v["period"] == period]
            if len(same) != 3 or not _positive(quote["id"]) or any(
                    v["quote"]["id"] != quote["id"] or v["quote"]["description"] != quote["description"]
                    for v in same):
                continue
            major, = [v for v in same if v["penalty_time"] == 20 and v["violator"] == person]
            other, = [v for v in same if v["penalty_time"] == 2 and v["violator"]["team_id"] == opponent["id"]]
            description = (f'Удаление. {person["name"]} ({team["name"]}). 4 мин. {minor["penalty_reason"]}. '
                           f'20 мин. {major["penalty_reason"]} и {other["violator"]["name"]} '
                           f'({opponent["name"]}) 2 мин. {other["penalty_reason"]}.')
            if quote["description"] != description or not _number(person):
                continue
            player, = [p for p in team["players"] if _number(p) == _number(person) and p["name"] == person["name"]]
            minutes, = [m["val"] for m in player["match_stats"] if m["id"] == "pim"]
            own = [p for p in pens if p["side"] == side]
            personal = [p for p in own if p["num"] == _number(person) and p["who"] == _person(person)]
            target, = [p for p in personal if p["time"] == at and p["period"] == period and p["min"] == 2]
            if (totals[side] == sum(p["min"] for p in own) + 2
                    and minutes == sum(p["min"] for p in personal) + 2
                    and parts[period-1]["pim"][side] == sum(p["min"] for p in own if p["period"] == period) + 2):
                candidates.append(target)
        except _BAD:
            continue
    if len(candidates) == 1:
        candidates[0]["min"] = 4


def _mhl_report(e, row, get):
    """Одна загрузка для уточнений штрафов и бросков данной карточки."""
    page = None

    def read():
        nonlocal page
        if page is None:
            page = ""
            try:
                body = get("https://text.mhl.khl.ru/%d.html" % e["khl_id"])
                if ds.match_title(body, row):
                    page = body
            except _BAD:
                pass
        return page

    return read


def _mhl_minutes(e, pens, totals, report):
    """Мобильная лента может склеить два одинаковых удаления в одну запись."""
    def minutes(side):
        return sum(p["min"] for p in pens if p["side"] == side)

    if not totals or totals == [minutes(0), minutes(1)]:
        return True
    try:
        candidates = []
        for side, team in enumerate((e["team_a"], e["team_b"])):
            if totals[side] - minutes(side) != 2:
                continue
            for player in team.get("players") or []:
                num, name = _number(player), _person(player)
                if not num or not name:
                    continue
                personal = [p for p in pens if (p["side"], p["num"], p["who"]) == (side, num, name)]
                pim = [x["val"] for x in player.get("match_stats") or [] if x.get("id") == "pim"]
                if pim != [sum(p["min"] for p in personal) + 2]:
                    continue
                for p in personal:
                    if p["min"] == 2 and p["reason"] and personal.count(p) == 1:
                        line = f'Удаление. {team["name"]}. {num}. {player["name"]}. 2 мин. {p["reason"]}.'
                        candidates.append((p, line))
        if not candidates:
            return False
        page = report()
        if not page:
            return False
        events = []
        for li in re.findall(r'<li class="b-text_translation_item">(.*?)</li>', page, re.S):
            clock = re.search(r'<span class="e-event_time">([0-9]{2}:[0-9]{2})</span>', li)
            text = re.search(r'<p class="e-action_txt">(.*?)</p>', li, re.S)
            if clock and text:
                line = " ".join(html.unescape(re.sub("<[^>]*>", "", text[1])).split())
                # Наказан тот же игрок, хотя один из двух малых штрафов отбывал партнёр.
                line = re.sub(r" Отбывал: [1-9]\d?\. [А-Яа-яЁёA-Za-z'’-]+(?: [А-Яа-яЁёA-Za-z'’-]+){1,3}$", "", line)
                events.append((clock[1], line))
        for side in (0, 1):
            matched = [p for p, line in candidates if p["side"] == side and events.count((p["time"], line)) == 2]
            if len(matched) == 1:
                matched[0]["min"] = 4  # один двойной малый, без дубля в карточке
    except _BAD:
        return False
    return totals == [minutes(0), minutes(1)]


def _stats_line(text):
    row = {}
    for field in text.split(";"):
        label, _, numbers = field.strip().partition(":")
        key = _LABELS.get(label.replace("ё", "е"))
        pair = re.split(r"\s*[-–—]\s*", numbers.strip())
        if not key or len(pair) != 2:
            continue
        if key == "attack" and all(re.fullmatch(r"\d\d?:[0-5]\d", t) for t in pair):
            row[key] = [int(t[:-3])*60 + int(t[-2:]) for t in pair]
        elif all(re.fullmatch(r"\d{1,3}", x) for x in pair):
            row[key] = list(map(int, pair))
    return row


def _mhl_final_shots(total, parts, report):
    # Старая строка в ленте может расходиться с итоговой таблицей по периодам.
    keys = ("shots", "sog")
    if len(parts) not in (3, 4) or any(k not in total for k in keys):
        return
    if all(k in part for part in parts for k in keys):
        return
    periods = {}
    for block in re.findall(r'<div class="game-legend-item-text-block">(.*?)</div>', report(), re.S):
        line = " ".join(html.unescape(re.sub("<[^>]+>", " ", block)).split())
        match = re.match(r"Статистика ([1-4]) периода:\s*(.*)", line)
        if not match:
            continue
        i = int(match[1]) - 1
        if i >= len(parts) or i in periods:
            return
        data = _stats_line(match[2])
        if data.get("goals") != parts[i]["goals"] or any(k not in data for k in keys):
            return
        if any(not g <= s <= a for g, s, a in zip(data["goals"], data["sog"], data["shots"])):
            return
        if any(k in parts[i] and parts[i][k] != data[k] for k in keys):
            return
        periods[i] = data
    if len(periods) != len(parts):
        return
    if any([sum(p[k][s] for p in periods.values()) for s in (0, 1)] != total[k] for k in keys):
        return
    for i, part in enumerate(parts):
        for k in keys:
            part[k] = periods[i][k]


def _statistics(e, teams, periods, goals, live, target, report=None):
    # В перерыве и после финала доступны отдельные строки по периодам. Во время
    # игры используем текущие значения команд, не старую «Статистику матча».
    total, parts = {}, [{} for _ in periods]
    for event in e.get("text_events") or []:
        line = event.get("text") or ""
        m = re.match(r"Статистика (матча|овертайма|[1234](?:-го)? периода):\s*(.*)", line)
        if not m:
            continue
        if m[1] == "матча":
            if not live and not total:
                total = _stats_line(m[2])
            continue
        i = 3 if m[1] == "овертайма" else int(m[1][0])-1
        if i < len(parts) and not parts[i]:
            values = _stats_line(m[2])
            if values.get("goals", periods[i]) == periods[i]:
                parts[i] = values
    if total.get("goals", target) != target:
        total = {}
    for name, key in _TEAMS.items():
        pair = [t.get(name) for t in teams]
        if all(type(n) is int and 0 <= n <= 999 for n in pair):
            total[key] = pair
    total["goals"] = target
    if any(a < b for a, b in zip(total.get("sog", target), target)):
        total.pop("sog", None)
    if "shots" in total and any(a < b for a, b in zip(total["shots"], total.get("sog", target))):
        total.pop("shots")
    for i, part in enumerate(parts):
        part["goals"] = periods[i]
        if len(goals) == sum(target) and all(g["strength"] for g in goals):
            for mark, key in (("БОЛ", "pp"), ("МЕН", "sh")):
                part[key] = [sum(g["period"] == i+1 and g["side"] == side and g["strength"] == mark
                                 for g in goals) for side in (0, 1)]
    if live and parts and e.get("period") == len(parts):
        # Пока нет итоговой строки текущего периода, вычитаем из данных команды
        # только известные показатели всех предыдущих периодов.
        for key in ("sog", "shots", "fo", "hits", "blocks", "pim"):
            if key not in total or key in parts[-1] or any(key not in row for row in parts[:-1]):
                continue
            current = [total[key][s] - sum(row[key][s] for row in parts[:-1]) for s in (0, 1)]
            lower = periods[-1] if key in ("sog", "shots") else [0, 0]
            if all(a >= b for a, b in zip(current, lower)):
                parts[-1][key] = current
    if not live and parts:
        # Не показываем разбивку, если лига исправила только общий протокол.
        check_shots = False
        for k, pair in total.items():
            if all(k in row for row in parts) and [sum(row[k][s] for row in parts) for s in (0, 1)] != pair:
                if k in ("sog", "shots"):
                    check_shots = True
                for row in parts:
                    row.pop(k, None)
        if report and check_shots:
            _mhl_final_shots(total, parts, report)
    return total, parts


def _logo(lg, team):
    code = team.get("khl_id")
    if _positive(code):
        return "https://img.khl.ru/teams/ru/%d/%d/200.png" % (ds.STAGE[lg], code)
    return ""


def load(lg, row, now, get):
    """row — строка season.json, now — Unix-секунды. Время встречи в результате по Уфе."""
    try:
        if lg not in ds.STAGE or not _positive(row[5]):
            return None
        resolved = _resolve(lg, row, now, get)
        if not resolved:
            return None
        e, source = resolved
        live = e["game_state_key"] == "in_progress"
        score, stage = ds.pair(e.get("score")), e.get("period")
        if (not score or e["start_at"]/1000 > now or (not live and e["game_state_key"] != "finished")
                or (live and (type(stage) is not int or stage not in _PHASES))
                or (not live and score[0] == score[1])):
            return None
        teams = (e["team_a"], e["team_b"])
        sides = {team["id"]: i for i, team in enumerate(teams)}
        scores = e.get("scores") or {}
        series = ds.pair(scores.get("bullitt"))
        limit = min(stage, 4) if live else 4
        periods = []
        for key in ds.PERIODS[:limit]:
            part = ds.pair(scores.get(key))
            if not part:
                break
            periods.append(part)
        target = score[:]
        if series and not live:
            winner = int(score[1] > score[0])
            if abs(score[0] - score[1]) != 1 or series[winner] <= series[1-winner]:
                return None
            target[winner] -= 1
        if [sum(p[s] for p in periods) for s in (0, 1)] != target:
            periods = []
        goals = _goals(e, sides, target, periods, limit)
        if not periods and live and stage in (1, 2, 3, 4) and score == [0, 0]:
            periods = [[0, 0] for _ in range(stage)]
        if not periods and goals:
            # Подтверждённая цепочка от 0:0 до табло позволяет восстановить голы
            # по периодам, пока поля scores ещё не обновлены.
            last_period = max(g["period"] for g in goals)
            if live:
                through = limit if stage != 10 else last_period
            else:
                through = 4 if series or scores.get("overtime") or last_period == 4 else 3
            periods = [[sum(g["period"] == p and g["side"] == side for g in goals)
                        for side in (0, 1)] for p in range(1, through+1)]
        pens = _penalties(e, sides, row[2:4], limit)
        report = _mhl_report(e, row, get) if lg == "mhl" else None
        stats, parts = _statistics(e, teams, periods, goals, live, target, report)
        if lg == "khl" and not live:
            _khl_combined_minor(e, teams, pens, stats.get("pim"), parts)
        balance = [] if live else _reconcile_minutes(lg, e, pens, stats.get("pim"), parts)
        extra = "Б" if series else "ОТ" if scores.get("overtime") or len(periods) == 4 else ""
        result = dict(league="КХЛ" if lg == "khl" else "МХЛ", home=row[2], away=row[3],
                      city=_text(e.get("location")) or row[4],
                      time=datetime.fromtimestamp(e["start_at"]/1000, _UFA).strftime("%H:%M"),
                      score=score, periods=periods, goals=goals, pens=pens, stats=stats, periodStats=parts,
                      source=source, live=live, stage=_PHASES[stage] if live else "", extra="" if live else extra,
                      logoUrls=[_logo(lg, t) for t in teams])
        if report and not _mhl_minutes(e, pens, stats.get("pim"), report):
            result["partial"] = True
        if balance:
            remaining = [p for p in balance if stats["pim"][p["side"]] ==
                         p["min"] + sum(q["min"] for q in pens if q["side"] == p["side"])]
            if remaining:
                result["penaltyBalance"] = remaining
        if series:
            result["shootout"] = series
        return result
    except _BAD:
        return None
