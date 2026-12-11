#!/usr/bin/env python3
"""Настоящий api.py на локальном порту с данными сценария чата матча 16.12.2026 (Ак Барс — «Салават», 19:00 МСК).
python3 chat-srv.py <before|live|after|archive|early|farm> <порт> <каталог вне репозитория>
before — за 45 мин до начала, live — 62-я минута (перерыв), after — через 3 ч, archive — через 30 ч, early — за 3 дня,
farm — за 30 мин до начала, тот же вечер у «Толпара» (начало в 18:30 по Уфе, идёт 3-й период, свой чат «tolpar-ДАТА»),
«Торос» — 20 декабря (переключатель чатов, блок «Чаты матчей»).
Время api.py подменено, данные — во временной папке; в <каталог>/init-<сценарий>.json — initData, подписанная тестовым
токеном, для пользователя 2 (@salavat_fan02) и владельца 900, и время сценария. Снимки — chat-shots.js."""
import hashlib
import hmac
import json
import os
import sys
import tempfile
import threading
import time as _t
import types
from datetime import datetime
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
os.environ["ZV_DATA"] = tempfile.mkdtemp()
os.environ["BOT_TOKEN"] = "test"
os.environ["ZV_PAGE"] = REPO + "/index.html"
sys.path.insert(0, REPO + "/.github/server")
import api  # noqa: E402

sc, port, OUT = sys.argv[1], int(sys.argv[2]), sys.argv[3]
os.makedirs(OUT, exist_ok=True)
D = "2026-12-16"
KO = datetime.fromisoformat("2026-12-16T19:00:00").replace(tzinfo=api.MSK).timestamp()
NOW = {"before": KO - 45 * 60, "live": KO + 62 * 60, "after": KO + 3 * 3600, "archive": KO + 30 * 3600, "early": KO - 3 * 86400, "farm": KO - 30 * 60}[sc]
T0 = _t.time()
api.time = types.SimpleNamespace(time=lambda: NOW + (_t.time() - T0), sleep=_t.sleep, monotonic=_t.monotonic)
api.tg = lambda method, **kw: {"ok": True, "result": {"message_id": 1, "username": "zvenya_bot"}}
api.owner_id = lambda: "900"
api._cache["subs"] = {str(i): {"on": True} for i in range(1, 10)}

U = {"1": ("Ринат", ""), "2": ("Алия", "salavat_fan02"), "3": ("Тимур", "ufa_hockey"), "4": ("Олег", "kazan_ne_ufa"), "5": ("Иван", "spartak_ufa"),
     "900": ("Админ", "")}


def user(uid):
    n, nick = U[uid]
    return {"id": uid if uid != "1" else "1004821", "name": n, "u": nick}


def init_data(uid):
    u = user(uid)
    pairs = {"auth_date": str(int(NOW)), "query_id": "AAA", "user": json.dumps({"id": int(u["id"]), "first_name": u["name"], "username": u["u"] or None}, ensure_ascii=False)}
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", b"test", hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)


def say(uid, tx, at, re_=None):
    api.CHAT_LAST.clear()
    b = {"d": D, "tx": tx}
    if re_:
        b["re"] = re_
    c, r = api.chat_send(user(uid), b, at)
    return r.get("msg", {}).get("id")


lineup = {"ok": True, "date": D, "opp": "Ак Барс", "post": 1, "at": int(KO - 58 * 60), "src": "hcsu61",
          "g": ["Семен Вязовой", "Иван Бочаров"],
          "f": [["Мэттью Маджо", "Вадим Шипачев", "Шелдон Ремпал"], ["Девин Броссо", "Джек Родуолд", "Александр Жаровский"],
                ["Данил Алалыкин", "Максим Кузнецов", "Егор Сучков"], ["Владислав Ефремов", "Максим Загребин", "Денис Орлович-Грудков"]],
          "d": [["Александр Алексеев", "Никита Зоркин"], ["Ярослав Цулыгин", "Григорий Панин"], ["Дин Стюарт", "Александр Комаров"]], "cap": {}}
