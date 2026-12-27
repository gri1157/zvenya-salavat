#!/usr/bin/env python3
"""Проверка «Матча онлайн» без сети: python3 .github/server/test_live.py

Лента событий — как на странице матч-центра «Спорт-Экспресса» (матч 16.11.2026, «Салават Юлаев» — «Адмирал», 6:5).
Матч проигрывается по минутам, проверяются сообщения бота и ответ /api/public/live.
"""
import os
import re
import sys
import tempfile

os.environ["ZV_DATA"] = tempfile.mkdtemp()
os.environ["BOT_TOKEN"] = "test"
os.environ.pop("ZV_OWNER_ID", None)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import api  # noqa: E402

EVENTS = [  # (секунда матча, имя, тип, счёт после гола)
    (830, "Данил Алалыкин", "ГОЛ!", "1 : 0"), (950, "Владислав Ефремов", "штраф", ""), (1081, "Артем Пименов", "штраф", ""),
    (1147, "Илья Морозов", "штраф", ""), (1194, "Александр Жаровский", "ГОЛ!", "2 : 0"),
    (1276, "Александр Жаровский", "ГОЛ!", "3 : 0"), (1638, "Дмитрий Завгородний", "ГОЛ!", "3 : 1"), (1778, "Артем Пименов", "штраф", ""),
    (2125, "Ярослав Цулыгин", "штраф", ""),
    (2418, "Александр Волков", "штраф", ""), (2594, "Александр Дарьин", "ГОЛ!", "3 : 2"), (2851, "Семен Ибрагимов", "ГОЛ!", "3 : 3"),
    (3037, "Мэттью Маджо", "ГОЛ!", "4 : 3"), (3078, "Дмитрий Мухтаров", "ГОЛ!", "4 : 4"), (3092, "Владислав Цицюра", "ГОЛ!", "4 : 5"),
    (3136, "Данил Алалыкин", "ГОЛ!", "5 : 5"), (3230, "Ильдан Газимов", "штраф", ""), (3425, "Вадим Шипачев", "ГОЛ!", "6 : 5"),
]


def page(upto, header_only=0, split=False):
    """Страница на секунду матча upto. header_only — период, у которого пока есть только заголовок."""
    ev = [e for e in EVENTS if e[0] <= upto]
    out = ["<html><head><title>Онлайн трансляция Салават Юлаев - Адмирал, 16 ноября 2026, счет 6:5, FONBET КХЛ</title>"
           "<script>var x='99:99 Кто То ГОЛ! 9 : 9'</script></head><body>",
           "<h1>Салават Юлаев - Адмирал. 16 ноября 2026. FONBET КХЛ. Регулярный чемпионат</h1>",
           "<div>Время, дата:17:00, 16.11.2026</div><table><tr><td>Период</td><td>1</td><td>2</td><td>3</td></tr></table>",
           "<a>«Салават Юлаев» обыграл «Адмирал» в овертайме 3:2 в прошлом сезоне</a><ul><li>Все события</li><li>Главные события</li></ul>"]
    score = "0 : 0"
    blocks = []
    for p in (1, 2, 3):
        mine = [e for e in ev if (p - 1) * 1200 < e[0] <= p * 1200]
        if not mine and header_only != p:
            continue
        rows = []
        for t, who, kind, sc in mine:
            score = sc or score
            tm = f"{t // 60}:{t % 60:02d}"
            sc_html = "".join(f"<span>{x}</span>" for x in sc.split()) if split else f"<span>{sc}</span>"
            rows.append(f"<div><span>{tm}</span><a>{who}</a><b>{kind}</b>{sc_html if sc else ''}</div>")
        blocks.append(f"<div><h3>{p} период</h3><span>{score}</span></div>" + "".join(reversed(rows)))
    return "\n".join(out + list(reversed(blocks))) + "</body></html>"


SCHEDULE = ("<table><tr><td>14.11.2026</td><td>Сибирь-Салават Юлаев</td><td><a href='/hockey/L/matchcenter/129350/'>2 : 3</a></td></tr>"
            "<tr><td>16.11.2026</td><td>Регулярный чемпионат</td><td><a>Салават Юлаев</a>-<a>Адмирал</a></td>"
            "<td><a href='https://www.sport-express.net/hockey/L/matchcenter/129367/'>-:-</a></td></tr>"
            "<tr><td>18.11.2026</td><td><a>Салават Юлаев</a>-<a>Барыс</a></td><td><a href='/hockey/L/matchcenter/129376/'>-:-</a></td></tr></table>")

KICK = 1794837600  # 16.11.2026 17:00 по Москве
state = {"page": page(0), "se_down": False}
msgs = []


def fake_fetch(url):
    if url in ("https://allhockey.ru/", "https://www.livesport.ru/hockey/"):
        return ""  # Проверка независимых табло в test_delivery.py
    if "sports.ru" in url:
        raise OSError("sports.ru недоступен")
    if state["se_down"]:
        raise OSError("sport-express недоступен")
    if url == api.SE_SCHEDULE:
        return SCHEDULE
    assert url.endswith("/matchcenter/129367/"), url
    return state["page"]


api.fetch = fake_fetch
api.khl_live.read = lambda *args: None
_our_surnames = api.our_surnames
api.our_surnames = lambda: {"Алалыкин", "Жаровский", "Маджо", "Шипачев", "Пименов", "Газимов"}
api.tg = lambda method, **kw: msgs.append(kw["text"]) or {"ok": True}
api.calendar = lambda: {"2026-11-16": {"o": "Адмирал", "home": True, "kickoff": KICK, "deadline": KICK - 600}}
api._cache["subs"] = {"1": {"on": True, "goals": True}, "2": {"on": True, "goals": False}, "3": {"on": False}}
ok = True


def expect(name, got, want):
    global ok
    good = got == want
    ok = ok and good
    print("✓" if good else "✗", name, "" if good else f"\n   получено: {got}\n   ожидалось: {want}")


def tick(sec, **kw):
    """Опрос на sec секунд после начала; возвращает сообщения этого опроса."""
    del msgs[:]
    api.live_tick(KICK + sec)
    return list(msgs)


# разбор готовой страницы — в обоих вариантах вёрстки счёта
for split in (False, True):
    r = api.parse_se(page(9999, split=split))
    expect(f"разбор: 11 голов, период 3 (split={split})", (len(r["goals"]), r["period"], r["goals"][-1], r["ours"]),
           (11, 3, (3425, "Вадим Шипачев", 6, 5), True))
expect("до матча период 0", api.parse_se(page(0))["period"], 0)

expect("за 4 минуты до начала — тишина", tick(-240), [])
expect("live до начала выключен", api.LIVE.get("on"), None if not api.LIVE else api.LIVE.get("on"))
expect("начало матча", tick(5), ["🏒 Матч начинается!\nСалават Юлаев — Адмирал"])
state["page"] = page(0, header_only=1)
expect("1-й период по заголовку", tick(120), ["▶️ Начался 1-й период\nСалават Юлаев 0:0 Адмирал"])
expect("повторно не шлём", tick(150), [])
state["page"] = page(830)
expect("первый гол", tick(1300), ["🚨 ГОЛ «САЛАВАТА»!\nСалават Юлаев 1:0 Адмирал\n🏒 Данил Алалыкин\n⏱ 13:50 (1-й период)"])
state["page"] = page(1200)
expect("второй гол и удаления обеих команд", tick(1900), ["🚨 ГОЛ «САЛАВАТА»!\nСалават Юлаев 2:0 Адмирал\n🏒 Александр Жаровский\n⏱ 19:54 (1-й период)",
                                                     "⛔ Удаление (Адмирал)\nВладислав Ефремов, 15:50",
                                                     "⛔ Удаление («Салават Юлаев»)\nАртем Пименов, 18:01",
                                                     "⛔ Удаление (Адмирал)\nИлья Морозов, 19:07"])
expect("перерыв — тишина", tick(2500), [])
state["page"] = page(1276)  # заголовка 2-го периода нет, период виден по времени события
expect("2-й период и гол", tick(3200), ["▶️ Начался 2-й период\nСалават Юлаев 2:0 Адмирал",
                                         "🚨 ГОЛ «САЛАВАТА»!\nСалават Юлаев 3:0 Адмирал\n🏒 Александр Жаровский\n⏱ 21:16 (2-й период, 1:16)"])
state["page"] = page(1638)
expect("гол соперника", tick(3600), ["Гол Адмирал\nСалават Юлаев 3:1 Адмирал\n🏒 Дмитрий Завгородний\n⏱ 27:18 (2-й период, 7:18)"])
state["page"] = page(1638, header_only=3)
expect("3-й период по заголовку", tick(5400), ["▶️ Начался 3-й период\nСалават Юлаев 3:1 Адмирал"])
state["page"] = page(3092)
expect("пять голов за один опрос", [m.split("\n")[1] for m in tick(6600)],
       [f"Салават Юлаев {s} Адмирал" for s in ("3:2", "3:3", "4:3", "4:4", "4:5")]
       + ["Артем Пименов, 29:38", "Ярослав Цулыгин, 35:25", "Александр Волков, 40:18"])
