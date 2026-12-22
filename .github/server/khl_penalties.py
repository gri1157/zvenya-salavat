"""Сверка двух малых штрафов в одной строке мобильного протокола КХЛ."""
import re


def _double_minor(row, team):
    """КХЛ подписывает один эпизод либо как 4 мин., либо как две причины по 2 мин."""
    if row.get("penalty_time") != 2:
        return None
    desc = (row.get("quote") or {}).get("description")
    first = row.get("penalty_reason")
    if not isinstance(desc, str) or not isinstance(first, str):
        return None
    reason = r"[А-ЯЁа-яё][А-ЯЁа-яё -]{1,66}"
    if not re.fullmatch(reason, first):
        return None
    prefix = f'Удаление. {row["violator"]["name"]} ({team["name"]}). '
    if desc == f"{prefix}4 мин. {first}.":
        return first
    prefix += f"2 мин. {first}. 2 мин. "
    if desc.startswith(prefix) and desc.endswith("."):
        second = desc[len(prefix):-1]
        if re.fullmatch(reason, second):
            return f"{first} (2 мин) + {second} (2 мин)"
    return None


def violations(event):
    """Не меняем исходные данные и ключ уведомления (время, игрок)."""
    rows = event.get("violations") or []
    result = list(rows)
    for i, row in enumerate(rows):
        try:
            if row["penalty_time"] != 2:
                continue
            person = row["violator"]
            team = next(t for t in (event["team_a"], event["team_b"]) if t["id"] == person["team_id"])
            reason = _double_minor(row, team)
            if not reason or not person["shirt_number"]:
                continue
            # Это описание относится к той же записи. Второе нарушение может
            # позднее появиться отдельной строкой. Тогда оставляем обе как есть.
            team_rows = [v for v in rows if v["violator"]["team_id"] == team["id"]]
            if team["pim"] != sum(v["penalty_time"] for v in team_rows) + 2:
                continue

            def same(p):
                return p["name"] == person["name"] and p["shirt_number"] == person["shirt_number"]

            player, = [p for p in team["players"] if same(p)]
            personal = [v for v in team_rows if same(v["violator"])]
            if sum(v["time"] == row["time"] for v in personal) != 1:
                continue
            if sum(bool(_double_minor(v, team)) for v in team_rows) != 1:
                continue
            minutes, = [m["val"] for m in player["match_stats"] if m["id"] == "pim"]
            if minutes == sum(v["penalty_time"] for v in personal) + 2:
                result[i] = dict(row, penalty_time=4, penalty_reason=reason)
        except (AttributeError, KeyError, TypeError, ValueError, StopIteration):
            continue
    return result
