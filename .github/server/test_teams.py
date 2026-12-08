#!/usr/bin/env python3
"""Трансляции других команд без сети: python3 .github/server/test_teams.py

Сборная России, «Торос» (ВХЛ) и «Толпар» (МХЛ). Страницы — в вёрстке матч-центра «Спорт-Экспресса» (данные goalsAndPenalties):
у сборной голы с авторами, у ВХЛ и МХЛ сайт авторов не пишет — для «Тороса» их даёт протокол vhlru.ru,
для обоих клубов — текстовая трансляция в открытом канале клуба (t.me/s/toros_hockeyclub, t.me/s/hctolpar).
Проверяются сообщения бота, отключение команд (/toros), /api/public/teams и что «Матч онлайн» «Салавата» и игра не задеваются.
"""
import json
import os
import sys
import tempfile
from datetime import datetime

os.environ["ZV_DATA"] = tempfile.mkdtemp()
os.environ["BOT_TOKEN"] = "test"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import api  # noqa: E402

D = "2026-12-12"
KN = datetime.fromisoformat(f"{D}T15:30:00").replace(tzinfo=api.MSK).timestamp()  # сборная
KT = datetime.fromisoformat(f"{D}T17:00:00").replace(tzinfo=api.MSK).timestamp()  # «Торос»
ok = True
msgs = []


def expect(name, got, want):
    global ok
    good = got == want
    ok = ok and good
    print("✓" if good else "✗", name, "" if good else f"\n   получено: {got}\n   ожидалось: {want}")


def se_page(mid, home, away, goals, code, ko, pens=()):
    """goals: [(период, секунда, «Имя Фамилия» или "", гол хозяев?, [ассистенты])]."""
    h = a = 0
    per = {}
    for p, t, who, ih, ast in goals:
        h, a = (h + 1, a) if ih else (h, a + 1)
        f, _, l = who.partition(" ") if who else ("", "", "Unknown")
        per.setdefault(p, []).append({"id": len(per) + h + a, "time": t, "team": {"id": 1, "name": home if ih else away},
                                      "player": {"id": 0, "firstName": f, "lastName": l}, "isHomeGoal": ih, "homeScore": h, "guestScore": a,
                                      "parity": "", "type": "", "passes": [{"player": {"firstName": x.split()[0], "lastName": x.split()[1]}} for x in ast]})
    pp = [{"name": f"{p} период", "num": p, "items": [{"time": t, "penaltyTime": 2, "description": why, "player": {"firstName": w.split()[0], "lastName": w.split()[1]},
                                                       "team": {"name": tm}}]} for p, t, w, why, tm in pens]
    gp = {"goals": {"periods": [{"name": f"{p} период", "num": p, "items": it} for p, it in sorted(per.items())]}, "penalties": {"periods": pp}}
    data = {"info": {"params": [{"code": "date", "title": "Время, дата:", "value": ko}]}, "goalsAndPenalties": gp,
            "composition": {"homeTeam": {"name": home}, "guestTeam": {"name": away}}}
    dd = f"{int(D[8:])} декабря {D[:4]}"
    return (f"<html><head><title>Онлайн трансляция {home} - {away}, {dd}, турнир. Спорт-Экспресс</title></head><body><h1>{home} - {away}. {dd}</h1>"
            f"<script>var m={{\"id\":{mid},\"date\":\"{D}\",\"score\":{{\"homeScore\":{h},\"guestScore\":{a},\"scoreType\":\"\",\"overtime\":0}},"
            f"\"status\":{{\"code\":\"{code}\"}}}};var s={json.dumps(data, ensure_ascii=False, separators=(",", ":"))}</script></body></html>")


S = {"nat": {"goals": [], "code": "not-started", "pens": []}, "toros": {"goals": [], "code": "not-started"},
     "tolpar": {"goals": [], "code": "not-started"}, "vhl": [], "down": set(), "chan": {"toros_hockeyclub": [], "hctolpar": []}}


def chan_page(ch):
    """Открытая лента канала в вёрстке t.me/s/: посты (минута после начала «Толпара», текст)."""
    out = ""
    for i, (mins, text) in enumerate(S["chan"][ch]):
        ts = datetime.fromtimestamp(KT + mins * 60, api.UFA).isoformat()
        out += (f'<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message" data-post="{ch}/{100 + i}">'
                f'<div class="tgme_widget_message_text js-message_text" dir="auto">{text}</div><time datetime="{ts}" class="time">t</time></div></div>')
    return "<html><body>" + out + "</body></html>"
