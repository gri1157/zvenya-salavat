"""Сверка ленты «Салавата». Счёт в ключах — хозяева:гости, us/them — со стороны клуба."""
import re


def score_key(us, them, home):
    return "%d:%d" % ((us, them) if home else (them, us))


def chain(goals):
    """СЭ на время ставит новой шайбе 00:00 и переставляет весь протокол."""
    h = a = last = 0
    for t, who, x, y in goals:
        if not who or not (0 < t <= 3900 and t >= last) or (x - h, y - a) not in ((0, 1), (1, 0)):
            return False
        h, a, last = x, y, t
    return True


def follows(goals, keys):
    return all("%d:%d" % (r[2], r[3]) == k for r, k in zip(goals, keys))


def express(se, st, period_codes, breaks):
    """Различаем табло и полный протокол. Противоречивую строку не используем даже для отмены."""
    if not se:
        return None, None
    state = se.get("state") or {}
    code = state.get("code") or ""
    if code in ("not-started", "postponed", "cancelled", "canceled"):
        return None, None
    p = max(se["period"], period_codes.get(code, 0), breaks.get(code, 0))
    final = code == "finished"
    if final and not p:
        p = 5 if "bul" in (state.get("type") or "").lower() else 4 if state.get("ot") else 3
    if not p:
        return None, None
    goals = se["goals"]
    if not chain(goals) or not follows(goals, st["goals"]):
        return None, None
    h, a = goals[-1][2:] if goals else (0, 0)
    sh, sa = state.get("home"), state.get("guest")
    if (final or code in period_codes or code in breaks) and sh is not None and sa is not None and (h, a) != (sh, sa):
        if sh < h or sa < a:
            return None, None
        sr = st.get("srfeed")
        if final and st.get("src") == "sr" and sr and st["goals"] and st["goals"][-1] == "%d:%d" % (sh, sa):
            return dict(se, period=p), dict(h=sh, a=sa, period=p, code=code)
        if not (final and p == 5 and h == a and sh + sa == h + a + 1):
            return None, dict(h=sh, a=sa, period=p, code=code, score_only=True,
                              x={4: "ОТ", 5: "Б"}.get(p, ""))
        h, a = sh, sa
    return dict(se, period=p), dict(h=h, a=a, period=p, code=code)


def league_protocol(k, home):
    """Сохраняем принадлежность игроков, ассистентов и статистику из одного ответа КХЛ."""
    goals = [(g["t"], g["who"], g["us"] if home else g["them"], g["them"] if home else g["us"])
             for g in k["goals"]]
    if not chain(goals) or (goals[-1][2:] if goals else (0, 0)) != (k["h"], k["a"]):
        return None
    code = k["code"]
    return dict(period=k["period"], goals=goals, league=k, stats=k.get("stats"),
                state=dict(code=code, home=k["h"], guest=k["a"], type=k.get("x", ""), ot=k["period"] == 4))


def prior_score(st, live, home):
    """После перезапуска LIVE ещё пуст. Для проверки отката нужна сохранённая ступень счёта."""
    if live.get("period"):
        return live
    if st.get("board"):
        return st["board"]
    pairs = [st.get("reserve_score")]
    if st.get("goals"):
        h, a = map(int, st["goals"][-1].split(":"))
        pairs.append([h, a] if home else [a, h])
    if st.get("srfeed"):
        pairs.append([st["srfeed"][-1][k] for k in ("us", "them")])
    score = max((p for p in pairs if p), key=sum, default=None)
    if score:
        return dict(us=score[0], them=score[1], period=st.get("p") or 1, fin=st.get("fin", False))
    return live


def remember(st, us, them, period):
    st["board"] = dict(us=us, them=them, period=period, fin=bool(st.get("fin")))


def clean_assists(names, opponent):
    # В конце первого гола Sports.ru сразу после фамилии бывает строка с названием клуба.
    clubs = {"ак барс", "салават", "салават юлаев", opponent.casefold()}
    return [n for n in names if n.strip(" «»").casefold() not in clubs
            and not re.fullmatch(r"(?:период|перерыв|овертайм|буллиты|статистика|составы)", n, re.I)]