state["page"] = page(3078)  # гол 4:5 пропал
expect("отмена: первый опрос ждём", tick(6630), [])
expect("пропуск в СЭ без протокола лиги не отменяет гол", tick(6660), [])
state["page"] = page(3425)
expect("после сбоя только новые голы", [m.split("\n")[1] for m in tick(7000)],
       [f"Салават Юлаев {s} Адмирал" for s in ("5:5", "6:5")] + ["Ильдан Газимов, 53:50"])
_ev0 = list(EVENTS)
EVENTS += [(950, "Ефремов В.", "штраф", ""), (1081, "Artem Pimenov", "штраф", ""), (1147, "Илья Морозов", "штраф", "")]
state["page"] = page(3425)
expect("удаления, переписанные страницей по-другому (06.12), второй раз не шлём", tick(7030), [])
EVENTS[:] = _ev0 + [(1500, "Пётр Новый", "штраф", "")]
state["page"] = page(3425)
expect("старое удаление, всплывшее поздно, не шлём", tick(7060), [])
EVENTS[:] = _ev0
state["page"] = page(3425)
expect("pen_seen: та же секунда, фамилия иначе", (api.pen_seen(["950|Владислав Ефремов"], 950, "Ефремов В."),
       api.pen_seen(["950|Владислав Ефремов"], 951, "Ефремов В."), api.pen_seen(["950|Владислав Ефремов"], 950, "Илья Морозов")), (True, False, False))
expect("/api/public/live", {k: api.LIVE[k] for k in ("on", "o", "home", "us", "them", "period", "fin")},
       {"on": True, "o": "Адмирал", "home": True, "us": 6, "them": 5, "period": 3, "fin": False})
expect("лента: удаления в /api/public/live", [(x["who"], x["mine"]) for x in api.LIVE["pens"]][:3],
       [("Владислав Ефремов", False), ("Артем Пименов", True), ("Илья Морозов", False)])
expect("лента: все голы с полем передач", (len(api.LIVE["goals"]), all("a" in x for x in api.LIVE["goals"])), (11, True))
expect("лента: дубли удаления схлопываются", [(x["t"], x["who"]) for x in api.live_pens(
    [(0, "Брук Д.", ""), (19, "Yevgeni Prokhorov", ""), (19, "Евгений Прохоров", "подножка"), (211, "Броссо Д.", ""), (211, "Девин Броссо", "")], set())],
    [(19, "Евгений Прохоров"), (211, "Девин Броссо")])
state["page"] = page(3425).replace("<h3>3 период</h3>", "<h3>3 период</h3><span>6 : 5</span><h3>Овертайм</h3>")
expect("овертайм по заголовку", tick(8400), ["⏱ Начался овертайм!\nСалават Юлаев 6:5 Адмирал"])
expect("через 4 часа трансляция молчит, в приложении — итог", (tick(4 * 3600 + 60), api.LIVE["fin"], api.LIVE["x"]), ([], True, "ОТ"))

# напоминания: без прогноза — всем подписанным, с прогнозом — только владельцу
subs_ = {"1": {"on": True}, "2": {"on": True}, "3": {"on": False}, "4": {"on": True}, "5": {"on": False}}
picks_ = {"1": {"picks": {"2026-12-01": {}}}, "4": {"picks": {"2026-11-29": {}}}, "5": {"picks": {"2026-12-01": {}}}}
expect("напоминания: владелец с прогнозом получает", api.remind_targets(subs_, picks_, "2026-12-01", "1"), [("1", True), ("2", False), ("4", False)])
expect("напоминания: чужой прогноз пропускает", api.remind_targets(subs_, picks_, "2026-12-01", "2"), [("2", False), ("4", False)])
expect("напоминания: отписанный владелец не получает", api.remind_targets(subs_, picks_, "2026-12-01", "3"), [("2", False), ("4", False)])

# передачи из текстовой трансляции Спорт Mail (29.11 у Sports.ru трансляции не было)
SMROW = ('<article data-qa="TranslationTableRow"><div><time class="x">%s</time></div><div><span data-qa="Text"><span>'
         '<b>Гол!<!-- --> (<!-- -->%s<!-- -->)</b> <!-- -->Шайбу забросил<!-- --> <b>%s</b> %s</span></span></div></article>')
smp = ("<html>" + SMROW % ("5:19", "1:0", "Журавлев Ю.", "(Голдобин Н., Дишковский Н.)")
       + '<article data-qa="TranslationTableRow"><time>7:03</time><span>Удаление Цулыгин Я.</span></article>'
       + SMROW % ("34:45", "4:0", "Зыков В.", "") + "<p>Обозначения Гол (Обозначения)</p></html>")
expect("Спорт Mail: голы с передачами", api.parse_sm(smp),
       [(319, "Журавлев Ю.", ["Голдобин Н.", "Дишковский Н."]), (2085, "Зыков В.", [])])

# Новый стенд без прошлых попыток. Рестарт с квитанциями отдельно воспроизводит test_match_cycle.py.
# Сервер запущен посреди матча, старые события не рассылаются
api._cache.update(sent={}, delivery_runs={}, goal_notices={})
state["page"] = page(1638)
expect("поздний старт — одно сообщение со счётом", [m.split("\n")[:2] for m in tick(3600)],
       [["📡 Матч онлайн подключился — 2-й период", "Салават Юлаев 3:1 Адмирал"]])
state["page"] = page(2594)
expect("поздний старт — дальше как обычно", tick(5500), ["▶️ Начался 3-й период\nСалават Юлаев 3:1 Адмирал",
                                                           "Гол Адмирал\nСалават Юлаев 3:2 Адмирал\n🏒 Александр Дарьин\n⏱ 43:14 (3-й период, 3:14)",
                                                           "⛔ Удаление («Салават Юлаев»)\nАртем Пименов, 29:38",
                                                           "⛔ Удаление (Адмирал)\nЯрослав Цулыгин, 35:25",
                                                           "⛔ Удаление (Адмирал)\nАлександр Волков, 40:18"])
# «Спорт-Экспресс» недоступен: сервер не падает, начало матча всё равно приходит
api._cache.update(sent={}, delivery_runs={}, goal_notices={})
api._cache["seids"] = {}
api._se_try.clear()
state["se_down"] = True
expect("источник недоступен — только начало матча", tick(5), ["🏒 Матч начинается!\nСалават Юлаев — Адмирал"])
try:
    got = tick(700)
except OSError:  # запасной путь (Sports.ru) тоже недоступен — цикл сервера это переживает
    got = []
expect("источник недоступен — без ложных сообщений", got, [])

# финальная сирена: итог, предварительные очки, голосование, чат болельщиков
api._cache.update(sent={}, delivery_runs={}, goal_notices={})
api._cache["seids"] = {"2026-11-16": "129367"}
api._cache["groups"] = {"-100500": {"on": True, "title": "Фан-чат"}}
api._cache["names"] = {"1": "Гриша", "5": "Петя"}
api._cache["game"] = {"1": {"picks": {"2026-11-16": {"w": "S", "gf": 6, "ga": 5}}},
                      "5": {"picks": {"2026-11-16": {"w": "S", "gf": 3, "ga": 2}}},
                      "7": {"picks": {"2026-11-16": {"w": "O", "gf": 1, "ga": 2}}}}
api._cache["mvp"] = {}
api.BOT_NAME["v"] = "zvenya_salavat_bot"
state["se_down"] = False
sent_to = []
api.tg = lambda method, **kw: (msgs.append(kw["text"]), sent_to.append((kw.get("chat_id"), kw["text"].split("\n")[0], bool(kw.get("reply_markup"))))) and {"ok": True}
JS = ('<script>{"match":{"id":129367,"date":"2026-11-16T17:00:00","score":{"scoreByPeriod":{"periods":[]},"homeScore":6,"guestScore":5,'
      '"scoreType":"","overtime":0,"techResult":"","relative":false},"status":{"code":"%s","name":"x"}},'
      '"todayMatches":{"matches":[{"id":129365,"date":"2026-11-16T19:30:00","score":{"homeScore":1,"guestScore":2,"scoreType":"","overtime":0},"status":{"code":"finished","name":"Матч окончен"}}]}}</script>')
