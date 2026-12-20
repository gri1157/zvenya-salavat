"""Сверка отмен для всех лиг. Внутренние ключи — хозяева:гости, время — секунды игры."""

LEAGUES = ("КХЛ", "ВХЛ", "МХЛ", "ФХР")


def protocol(board, goals):
    """Табло без последовательной ленты не подтверждает снятие шайбы."""
    if goals is None or board.get("old"):
        return None
    steps = {}
    h = a = last = 0
    for row in goals:
        if isinstance(row, dict):
            t, x, y = row.get("t"), row.get("h"), row.get("a")
        else:
            t, _, x, y = row
        if not t or t < last or (x, y) not in ((h + 1, a), (h, a + 1)):
            return None
        steps[f"{x}:{y}"] = t
        h, a, last = x, y, t
    return steps if (h, a) == (board["h"], board["a"]) else None


def reset(st):
    for key in ("rollback", "rollback_at", "review"):
        st.pop(key, None)


def confirm(st, previous, prior, target, usable, now, breaks, home):
    """Принимаем только одну снятую шайбу. Пауза, конфликт или пропуск обнуляют ожидание."""
    if (previous.get("fin") or (prior[0] - target[0], prior[1] - target[1]) not in ((1, 0), (0, 1))
            or any(b["code"] in breaks for _, b in usable)):
        reset(st)
        return False
    league = next((b for n, b in usable if n in LEAGUES and b.get("proof") is not None), None)
    if not league:
        reset(st)
        return False
    steps = list(league["proof"])
    known = st.get("goals", [])
    if steps[:len(known)] != known[:len(steps)]:
        reset(st)
        return False
    h, a = prior if home else prior[::-1]
    clock = st.get("goal_times", {}).get(f"{h}:{a}")
    # На границе периодов обе ленты могут одновременно показать старый срез.
    buzzer = bool(clock and clock <= 3600 and (clock - 1) % 1200 >= 1194)
    paired = not buzzer and any(n == "Спорт-Экспресс" and b.get("proof") is not None
                                and list(b["proof"]) == steps and b["period"] == league["period"] for n, b in usable)
    tag = [*prior, *target, league["period"], paired]
    review = st.get("review", {})
    if review.get("tag") != tag or not 0 <= now - review["last"] <= 60:
        review = st["review"] = dict(tag=tag, start=now, last=now, count=1)
    elif now > review["last"]:
        review.update(last=now, count=review["count"] + 1)
    # Совпали протоколы лиги и СЭ — 30 с. Одна лига — не менее 150 с непрерывного наблюдения.
    return now - review["start"] >= (30 if paired else 150) and review["count"] >= (2 if paired else 4)


def remember(st, feed, home):
    for g in feed:
        if g.get("t") and "us" in g and "them" in g:
            h, a = (g["us"], g["them"]) if home else (g["them"], g["us"])
            st.setdefault("goal_times", {})[f"{h}:{a}"] = g["t"]


def cancel(st, gone):
    for key in gone:
        clock = st.get("goal_times", {}).pop(key, None)
        # Даже если был только счёт, одно табло не должно вернуть снятую рассылку.
        st.setdefault("cancelled_goals", {}).setdefault(key, []).append(clock or 0)
        st.get("per", {}).pop(key, None)
        st.get("seen", {}).pop("g|" + key, None)


def repeated(st, key, clock):
    times = st.get("cancelled_goals", {}).get(key)
    return bool(times and (not clock or any(t and abs(clock - t) <= 1 for t in times)))