def select(st, responses, prior, home, now, choose_board, period_codes, breaks):
    """КХЛ даёт полные события, резервные табло — независимую сверку счёта."""
    se, board = express(responses.get("СЭ"), st, period_codes, breaks)
    k = responses.get("КХЛ")
    official = league_protocol(k, home) if k else None
    if official and not follows(official["goals"], st["goals"]):
        official = None
    league = {n: k[n] for n in ("period", "code", "h", "a")} if official else None
    boards = [("КХЛ", league), ("Спорт-Экспресс", board), ("AllHockey", responses.get("AllHockey")),
              ("LiveSport", responses.get("LiveSport"))]
    chosen, info = choose_board(boards, prior, home, st, now, rollback_wait=30, sal=True)
    st["verification"] = info
    if not chosen:
        return None, None
    h, a = chosen["h"], chosen["a"]

    def same(b):
        return b and (b["h"], b["a"]) == (h, a) and b["period"] >= chosen["period"]

    locked = st.get("fin") and prior.get("us") != prior.get("them")
    if info.get("correction") and not same(league):
        # Одиночный отставший резерв не может снять гол лиги даже при длительном сбое.
        confirmed = len(st.get("protocol_goals", [])) > h + a
        other = len(st.get("srfeed", [])) > h + a and st.get("src") == "sr"
        score = "%d:%d" % ((h, a) if home else (a, h))
        votes = sum(r["score"] == score and r["period"] >= prior["period"] for r in info["sources"])
        if ((confirmed or other) and votes < 2) or (confirmed and now - st["league_seen"] < 180):
            st.pop("rollback", None)
            return None, None
    if locked and score_key(prior["us"], prior["them"], home) != "%d:%d" % (h, a):
        return None, None
    final = chosen["code"] == "finished"
    if same(league):
        se = official
        info["source"] = "КХЛ"
        if final:
            se["state"] = dict(se["state"], code="finished")
        st["league_seen"] = now
        if k["pens"] or not st.get("protocol_pens"):
            st["protocol_pens"] = k["pens"]
        st["protocol_goals"] = k["goals"]
        st.setdefault("snap", {}).update(k.get("snapshots") or {})
        if k["code"] == "finished" and k.get("stats"):
            st["official_final"] = True
        elif final:  # сирену уже дали, но лига ещё не закончила сверку статистики
            se["stats"] = None
    elif st.get("official_final"):
        return None, None
    elif se and same(board):
        # При краткой потере КХЛ не заменяем уже известные события менее полными.
        if st.get("protocol_goals"):
            goals = list(se["goals"])
            for i, (r, old) in enumerate(zip(goals, st["protocol_goals"])):
                if score_key(old["us"], old["them"], home) == "%d:%d" % r[2:]:
                    goals[i] = (old["t"], old["who"], r[2], r[3])
            if chain(goals):
                se["goals"] = goals
        if final:
            se["state"] = dict(se["state"], code="finished")
        if st.get("league_seen") and now - st["league_seen"] < (1200 if final else 180):
            se["stats"] = None
        elif se.get("stats"):
            se["provisional"] = True
            if final and not ({"blk", "fo"} & se["stats"].keys()):
                # Краткое табло СЭ не учитывает все дисциплинарные штрафы после сирены.
                se["stats"] = {k: v for k, v in se["stats"].items() if k != "pim"}
    else:
        se = None
    if not se and locked:
        return None, None
    st["board_code"] = chosen["code"]
    info["intermission"] = chosen["code"] in breaks
    if se:
        return se, None
    info["fallback"] = True
    return None, chosen


def penalties(st, secondary):
    """Время уже описано протоколом КХЛ. Сохраняем все одновременные удаления обеих команд."""
    known = st.get("protocol_pens", [])
    if not known:
        return secondary
    times = {x["t"] for x in known}
    return sorted(known + [x for x in secondary if x["t"] not in times], key=lambda p: p["t"])