api._cache["lineups"] = {D: lineup}
if sc != "early":
    a = say("3", "Кузнецов в третьей, наконец-то", KO - 50 * 60)
    say("1", "В Казани всегда тяжело, но с таким первым звеном можно брать очки", KO - 48 * 60)
    say("2", "Ставлю 2:3, Шипачев забьёт", KO - 46 * 60)
    api.chat_admin(user("900"), {"d": D, "act": "pin", "tx": "Смотрим выезд вместе в спорт-баре, сбор в 20:30. Приходите в шарфах!"})
    c = api.chat_store(D)
    api.chat_poll(D, c, api.calendar()[D], KO - 45 * 60)
    for uid, pk in (("1", "Вадим Шипачев"), ("3", "Другой / соперник"), ("4", "Другой / соперник"), ("5", "Александр Жаровский")):
        api.chat_vote(user(uid), {"d": D, "round": 0, "pick": pk}, KO - 44 * 60)
if sc in ("live", "after", "archive"):
    seen = {}
    goals = [{"t": 872, "who": "Вадим Шипачев", "mine": True, "us": 1, "them": 0, "a": ["Сучков", "Алалыкин"]}]
    pens = [{"t": 965, "who": "Александр Алексеев", "why": "подножка", "mine": True}]
    say("3", "Казань сегодня с первой минуты давит, Вязовой выручает", KO + 12 * 60)
    m1 = say("2", "Какой пас Алалыкина! Первое звено снова тащит", KO + 27 * 60)
    m2 = say("1", "Шипачев капитан не просто так 👏", KO + 28 * 60)
    say("4", "Ну судья хуй, опять не видит подножку", KO + 30 * 60)
    m3 = say("2", "Третье звено сегодня вообще лучшее по броскам", KO + 40 * 60, a)
    say("3", "Двое минут продержаться, меньшинство у нас сильное", KO + 31 * 60)
    for i, uid in enumerate(("1", "3", "4", "5")):
        api.chat_react(user(uid), {"d": D, "ev": "g:872", "emoji": "🔥" if i < 3 else "👏"}, KO + 30 * 60)
    for uid in ("3", "4"):
        api.chat_react(user(uid), {"d": D, "id": m3, "emoji": "👏"}, KO + 41 * 60)
    api.chat_react(user("5"), {"d": D, "id": m2, "emoji": "🔥"}, KO + 41 * 60)
    per = {"ps": [{"p": 1, "sc": [1, 0], "v": {"sog": [9, 12], "fo": [11, 9], "hit": [6, 4], "pim": [2, 4]}}], "now": {"sog": [9, 12], "fo": [11, 9], "hit": [6, 4], "pim": [2, 4]}}
    fin = sc != "live"
    if fin:
        goals += [{"t": 1890, "who": "Дмитрий Яшкин", "mine": False, "us": 1, "them": 1, "a": []},
                  {"t": 2950, "who": "Мэттью Маджо", "mine": True, "us": 2, "them": 1, "a": ["Шипачев"]},
                  {"t": 3410, "who": "Илья Сафонов", "mine": False, "us": 2, "them": 2, "a": []},
                  {"t": 3840, "who": "Девин Броссо", "mine": True, "us": 3, "them": 2, "a": ["Родуолд", "Маджо"]}]
        per = {"ps": per["ps"] + [{"p": 2, "sc": [2, 1], "v": {"sog": [10, 9], "fo": [9, 11], "hit": [6, 5], "pim": [0, 2]}},
                                  {"p": 3, "sc": [2, 2], "v": {"sog": [6, 8], "fo": [8, 7], "hit": [5, 4], "pim": [2, 0]}}],
               "now": {"sog": [27, 31], "fo": [30, 28], "hit": [18, 14], "pim": [4, 6]}}
    api.LIVE.clear()
    api.LIVE.update(on=True, d=D, o="Ак Барс", home=False, us=goals[-1]["us"], them=goals[-1]["them"], period=4 if fin else 1, x="ОТ" if fin else "",
                    goals=[dict(g, at=int(KO + {872: 25, 1890: 75, 2950: 105, 3410: 135, 3840: 160}[g["t"]] * 60)) for g in goals],
                    pens=[dict(p, at=int(KO + 29 * 60)) for p in pens], kickoff=int(KO), fin=fin, ts=int(NOW), per=per)
    if fin:
        api._cache["finals"] = {D: {k: v for k, v in api.LIVE.items() if k not in ("on", "ts")}}
        api.chat_store(D)  # закрыть раунды опроса
        for r, votes in ((1, (("1", "Мэттью Маджо"), ("2", "Другой / соперник"), ("3", "Другой / соперник"))),
                         (2, (("1", "Мэттью Маджо"), ("2", "Мэттью Маджо"), ("4", "Вадим Шипачев"))),
                         (3, (("2", "Другой / соперник"), ("3", "Другой / соперник"))), (4, (("2", "Девин Броссо"), ("1", "Вадим Шипачев")))):
            api.chat_store(D)["poll"]["v"][str(r)] = {user(u)["id"]: pk for u, pk in votes}
        say("3", "Вот это камбэк в Казани! Всем спасибо за чат", KO + 165 * 60)
        say("2", "До встречи на следующем матче 🔥", KO + 166 * 60)
        api.CHAT_LAST.clear()
    else:
        api.chat_vote(user("2"), {"d": D, "round": 1, "pick": "Вадим Шипачев"}, KO + 50 * 60)
        for uid, pk in (("1", "Мэттью Маджо"), ("3", "Другой / соперник"), ("4", "Другой / соперник")):
            api.chat_vote(user(uid), {"d": D, "round": 1, "pick": pk}, KO + 50 * 60)
