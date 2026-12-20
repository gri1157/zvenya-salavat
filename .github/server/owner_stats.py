"""Сводка для проверенного владельца. Только память процесса и локальные файлы.

Не использовать здесь bot_status, teams_public или team_sched: они могут запускать
внешние процессы и обновлять данные через сеть. Перечисляем поля ответа явно, не
передаём в браузер записи хранилищ, адреса чатов и исходные тексты сообщений.
"""
import hashlib
import json
import os
import re
from collections import Counter
from datetime import datetime, timedelta


_LEAGUES = {"sal": "КХЛ", "toros": "ВХЛ", "tolpar": "МХЛ", "nat": "Сборные"}
_SOURCES = ("ВХЛ", "МХЛ", "ФХР", "КХЛ", "Спорт-Экспресс", "AllHockey", "LiveSport", "Sports.ru")
_TITLES = {"move": "Вызовы игроков", "farmday": "Сводка фарм-клубов", "news": "Объявление",
           "results": "Очки за матч", "remind": "Напоминание о прогнозе", "forecast": "Предварительные очки"}
_WARNINGS = ("матч по расписанию без трансляции", "нет свежего табло",
             "расходятся источники", "25 минут без изменений, проверьте эфир")


def _number(value):
    if type(value) in (float, int) and 0 <= value < 10**12:
        return int(value)
    return None


def _day(value):
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        try:
            return datetime.fromisoformat(value).date().isoformat()
        except ValueError:
            return None
    return None


def _opponent(value):
    if isinstance(value, str) and value.strip() and not re.search(r"[<>@/]|\d{6}", value):
        return " ".join(value.split())[:85]
    return None


def _reason(raw):
    """Ответы Telegram могут включать адрес получателя. Группируем до выдачи."""
    reason = str(raw).lower()
    if "connectionreset" in reason:
        return "Сброс соединения"
    if "timeout" in reason or "timed out" in reason:
        return "Время ожидания истекло"
    if "429" in reason or "too many requests" in reason:
        return "Лимит Telegram"
    if "403" in reason or "forbidden" in reason or "blocked" in reason:
        return "Отправка запрещена"
    if "chat not found" in reason:
        return "Чат не найден"
    if "нет ответа" in reason or "нет подтверждения" in reason:
        return "Нет подтверждения Telegram"
    return "Другая ошибка"


def deliveries(api):
    """Те же десять записей, что у /delivery. Время в секундах, первыми свежие."""
    with api.LOCK:
        rows = list(api.load("delivery").get("rows") or [])
    result = []
    # Учитываем и старшие записи, перешедшие за границу последних десяти:
    # добавление нового события не должно переносить подтверждение на соседнее.
    seen = Counter(_number(r.get("t")) for r in rows[:-10])
    for row in rows[-10:]:
        team = row.get("team")
        if team not in (*_LEAGUES, "groups"):
            team = None
        kind = row.get("kind")
        if kind not in api.EVENTS and kind not in _TITLES:
            kind = None
        title = api.EVENTS.get(kind) or _TITLES.get(kind)
        if not title:
            title = "Чаты болельщиков" if team == "groups" else "Рассылка"
        ok = len(row.get("ok") or [])
        failed = row.get("failed") or {}
        counts = Counter(_reason(value) for value in failed.values())
        errors = [{"reason": k, "count": n} for k, n in sorted(counts.items(), key=lambda p: (-p[1], p[0]))]
        t = _number(row.get("t"))
        # Номер в списке меняется с каждой рассылкой. Различаем даже одинаковые
        # события за одну секунду, не подмешивая в ключ идентификаторы людей.
        key = json.dumps([t, team, kind, row.get("title"), ok, errors], sort_keys=True)
        seen[t] += 1
        digest = hashlib.sha256((key + "|" + str(seen[t])).encode()).hexdigest()[:24]
        result.append(dict(id=digest, t=t, team=team, kind=kind, title=title,
                           ok=ok, fail=len(failed), n=ok + len(failed), errors=errors))
    return result[::-1]