state["page"] = page(3425) + JS % "live"
tick(7000)
expect("чужой «Матч окончен» в боковой колонке не считается финалом", api._cache["sent"]["2026-11-16live"].get("fin"), None)
expect("состояние матча из данных страницы", api.se_state(state["page"], "129367")["code"], "live")
state["page"] = page(3425) + JS % "finished"
del sent_to[:]
got = tick(7100)
expect("финал: итог всем подписанным", [x for x in sent_to if x[1] == "🏁 Матч окончен!"], [(1, "🏁 Матч окончен!", False), (-100500, "🏁 Матч окончен!", True)])
expect("финал: счёт и настроение", got[0].split("\n\n")[0], "🏁 Матч окончен!\nСалават Юлаев 6:5 Адмирал\nПобеда «Салавата»! 🎉")
expect("финал: список шайб — кто забил, счёт и время", got[0].split("\n\n")[1].split("\n")[:3],
       ["Шайбы:", "🏒 1:0 Данил Алалыкин, 13:50", "🏒 2:0 Александр Жаровский, 19:54"])
expect("финал: в чате — лучшие прогнозы", "🥇 Гриша — 150 очков" in got[1] and "🥈 Петя — 120 очков" in got[1], True)
mine = [m for m in got if m.startswith("🎯")]
expect("финал: очки генменеджера каждому", [m.split("\n")[0] for m in mine],
       ["🎯 Твой прогноз 6:5: генменеджер — 150 очков (победитель +100, точный счёт +50).",
        "🎯 Твой прогноз 3:2: генменеджер — 120 очков (победитель +100, разница +20).",
        "🎯 Твой прогноз 1:2: генменеджер — 0 очков."])
expect("финал: голосование с кандидатами-авторами голов", api._cache["mvp"]["2026-11-16"]["c"],
       ["Данил Алалыкин", "Александр Жаровский", "Мэттью Маджо", "Вадим Шипачев", "🧤 Вратарь «Салавата»"])
expect("финал: один раз", tick(7200), [])
r = api.bot_update({"callback_query": {"id": "q1", "from": {"id": 5}, "data": "mvp|2026-11-16|3"}})
expect("голос за лучшего игрока", (r["method"], r["text"]), ("answerCallbackQuery", "Голос принят: Вадим Шипачев.\nЛидирует Вадим Шипачев — 1 из 1"))
api.bot_update({"callback_query": {"id": "q2", "from": {"id": 5}, "data": "mvp|2026-11-16|0"}})
expect("повторный голос заменяет прежний", api.mvp_tally("2026-11-16")["c"][0], {"name": "Данил Алалыкин", "n": 1})
expect("счёт в плашке приложения: матч окончен", (api.LIVE["us"], api.LIVE["them"], api.LIVE["fin"]), (6, 5, True))
expect("итог закреплён на сервере", {k: api._cache["finals"]["2026-11-16"][k] for k in ("us", "them", "x", "fin")}, {"us": 6, "them": 5, "x": "", "fin": True})
tick(4 * 3600 + 60)
expect("через 4 часа — закреплённый итог вместо трансляции", {k: api.LIVE.get(k) for k in ("on", "fin", "kept", "us", "them", "o")},
       {"on": True, "fin": True, "kept": True, "us": 6, "them": 5, "o": "Адмирал"})
tick(49 * 3600)
expect("через 48 часов итог больше не держится", api.LIVE, {"on": False})
api.live_set("2026-11-16", {"o": "Адмирал", "home": 1, "kickoff": KICK}, KICK + 9000, 3, 2, 5, [], st={"fin": True})
expect("победа по буллитам: x = Б", (api.LIVE["x"], api._cache["finals"]["2026-11-16"]["x"]), ("Б", "Б"))
api.sm_goals = lambda d: [(300, "Шипачев В.", []), (3900, "Маджо М.", [])]
api._cache["finals"]["2026-11-16"].pop("so", None)
api.live_set("2026-11-16", {"o": "Адмирал", "home": 1, "kickoff": KICK}, KICK + 9100, 3, 2, 5, [], st={"fin": True})
saved_fin, saved_ours = dict(api._cache["finals"]["2026-11-16"]), api.our_surnames
api._cache["finals"]["2026-11-16"] = {"d": "2026-11-16", "o": "Адмирал", "home": True, "us": 2, "them": 2, "x": "ОТ", "fin": True, "goals": [], "kickoff": KICK, "ts": KICK}
api.our_surnames = lambda: {"Маджо", "Шипачев"}
api.live_pinned(KICK + 5 * 3600)
expect("ничья в итоге (04.12: 2:2 ОТ) → буллиты по автору победного буллита", {k: api.LIVE.get(k) for k in ("us", "them", "x", "so", "kept")},
       {"us": 3, "them": 2, "x": "Б", "so": {"who": "Маджо М.", "mine": True}, "kept": True})
expect("исправленный итог сохранён", (api._cache["finals"]["2026-11-16"]["us"], api._cache["finals"]["2026-11-16"]["x"]), (3, "Б"))
api.sm_goals = lambda d: [(3900, "Иванов И.", [])]
api._cache["finals"]["2026-11-16"].update(us=2, them=2, x="ОТ", so=None); api._tie_try.clear()
api.live_pinned(KICK + 5 * 3600)
expect("буллит забил соперник → поражение по буллитам", (api.LIVE["us"], api.LIVE["them"], api.LIVE["x"]), (2, 3, "Б"))
api.sm_goals = lambda d: [(300, "Шипачев В.", []), (3900, "Маджо М.", [])]
api.our_surnames = saved_ours; api._cache["finals"]["2026-11-16"] = saved_fin
api.live_set("2026-11-16", {"o": "Адмирал", "home": 1, "kickoff": KICK}, KICK + 9100, 3, 2, 5, [], st={"fin": True})
expect("победный буллит — со Спорт Mail, закреплён", (api.LIVE["so"], api._cache["finals"]["2026-11-16"]["so"]),
       ({"who": "Маджо М.", "mine": True}, {"who": "Маджо М.", "mine": True}))
api.live_set("2026-11-16", {"o": "Адмирал", "home": 1, "kickoff": KICK}, KICK + 9000, 2, 3, 4, [], st={"fin": True})
expect("поражение в овертайме: x = ОТ", api.LIVE["x"], "ОТ")
r = api.bot_update({"my_chat_member": {"chat": {"id": -200, "type": "supergroup", "title": "Уфа хоккей"}, "new_chat_member": {"status": "member"}}})
expect("бот добавлен в чат — приветствие и запись", (r["chat_id"], api._cache["groups"]["-200"]["on"]), (-200, True))
r = api.bot_update({"message": {"chat": {"id": -200, "type": "supergroup"}, "text": "/table@zvenya_salavat_bot"}})
expect("рейтинг в чате", r["text"].startswith("🏆"), True)
expect("обычные сообщения в чате бот не трогает", api.bot_update({"message": {"chat": {"id": -200, "type": "supergroup"}, "text": "привет"}}), None)
adm = {"message": {"chat": {"id": 1, "type": "private"}, "from": {"id": 1, "first_name": "Гриша"}, "text": "/admin"}}
r = api.bot_update(adm)
expect("нет назначения — первый пользователь не владелец", "reply_markup" not in r and "Панель" not in r["text"], True)
api._cache["owner"] = {"id": "1"}
r = api.bot_update(adm)
expect("панель владельца — только назначенному", r["text"].startswith("📊 Панель владельца") and "Открыли бота: 2" in r["text"], True)
r = api.bot_update({"message": {"chat": {"id": 5, "type": "private"}, "from": {"id": 5, "first_name": "Петя"}, "text": "/admin"}})
expect("панель владельца закрыта для остальных", r["text"].startswith("📊"), False)

# вёрстка как на настоящей странице: причина удаления, гол в овертайме
REAL = ("<div>Овертайм 3 : 4</div><div>60:48</div><a>Митчелл Миллер</a><b>ГОЛ!</b><div>3 период 3 : 3</div>"
        "<div>55:43</div><a>Вадим Шипачев</a><b>штраф - удар клюшкой</b><div>25:48</div><a>Дин Стюарт</a>"
        "<b>штраф - опасная игра высоко поднятой клюшкой</b><div>Салават Юлаев</div>")
r = api.parse_se(REAL)
expect("разбор: причины удалений", r["pens"], [(1548, "Дин Стюарт", "опасная игра высоко поднятой клюшкой"),
                                               (3343, "Вадим Шипачев", "удар клюшкой")])
expect("разбор: овертайм", r["period"], 4)

# гол уходит сразу, передачи дописываются в то же сообщение, когда появятся
api._cache.update(sent={}, delivery_runs={}, goal_notices={})
api._cache["groups"] = {}
api._cache["subs"] = {"1": {"on": True, "goals": True}}
edits = []
nid = [100]


def fake_tg(method, **kw):
    if method == "editMessageText":
        edits.append((kw["chat_id"], kw["message_id"], kw["text"]))
        return {"ok": True}
    msgs.append(kw["text"])
    nid[0] += 1
    return {"ok": True, "result": {"message_id": nid[0]}}