# как на настоящей странице 08.12: весь сезон («03.09.2026 | Регулярный чемпионат | Торос | - | Молот | 1 | : | 2 | Б | Протокол»), ниже — ближайшие со временем
TAG_T = ("<table><tr><td>03.09.2026</td><td>Регулярный чемпионат</td><td>Торос</td><td>-</td><td>Молот</td><td><a href='/hockey/L/matchcenter/149000/'><b>1</b><i>:</i><b>2</b></a></td><td>Б</td><td>Протокол</td></tr>"
         "<tr><td>07.12.2026</td><td>Регулярный чемпионат</td><td>Химик</td><td>-</td><td>Торос</td><td><a href='/hockey/L/matchcenter/150000/'><b>5</b><i>:</i><b>2</b></a></td><td>Протокол</td></tr>"
         "<tr><td>11.12.2026</td><td>Регулярный чемпионат</td><td>Динамо СПб СПб</td><td>-</td><td>Торос</td><td><a href='/hockey/L/matchcenter/150003/'>-:-</a></td><td>Превью</td></tr>"
         "<tr><td>12.12.2026</td><td>Регулярный чемпионат</td><td>СКА-ВМФ</td><td>-</td><td>Торос</td><td><a href='/hockey/L/matchcenter/150001/'>-:-</a></td><td>Превью</td></tr>"
         "<tr><td>20.12.2026</td><td>Регулярный чемпионат</td><td>Торос</td><td>-</td><td>ЦСК ВВС</td><td><a href='/hockey/L/matchcenter/150002/'>-:-</a></td><td>Превью</td></tr></table>"
         "<table><tr><td>20.12.2026</td><td>вс</td><td>17:00</td><td>Торос</td><td>ЦСК ВВС</td><td>Превью</td></tr>"
         "<tr><td>12.12.2026</td><td>сб</td><td>17:00</td><td>СКА-ВМФ</td><td>Торос</td><td>Превью</td></tr>"
         "<tr><td>11.12.2026</td><td>пт</td><td>19:00</td><td>Динамо СПб СПб</td><td>Торос</td><td>Превью</td></tr>"
         "<tr><td>07.12.2026</td><td>пн</td><td>18:30</td><td>Химик</td><td>Торос</td><td>5</td></tr></table>")
TAG_P = ("<table><tr><td>12.12.2026</td><td>Регулярный чемпионат</td><td>МХК Молот</td><td>-</td><td>Толпар</td><td><a href='/hockey/L/matchcenter/160001/'>-:-</a></td></tr></table>"
         "<table><tr><td>12.12.2026</td><td>сб</td><td>00:00</td><td>МХК Молот</td><td>Толпар</td><td>Превью</td></tr></table>")


def vhl_report():
    rows = "".join(f"<td>{t}</td><td>{sc}</td><td>рав.</td><td>{w}</td>" + "".join(f"<td>{x}</td>" for x in ast) for t, sc, w, ast in S["vhl"])
    return f"<html><body><h1>Протокол игры</h1><p>Сезон 2026/2027</p><p>12 Декабрь 2026, Суббота, 17:00</p><p>СКА-ВМФ</p><p>Торос</p><table><tr>{rows}</tr></table></body></html>"


def fake_fetch(url):
    if any(k in url for k in S["down"]):
        raise OSError("недоступен")
    if url.startswith("https://t.me/s/"):
        return chan_page(url.rsplit("/", 1)[1])
    if url == f"{api.SE}/live/hockey/12-12-2026/":
        return "<a href='/hockey/L/matchcenter/139999/'>ВХЛ</a><a href='https://www.sport-express.net/hockey/L/matchcenter/140001/'>Россия - Беларусь</a>"
    if url.endswith("/matchcenter/139999/"):
        return "<title>Онлайн трансляция Химик - Рязань, 12 декабря 2026, OLIMPBET Чемпионат России – ВХЛ</title>"
    if url.endswith("/matchcenter/140001/"):
        n = S["nat"]
        return se_page(140001, "Россия", "Беларусь", n["goals"], n["code"], "15:30, 12.12.2026", n["pens"])
    if url == api.SE + "/tag/toros-1591/schedule/":
        return TAG_T
    if url == api.SE + "/tag/tolpar-3191/schedule/":
        return TAG_P
    if url.endswith("/matchcenter/150001/"):
        return se_page(150001, "СКА-ВМФ", "Торос", S["toros"]["goals"], S["toros"]["code"], "17:00, 12.12.2026")
    if url.endswith("/matchcenter/160001/"):
        return se_page(160001, "МХК Молот", "Толпар", S["tolpar"]["goals"], S["tolpar"]["code"], "00:00, 12.12.2026")
    if url == "https://www.vhlru.ru/teams/15531/":
        return ("<li>07</li><li>Дек</li><li>ХИМ</li><a href='/report/1430/?idgame=904999'>5 : 2</a><li>ТРС</li><a href='/report/1430/?idgame=904999'>О матче</a>"
                "<li>12</li><li>Дек</li><li>КЛГ</li><a href='/report/1430/?idgame=905000'>-:-</a><li>ОКР</li><a href='/report/1430/?idgame=905000'>О матче</a>"
                "<li>12</li><li>Дек</li><li>СКА</li><a href='/report/1430/?idgame=905001'>-:-</a><li>ТРС</li><a href='/report/1430/?idgame=905001'>О матче</a>")
    if url.endswith("idgame=904999"):
        return "<p>07 Декабрь 2026, Понедельник, 18:30</p><p>Химик</p><p>Торос</p>"
    if url.endswith("idgame=905000"):
        raise AssertionError("чужой матч открывать не нужно")
    if url.endswith("idgame=905001"):
        return vhl_report()
    raise AssertionError(url)


