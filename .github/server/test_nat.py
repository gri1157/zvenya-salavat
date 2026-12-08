#!/usr/bin/env python3
"""Проверка трансляции матчей сборной без сети: python3 .github/server/test_nat.py

Матч «Россия — Беларусь» проигрывается по минутам по страницам в вёрстке матч-центра «Спорт-Экспресса»:
поиск матча в дневном списке, сообщения бота (за 30 минут, начало, голы, итог) и ответ /api/public/nat.
Заодно проверяется, что трансляция «Салавата» (/api/public/live) и игра прогнозов не задеваются.
"""
import os
import sys
import tempfile
from datetime import datetime

os.environ["ZV_DATA"] = tempfile.mkdtemp()
os.environ["BOT_TOKEN"] = "test"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import api  # noqa: E402

KICK = datetime.fromisoformat("2026-12-12T15:30:00").replace(tzinfo=api.MSK).timestamp()
MID = "140001"
EVENTS = [(412, "Вадим Шипачев", "ГОЛ!", "1 : 0"), (800, "Иван Иванов", "штраф", ""), (1500, "Павел Петров", "ГОЛ!", "1 : 1"),
          (2950, "Никита Нестеров", "ГОЛ!", "2 : 1")]
state = {"upto": -1, "fin": False, "day": True}
msgs = []


def match_page(home="Россия", away="Беларусь", mid=MID):
    ev = [e for e in EVENTS if e[0] <= state["upto"]]
    rows = "".join(f"<div><span>{t // 60}:{t % 60:02d}</span><a>{w}</a><b>{k}</b>{f'<span>{s}</span>' if s else ''}</div>"
                   for t, w, k, s in reversed(ev))
    sc = ev and [e for e in ev if e[3]][-1][3].replace(" ", "") or "0:0"
    h, a = sc.split(":")
    code = "finished" if state["fin"] else "not-started" if state["upto"] < 0 else "live"
    return (f"<html><head><title>Онлайн трансляция {home} - {away}, 12 декабря 2026, Кубок Первого канала. Спорт-Экспресс</title>"
            f"<script>var d={{\"id\":{mid},\"date\":\"2026-12-12\",\"status\":{{\"code\":\"{code}\"}},\"homeScore\":{h},"
            f"\"guestScore\":{a},\"scoreType\":\"\",\"overtime\":0}}</script></head><body><h1>{home} - {away}</h1>{rows}</body></html>")


def fake_fetch(url):
    if url == f"{api.SE}/live/hockey/12-12-2026/":
        if not state["day"]:
            raise OSError("список дня недоступен")
        return ("<a href='/hockey/L/matchcenter/139999/'>ВХЛ</a><a href='https://www.sport-express.net/hockey/L/matchcenter/140001/'>"
                "Россия - Беларусь</a><a href='/hockey/L/matchcenter/139998/'>Казахстан</a>")
    if url.endswith("/matchcenter/139999/"):
        return "<title>Онлайн трансляция Химик - Рязань, 12 декабря 2026, OLIMPBET Чемпионат России – ВХЛ</title>"
    if url.endswith("/matchcenter/139998/"):
        return "<title>Онлайн трансляция Казахстан - Словакия, 12 декабря 2026, Кубок Первого канала</title>"
    assert url.endswith(f"/matchcenter/{MID}/"), url
    return match_page()


api.fetch = fake_fetch
api.our_surnames = lambda: {"Шипачев", "Алалыкин"}
api.tg = lambda method, **kw: (msgs.append(kw["text"]) if "text" in kw else None) or {"ok": True, "result": {"message_id": 1}}
api.calendar = lambda: {}
api.nat_calendar = lambda: {"2026-12-12": {"o": "Беларусь", "t": "Кубок Первого канала", "kickoff": KICK}}
api._cache["subs"] = {"1": {"on": True, "goals": True}, "2": {"on": True, "goals": False}, "3": {"on": False}}
ok = True


def expect(name, got, want):
    global ok
    good = got == want
    ok = ok and good
    print("✓" if good else "✗", name, "" if good else f"\n   получено: {got}\n   ожидалось: {want}")


def tick(sec):
    del msgs[:]
    api.nat_tick(KICK + sec)
    return list(msgs)


expect("за 2 часа до начала — тишина, трансляции нет", (tick(-7200), api.NATL.get("on")), ([], False))
expect("за 50 минут — тишина", tick(-3000), [])
expect("плашка до матча: соперник и время", {k: api.NATL.get(k) for k in ("on", "o", "ru", "them", "fin", "period")},
       {"on": True, "o": "Беларусь", "ru": 0, "them": 0, "fin": False, "period": 0})