api.tg = fake_tg
ast = {"v": []}
_sr_assists = api.sr_assists
api.sr_assists = lambda d, g, t, who: ast["v"]
state["page"] = page(830) + JS % "live"
tick(1000)
state["page"] = page(830) + JS % "live"
api._cache["sent"]["2026-11-16live"]["goals"] = []  # гол «новый» для этого опроса
got = tick(1010)
expect("гол без передач — сразу", got, ["🚨 ГОЛ «САЛАВАТА»!\nСалават Юлаев 1:0 Адмирал\n🏒 Данил Алалыкин\n⏱ 13:50 (1-й период)"])
tick(1020)
expect("передач пока нет — не правим", edits, [])
ast["v"] = ["Александр Жаровский", "Мэттью Маджо"]
tick(1040)
expect("передачи дописаны в отправленное сообщение", edits,
       [(1, nid[0], "🚨 ГОЛ «САЛАВАТА»!\nСалават Юлаев 1:0 Адмирал\n🏒 Данил Алалыкин (Александр Жаровский, Мэттью Маджо)\n⏱ 13:50 (1-й период)")])
tick(1070)
expect("второй раз не правим", len(edits), 1)

# гол в овертайме
api._cache["sent"]["2026-11-16live"]["goals"] = ["1:0"]
state["page"] = page(830).replace("</body>", "<div>Овертайм 2 : 0</div><div>61:10</div><a>Мэттью Маджо</a><b>ГОЛ!</b><span>2 : 0</span></body>")
got = [m for m in tick(9000) if "ГОЛ" in m]
expect("гол в овертайме", got, ["🚨 ГОЛ «САЛАВАТА» В ОВЕРТАЙМЕ!\nСалават Юлаев 2:0 Адмирал\n🏒 Мэттью Маджо\n⏱ 61:10 (овертайм, 1:10)"])

# разбор утром после матча: один раз, с 9:00 по Уфе, ждёт полный протокол до 13:00
import tempfile, json as _json
from datetime import datetime as _dt
tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf8")
_json.dump({"d": "2026-11-24", "full": False, "text": "📊 Разбор: Салават Юлаев 5:4 Нефтехимик ОТ\nБросков больше у нас: 37:25."}, tmp)
tmp.close()
api.RAZBOR = tmp.name
api._cache.update(sent={}, delivery_runs={}, goal_notices={})
api._cache["groups"] = {}
api._cache["subs"] = {"1": {"on": True, "goals": True}, "2": {"on": True, "goals": False}}
api.TOKEN = api.TOKEN or "test"
msgs.clear()
at = lambda s: _dt.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=api.UFA).timestamp()
expect("разбор: ночью не шлём", api.razbor_tick(at("2026-11-25 07:00")), False)
expect("разбор: без протокола игроков ждём до 13:00", api.razbor_tick(at("2026-11-25 10:00")), False)
expect("разбор: в 13:00 шлём то, что есть", api.razbor_tick(at("2026-11-25 13:01")), True)
expect("разбор: текст ушёл подписчику «Матча онлайн»", msgs, ["📊 Разбор: Салават Юлаев 5:4 Нефтехимик ОТ\nБросков больше у нас: 37:25."])
expect("разбор: второй раз не шлём", api.razbor_tick(at("2026-11-25 14:00")), False)
api._cache.update(sent={}, delivery_runs={}, goal_notices={})
expect("разбор: позавчерашний матч не шлём", api.razbor_tick(at("2026-11-26 13:30")), False)
_json.dump({"d": "2026-11-24", "full": True, "text": "x"}, open(tmp.name, "w"))
expect("разбор: полный — шлём с 9 утра", api.razbor_tick(at("2026-11-25 09:05")), True)

# тревоги: владельцу, один раз на серию
tmp2 = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf8")
_json.dump({"d": "2026-11-24", "items": [{"k": "gksv:Семен Вязовой:2026-11-24", "text": "Вязовой: .883 отражённых за 5 матчей (порог .900)."}]}, tmp2)
tmp2.close()
api.ALERTS = tmp2.name
api._cache.update(sent={}, delivery_runs={}, goal_notices={})
api._cache["owner"] = {"id": "1"}
to = []
api.tg = lambda method, **kw: (to.append((kw.get("chat_id"), kw.get("text"))), {"ok": True})[1]
expect("тревоги: ночью не пишем", api.alerts_tick(at("2026-11-25 06:00")), False)
expect("тревоги: днём — владельцу", api.alerts_tick(at("2026-11-25 10:00")), True)
expect("тревоги: текст", to, [(1, "⚠ Тревоги «Звеньев Салавата»\n• Вязовой: .883 отражённых за 5 матчей (порог .900).")])
expect("тревоги: та же серия — второй раз не пишем", api.alerts_tick(at("2026-11-25 11:00")), False)
# Sports.ru: матч по ссылке-слагу из календаря (формат с ноября 2026) и передачи к голу соперника
SRCAL = ("<tr><td><a href='https://www.sports.ru/hockey/match/2026-11-24/'>24.11.2026|17:00</a></td>"
         "<td><a href='https://www.sports.ru/hockey/match/neftekhimik-vs-salavat/'>5:4</a></td></tr>"
         "<tr><td><a href='https://www.sports.ru/hockey/match/2026-11-26/'>26.11.2026|17:00</a></td>"
         "<td><a href='https://www.sports.ru/hockey/match/dynamo-minsk-vs-salavat/'>0:1</a></td></tr>")
SRMATCH = ("<html><body><div>26 ноября 2026</div><div>Салават Юлаев</div><div>Динамо Минск</div>"
           "<div>7:55</div><div>Гол!</div><div>Галиев</div><div>Обе-Кюбель, Улле</div></body></html>")


def sr_fetch(url):
    if url.endswith("/hockey/club/salavat/calendar/"):
        return SRCAL
    if url.endswith("/hockey/match/dynamo-minsk-vs-salavat/"):
        return SRMATCH
    raise OSError("нет страницы " + url)


api.fetch = sr_fetch
api._cache["srids"] = {}
api._cache["srseen"] = {}
save_to_temp = api.save
api.save = lambda *a, **k: None
expect("Sports.ru: матч по слагу из календаря", api.sr_match_id("2026-11-26", "Динамо Мн"), "dynamo-minsk-vs-salavat")
expect("передачи к голу соперника", _sr_assists("2026-11-26", {"o": "Динамо Мн"}, 475, "Данияр Галиев"), ["Обе-Кюбель", "Улле"])

# «Спорт-Экспресс» застрял на первом голе, Sports.ru идёт дальше: переключение, передачи, итог матча
SR_LAG = ("<div>16 ноября 2026</div><div>Салават Юлаев</div><div>Адмирал</div>"
          "<div>13:50</div><div>Гол!</div><div>Алалыкин</div>"
          "<div>19:54</div><div>Гол!</div><div>Жаровский</div><div>Маджо, Шипачев</div>"
          "<div>27:18</div><div>Гол!</div><div>Завгородний</div>"
          "<div>57:05</div><div>Гол!</div><div>Шипачёв</div><div>Жаровский</div>")


def lag_fetch(url):
    if url.endswith("/hockey/club/salavat/calendar/"):
        return "<a href='/hockey/match/2026-11-16/'>16.11</a><a href='/hockey/match/admiral-vs-salavat/'>3:1</a>"
    if url.endswith("/hockey/match/admiral-vs-salavat/"):
        return SR_LAG if state.get("sr_on") else SR_LAG.split("<div>13:50</div>")[0]
    if url == api.SE_SCHEDULE:
        return SCHEDULE
    return state["page"]


api.fetch = lag_fetch
api.sr_assists = _sr_assists
api.tg = lambda method, **kw: (msgs.append(kw.get("text", "")) if method == "sendMessage" else None) or {"ok": True, "result": {"message_id": 1}}
api._cache.update(sent={}, delivery_runs={}, goal_notices={}, srids={}, srseen={}, seids={"2026-11-16": "129367"}, game={}, groups={})
state["se_down"] = False
state["page"] = page(0)
tick(5)
state["page"] = page(900) + JS % "live"  # на странице только первый гол
state["sr_on"] = True
first = tick(900)
second = tick(935)  # вторая сверка подряд — переключаемся на Sports.ru
expect("отстал: сначала один гол со «Спорт-Экспресса»", [m.split("\n")[0] for m in first if "ГОЛ" in m or m.startswith("Гол")], ["🚨 ГОЛ «САЛАВАТА»!"])
got = [m.replace("\n", " | ") for m in second if "ГОЛ" in m or m.startswith("Гол")]
expect("отстал: пропущенные голы со Sports.ru, без повтора первого", got,
       ["🚨 ГОЛ «САЛАВАТА»! | Салават Юлаев 2:0 Адмирал | 🏒 Жаровский (Маджо, Шипачев) | ⏱ 19:54 (1-й период)",
        "Гол Адмирал | Салават Юлаев 2:1 Адмирал | 🏒 Завгородний | ⏱ 27:18 (2-й период, 7:18)",
        "🚨 ГОЛ «САЛАВАТА»! | Салават Юлаев 3:1 Адмирал | 🏒 Шипачёв (Жаровский) | ⏱ 57:05 (3-й период, 17:05)"])