api.fetch = fake_fetch
api.our_surnames = lambda: {"Жаровский", "Вязовой", "Цулыгин"}
api.farm_names = lambda key: {"toros": ["Дмитрий Сидляров", "Олег Седанцов", "Павел Волокитин", "Николай Хворов"],
                              "tolpar": ["Александр Ранерт", "Ярослав Ахметов", "Михаил Шебякин", "Артемий Ласкавый"]}.get(key, [])
kbs = []
api.tg = lambda method, **kw: (msgs.append((kw["chat_id"], kw["text"])) if "text" in kw else None) or kbs.append(kw.get("reply_markup")) or {"ok": True, "result": {"message_id": 1}}
api.calendar = lambda: {}
api.nat_calendar = lambda: {D: {"o": "Беларусь", "t": "Кубок Первого канала", "kickoff": KN}}
api._cache["subs"] = {"1": {"on": True, "goals": True}, "2": {"on": True, "goals": False}, "3": {"on": True, "goals": True, "t_toros": False},
                      "4": {"on": False}}


def tick(key, at):
    del msgs[:]
    [api._t_page.pop(u) for u in list(api._t_page) if u.startswith("https://t.me/")]  # лента канала кэшируется на 40 с
    api.team_tick(key, at)
    return [t for c, t in msgs if c == 1]


def who_got(key, at):
    del msgs[:]
    api.team_tick(key, at)
    return sorted({c for c, t in msgs})


# ---------- сборная
expect("сборная: за 2 часа — тишина", (tick("nat", KN - 7200), api.TL["nat"].get("on")), ([], False))
expect("сборная: за 50 минут — тишина, плашка с соперником", (tick("nat", KN - 3000), api.TL["nat"]["o"], api.TL["nat"]["us"]), ([], "Беларусь", 0))
expect("сборная: за 30 минут — напоминание", tick("nat", KN - 1700),
       ["🇷🇺 Сегодня играет сборная: Россия — Беларусь (Кубок Первого канала), начало в 17:30 по Уфе.\n"
        "Трансляция — в приложении, во вкладке «Матч». Это матч сборной: прогнозов и очков нет."])
expect("сборная: найдена в дневном списке, Россия дома", api.load("tids").get(f"nat|{D}"), {"id": "140001", "home": True, "o": "Беларусь", "kickoff": KN})
S["nat"]["code"] = "1st-period"
expect("сборная: начало", tick("nat", KN + 30), ["🏒 Сборная России: матч начался!\nРоссия — Беларусь"])
S["nat"]["goals"] = [(1, 412, "Александр Жаровский", True, ["Ярослав Цулыгин", "Никита Гусев"])]
expect("сборная: гол игрока «Салавата», с передачами", tick("nat", KN + 500),
       ["🚨 ГОЛ СБОРНОЙ РОССИИ!\nРоссия 1:0 Беларусь\n🏒 Александр Жаровский (Ярослав Цулыгин, Никита Гусев) — игрок «Салавата Юлаева»! 💚\n⏱ 6:52 (1-й период)"])
expect("сборная: повторно не шлём", tick("nat", KN + 530), [])
S["nat"]["code"], S["nat"]["goals"] = "2st-period", S["nat"]["goals"] + [(2, 1500, "Павел Петров", False, [])]
S["nat"]["pens"] = [(2, 1300, "Иван Иванов", "подножка", "Беларусь")]
expect("сборная: гол соперника (удаления в бот не идут)", tick("nat", KN + 2600), ["Гол — Беларусь\nРоссия 1:1 Беларусь\n🏒 Павел Петров\n⏱ 25:00 (2-й период, 5:00)"])
t = api.TL["nat"]
expect("сборная: лента для приложения", ([(g["who"], g["mine"], g["sy"], g["a"]) for g in t["goals"]], [(p["who"], p["mine"]) for p in t["pens"]], t["period"], t["ru"]),
       ([("Александр Жаровский", True, True, ["Ярослав Цулыгин", "Никита Гусев"]), ("Павел Петров", False, False, [])], [("Иван Иванов", False)], 2, 1))
S["nat"]["code"], S["nat"]["goals"] = "finished", S["nat"]["goals"] + [(3, 2950, "Никита Нестеров", True, [])]
tick("nat", KN + 4000)
expect("сборная: итог пришёл одним сообщением после гола", msgs[-1][1],
       "🏁 Сборная России: победа!\nРоссия 2:1 Беларусь\n💚 Голы игроков «Салавата»: Александр Жаровский\nМатч сборной — очки в игре не начисляются.")
expect("сборная: итог второй раз не шлём", tick("nat", KN + 4030), [])
expect("сборная: итог закреплён после окна", (tick("nat", KN + 6 * 3600), api.TL["nat"].get("kept"), api.TL["nat"].get("us")), ([], True, 2))
expect("сборная: через 2 дня итога нет", (api.team_tick("nat", KN + 48 * 3600), api.TL["nat"].get("on")), (False, False))
expect("/api/public/nat = состояние сборной", api.NATL is api.TL["nat"], True)