def _users(api, monitor, today):
    subs = [s for s in api.load("subs").values() if s.get("on")]
    yesterday = (today - timedelta(days=1)).isoformat()
    previous = _number((monitor.get("counts") or {}).get(yesterday))
    votes = Counter()
    players = 0
    for game in api.load("game").values():
        picks = game.get("picks")
        if picks:
            players += 1
            votes.update(d for d in picks if _day(d))
    return dict(opened=len(api.load("names")), subscribers=len(subs),
                delta=len(subs) - previous if previous is not None else None,
                online=sum(bool(s.get("goals", True)) for s in subs),
                groups=sum(bool(g.get("on")) for g in api.load("groups").values()),
                leagues=len(api.load("leagues")), players=players,
                forecasts=[{"d": d, "count": votes[d]} for d in sorted(votes)[-6:]])


def _backup(api, monitor, today):
    path = os.path.join(api.DATA, "snapshots")
    try:
        with os.scandir(path) as entries:
            days = {e.name[:-4] for e in entries if re.fullmatch(r"\d{4}-\d\d-\d\d\.zip", e.name)
                    and e.is_file(follow_symlinks=False)}
    except FileNotFoundError:
        days = set()
    except OSError:
        days = None
    return dict(last=_number(monitor.get("backup")), limit=14,
                today=(monitor.get("day") == today and today in days) if days is not None else None,
                count=len(days) if days is not None else None)


def _issues(api, monitor):
    allowed = {name + " — " + note for name in api.CLUBS.values() for note in _WARNINGS}
    allowed.add("Есть сообщения без подтверждения Telegram · /delivery")
    allowed.add("Салават — за 30 минут до матча нет подтверждённой заявки")
    result = []
    for message in monitor.get("issues") or []:
        if isinstance(message, str) and message in allowed:
            result.append(message)
        elif str(message).startswith("Не создана резервная копия"):
            result.append("Не создана резервная копия")
        else:
            result.append("Предупреждение мониторинга")
    return result


def _schedule(api, key, now, today, current):
    """Календарь лиги с уточнениями из уже загруженных карточек и расписаний."""
    by_day, finished = {}, set()

    def put(day, row):
        if not _day(day) or day < today:
            return
        old = by_day.get(day, {})
        opponent = _opponent(row.get("o")) or old.get("o")
        if not opponent:
            return
        ko = _number(row.get("kickoff")) or None
        if key == "sal" and ko and datetime.fromtimestamp(ko, api.MSK).strftime("%H:%M") == "23:59":
            ko = None  # техническая заглушка calendar() для неизвестного времени
        msk = row.get("msk")
        if not ko and isinstance(msk, str) and re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d", msk) and msk != "00:00":
            ko = _number(api.ko_at(day, msk))
        if old.get("o") != opponent:
            old = {}
        by_day[day] = dict(d=day, o=opponent, home=row["home"] if isinstance(row.get("home"), bool) else old.get("home"),
                           kickoff=ko or old.get("kickoff"))

    calendar = (api.calendar() if key == "sal" else
                api.nat_calendar() if key == "nat" else api.season_team(key))
    for day, row in calendar.items():
        put(day, row)
    if key != "sal":
        sched, results = api._t_games.get(key, ([], []))
        finished.update(row.get("d") for row in results)
        for row in sched:
            put(row.get("d"), row)
        nxt = api._t_next.get(key, (0, None))[1]
        if nxt:
            put(nxt.get("d"), nxt)
    if current.get("fin") or current.get("period"):
        finished.add(current.get("d"))
    else:
        put(current.get("d"), current)
    return [g for d, g in sorted(by_day.items()) if d not in finished
            and (not g["kickoff"] or g["kickoff"] >= now)][:4]