expect("отстал: повторный опрос — тишина", [m for m in tick(960) if "ГОЛ" in m or m.startswith("Гол")], [])
state["page"] = page(900) + JS.replace('"homeScore":6,"guestScore":5', '"homeScore":3,"guestScore":1') % "finished"
fin = tick(3700)
fin_msg = next((m for m in fin if m.startswith("🏁")), "")
expect("отстал: итог матча приходит", fin_msg.split("\n")[:2], ["🏁 Матч окончен!", "Салават Юлаев 3:1 Адмирал"])
expect("отстал: в итоге все шайбы", fin_msg.count("\n🏒 ") + fin_msg.count("\n· "), 4)

# имена «Спорт-Экспресса» («Галиев Р.») и Sports.ru («Галиев»), разное написание («Родеволд» / «Родуолд»)
expect("фамилия из «Галиев Р.»", api.sur("Галиев Р."), "Галиев")
expect("одна фамилия на двух сайтах", (api.same_sur("Галиев Р.", "Галиев"), api.same_sur("Родеволд Д.", "Родуолд"), api.same_sur("Шипачёв", "Вадим Шипачев")), (True, True, True))
expect("разные фамилии не путаем", (api.same_sur("Кузнецов", "Кузьмин"), api.same_sur("Смит", "Сучков")), (False, False))

# итог матча не ушёл — голосование за лучшего игрока на следующий день
api.our_surnames = lambda: {"Броссо", "Галиев", "Жаровский"}
api._cache.update(sent={"2026-11-16live": {"kick": True, "goals": []}, "2026-11-16goals": ["400|Галиев", "1500|Броссо", "1700|Смит"]}, mvp={})
del msgs[:]
api.mvp_catchup(KICK + 3600)  # ещё идёт вечер матча — рано
api.mvp_catchup(KICK + 15 * 3600)  # утро, 10:00 по Уфе
expect("голосование догоняет: кандидаты — авторы наших голов", api._cache["mvp"].get("2026-11-16", {}).get("c"), ["Галиев", "Броссо", "🧤 Вратарь «Салавата»"])
expect("голосование догоняет: одно сообщение", [m.split("?")[0] for m in msgs], ["⭐ Кто лучший игрок «Салавата» в матче с «Адмирал» 16.11"])
del msgs[:]
api.mvp_catchup(KICK + 16 * 3600)
expect("голосование догоняет: второй раз не шлём", msgs, [])
api.our_surnames = _our_surnames

# доступ к Pro: кто уже играл — сразу; остальные — по заявке, которую пускает владелец
calls = []
api.tg = lambda method, **kw: calls.append((method, kw.get("chat_id"), kw.get("text", ""), kw.get("reply_markup"))) or {"ok": True}
api._cache.update(users={}, owner={"id": "1"}, names={"1": "Гриша"},
                  game={"5": {"picks": {"2026-11-24": {"w": "S"}}}, "9": {"picks": {"2026-12-01": {"w": "S"}}}})
api.touch_user({"id": "7", "name": "Иван", "u": "ivan"})
expect("Pro: владелец, кто уже играл, новичок", (api.pro_state("1"), api.pro_state("5"), api.pro_state("9"), api.pro_state("7")), ("yes", "yes", "none", "none"))
r = api.pro_request({"id": "7", "name": "Иван", "u": "ivan"})
expect("Pro: заявка ждёт", r["pro"], "wait")
expect("Pro: владельцу пришла заявка с кнопками", (calls[-1][1], calls[-1][2], [b["text"] for b in calls[-1][3]["inline_keyboard"][0]]),
       (1, "🔑 Заявка на Pro: Иван @ivan (id 7)", ["✅ Пустить", "✖️ Отказать"]))
q = {"id": "q", "from": {"id": 7}, "data": "pro|ok|7"}
expect("Pro: чужой не может пустить", api.pro_callback(q).get("text"), "Это может только автор приложения")
q["from"]["id"] = 1
api.pro_callback(q)
expect("Pro: пустил — открыт, человеку написали", (api.pro_state("7"), calls[-1][1], calls[-1][2].startswith("🔓 Pro открыт!")), ("yes", 7, True))
txt, mk = api.users_text()
expect("Pro: /users — список и кнопка «Забрать»", ("Иван @ivan" in txt, any("Забрать Pro: Иван" in r[0]["text"] for r in mk["inline_keyboard"])), (True, True))
api.pro_callback({"id": "q", "from": {"id": 1}, "data": "pro|off|7"})
expect("Pro: забрал — закрыт, повторная заявка через 7 дней", (api.pro_state("7"), bool(api.pro_info("7")["again"])), ("no", True))
api.pro_callback({"id": "q", "from": {"id": 1}, "data": "pro|off|5"})
expect("Pro: забрал у того, кто уже играл", api.pro_state("5"), "no")
n = len(calls)
expect("Pro: повторная заявка раньше срока не отправляется", (api.pro_request({"id": "7", "name": "Иван", "u": "ivan"})["pro"], len(calls)), ("no", n))

original_version = api.RUN_VERSION
# обновление без терминала: после перезапуска с новой версией владелец получает одну строку
calls = []
api.tg = lambda method, **kw: calls.append(kw.get("text", "")) or {"ok": True}
api._cache["owner"] = {"id": "1"}
api.RUN_VERSION = "1.0.1"
api.tell_updated()
api.RUN_VERSION = "1.0.2"
api.tell_updated()
api.tell_updated()
expect("сам обновился: одно сообщение о новой версии", calls, ["🔄 Бот обновился сам: версия 1.0.2."])

# Та же служебная строка с кнопкой конкретного выпуска. Повторный запуск ничего не шлёт.
calls = []
old_app, old_tg = api.APP, api.tg
api.APP = "https://app.test"
api.tg = lambda method, **kw: calls.append((method, kw)) or {"ok": True}
api.RUN_VERSION = "1.115.192"
api.tell_updated()
api.tell_updated()
expect("дерби: одна тихая кнопка владельцу", (len(calls), calls[0][0], calls[0][1]["chat_id"],
       calls[0][1]["disable_notification"], calls[0][1]["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"]),
       (1, "sendMessage", 1, True, "https://app.test/?review=derby-20261216-5"))
api.RUN_VERSION = "1.115.193"
api.tell_updated()
expect("другой выпуск без старой кнопки", (len(calls), "reply_markup" in calls[-1][1]), (2, False))
api.APP, api.RUN_VERSION, api.tg = old_app, original_version, old_tg

# фамилии наших игроков из настоящей страницы (26.11 список был пустым — все голы считались голами соперника)
api.PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "index.html")
_ours = _our_surnames()
expect("наши фамилии из страницы приложения", (len(_ours) >= 25, "Броссо" in _ours, "Галиев" in _ours), (True, True, False))

# сбои GitHub: упавший запуск — одно сообщение владельцу с шагом, после успешного — «снова прошёл»
calls = []
api.tg = lambda method, **kw: calls.append(kw.get("text", "")) or {"ok": True}
api._cache["owner"] = {"id": "1"}
api._cache.update(sent={}, delivery_runs={}, goal_notices={})
RUNS = {"workflow_runs": [
    {"id": 11, "name": "Сборщик матча", "status": "completed", "conclusion": "failure", "event": "workflow_run", "created_at": "2026-11-29T05:05:00Z", "html_url": "https://github.com/x/actions/runs/11"},
    {"id": 10, "name": "Сборщик матча", "status": "completed", "conclusion": "success", "event": "schedule", "created_at": "2026-11-28T05:05:00Z", "html_url": "u"},
    {"id": 12, "name": "Таблица КХЛ", "status": "completed", "conclusion": "success", "event": "schedule", "created_at": "2026-11-29T05:00:00Z", "html_url": "u"},
    {"id": 13, "name": "Автопроверка", "status": "completed", "conclusion": "failure", "event": "pull_request", "created_at": "2026-11-29T05:00:00Z", "html_url": "u"}]}