# ---------- «Торос»: авторы голов — из протокола ВХЛ; кто выключил /toros, тому не шлём
expect("Торос: до 8 утра не ищем", (tick("toros", KT - 12 * 3600), api.load("tids").get(f"toros|{D}")), ([], None))
expect("Торос: за 2 часа — найден в расписании клуба, ждём", (tick("toros", KT - 7000), api.load("tids").get(f"toros|{D}")),
       ([], {"id": "150001", "home": False, "o": "СКА-ВМФ", "kickoff": KT}))
S["toros"]["code"] = "1st-period"
expect("Торос: начало — только тем, у кого не выключен", (who_got("toros", KT + 20), msgs[0][1] if msgs else ""),
       ([1], "🏒 «Торос»: матч начался!\nСКА-ВМФ — Торос\nНе присылать про «Тороса»: /toros · только итог: /settings"))
expect("Торос: кнопка открывает «Торос» во вкладке «Матч»", kbs[-1]["inline_keyboard"][0][0]["web_app"]["url"], api.APP + "/?team=toros#games")
S["toros"]["goals"] = [(1, 0, "", True, []), (1, 0, "", False, [])]
S["vhl"] = [("05:10", "1:0", "11.Петров Пётр(3)", []), ("22:31", "1:1", "23.Сидляров Дмитрий(12)", ["44.Хворов Николай(22)", "22.Седанцов Олег(13)"])]
expect("Торос: голы с авторами из протокола ВХЛ", tick("toros", KT + 900),
       ["Гол — СКА-ВМФ\nСКА-ВМФ 1:0 Торос\n🏒 Пётр Петров\n⏱ 5:10 (1-й период)",
        "🚨 Гол «Тороса»!\nСКА-ВМФ 1:1 Торос\n🏒 Дмитрий Сидляров (Николай Хворов, Олег Седанцов)\n⏱ 22:31 (2-й период, 2:31)"])
S["toros"]["goals"].append((2, 0, "", False, []))
S["down"].add("vhlru.ru")
expect("Торос: период гола — по времени из протокола", [g["p"] for g in api.TL["toros"]["goals"]], [1, 2])
expect("Торос: для приложения 1.115.148 — поле ru", [g["ru"] for g in api.TL["toros"]["goals"]], [False, True])
expect("Торос: протокол не открылся — гол ждёт автора", tick("toros", KT + 1500), [])
expect("Торос: ещё ждём (2 минуты)", tick("toros", KT + 1630), [])
expect("Торос: через 3 минуты уходит без автора", tick("toros", KT + 1690), ["🚨 Гол «Тороса»!\nСКА-ВМФ 1:2 Торос\n⏱ 2-й период"])
S["toros"]["code"] = "finished"
expect("Торос: итог", tick("toros", KT + 9000), ["🏁 «Торос»: победа!\nСКА-ВМФ 1:2 Торос"])
expect("Торос: в приложении счёт «наши : соперник»", (api.TL["toros"]["us"], api.TL["toros"]["them"], api.TL["toros"]["fin"], api.TL["toros"]["home"]), (2, 1, True, False))

# ---------- «Толпар»: время не объявлено (00:00), авторов нет
api._cache["tids"].pop(f"tolpar|{D}", None)
expect("Толпар: время 00:00 — ждём весь день, без ошибки", (tick("tolpar", KT), api.TL["tolpar"].get("kickoff")), ([], 0))
S["tolpar"]["code"] = "2st-period"
S["tolpar"]["goals"] = [(1, 0, "", False, [])]
expect("Толпар: начался — начало сразу, гол ждёт автора из канала", tick("tolpar", KT + 600),
       ["🏒 «Толпар»: матч начался!\nМХК Молот — Толпар\nНе присылать про «Толпара»: /tolpar · только итог: /settings"])
S["chan"]["hctolpar"] = [(-40, "Сегодня играем с «Молотом» 🏒 Ранерт в первом звене"),
                         (9, "8’ АЛЕКСАНДР РАНЕРТ ДОБИВАЕТ И ЗАБИВАЕТ 🚨 0️⃣ ✖️ 1️⃣ Открываем счёт! 🎠 Пацаны с Зорге")]
expect("Толпар: канал клуба написал — гол с автором и минутой", tick("tolpar", KT + 660),
       ["🚨 Гол «Толпара»!\nМХК Молот 0:1 Толпар\n🏒 Александр Ранерт\n⏱ 8-я минута"])
S["tolpar"]["goals"] += [(1, 0, "", True, [])]
S["chan"]["hctolpar"] += [(12, "11’ Молот сравнивает 1️⃣ ✖️ 1️⃣"), (13, "8’ АЛЕКСАНДР РАНЕРТ ДОБИВАЕТ И ЗАБИВАЕТ 🚨 0️⃣ ✖️ 1️⃣")]
expect("Толпар: гол соперника автора не ждёт", tick("tolpar", KT + 780), ["Гол — МХК Молот\nМХК Молот 1:1 Толпар\n⏱ 1-й период"])
S["tolpar"]["goals"] += [(2, 0, "", False, [])]
expect("Толпар: в канале пока нет — ждём", tick("tolpar", KT + 1900), [])
expect("Толпар: через 3 минуты — без автора", tick("tolpar", KT + 2090), ["🚨 Гол «Толпара»!\nМХК Молот 1:2 Толпар\n⏱ 2-й период"])
t = api.TL["tolpar"]
expect("Толпар: лента для приложения — автор и минута", [(g["who"], g["min"], g["p"]) for g in t["goals"]], [("Александр Ранерт", 8, 1), ("", 0, 1), ("", 0, 2)])