pre = tick(-1700)
expect("за 30 минут — напоминание, без очков", pre[:1],
       ["🇷🇺 Сегодня играет сборная: Россия — Беларусь (Кубок Первого канала), начало в 17:30 по Уфе.\n"
        "Трансляция — в приложении, во вкладке «Матч». Это матч сборной: прогнозов и очков нет."])
expect("напоминание второй раз не шлём", tick(-1600), [])
expect("матч найден в дневном списке «Спорт-Экспресса» (чужие матчи пропущены)", api.load("natids").get("2026-12-12"),
       {"id": MID, "home": True})
state["upto"] = 0
expect("начало", tick(5), ["🏒 Сборная: матч начался!\nРоссия — Беларусь"])
state["upto"] = 412
expect("гол игрока «Салавата»", tick(500),
       ["🚨 ГОЛ СБОРНОЙ РОССИИ!\nРоссия 1:0 Беларусь\n🏒 Вадим Шипачев — игрок «Салавата Юлаева»! 💚\n⏱ 6:52 (1-й период)"])
expect("повторно гол не шлём", tick(530), [])
state["upto"] = 1500
expect("гол соперника; удаление в бот не идёт", tick(1600), ["Гол — Беларусь\nРоссия 1:1 Беларусь\n🏒 Павел Петров\n⏱ 25:00 (2-й период, 5:00)"])
expect("лента: удаление есть, игрок «Салавата» подсвечен",
       ([(g["who"], g["ru"], g["sy"]) for g in api.NATL["goals"]], [p["who"] for p in api.NATL["pens"]], api.NATL["period"]),
       ([("Вадим Шипачев", True, True), ("Павел Петров", False, False)], ["Иван Иванов"], 2))
state["upto"] = 2950
tick(3100)
state["fin"] = True
expect("итог", tick(3300), ["🏁 Сборная: победа!\nРоссия 2:1 Беларусь\n💚 Голы игроков «Салавата»: Вадим Шипачев\nМатч сборной — очки в игре не начисляются."])
expect("итог второй раз не шлём", tick(3330), [])
expect("/api/public/nat: итог", {k: api.NATL.get(k) for k in ("on", "fin", "ru", "them", "x")},
       {"on": True, "fin": True, "ru": 2, "them": 1, "x": ""})
expect("итог закреплён после окна опроса", (tick(6 * 3600), api.NATL.get("kept"), api.NATL.get("ru")), ([], True, 2))
expect("через 2 дня итога нет", (tick(48 * 3600), api.NATL.get("on")), ([], False))
expect("трансляция «Салавата» не задета", api.LIVE, {"on": False})
expect("игра прогнозов не задета", (api.load("game"), api.load("finals")), ({}, {}))

# сервер включили посреди матча: старые голы не рассылаем
api._cache["sent"] = {}
api._cache["natids"] = {}
state.update(upto=1500, fin=False)
api._nat_try.clear()
expect("включились посреди матча — старое не шлём", tick(2000), [])
expect("…но счёт в приложении есть", (api.NATL.get("ru"), api.NATL.get("them")), (1, 1))

# Россия в гостях: «Казахстан - Россия»
api._cache["natids"] = {}
api._nat_try.clear()
api._nat_seen.clear()
_mp = match_page
match_page = lambda: _mp("Казахстан", "Россия")  # noqa: E731
expect("Россия в гостях: найдено, Россия не дома", api.nat_match_id("2026-12-12", "Казахстан", KICK), (MID, False))
match_page = _mp

# список дня недоступен — сервер не падает, плашка показывает ожидание
api._cache["natids"] = {}
api._nat_try.clear()
state["day"] = False
api.fetch = fake_fetch
api.nat_calendar = lambda: {"2026-12-12": {"o": "Беларусь", "t": "", "kickoff": KICK}}
api._cache["sent"] = {}
api.NATL.clear()
tick(100)
expect("источник недоступен: ждём, без ошибки", (api.NATL.get("on"), api.NATL.get("wait")), (True, True))

# расписание из настоящего index.html
api.PAGE = os.path.join(HERE, "..", "..", "index.html")
api._nat["mtime"] = 0
import importlib  # noqa: E402
real = importlib.reload(api)
real.PAGE = os.path.join(HERE, "..", "..", "index.html")
g = real.nat_calendar()
expect("расписание сборной читается из index.html", all(len(d) == 10 and v["o"] and v["kickoff"] for d, v in g.items()) and len(g) >= 1, True)

print("ВСЁ В ПОРЯДКЕ" if ok else "ЕСТЬ ОШИБКИ")
sys.exit(0 if ok else 1)