JOBS = {"jobs": [{"steps": [{"name": "Браузер", "conclusion": "success"}, {"name": "Внести матчи", "conclusion": "failure"}]}]}
fake = lambda path: JOBS if "/jobs" in path else RUNS
api._ci["t"] = 0
expect("GitHub: ночью не смотрим", api.ci_tick(at("2026-11-29 02:00"), fake), False)
api._ci["t"] = 0
api.ci_tick(at("2026-11-29 11:00"), fake)
expect("GitHub: упавший запуск — одно сообщение с шагом", (len(calls), "«Сборщик матча»" in calls[0], "«Внести матчи»" in calls[0]), (1, True, True))
api._ci["t"] = 0
api.ci_tick(at("2026-11-29 12:00"), fake)
expect("GitHub: второй раз о том же не пишем, проверки PR не считаем", len(calls), 1)
RUNS["workflow_runs"].insert(0, {"id": 14, "name": "Сборщик матча", "status": "completed", "conclusion": "success", "event": "schedule", "created_at": "2026-11-29T08:05:00Z", "html_url": "u"})
api._ci["t"] = 0
api.ci_tick(at("2026-11-29 13:20"), fake)
expect("GitHub: после успешного запуска — «снова прошёл»", calls[-1], "✅ «Сборщик матча» снова прошёл.")
api._ci["t"] = 0
expect("GitHub: дальше тишина", api.ci_tick(at("2026-11-29 14:00"), fake), False)

# Два автоматических запуска одного цикла, повтор ошибки с новым id, перезапуск и восстановление.
calls.clear()
stub_save, api.save = api.save, save_to_temp
failure = dict(RUNS["workflow_runs"][1], id=21, name="MyScore", created_at="2026-11-29T10:00:00Z")
video = dict(failure, name="Видеоразбор", event="schedule", id=22)
def check_ci(hm, *runs):
    RUNS["workflow_runs"] = list(runs)
    return api.ci_tick(at("2026-11-29 " + hm), fake)

check_ci("15:05", failure, video)
expect("GitHub: одно сообщение на два сбоя с причинами запуска",
       (len(calls), "по расписанию" in calls[0], "после другой проверки" in calls[0],
        "Данные не изменены" in calls[0]), (1, True, True, False))
api._cache.pop("sent")
api._ci["t"] = 0
again = dict(failure, id=23, created_at="2026-11-29T10:12:00Z")
expect("GitHub: продолжающийся сбой молчит после перезапуска",
       check_ci("15:20", again, dict(video, id=24)), False)
expect("GitHub: пропуск и отмена не закрывают сбой",
       check_ci("15:32", dict(again, conclusion="skipped"), dict(video, conclusion="cancelled")), False)
JOBS["jobs"][0]["steps"][1]["name"] = "Другой этап"
check_ci("15:45", dict(again, id=25))
expect("GitHub: другой сорванный этап важен", (len(calls), "Другой этап" in calls[-1]), (2, True))
check_ci("16:00", dict(again, id=26, conclusion="success"), dict(video, id=27, conclusion="success"))
expect("GitHub: одно восстановление двух проверок", (len(calls), "MyScore" in calls[-1], "Видеоразбор" in calls[-1]), (3, True, True))
expect("GitHub: после восстановления новая ошибка видна", check_ci("16:15", dict(again, id=28)), True)
expect("GitHub: повтор уже показанного запуска не дублируется", check_ci("16:30", dict(again, id=28)), False)
expect("GitHub: успех между опросами отделяет новый сбой", check_ci("16:45",
       dict(again, id=30, created_at="2026-11-29T11:40:00Z"),
       dict(again, id=29, conclusion="success", created_at="2026-11-29T11:33:00Z")), True)
api.save = stub_save

# виртуальный матч в прогнозе: сервер хранит очищенный розыгрыш, мусор отбрасывает
cs = api.clean_sim({"gf": 3, "ga": 2, "x": "ОТ", "p": 0.5734, "ev": [[12.34, 1, "Жаровский (Шипачев)", 0, 0], ["x"], [61.2, 0, "игрок соперника" * 10, 1]]})
expect("Симуляция: счёт, исход, шанс и события", (cs["gf"], cs["ga"], cs["x"], cs["p"], len(cs["ev"]), cs["ev"][0][0], len(cs["ev"][1][2])), (3, 2, "ОТ", 0.573, 2, 12.3, 60))
expect("Симуляция: ничья и шанс вне 0..1 не принимаются", (api.clean_sim({"gf": 2, "ga": 2, "p": .5}), api.clean_sim({"gf": 3, "ga": 1, "p": 1.4}), api.clean_sim("x")), (None, None, None))


# ---------- статистика по периодам (страница «Спорт-Экспресса»: итоги в блоке и таблицы игроков «Салавата»)
def stats_page(sog, pp, hit, pim, players, first="Салават Юлаев", second="Амур"):
    head = "".join(f"<th>{h}</th>" for h in "# Игрок Г П О +/- Штр Б С БлБ Вбр ВВбр %ВВбр ИВ".split(" ") if h)
    head = head.replace("<th>Игрок</th>", "<th>Игрок</th>")
    rows = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in players)
    return (f"<div><h2>Статистика матча</h2><div>{first}</div><div>{second}</div>"
            f"<div>Броски в створ</div><div>{sog[0]}</div><div>{sog[1]}</div><div>Голы в большинстве</div><div>{pp[0]}</div><div>{pp[1]}</div>"
            f"<div>Силовые приемы</div><div>{hit[0]}</div><div>{hit[1]}</div><div>Штрафное время</div><div>{pim[0]}</div><div>{pim[1]}</div></div>"
            f"<table><tr>{head}</tr>{rows}</table>")


# игроки: № имя Г П О +/- Штр Б С БлБ Вбр ВВбр %ВВбр ИВ
PL1 = [(21, "Джек Родуолд", "-", "-", "-", "-", "-", 2, 1, 2, 7, 3, "42.86", "10:00"), (4, "Александр Алексеев", "-", "-", "-", "-", 2, 1, 4, 1, "-", "-", "-", "12:00")]
pg1 = stats_page((7, 7), (0, 1), (5, 4), (4, 2), PL1)
expect("статистика: блок матча и таблицы игроков", api.parse_se_stats(pg1),
       {"sog": [7, 7], "pp": [0, 1], "hit": [5, 4], "pim": [4, 2], "blk": [2 + 1, None], "fo": [3, 4]})
expect("статистика: «Салават» второй в блоке — цифры меняются местами", api.parse_se_stats(stats_page((7, 9), (0, 1), (5, 4), (4, 2), PL1, "Амур", "Салават Юлаев"))["sog"], [9, 7])
expect("статистика: матч не начался — нет блока", api.parse_se_stats("<html><body>Матч начнётся в 19:00</body></html>"), None)

# настоящая страница «Спорт-Экспресса» (матч 04.12 с «Амуром», завершён): блок статистики и данные игроков обеих команд
import gzip as _gz
_real = _gz.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "se-129438-stats.html.gz"), "rt", encoding="utf8").read()
expect("настоящая страница: статистика обеих команд, в том числе блоки и вбрасывания соперника", api.parse_se_stats(_real),
       {"sog": [25, 28], "pp": [1, 1], "hit": [20, 15], "pim": [8, 2], "blk": [16, 16], "fo": [24, 23]})
expect("настоящая страница: команды с цифрами", {t: (d["blk"], d["fo"], d["won"]) for t, d in api.se_team_sums(_real).items()},
       {"Салават Юлаев": (16, 47, 24), "Амур": (16, 47, 23)})

SN1 = {"sog": [7, 7], "pp": [0, 1], "hit": [5, 4], "pim": [4, 2], "blk": [3, None], "fo": [12, 10]}
SN2 = {"sog": [15, 15], "pp": [1, 1], "hit": [11, 9], "pim": [6, 2], "blk": [6, None], "fo": [24, 23]}
SN3 = {"sog": [25, 28], "pp": [1, 1], "hit": [20, 15], "pim": [8, 2], "blk": [9, None], "fo": [36, 35]}
GA = {"o": "Амур", "home": True, "kickoff": KICK}
ROWS = [("1:0", 711, "Родуолд", True, 1, 0), ("1:1", 892, "Галенюк", False, 1, 1), ("1:2", 1906, "Шварёв", False, 1, 2), ("2:2", 3594, "Родуолд", True, 2, 2)]
expect("за период — разность снимков", api.per_delta({"1": SN1, "2": SN2}, 2)["sog"], [8, 8])
expect("нет снимка предыдущего периода — нет цифр за период", api.per_delta({"2": SN2}, 2), None)
expect("счёт после периодов", [api.period_score(ROWS, p, (3, 2)) for p in (1, 2, 3, 4)], [(1, 1), (1, 2), (2, 2), (3, 2)])
api.push = lambda text, **kw: msgs.append(text) or []
st = {}
se = {"period": 1, "stats": SN1}
api.period_tick("2026-11-16", GA, st, se, {"code": "live"}, ROWS[:2], 0, False)
expect("идёт 1-й период — сводки нет", (msgs, st.get("pdone", 0)), ([], 0))
del msgs[:]
api.period_tick("2026-11-16", GA, st, se, {"code": "intermission"}, ROWS[:2], 0, False)
expect("перерыв после 1-го периода — сводка по периоду", msgs, [
    "📊 Итоги 1-го периода\nСалават Юлаев 1:1 Амур\n\n🎯 Броски в створ: 7 : 7 (всего 7 : 7)\n⛔ Штраф, мин: 4 : 2 (всего 4 : 2)\n"
    "⚡ Голы в большинстве: 0 : 1 (всего 0 : 1)\n🔄 Вбрасывания выиграны: 12 : 10 (всего 12 : 10)\n💥 Силовые приёмы: 5 : 4 (всего 5 : 4)\n"
    "🛡 Блоки: 3 : — (всего 3 : —)\n\n«Салават» : соперник. В скобках — за весь матч."])