# ---------- расписание и /api/public/teams
nx = api.team_next("toros", KT - 86400 + 7 * 3600)  # полночь 12.12: матч 11.12 в 19:00 уже прошёл
expect("ближайший матч «Тороса» из расписания (новые сверху, прошедшие пропускаем)", nx, {"d": D, "o": "СКА-ВМФ", "home": False, "kickoff": int(KT), "t": "ВХЛ"})
expect("ближайший матч «Толпара»: время не объявлено", api.team_next("tolpar", KT - 86400)["kickoff"], 0)
pub = api.teams_public(KT + 700)
expect("/api/public/teams: три команды", sorted(pub), ["nat", "tolpar", "toros"])
expect("/api/public/teams: расписание и результаты у каждой", all("sched" in v and "res" in v for v in pub.values()), True)
up, res = api.team_games("toros", KT - 86400)
expect("Торос: ближайшие матчи — со временем, имя без повтора города", [(g["d"], g["o"], g["home"], g["kickoff"]) for g in up],
       [("2026-12-11", "Динамо СПб", False, int(datetime.fromisoformat("2026-12-11T19:00:00").replace(tzinfo=api.MSK).timestamp())),
        ("2026-12-20", "ЦСК ВВС", True, int(datetime.fromisoformat("2026-12-20T17:00:00").replace(tzinfo=api.MSK).timestamp()))])
expect("Торос: результаты — сыгранный 12.12 из итога сервера, остальные со «Спорт-Экспресса» (ОТ/Б)",
       [(g["d"], g["o"], g["home"], g["us"], g["them"], g["x"]) for g in res],
       [(D, "СКА-ВМФ", False, 2, 1, ""), ("2026-12-07", "Химик", False, 2, 5, ""), ("2026-09-03", "Молот", True, 1, 2, "Б")])
expect("ближайший матч — без повтора города", api.team_next("toros", KT - 2 * 86400)["o"], "Динамо СПб")
up, res = api.team_games("nat", KN + 86400)
expect("сборная: после матча — итог с голами, в ближайших его нет", (up, [(g["o"], g["us"], g["them"], g["t"]) for g in res], [g["who"] for g in res[0]["goals"]]),
       ([], [("Беларусь", 2, 1, "Кубок Первого канала")], ["Александр Жаровский", "Павел Петров", "Никита Нестеров"]))
expect("сборная: до матча — в ближайших", [g["o"] for g in api.team_games("nat", KN - 86400)[0]], [])
api._cache["tfin"].pop(f"nat|{D}")
expect("сборная: без итога — матч в ближайших до конца окна", [g["o"] for g in api.team_games("nat", KN - 86400)[0]], ["Беларусь"])
up, res = api.team_games("tolpar", KT - 86400)
expect("Толпар: ближайший без времени (00:00)", [(g["o"], g["kickoff"]) for g in up], [("МХК Молот", 0)])
expect("трансляция «Салавата» и игра не задеты", (api.LIVE, api.load("game"), api.load("finals")), ({"on": False}, {}, {}))

# ---------- команды бота
r = api.bot_update({"message": {"chat": {"id": 1, "type": "private"}, "text": "/toros"}})
expect("/toros выключает «Торос»", (r["text"].startswith("Матчи «Тороса» присылать не буду"), api.load("subs")["1"].get("t_toros")), (True, False))
r = api.bot_update({"message": {"chat": {"id": 1, "type": "private"}, "text": "/toros"}})
expect("/toros включает снова", (r["text"].startswith("⚡ Буду присылать матчи «Тороса»"), api.load("subs")["1"].get("t_toros")), (True, True))

expect("/toros подсказывает /settings", "/settings" in r["text"], True)

