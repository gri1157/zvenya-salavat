"""Сверка закреплённой в приложении игры. Никаких вызовов Telegram или работы с рассылками."""
import khl_live

_next = {}


def _merge(api, day, game, old, league):
    if not league or league["code"] != "finished":
        return
    score = (league["h"], league["a"]) if game["home"] else (league["a"], league["h"])
    if score != (old.get("us"), old.get("them")) or score[0] == score[1]:
        return
    by_score = {(g["us"], g["them"]): g for g in old.get("goals", [])}
    current = {(g["us"], g["them"]) for g in league["goals"]}
    if not by_score.keys() <= current:
        return
    # Уточнения не должны всплыть в ленте чата как действия текущей минуты.
    end = int(old.get("ts") or game["kickoff"])
    goals, rows = [], []
    for g in league["goals"]:
        us, them = g["us"], g["them"]
        prior = by_score.get((us, them), {})
        goals.append(dict(g, at=prior.get("at", end)))
        rows.append((None, g["t"], g["who"], g["mine"], us, them))
    data = dict(old, goals=goals, period=league["period"], x=league["x"], source="КХЛ", intermission=False)
    for key in ("score_only", "conflict_since", "correction", "wait"):
        data.pop(key, None)
    if league["pens"]:
        times = {p["t"]: p.get("at", end) for p in old.get("pens", [])}
        data["pens"] = [dict(p, at=times.get(p["t"], end)) for p in league["pens"]]
    if league.get("stats"):
        per = api.per_for_app(league["snapshots"], rows, score, league["stats"], shootout=league["x"] == "Б")
        if per:
            data["per"] = per
    local = "%d:%d" % score
    sources = [s for s in old.get("sources", []) if s["name"] != "КХЛ" and s["score"] == local and s.get("final")]
    official = {"name": "КХЛ", "score": local, "period": league["period"], "break": False, "final": True}
    data.update(sources=[official] + sources, sync="agree" if sources else "single")
    return data


def refresh(api, now):
    """Применяем только подтверждённый финал той же игры и того же счёта. Вне LOCK ходим в сеть."""
    with api.LOCK:
        day = api.LIVE.get("d")
        if not day or not api.LIVE.get("kept") or not api.LIVE.get("fin") or now < _next.get(day, 0):
            return False
        old = api.load("finals").get(day)
        if not old or old.get("d") != day or not old.get("fin") or old.get("cancelled"):
            return False
        if not 0 < now - old.get("kickoff", 0) < api.PIN_H * 3600:
            return False
        game = api.calendar().get(day)
        if not game or any(game.get(k) != old.get(k) for k in ("home", "o", "kickoff")):
            return False
        _next.clear()
        _next[day] = now + 300
    league = khl_live.read(day, game)
    new = _merge(api, day, game, old, league)
    if not new:
        return False
    with api.LOCK:
        finals = api.load("finals")
        if finals.get(day) is not old or api.LIVE.get("d") != day or not api.LIVE.get("kept"):
            return False
        if new != old:
            finals[day] = new
            try:
                api.save("finals")
            except OSError:
                finals[day] = old
                raise
        api.LIVE.update(new, on=True, kept=True)
        for k in ("score_only", "conflict_since", "correction", "wait"):
            api.LIVE.pop(k, None)
        if league.get("stats"):
            _next[day] = now + 3600
    return True