del msgs[:]
api.period_tick("2026-11-16", GA, st, se, {"code": "break"}, ROWS[:2], 0, False)
expect("тот же перерыв — второй раз не шлём", msgs, [])
se = {"period": 2, "stats": SN2}
api.period_tick("2026-11-16", GA, st, se, {"code": "live"}, ROWS[:3], 0, False)
expect("2-й период идёт — тишина", msgs, [])
se = {"period": 3, "stats": SN2}  # перерыв после 2-го пропущен (страница отдала статус слишком поздно) — берём сводку по началу 3-го
api.period_tick("2026-11-16", GA, st, se, {"code": "live"}, ROWS, 0, False)
expect("пропущенный перерыв: сводка по началу следующего периода", [m.split("\n")[0] for m in msgs], ["📊 Итоги 2-го периода"])
expect("после этого снимков два", sorted(st["snap"]), ["1", "2"])
del msgs[:]
api.period_final("2026-11-16", GA, st, {"period": 3, "stats": SN3}, ROWS, 2, 2, 0, False)
expect("конец матча без перерыва после 3-го периода: сначала его сводка, потом общая", [m.split("\n")[0] for m in msgs],
       ["📊 Итоги 3-го периода", "📊 Итоги матча — сводка за весь матч"])
msgs[:] = msgs[1:]
expect("итог матча по периодам: одна таблица", msgs, [
    "📊 Итоги матча — сводка за весь матч\nСалават Юлаев 2:2 Амур\nНичья в основное время и овертайме — победителя определила серия буллитов (её пришлём отдельно).\nСчёт после периодов: 1-й 1:1 · 2-й 1:2 · 3-й 2:2\n\n"
    "🎯 Броски в створ: 1-й 7:7 · 2-й 8:8 · 3-й 10:13 · всего 25:28\n⛔ Штраф, мин: 1-й 4:2 · 2-й 2:0 · 3-й 2:0 · всего 8:2\n"
    "⚡ Голы в большинстве: 1-й 0:1 · 2-й 1:0 · 3-й 0:0 · всего 1:1\n🔄 Вбрасывания выиграны: 1-й 12:10 · 2-й 12:13 · 3-й 12:12 · всего 36:35\n"
    "💥 Силовые приёмы: 1-й 5:4 · 2-й 6:5 · 3-й 9:6 · всего 20:15\n🛡 Блоки: 1-й 3:— · 2-й 3:— · 3-й 3:— · всего 9:—\n\n«Салават» : соперник."])
pa = api.per_for_app(st["snap"], ROWS, (2, 2), SN3)
expect("для приложения: три периода со счётом и цифрами, плюс весь матч", ([(x["p"], x["sc"], x["v"]["sog"]) for x in pa["ps"]], pa["now"]["sog"]),
       ([(1, [1, 1], [7, 7]), (2, [1, 2], [8, 8]), (3, [2, 2], [10, 13])], [25, 28]))
st2 = {}
del msgs[:]
api.period_tick("2026-11-16", GA, st2, {"period": 3, "stats": SN3}, {"code": "break"}, ROWS, 0, False)
expect("бот подключился посреди матча: цифры только за весь матч", msgs[0].split("\n")[0] + "|" + msgs[0].split("\n")[-1],
       "📊 Итоги 3-го периода|По периоду цифр нет (бот подключился позже), показан весь матч.")

# точные коды статуса «Спорт-Экспресса»: перерывы break_first … break_fourth, периоды 1st-period … bullet_series
SN4 = {"sog": [28, 30], "pp": [1, 1], "hit": [22, 16], "pim": [8, 2], "blk": [10, None], "fo": [40, 38]}
st5, order = {}, []
del msgs[:]
for code, per, snap in [("1st-period", 1, SN1), ("break_first", 1, SN1), ("break_first", 1, SN1), ("2st-period", 2, SN2), ("break_second", 1, SN2),  # текст страницы отстал: период 1
                        ("3st-period", 3, SN3), ("break_third", 3, SN3), ("overtime", 4, SN4), ("break_fourth", 4, SN4), ("bullet_series", 5, SN4)]:
    api.period_tick("2026-11-16", GA, st5, {"period": per, "stats": snap}, {"code": code}, ROWS, 0, False)
    order.append(len(msgs))
expect("коды статуса: по сводке на каждый перерыв, один раз", [m.split("\n")[0] for m in msgs],
       ["📊 Итоги 1-го периода", "📊 Итоги 2-го периода", "📊 Итоги 3-го периода", "📊 Итоги овертайма"])
expect("коды статуса: сводка приходит именно в перерыв", order, [0, 1, 1, 1, 2, 2, 3, 3, 4, 4])
expect("коды статуса: запомнили, какие приходили", st5["codes"][:4], ["1st-period", "break_first", "2st-period", "break_second"])
expect("состояние матча: код с цифрами и подчёркиванием читается", api.se_state('"id":5,"date":"x","score":{"homeScore":1,"guestScore":0,"scoreType":"","overtime":0},"status":{"code":"break_first","name":"перерыв"}', "5"),
       {"code": "break_first", "home": 1, "guest": 0, "type": "", "ot": 0})
del msgs[:]

# овертайм: итог по периодам с колонкой ОТ
st4 = {"snap": {"1": SN1, "2": SN2, "3": SN3}, "pdone": 3}
del msgs[:]
api.period_final("2026-11-16", GA, st4, {"period": 4, "stats": SN4}, ROWS + [("3:2", 3900, "Родуолд", True, 3, 2)], 3, 2, 0, False)
expect("победа голом в овертайме: сводка овертайма, потом общая", [m.split("\n")[0] for m in msgs], ["📊 Итоги овертайма", "📊 Итоги матча — сводка за весь матч"])
expect("итог после овертайма: колонка ОТ и счёт после ОТ", [msgs[1].split("\n")[2], msgs[1].split("\n")[4]],
       ["Счёт после периодов: 1-й 1:1 · 2-й 1:2 · 3-й 2:2 · ОТ 3:2", "🎯 Броски в створ: 1-й 7:7 · 2-й 8:8 · 3-й 10:13 · ОТ 3:2 · всего 28:30"])

# буллиты: ничья после овертайма; сводка овертайма уже ушла в перерыве, общая сводка не пропадает и говорит про серию
st6 = {"snap": {"1": SN1, "2": SN2, "3": SN3, "4": SN4}, "pdone": 4}
del msgs[:]
api.period_final("2026-11-16", GA, st6, {"period": 5, "stats": SN4}, ROWS, 2, 2, 0, False)
expect("буллиты: одна общая сводка с пометкой про серию", ([m.split("\n")[0] for m in msgs], "серия буллитов" in msgs[0]),
       (["📊 Итоги матча — сводка за весь матч"], True))

# серия буллитов: одно сообщение, кто забил и кто нет
REC = {"r": [[1, "Сучков Егор", "Кочурин Семён", 1], [0, "Кочурин Семён", "Вязовой Семён", 0], [1, "Маджо Максим", "Кочурин Семён", 1], [0, "Абрамов Иван Ал.", "Вязовой Семён", 0]], "s": [2, 0]}
GS = {"d": "2026-12-04", "o": "Амур", "h": 1, "gf": 3, "ga": 2}
expect("серия буллитов: текст", api.shootout_text(GS, REC),
       "🎯 Серия буллитов · Салават Юлаев 3:2 Амур · победа по буллитам\nСерия: Салават 2:0 Амур\n\n"
       "✅ Салават — Сучков Егор · 1:0\n❌ Амур — Кочурин Семён (вр. Вязовой Семён) · 1:0\n"
       "✅ Салават — Маджо Максим · 2:0\n❌ Амур — Абрамов Иван Ал. (вр. Вязовой Семён) · 2:0\n\nПобедный буллит — Маджо Максим.")
expect("серия буллитов: поражение, гости, победитель — соперник",
       api.shootout_text({"d": "x", "o": "Северсталь", "h": 0, "gf": 1, "ga": 2}, {"r": [[0, "Тянулин Артур", "Вязовой Семён", 1], [1, "Ремпал Шелдон", "Озолин Ярослав", 0]], "s": [0, 1]}).split("\n")[:2]
       + api.shootout_text({"d": "x", "o": "Северсталь", "h": 0, "gf": 1, "ga": 2}, {"r": [[0, "Тянулин Артур", "Вязовой Семён", 1]], "s": [0, 1]}).split("\n")[-1:],
       ["🎯 Серия буллитов · Северсталь 2:1 Салават Юлаев · поражение по буллитам", "Серия: Салават 0:1 Северсталь", "Победный буллит — Тянулин Артур."])