# ---------- режимы уведомлений (/settings)
expect("режим по умолчанию — все голы", api.team_mode({"on": True}, "toros"), "all")
expect("старый /goals выкл — команды тоже выкл", api.team_mode({"on": True, "goals": False}, "tolpar"), "off")
expect("старый /toros выкл", api.team_mode({"on": True, "t_toros": False}, "toros"), "off")
expect("выбранный режим важнее старых флагов", api.team_mode({"on": True, "goals": False, "m_toros": "fin"}, "toros"), "fin")
W = [(sb, k) for sb in ({"on": True, "m_toros": "fin"},) for k in ("start", "goal", "final")]
expect("«только итог»: только финал", [api.wants(sb, "toros", k) for sb, k in W], [False, False, True])
expect("«Салават» — по /goals, режимы команд не задевают", (api.wants({"on": True, "m_toros": "off"}, None, "goal"), api.wants({"on": True, "goals": False}, None, None)), (True, False))
expect("выключенный бот — ничего", api.wants({"on": False, "m_toros": "all"}, "toros", "final"), False)
api._cache["subs"]["7"] = {"on": True, "goals": False}
del msgs[:]
r = api.bot_update({"message": {"chat": {"id": 7, "type": "private"}, "text": "/settings"}})
rows = r["reply_markup"]["inline_keyboard"]
expect("/settings: меню — «Салават», три команды и вызовы", (len(rows), [b["callback_data"] for b in rows[1]]), (5, ["nt|nat|all", "nt|nat|fin", "nt|nat|off"]))
expect("/settings: отмечен текущий выбор", ("✅" in rows[0][1]["text"], all("✅" in row[2]["text"] for row in rows[1:4]), "✅" in rows[4][0]["text"]), (True, True, True))
q = {"id": "q1", "from": {"id": 7}, "data": "nt|toros|fin", "message": {"message_id": 5, "chat": {"id": 7}}}
r = api.bot_update({"callback_query": q})
sb7 = api.load("subs")["7"]
expect("кнопка «только итог» сохраняет и фиксирует остальные", (r["method"], sb7["m_toros"], sb7["m_tolpar"], sb7["m_nat"]), ("answerCallbackQuery", "fin", "off", "off"))
expect("меню обновилось в том же сообщении", bool(msgs) and "«Торос»: только итог" in msgs[-1][1], True)
api.bot_update({"callback_query": dict(q, data="nt|sal|on")})
sb7 = api.load("subs")["7"]
expect("«Салават» вкл не задевает выбранное у команд", (sb7["goals"], sb7["m_toros"], sb7["m_tolpar"]), (True, "fin", "off"))
expect("неизвестная кнопка — без изменений", api.bot_update({"callback_query": dict(q, data="nt|xxx|all")}), {"method": "answerCallbackQuery", "callback_query_id": "q1"})
del msgs[:]
api.push_team("toros", "гол", kind="goal"); g7 = [c for c, _ in msgs]
del msgs[:]
api.push_team("toros", "итог", kind="final"); f7 = [c for c, _ in msgs]
expect("рассылка: «только итог» получает финал, но не гол", (7 in g7, 7 in f7), (False, True))
r = api.bot_update({"message": {"chat": {"id": 7, "type": "private"}, "text": "/toros"}})
expect("/toros из «только итог» — выключает", (api.load("subs")["7"]["m_toros"], r["text"].startswith("Матчи «Тороса» присылать не буду")), ("off", True))
r = api.bot_update({"message": {"chat": {"id": 7, "type": "private"}, "text": "/goals"}})
expect("/goals после /settings — только «Салават»", (api.load("subs")["7"]["goals"], api.load("subs")["7"]["m_toros"], "«Салавата»" in r["text"] and "/settings" in r["text"]), (False, "off", True))
api._cache["subs"]["8"] = {"on": True}
r = api.bot_update({"message": {"chat": {"id": 8, "type": "private"}, "text": "/goals"}})
expect("/goals без /settings — как раньше, с подсказкой", (api.team_mode(api.load("subs")["8"], "toros"), "/settings" in r["text"]), ("off", True))
del api._cache["subs"]["7"], api._cache["subs"]["8"]

# ---------- вызовы между «Салаватом» и фарм-клубами (данные приложения: GAMES, RAW, TOROS_*, TOLPAR*)
MV = {"RAW": [[4, "Александр Алексеев", "D", 18, 1, 13, -3, 8], [7, "Иван Иванов", "F", 5, 0, 1, 0, 0], [9, "Пётр Сидоров", "F", 20, 2, 2, 0, 0]],
      "GAMES": [{"d": "2026-12-01", "o": "Трактор", "dr": [0, 1, 2], "gk": ["Семен Вязовой", 30, 28]},
                {"d": "2026-12-04", "o": "Северсталь", "dr": [0, 2], "gk": ["Семен Вязовой", 25, 24]}],
      "TOROS_F": [["Олег Седанцов", 22, 29, 12, 13, 25], ["Иван Иванов", 7, 10, 2, 3, 5]], "TOROS_D": [["Дмитрий Сидляров", 23, 29, 11, 15, 26]],
      "TOROS_G": [["Егор Бай", 31, 21, 11, 5]], "TOLPAR": [["Александр Ранерт", 8, "F", 21, 12, 13, 25]], "TOLPAR_G": [["Михаил Поваров", 30, 21, 9]]}
mvpage = os.path.join(os.environ["ZV_DATA"], "page.html")
mvt = [1_800_000_000]


def mv_write():
    with open(mvpage, "w", encoding="utf8") as f:
        f.write("<script>\n" + "".join(f"const {k}={json.dumps(v, ensure_ascii=False)};\n" for k, v in MV.items()) + "</script>")
    mvt[0] += 10
    os.utime(mvpage, (mvt[0], mvt[0]))


def mv_tick(at):
    del msgs[:]
    api.moves_tick(at)
    return [t for c, t in msgs if c == 1]


real_page, api.PAGE = api.PAGE, mvpage
NOW = datetime.fromisoformat("2026-12-08T12:00:00").replace(tzinfo=api.UFA).timestamp()
mv_write()
expect("склонение: 1 матч, 3 матча, 11 матчей, 21 очко", [api.pl_ru(n, f) for n, f in ((1, api.GP_RU), (3, api.GP_RU), (11, api.GP_RU), (21, api.PTS_RU))],
       ["1 матч", "3 матча", "11 матчей", "21 очко"])