for k in ("toros", "tolpar", "nat"):
    api._t_next[k] = (NOW + 10 ** 6, None)  # расписание команд не обновлять из сети
if sc == "farm":  # «Толпар» в тот же вечер — идёт 3-й период; «Торос» — 20 декабря. Игроки — как в test_teams.py, соперник — заглушки
    FK, TKO = KO - 150 * 60, KO + 4 * 86400 - 2 * 3600
    api._t_games["tolpar"] = ([{"d": D, "o": "Белые медведи", "home": True, "kickoff": int(FK), "t": "МХЛ"}],
                              [{"d": "2026-12-13", "o": "МХК Молот", "home": False, "us": 4, "them": 2, "x": ""}])
    api._t_games["toros"] = ([{"d": "2026-12-20", "o": "ЦСК ВВС", "home": True, "kickoff": int(TKO), "t": "ВХЛ"}],
                             [{"d": "2026-12-13", "o": "СКА-ВМФ", "home": False, "us": 2, "them": 1, "x": ""}])
    api.TL["tolpar"].clear()
    api.TL["tolpar"].update(on=True, key="tolpar", d=D, o="Белые медведи", home=True, t="МХЛ", kickoff=int(FK), ts=int(NOW), us=2, them=1, period=3, x="", fin=False,
                            goals=[{"t": 725, "p": 1, "min": 0, "who": "Ярослав Ахметов", "a": ["Михаил Шебякин"], "mine": True, "ru": True, "us": 1, "them": 0, "sy": False, "at": int(FK + 22 * 60)},
                                   {"t": 2020, "p": 2, "min": 0, "who": "Пётр Петров", "a": [], "mine": False, "ru": False, "us": 1, "them": 1, "sy": False, "at": int(FK + 65 * 60)},
                                   {"t": 2472, "p": 3, "min": 0, "who": "Александр Ранерт", "a": ["Артемий Ласкавый", "Ярослав Ахметов"], "mine": True, "ru": True, "us": 2, "them": 1,
                                    "sy": False, "at": int(FK + 110 * 60)}],
                            pens=[{"t": 2282, "who": "Иван Иванов", "why": "Подножка", "min": 2, "served": "", "mine": False, "sy": False, "at": int(FK + 72 * 60)}])
    R = "tolpar-" + D
    for uid, tx, at in (("5", "Вперёд, «Толпар»!", FK - 20 * 60), ("3", "Сравняли, надо собраться", FK + 66 * 60),
                        ("1", "Ранерт! Какой бросок", FK + 111 * 60), ("2", "Досмотрю тут и в чат «Салавата»", FK + 112 * 60)):
        api.CHAT_LAST.clear()
        api.chat_send(user(uid), {"d": R, "tx": tx}, at)
    for uid in ("1", "3", "4"):
        api.chat_react(user(uid), {"d": R, "ev": "g:2472", "emoji": "🔥"}, FK + 111 * 60)
    for i in range(12):
        api.chat_seen(R, f"ip:{i}", NOW)
for k in list(api.CHAT_SEEN.get(D, {})):
    api.CHAT_SEEN[D].pop(k, None)
for i in range(37):
    api.chat_seen(D, f"ip:{i}", NOW)
api.BOT_NAME["v"] = "zvenya_bot"
json.dump({"user": init_data("2"), "owner": init_data("900"), "now": NOW}, open(os.path.join(OUT, f"init-{sc}.json"), "w"))
srv = ThreadingHTTPServer(("127.0.0.1", port), api.H)
print("ready", port, flush=True)
srv.serve_forever()
