"""Состав «Салавата» из матч-центра «Спорт-Экспресса», без предположений о звеньях."""
import re
from datetime import date
from http.client import HTTPException


_CLUB = "Салават Юлаев"
_ROLES = ("goalkeeper", "defender", "forward")
_NAME = re.compile(r"[А-ЯЁ][А-Яа-яЁё]+(?:[- ’'][А-Яа-яЁё]+)*")


def _roster(composition, home):
    # Внутри амплуа игроки перечислены по номеру. Первый вратарь не обязательно стартовый.
    side = "homePersons" if home else "guestPersons"
    groups = {}
    for row in composition["personsByRole"]:
        role = row["role"]
        if role == "trainer":
            continue
        if role not in _ROLES or role in groups or not isinstance(row[side], list):
            return None
        groups[role] = row[side]
    # В протоколах нередко отсутствуют запасной вратарь или полевой игрок без смен.
    # По такому списку нельзя делать вывод о том, кто выбыл из заявки.
    g, d, f = (groups.get(role, []) for role in _ROLES)
    if len(g) != 2 or not 6 <= len(d) <= 8 or len(d) + len(f) != 20:
        return None
    names, ids, numbers = [], set(), set()
    for person in g + d + f:
        first, last = person["firstName"], person["lastName"]
        pid, num = person["id"], person["number"]
        if (not _NAME.fullmatch(first) or not _NAME.fullmatch(last)
                or type(pid) is not int or pid <= 0 or type(num) is not int or not 1 <= num <= 99):
            return None
        names.append(first + " " + last)
        ids.add(pid)
        numbers.add(num)
    if len(ids) == len(numbers) == len({n.casefold().replace("ё", "е") for n in names}) == 22:
        return {"src": "se", "roster": names}
    return None


def read(api, day, game):
    """Вернуть список из 22 хоккеистов только для подтверждённого матча и стороны."""
    try:
        home, opp = game["home"], game["o"]
        if (date.fromisoformat(day).isoformat() != day or type(home) is not bool
                or not opp or opp == _CLUB):
            return None
        mid = api.se_match_id(day, opp)
        if not re.fullmatch(r"[1-9][0-9]*", str(mid)):
            return None
        page = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
        match = api.se_obj(page, '"match":')
        comp = api.se_obj(page, '"composition":')
        # СЭ помечает московское время суффиксом Z. Дата совпадает с календарным днём на сайте.
        if (not match or not comp or match["id"] != int(mid) or not match["date"].startswith(day + "T")
                or match["status"]["code"] in ("cancelled", "canceled", "postponed")):
            return None
        for key, name in zip(("homeTeam", "guestTeam"), (_CLUB, opp) if home else (opp, _CLUB)):
            team, listed = match[key], comp[key]
            if (team["name"] != name or listed["name"] != name or team["id"] != listed["id"]
                    or (team["id"] == 8) != (name == _CLUB)):
                return None
        return _roster(comp, home)
    except (OSError, HTTPException, TypeError, KeyError, ValueError, AttributeError, IndexError):
        return None