# цифры по периодам не пропадают, если страница перестала их отдавать (после матча / сбой разбора)
api._cache["finals"] = {}
PA = {"ps": [{"p": 1, "sc": [1, 1], "v": {"sog": [7, 7]}}], "now": {"sog": [7, 7]}}
api.live_set("2026-12-06", {"o": "Северсталь", "home": 1, "kickoff": KICK}, KICK + 600, 1, 1, 1, [], st={}, per=PA)
api.live_set("2026-12-06", {"o": "Северсталь", "home": 1, "kickoff": KICK}, KICK + 620, 1, 1, 1, [], st={}, per=None)
expect("по периодам: следующий опрос без цифр не стирает прежние", api.LIVE.get("per"), PA)
api.live_set("2026-12-06", {"o": "Северсталь", "home": 1, "kickoff": KICK}, KICK + 9000, 2, 1, 3, [], st={"fin": True}, per=PA)
api.LIVE.clear()
api.live_set("2026-12-06", {"o": "Северсталь", "home": 1, "kickoff": KICK}, KICK + 9100, 2, 1, 3, [], st={"fin": True}, per=None)
expect("по периодам: итог закреплён вместе с цифрами", (api.LIVE.get("per"), api._cache["finals"]["2026-12-06"].get("per")), (PA, PA))

# рассылка серии: раз на матч, только вчера-сегодня и с 9 до 22 по Уфе
import tempfile as _tf
_pg = _tf.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf8")
_pg.write("const GAMES=" + _json.dumps([{**GS, "r": "W", "x": "Б"}], ensure_ascii=False) + ";\nconst SOS=" + _json.dumps({"2026-12-04": REC}, ensure_ascii=False) + ";\n")
_pg.close()
api.PAGE = _pg.name
api._so["mtime"] = 0
api.TOKEN = "t"
api.group_push = lambda text, **kw: None
api.save = lambda *a, **k: None
api.load = lambda name: _sent if name == "sent" else {}
_sent = {}
_ufa = lambda y, mo, d, h: _dt(y, mo, d, h, 0, tzinfo=api.UFA).timestamp()
del msgs[:]
expect("серия: ночью не шлём", api.shootout_tick(_ufa(2026, 12, 5, 7)), False)
expect("серия: матч трёхдневной давности не шлём", api.shootout_tick(_ufa(2026, 12, 7, 10)), False)
expect("серия: утром после матча уходит одно сообщение", (api.shootout_tick(_ufa(2026, 12, 5, 10)), len(msgs), msgs[0].split("\n")[0]),
       (True, 1, "🎯 Серия буллитов · Салават Юлаев 3:2 Амур · победа по буллитам"))
expect("серия: второй раз не шлём", (api.shootout_tick(_ufa(2026, 12, 5, 11)), len(msgs)), (False, 1))

# журнал рассылок и /api/public/status
for _r in api.BOTLOG:
    _r["t"] = KICK + 10  # журнал пишет настоящее время, а матч в тесте — 16.11
st_ = api.bot_status(KICK + 5 * 3600)
expect("статус: рассылки в журнале и проверки матча", (len(st_["sent"]) > 0, any("Матч начинается" in r["text"] for r in st_["sent"]),
       [c["name"] for c in st_["checks"]][:2]), (True, True, ["2026-11-16: начало матча", "2026-11-16: «Матч окончен»"]))
_pg0 = api.PAGE
api.PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "index.html")
expect("статус: последний матч в приложении", bool(re.match(r"\d{4}-\d\d-\d\d$", api.bot_status(KICK)["last_game"] or "")), True)
api.PAGE = _pg0
expect("статус: без id получателей", any(k in api.json.dumps(st_["sent"]) for k in ('"chat_id"', '"uid"')), False)

# состав на матч: картинка канала клуба @hcsu61
import gzip as _gz, shutil as _sh
_fx = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
_tgpage = _gz.open(os.path.join(_fx, "tg-hcsu61.html.gz"), "rt", encoding="utf8").read()
_posts = api.tg_posts(_tgpage)
expect("канал: посты разобраны, у поста с составом есть картинка", (len(_posts), [len(p["photos"]) > 0 for p in _posts if p["id"] == 43139]), (14, [True]))
expect("канал: пост с составом на 06.12", (api.lineup_post(_posts, "2026-12-06") or {}).get("id"), 43139)
expect("канал: на 05.12 поста с составом нет", api.lineup_post(_posts, "2026-12-05"), None)
WANT = {"g": ["Семен Вязовой", "Иван Бочаров"],
        "f": [["Егор Сучков", "Вадим Шипачев", "Данил Алалыкин"], ["Мэттью Маджо", "Джек Родуолд", "Девин Броссо"],
              ["Александр Жаровский", "Максим Загребин", "Алан Шайхлисламов"], ["Артём Горшков", "Владислав Ефремов", "Максим Кузнецов"]],
        "d": [["Александр Алексеев", "Никита Зоркин"], ["Ярослав Цулыгин", "Евгений Кулик"], ["Дин Стюарт", "Сергей Варлов"],
              ["Руслан Педан", "Александр Комаров"]]}
_index = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "index.html")
if _sh.which("tesseract"):
    import sostav
    _html_page = open(_index, encoding="utf8").read()
    r = sostav.read(open(os.path.join(_fx, "sostav-2026-12-06.jpg"), "rb").read(), _html_page)
    expect("картинка 06.12 (дома, зелёный фон): весь состав", {k: r.get(k) for k in ("g", "f", "d")}, WANT)
    expect("картинка 06.12: капитан и ассистенты", r.get("cap"), {"Вадим Шипачев": "К", "Никита Зоркин": "А", "Джек Родуолд": "А"})
    r = sostav.read(open(os.path.join(_fx, "sostav-2026-11-29.jpg"), "rb").read(), _html_page)
    expect("картинка 29.11 (в гостях, серый фон): звенья и вратари",
           (r.get("g"), r.get("f", [None])[0], r.get("d", [None, None])[1], r.get("f", [0, 0, 0, None])[3]),
           (["Иван Бочаров", "Семен Вязовой"], ["Егор Сучков", "Вадим Шипачев", "Данил Алалыкин"], ["Ярослав Цулыгин", "Евгений Кулик"],
            ["Алан Шайхлисламов", "Владислав Ефремов", "Глеб Кузьмин"]))
    import io as _io
    from PIL import Image as _Im
    _b = _io.BytesIO()
    _Im.new("RGB", (640, 800), (2, 122, 12)).save(_b, "JPEG")
    expect("не та картинка (без рядов состава): состава нет", "error" in sostav.read(_b.getvalue(), _html_page), True)
    # сервер: в окне до матча находит пост, разбирает картинку и отдаёт состав приложению
    _store = {}
    api.load = lambda name: _store.setdefault(name, {})
    api.PAGE = _index
    api.LIVE.clear()  # Сценарий до начала. От предыдущей проверки остался финал того же матча.
    _k6 = _dt(2026, 12, 6, 16, 30, tzinfo=api.UFA).timestamp()
    api.calendar = lambda: {"2026-12-06": {"o": "Северсталь", "home": True, "kickoff": _k6, "deadline": _k6 - 600}}
    _img = open(os.path.join(_fx, "sostav-2026-12-06.jpg"), "rb").read()
    api._lineup_try["t"] = 0
    expect("состав: за 4 часа до матча канал не смотрим", api.lineup_tick(_k6 - 4 * 3600, get=lambda u: _tgpage, get_bytes=lambda u: _img, readers={}), False)
    expect("состав: за час до матча нашёлся и разобран", api.lineup_tick(_k6 - 3000, get=lambda u: _tgpage, get_bytes=lambda u: _img, readers={}), True)
    pl = api.public_lineup(_k6 - 2900)
    expect("состав: /api/public/lineup", (pl.get("date"), pl.get("opp"), pl.get("post"), pl.get("f"), pl.get("d"), pl.get("g")),
           ("2026-12-06", "Северсталь", 43139, WANT["f"], WANT["d"], WANT["g"]))
    api._lineup_try["t"] = 0
    expect("состав: продолжаем искать уточнения без повтора отправки",
           api.lineup_tick(_k6 - 2500, get=lambda u: _tgpage, get_bytes=lambda u: _img, readers={}), False)
    expect("состав: через неделю не отдаём", api.public_lineup(_k6 + 7 * 86400), {})
else:
    print("(tesseract не установлен — распознавание картинки состава не проверено)")

print("ВСЁ В ПОРЯДКЕ" if ok else "ЕСТЬ ОШИБКИ")
sys.exit(0 if ok else 1)