expect("вызовы: первый запуск — запоминаем, не рассылаем", (mv_tick(NOW), api.load("moves")["sal"], api.load("moves")["last"].get("иван иванов")), ([], "2026-12-04", "sal"))
MV["TOROS_F"][1][2], MV["TOROS_F"][1][5] = 11, 6
mv_write()
expect("игрок «Салавата» сыграл за «Торос» — сообщение", mv_tick(NOW + 60),
       ["⬇️ Игрок «Салавата» сыграл за «Торос»\nИван Иванов: в ВХЛ в этом сезоне 11 матчей, 6 очков; за «Салават» в КХЛ — 5 матчей.\nВыключить такие сообщения — /settings."])
expect("кто получил: все с включённым ботом (и без «Матча онлайн»)", sorted({c for c, _ in msgs}), [1, 2, 3])
MV["TOROS_F"][1][2] = 12
mv_write()
expect("он же снова за «Торос» — не повторяем", mv_tick(NOW + 120), [])
expect("игрок без матчей за «Салават» играет за «Торос» — молчим", api.load("moves")["last"].get("олег седанцов"), None)
D8 = "2026-12-08"
api._cache["lineups"] = {D8: {"ok": True, "opp": "Химик", "g": ["Семен Вязовой", "Егор Бай"], "f": [["Олег Седанцов", "Иван Иванов", "Пётр Сидоров"]], "d": [["Александр Алексеев"]]}}
got = mv_tick(NOW + 180)
expect("состав с картинки: вызваны из «Тороса» — по сообщению на игрока", got,
       ["🔁 Вызов из «Тороса»\nВ составе «Салавата» на матч с «Химик» — Егор Бай: в ВХЛ в этом сезоне 21 матч.\nВыключить такие сообщения — /settings.",
        "🔁 Вызов из «Тороса»\nВ составе «Салавата» на матч с «Химик» — Олег Седанцов: в ВХЛ в этом сезоне 29 матчей, 25 очков.\nВыключить такие сообщения — /settings.",
        "🔁 Вызов из «Тороса»\nВ составе «Салавата» на матч с «Химик» — Иван Иванов: в ВХЛ в этом сезоне 12 матчей, 6 очков.\nВыключить такие сообщения — /settings."])
expect("состав второй раз не разбираем", mv_tick(NOW + 240), [])
MV["RAW"].append([22, "Олег Седанцов", "F", 1, 0, 0, 0, 0])
MV["GAMES"].append({"d": D8, "o": "Химик", "dr": [0, 1, 2, 3], "gk": ["Семен Вязовой", 20, 19]})
MV["GAMES"].append({"d": "2026-12-10", "o": "Авангард", "dr": [0, 1, 2, 3], "gk": ["Семен Вязовой", 20, 19]})
MV["RAW"].append([8, "Александр Ранерт", "F", 1, 0, 0, 0, 0])
MV["GAMES"][-1]["dr"].append(4)
mv_write()
expect("протокол после матча: о вызванных до матча не повторяем, новый — из «Толпара»", mv_tick(NOW + 3 * 86400),
       ["🔁 Вызов из «Толпара»\nАлександр Ранерт сыграл за «Салават» с «Авангард» (10 декабря): в МХЛ в этом сезоне 21 матч, 25 очков.\nВыключить такие сообщения — /settings."])
MV["TOROS_F"][1][2] = 13
mv_write()
expect("вызванный снова сыграл за «Торос» — это новость", [t.split("\n")[0] for t in mv_tick(NOW + 4 * 86400)], ["⬇️ Игрок «Салавата» сыграл за «Торос»"])
r = api.bot_update({"message": {"chat": {"id": 2, "type": "private"}, "text": "/settings"}})
expect("/settings: строка «Вызовы»", [b["callback_data"] for b in r["reply_markup"]["inline_keyboard"][-1]], ["nt|mv|on", "nt|mv|off"])
api.bot_update({"callback_query": {"id": "q9", "from": {"id": 2}, "data": "nt|mv|off", "message": {"message_id": 3, "chat": {"id": 2}}}})
MV["TOROS_F"][1][2] = 14
api.load("moves")["last"]["иван иванов"] = "sal"
mv_write()
mv_tick(NOW + 5 * 86400)
expect("выключил вызовы — не получает", sorted({c for c, _ in msgs}), [1, 3])
open(mvpage, "w").write("<html>битый файл</html>")
mvt[0] += 10
os.utime(mvpage, (mvt[0], mvt[0]))
expect("файл приложения не прочитался — тишина, без ошибки", mv_tick(NOW + 6 * 86400), [])
api.PAGE = real_page

# ---------- объявления владельца (news.json)
real_news = api.NEWS
nw = json.load(open(real_news, encoding="utf8"))
expect("news.json в репозитории читается, время — с часовым поясом", all(datetime.fromisoformat(x["at"]).utcoffset() is not None and x["id"] and x["text"] for x in nw), True)
expect("объявление об обновлении — 9 декабря в 10:00 по Уфе, про /settings",
       [(datetime.fromisoformat(x["at"]).astimezone(api.UFA).strftime("%d.%m %H:%M"), "/settings" in x["text"]) for x in nw if x["id"] == "2026-12-09-settings"], [("09.12 10:00", True)])
