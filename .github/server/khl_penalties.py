"""Сверка двух малых штрафов в одной строке мобильного протокола КХЛ."""
import re


def violations(event):
    """Не меняем исходные данные и ключ уведомления (время, игрок)."""
    rows = event.get("violations") or []
    result = list(rows)
    for i, row in enumerate(rows):
        try:
            if row["penalty_time"] != 2:
                continue
            desc = row["quote"]["description"]
            if not isinstance(desc, str) or desc.count("2 мин.") != 2:
                continue
            person = row["violator"]
            team = next(t for t in (event["team_a"], event["team_b"]) if t["id"] == person["team_id"])
            first = row["penalty_reason"]
            prefix = f'Удаление. {person["name"]} ({team["name"]}). 2 мин. {first}. 2 мин. '
            if not desc.startswith(prefix) or not person["shirt_number"]:
                continue
            second = desc[len(prefix):-1]
            if not desc.endswith(".") or not all(
                    re.fullmatch(r"[А-ЯЁа-яё][А-ЯЁа-яё -]{1,66}", s) for s in (first, second)):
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
            if sum((v.get("quote") or {}).get("description", "").count("2 мин.") >= 2 for v in team_rows) != 1:
                continue
            minutes, = [m["val"] for m in player["match_stats"] if m["id"] == "pim"]
            if minutes == sum(v["penalty_time"] for v in personal) + 2:
                result[i] = dict(row, penalty_time=4, penalty_reason=f"{first} (2 мин) + {second} (2 мин)")
        except (AttributeError, KeyError, TypeError, ValueError, StopIteration):
            continue
    return result