def _chat(tab):
    if not tab:
        return None
    return dict(d=_day(tab.get("d")), o=_opponent(tab.get("o")),
                kickoff=None if tab.get("ko0") else _number(tab.get("kickoff")),
                open=bool(tab.get("open")), live=bool(tab.get("live")), fin=bool(tab.get("fin")),
                total=_number(tab.get("total")), now=_number(tab.get("now")))


def _team(api, key, now, today, priority, chat):
    game = dict(api.LIVE if key == "sal" else api.TL.get(key, {}))
    if not game.get("on"):
        game = {}  # LIVE может содержать поля уже отключённой трансляции
    period = _number(game.get("period")) or None
    final = bool(game.get("fin"))
    running = bool(period or game.get("goals")) and not final
    ts = _number(game.get("ts")) or None
    age = max(0, now - ts) if ts else None
    waiting = bool(game.get("wait"))
    sources = []
    for source in game.get("sources") or []:
        if source.get("name") not in _SOURCES or not re.fullmatch(r"\d{1,3}:\d{1,3}", str(source.get("score"))):
            continue
        sources.append({"name": source["name"], "score": source["score"], "period": _number(source.get("period")),
                        "break": bool(source.get("break")), "final": bool(source.get("final"))})
    sched = _schedule(api, key, now, today, game)
    return dict(name=api.CLUBS[key], league=_LEAGUES[key], on=bool(game), live=running, fin=final,
                d=_day(game.get("d")), o=_opponent(game.get("o")),
                home=game["home"] if isinstance(game.get("home"), bool) else None,
                kickoff=_number(game.get("kickoff")) or None, period=period,
                us=_number(game.get("us")) if running or final else None,
                them=_number(game.get("them")) if running or final else None,
                x=game.get("x") if game.get("x") in ("Б", "ОТ") else "",
                intermission=bool(game.get("intermission")), clock=_number(game.get("clock")) or None,
                ts=ts, age=age, activity=_number(game.get("activity")), wait=waiting,
                stale=running and (waiting or age is None or age > 300),
                sync=game.get("sync") if game.get("sync") in ("single", "agree", "conflict") else None,
                source=game.get("source") if game.get("source") in _SOURCES else None, sources=sources,
                fallback=bool(game.get("fallback")), score_only=bool(game.get("score_only")),
                conflict_since=_number(game.get("conflict_since")), sched=sched, next=sched[0] if sched else None,
                chat=_chat(chat) if key in api.CHAT_KEYS else None, muted=priority and key in api.CHAT_FARM)


def snapshot(api, now):
    """Права проверяет вызывающий обработчик. Время — секунды Unix, день — по Уфе."""
    now = int(now)
    today = datetime.fromtimestamp(now, api.UFA).date()
    started = _number(api._BOT_T0)
    setup = dict(api.BOT_SETUP)
    with api.LOCK:
        monitor = dict(api.load("monitor"))
        users = _users(api, monitor, today)
        tabs = api.chat_tabs(now)
        priority = api.sal_priority(now)
    day = today.isoformat()
    return dict(now=now, started=started, version=api.page_version() or None, bot_version=api.RUN_VERSION or None,
                version_sync=api.RELEASE.status["state"],
                telegram_setup=dict(checked=_number(setup.get("checked")),
                                    menu=setup["menu"] if isinstance(setup.get("menu"), bool) else None,
                                    webhook=setup["webhook"] if isinstance(setup.get("webhook"), bool) else None,
                                    commands=setup["commands"] if isinstance(setup.get("commands"), bool) else None),
                health=dict(ok=True, games=len(api.calendar()), uptime=max(0, now - started) if started else None),
                users=users, issues=_issues(api, monitor), last_alert=_number(monitor.get("last_alert")),
                backup=_backup(api, monitor, day), priority=priority, delivery=deliveries(api),
                teams={k: _team(api, k, now, day, priority, tabs.get(k)) for k in _LEAGUES})