api.NEWS = os.path.join(os.environ["ZV_DATA"], "news.json")
with open(api.NEWS, "w", encoding="utf8") as f:
    json.dump([{"id": "t1", "at": "2026-12-20T10:00:00+05:00", "text": "🆕 Новое: /settings", "button": "Открыть Звенья", "frag": "#games"},
               {"id": "old", "at": "2026-12-19T22:00:00+05:00", "text": "опоздало"}], f, ensure_ascii=False)
AT = datetime.fromisoformat("2026-12-20T10:00:00+05:00").timestamp()


def news_at(t):
    del msgs[:], kbs[:]
    api.news_tick(t)
    return sorted(c for c, _ in msgs)


expect("объявление: до времени — тишина", news_at(AT - 60), [])
expect("объявление: в 10:00 — всем, у кого бот включён (и без «Матча онлайн», и с выключенным «Торосом»)", news_at(AT + 30), [1, 2, 3])
expect("объявление: текст и кнопка приложения", (msgs[0][1], kbs[0]["inline_keyboard"][0][0]["web_app"]["url"]), ("🆕 Новое: /settings", api.APP + "/#games"))
expect("объявление: второй раз не шлём; опоздавшее больше чем на 6 часов — не шлём", news_at(AT + 90), [])
expect("объявление: опоздавшее не отмечено как отправленное", "news|old" in api.load("sent"), False)
api.NEWS = real_news

# ---------- разбор протокола ВХЛ и страницы КХЛ-вёрстки
expect("протокол ВХЛ: время, счёт, автор, передачи",
       api.vhl_goals("<td>25:53</td><td>0:1</td><td>рав.</td><td>34.Тагиров Кирилл(2)</td><td>27.Давыдов Денис А.(2)</td><td>17:57</td><td>71. Смолёв Иван</td>"),
       [(1553, "0:1", "Кирилл Тагиров", ["Денис Давыдов"])])

# ---------- посты каналов клубов (настоящие тексты 06.12 и 07.12)
expect("счёт из поста: цифры-эмодзи и «✖️»", api.chan_score("13’ АЛЕКСАНДР РАНЕРТ ДОБИВАЕТ И ЗАБИВАЕТ 🚨 1️⃣ ✖️ 2️⃣ Отыгрываем одну шайбу!"), "1:2")
expect("счёт из поста: «➖» и минута не путается со счётом", api.chan_score("12’ ГОООЛ 🚨 Отыгрываем первую! Волокитин! 🏒 2️⃣ ➖ 1️⃣ 🏒"), "2:1")
expect("счёт из поста: 10 голов", api.chan_score("58’ гол 🚨 1️⃣0️⃣ ✖️ 2️⃣"), "10:2")
expect("счёт: в посте без счёта — пусто", api.chan_score("Замена вратаря! Поваров 🔁 Васильев"), "")
TP = ["Александр Ранерт", "Ярослав Ахметов", "Артемий Ласкавый", "Михаил Дегтярёв", "Михаил Шебякин"]
expect("автор: имя прописными", api.chan_author("34’ МИХАИЛ ШЕБЯКИН ЗАЕЗЖАЕТ НА ПЯТАК И КЛАДЁТ ШАЙБУ ПОД ПЕРЕКЛАДИНУ 🚨 3️⃣ ✖️ 3️⃣", TP), "Михаил Шебякин")
expect("автор: только фамилия", api.chan_author("12’ ГОООЛ 🚨 Отыгрываем первую! Волокитин! 🏒 2️⃣ ➖ 1️⃣", ["Павел Волокитин", "Николай Хворов"]), "Павел Волокитин")
expect("автор: первый названный (дальше — передача)", api.chan_author("30’ Ярослав Ахметов добивает шайбу после броска Ласкавого 🚨", TP), "Ярослав Ахметов")
expect("автор: чужой игрок — пусто", api.chan_author("6’ Москвичи открывают счёт матча 0️⃣ ✖️ 1️⃣", TP), "")
expect("автор: однофамильцы без имени — пусто", api.chan_author("Гол! Иванов 🚨 1:0", ["Пётр Иванов", "Олег Иванов"]), "")
expect("автор: однофамильцы, решает имя", api.chan_author("Гол! Олег Иванов 🚨 1:0", ["Пётр Иванов", "Олег Иванов"]), "Олег Иванов")

# ---------- расписание сборной из настоящего index.html
import importlib  # noqa: E402
real = importlib.reload(api)
real.PAGE = os.path.join(HERE, "..", "..", "index.html")
g = real.nat_calendar()
fn = real.farm_names("tolpar"), real.farm_names("toros")
expect("составы «Толпара» и «Тороса» читаются из index.html", (len(fn[0]) > 20, "Александр Ранерт" in fn[0], len(fn[1]) > 20, "Дмитрий Сидляров" in fn[1]), (True,) * 4)
expect("расписание сборной читается из index.html", bool(g) and all(len(d) == 10 and v["o"] and v["kickoff"] for d, v in g.items()), True)

print("ВСЁ В ПОРЯДКЕ" if ok else "ЕСТЬ ОШИБКИ")
sys.exit(0 if ok else 1)
