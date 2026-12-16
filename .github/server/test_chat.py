#!/usr/bin/env python3
"""Чат болельщиков без сети: python3 .github/server/test_chat.py

Фильтр мата, окно «можно писать», частота и длина, подпись, жалобы, ссылки от новичков, закрытый чат, реакции,
опрос «Кто забьёт следующим?», «Вам ответили», кнопки владельца, строки в утреннем разборе и кнопка под голом.
"""
import json
import os
import re
import sys
import tempfile
from datetime import datetime

os.environ["ZV_DATA"] = tempfile.mkdtemp()
os.environ["BOT_TOKEN"] = "test"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import api  # noqa: E402

ok = True


def expect(name, got, want):
    global ok
    good = got == want
    ok = ok and good
    print("✓" if good else "✗", name, "" if good else f"\n   получено: {got}\n   ожидалось: {want}")


# ----- фильтр мата
BAD = ["хуй", "Ну судья хуй, опять", "блять", "Блядь!", "пиздец", "ПИЗДЕЦ", "заебал", "ёбаный", "нахуй", "похую", "охуеть", "нихуя",
       "xyй", "хyй", "п1зда", "пи3да", "6лять", "x*й", "п*здец", "х.у.й", "п-и-з-д-а", "х у й", "о х у е т ь", "хууууй", "бляяять",
       "долбоёб", "мудак", "залупа", "съебал", "уебок", "хуйня", "«пиздец»", "ебануться", "разъебали", "eбать", "еbaть", "пидор"]
GOOD = ["оскорбление", "хлебать", "потребитель", "сабля", "рубля", "корабля", "страхую", "застрахуйте", "плохую", "сухую", "глухую",
        "команда", "употребляя", "колебля", "небо", "себе", "хлеб", "Глеба", "ребята", "победа", "обед", "убежать", "избегать",
        "мудрый", "бляха-муха", "похудеть", "ухудшение", "Хуан", "мандарин", "спидран", "хоккей", "2:3", "Шипачев (Сучков, Алалыкин) · 0:1"]
expect("мат → *** (обычный, латиница, цифры, звёздочки, точки, пробелы, повторы)", [w for w in BAD if "***" not in api.mat_clean(w)], [])
expect("обычные слова не трогаются", [w for w in GOOD if api.mat_clean(w) != w], [])
expect("знаки препинания и остальной текст на месте", api.mat_clean("Ну судья хуй, опять не видит подножку, бля просто"),
       "Ну судья ***, опять не видит подножку, *** просто")
expect("буквы через пробел — одна ***", api.mat_clean("ну х у й знает!"), "ну *** знает!")
with open(api.PAGE if os.path.exists(api.PAGE) else os.path.join(HERE, "..", "..", "index.html"), encoding="utf8") as f:
    PAGE_TXT = f.read()
names = set(re.findall(r'"([А-ЯЁ][а-яё]+(?:[ -][А-ЯЁа-яё][а-яё]+){0,2})"', PAGE_TXT))
expect(f"имена и клубы из index.html не трогаются ({len(names)})", [n for n in sorted(names) if api.mat_clean(n) != n], [])

# ----- обстановка: матч 16.12.2026 в 21:00 по Уфе, владелец — 900
KO = datetime.fromisoformat("2026-12-16T19:00:00").replace(tzinfo=api.MSK).timestamp()
D = "2026-12-16"
api.calendar = lambda: {"2026-12-13": {"o": "Северсталь", "home": True, "kickoff": KO - 3 * 86400, "deadline": KO - 3 * 86400 - 600},
                        D: {"o": "Ак Барс", "home": False, "kickoff": KO, "deadline": KO - 600},
                        "2026-12-19": {"o": "Адмирал", "home": True, "kickoff": KO + 3 * 86400, "deadline": KO + 3 * 86400 - 600}}
api.owner_id = lambda: "900"
sent = []
api.tg = lambda method, **kw: sent.append((method, kw)) or {"ok": True, "result": {"message_id": len(sent)}}
api._cache["subs"] = {"1": {"on": True}, "2": {"on": True}, "3": {"on": False}, "4": {"on": True}}
U = {k: {"id": k, "name": n, "u": nick} for k, n, nick in
     [("1", "Ринат", ""), ("2", "Алия", "salavat_fan02"), ("3", "Тимур", "ufa_hockey"), ("4", "Олег", "kazan_ne_ufa"),
      ("5", "Иван", "bet_master"), ("6", "Пётр", ""), ("900", "Админ", "admin")]}
U["1"]["id"] = "1234821"
U["1234821"] = U.pop("1")
api._cache["subs"]["1234821"] = {"on": True}


def send(uid, tx, at, re_=None):
    api.CHAT_LAST.clear() if at is None else None
    b = {"d": D, "tx": tx}
    if re_:
        b["re"] = re_
    return api.chat_send(U[uid], b, at)


T0 = KO - 30 * 60  # за 30 минут до начала
expect("пока открыт чат прошлого матча, в этот писать нельзя", api.chat_send(U["2"], {"d": D, "tx": "рано"}, KO - 2 * 86400 - 600)[0], 409)
expect("чат открыт заранее — сразу после чата прошлого матча", (api.chat_open(api.calendar()[D], KO - 2 * 86400 + 60), api.chat_open(api.calendar()[D], KO - 2 * 3600)), (True, True))
expect("открыт всегда ровно один чат", [api.chat_game(None, t)[0] for t in (KO - 3 * 86400 + 3600, KO - 2 * 86400 + 60, KO + 23 * 3600, KO + 25 * 3600)],
       ["2026-12-13", D, D, "2026-12-19"])
expect("первый матч в календаре — чат открыт и до него", api.chat_from({"kickoff": KO - 3 * 86400}), 0)
expect("после суток — только чтение", api.chat_send(U["2"], {"d": D, "tx": "поздно"}, KO + 25 * 3600)[0], 409)
c, r = send("2", "Кузнецов в третьей, наконец-то", T0)
expect("сообщение принято", (c, r["msg"]["nm"], r["msg"]["tx"], "uid" in r["msg"]), (200, "@salavat_fan02", "Кузнецов в третьей, наконец-то", False))
expect("подпись без ника — имя и 4 последние цифры id", api.chat_sig(U["1234821"]), "Ринат · #4821")
expect("не чаще раза в 5 секунд", send("2", "ещё", T0 + 2)[0], 429)
expect("длиннее 500 — нельзя", send("2", "а" * 501, T0 + 10)[0], 400)
expect("пустое — нельзя", send("2", "   ", T0 + 20)[0], 400)
c, r = send("1234821", "Ну судья хуй, опять", T0 + 30)
expect("мат заменён до сохранения", api.chat_store(D)["msgs"][-1]["tx"], "Ну судья ***, опять")
expect("автору о мате ничего не пришло", [m for m, kw in sent if m == "sendMessage"], [])

# ответ и «Вам ответили»
mid = api.chat_store(D)["msgs"][0]["id"]
del sent[:]
c, r = send("1234821", "Согласен", T0 + 40, mid)
expect("ответ с цитатой", r["msg"].get("re"), {"id": mid, "nm": "@salavat_fan02", "tx": "Кузнецов в третьей, наконец-то"})
expect("«Вам ответили» — тому, кому ответили", [(kw["chat_id"], kw["text"].split("\n")[0], kw["reply_markup"]["inline_keyboard"][0][0]["text"]) for m, kw in sent],
       [(2, "💬 Вам ответили в чате «Салавата»", "Открыть чат «Салавата»")])
del sent[:]
send("6", "И я согласен", T0 + 50, mid)
expect("«Вам ответили» не чаще раза в минуту", sent, [])
send("6", "Ещё раз", T0 + 120, mid)
expect("через минуту — снова", len(sent), 1)
del sent[:]
mid3 = send("3", "Давайте", T0 + 130)[1]["msg"]["id"]
send("6", "Тебе отвечаю", T0 + 140, mid3)
expect("у кого бот выключен — не шлём", sent, [])

# ссылка от новичка
del sent[:]
c, r = send("5", "Лучшие ставки тут: bet-site.ru", T0 + 200)
expect("ссылка от новичка не опубликована", (c, r.get("held")), (200, True))
expect("в ленте её нет", any("ставки" in m.get("tx", "") for m in api.chat_state(D, "2", 0, "2", T0 + 201)["msgs"]), False)
expect("владельцу — «Не опубликовано» с кнопками", [(kw["chat_id"], kw["text"][:38], [b["text"] for b in kw["reply_markup"]["inline_keyboard"][0]]) for m, kw in sent],
       [(900, "🔗 Не опубликовано, ссылка от новичка: ", ["Опубликовать", "Закрыть ему чат"])])
cb = sent[0][1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
before = api.chat_state(D, "2", 0, "2", T0 + 202)["last"]
expect("чужой не может нажать", api.chat_callback({"id": "q", "data": cb, "from": {"id": 2}}).get("text"), "Это может только админ")
api.chat_callback({"id": "q", "data": cb, "from": {"id": 900}, "message": {"message_id": 7, "chat": {"id": 900}, "text": "…"}})
st = api.chat_state(D, "2", before, "2", T0 + 203)
expect("«Опубликовать» — сообщение появилось новым номером", [m["tx"] for m in st["msgs"]], ["Лучшие ставки тут: bet-site.ru"])
api.CHAT_LAST.clear()
for i in range(5):
    api.chat_send(U["4"], {"d": D, "tx": f"сообщение {i}"}, T0 + 300 + i * 10)
expect("после 5 сообщений ссылка публикуется сразу", api.chat_send(U["4"], {"d": D, "tx": "www.example.com"}, T0 + 400)[1].get("held"), None)
expect("@канал от новичка — на проверку", api.chat_send(U["6"], {"d": D, "tx": "подписывайтесь @bestbets"}, T0 + 410)[1].get("held"), True)

# жалобы
del sent[:]
bad = api.chat_send(U["4"], {"d": D, "tx": "Все ваши болельщики — клоуны"}, T0 + 500)[1]["msg"]["id"]
expect("на своё жаловаться нельзя", api.chat_report(U["4"], {"d": D, "id": bad}, T0 + 501)[0], 400)
api.chat_report(U["2"], {"d": D, "id": bad}, T0 + 502)
api.chat_report(U["2"], {"d": D, "id": bad}, T0 + 503)  # повтор от того же — не считается
api.chat_report(U["3"], {"d": D, "id": bad}, T0 + 504)
expect("2 жалобы — ещё видно", "hid" in [m for m in api.chat_state(D, "6", 0, "6", T0 + 505)["msgs"] if m["id"] == bad][0], False)
api.chat_report(U["6"], {"d": D, "id": bad}, T0 + 506)
m = [m for m in api.chat_state(D, "6", 0, "6", T0 + 507)["msgs"] if m["id"] == bad][0]
expect("3 жалобы от разных — скрыто у всех, без текста", (m.get("hid"), "tx" in m), ("rep", False))
expect("владельцу — «Скрыто после 3 жалоб»", [(kw["text"][:24], [b["text"] for b in kw["reply_markup"]["inline_keyboard"][0]]) for _, kw in sent],
       [("🛡 Скрыто после 3 жалоб: ", ["Вернуть", "Закрыть ему чат"])])
cbs = [b["callback_data"] for b in sent[0][1]["reply_markup"]["inline_keyboard"][0]]
st = api.chat_state(D, "2", bad, "2", T0 + 508)
expect("приложение узнаёт о скрытии", bad in st["hid"], True)
api.chat_callback({"id": "q", "data": cbs[0], "from": {"id": 900}})
expect("«Вернуть» — снова видно", [m.get("tx") for m in api.chat_state(D, "6", 0, "6", T0 + 509)["msgs"] if m["id"] == bad], ["Все ваши болельщики — клоуны"])
api.chat_callback({"id": "q", "data": cbs[1], "from": {"id": 900}})
c, r = api.chat_send(U["4"], {"d": D, "tx": "а теперь?"}, T0 + 600)
expect("«Закрыть ему чат» — писать нельзя", (c, r.get("error")), (403, "Писать в чат вам закрыто"))
expect("закрытый видит, что ему закрыто", api.chat_state(D, "4", 0, "4", T0 + 601)["closed"], True)
expect("а читать может", len(api.chat_state(D, "4", 0, "4", T0 + 601)["msgs"]) > 0, True)
api.chat_admin(U["900"], {"d": D, "id": bad, "act": "unban"})
expect("владелец вернул чат", api.chat_send(U["4"], {"d": D, "tx": "спасибо"}, T0 + 700)[0], 200)

# реакции и закреп
first = api.chat_store(D)["msgs"][0]["id"]
api.chat_react(U["2"], {"d": D, "id": first, "emoji": "🔥"}, T0 + 710)
c, r = api.chat_react(U["3"], {"d": D, "id": first, "emoji": "🔥"}, T0 + 711)
expect("реакции считаются", r["rx"], {"🔥": 2})
c, r = api.chat_react(U["3"], {"d": D, "id": first, "emoji": "🔥"}, T0 + 712)
expect("повторное нажатие снимает", (r["rx"], r["myrx"]), ({"🔥": 1}, []))
expect("чужая реакция не принимается", api.chat_react(U["3"], {"d": D, "id": first, "emoji": "💩"}, T0 + 713)[0], 400)
api.chat_react(U["2"], {"d": D, "ev": "g:1", "emoji": "👏"}, T0 + 714)
expect("реакции под голом", api.chat_state(D, "2", 0, "2", T0 + 715)["ev"], {"g:1": {"👏": 1}})
expect("закреп — только владелец", api.chat_admin(U["2"], {"d": D, "act": "pin", "tx": "x"})[0], 403)
api.chat_admin(U["900"], {"d": D, "act": "pin", "tx": "Смотрим выезд вместе"})
expect("закреп виден всем", api.chat_state(D, None, 0, "ip:1", T0 + 716)["pin"]["tx"], "Смотрим выезд вместе")
expect("вне Телеграма: нет своих пометок", "own" in api.chat_state(D, None, 0, "ip:1", T0 + 716), False)
expect("в чате сейчас — разные люди за последнюю минуту", api.chat_state(D, None, 0, "ip:2", T0 + 717)["now"], 3)

# опрос «Кто забьёт следующим?»
expect("без состава опроса нет", "poll" in api.chat_state(D, "2", 0, "2", T0 + 800), False)
api._cache["lineups"] = {D: {"ok": True, "f": [["Мэттью Маджо", "Вадим Шипачев", "Данил Алалыкин"], ["Шелдон Ремпал", "Александр Жаровский", "Иван Морозов"]],
                             "d": [], "g": ["Семен Вязовой"]}}
rawpts = {}
for r_ in api.page_const(PAGE_TXT, "RAW") or []:
    rawpts[r_[1]] = (r_[4] or 0) + (r_[5] or 0)
api.PAGE = os.path.join(HERE, "..", "..", "index.html")
p = api.chat_state(D, "2", 0, "2", T0 + 801)["poll"]
want = sorted(["Мэттью Маджо", "Вадим Шипачев", "Данил Алалыкин", "Шелдон Ремпал", "Александр Жаровский", "Иван Морозов"], key=lambda n: -rawpts.get(n, -1))[:3]
expect("варианты — 3 нападающих из состава по очкам + «Другой / соперник»", p["opts"], want + ["Другой / соперник"])
api.chat_vote(U["2"], {"d": D, "round": 0, "pick": want[0]}, T0 + 802)
api.chat_vote(U["3"], {"d": D, "round": 0, "pick": "Другой / соперник"}, T0 + 803)
api.chat_vote(U["6"], {"d": D, "round": 0, "pick": want[1]}, T0 + 804)
c, r = api.chat_vote(U["6"], {"d": D, "round": 0, "pick": want[0]}, T0 + 805)
expect("голос можно поменять до гола", (r["poll"]["n"], r["poll"]["c"][want[0]], r["poll"]["my"]), (3, 2, want[0]))
expect("неизвестный вариант", api.chat_vote(U["6"], {"d": D, "round": 0, "pick": "Кто-то"}, T0 + 806)[0], 400)
api.LIVE.clear()
api.LIVE.update(d=D, on=True, fin=False, goals=[{"t": 872, "who": want[0], "mine": True, "us": 1, "them": 0}])
expect("старый раунд после гола закрыт", api.chat_vote(U["2"], {"d": D, "round": 0, "pick": want[0]}, KO + 900)[0], 409)
p = api.chat_state(D, "2", 0, "2", KO + 901)["poll"]
expect("итог раунда: угадали 2 из 3", (p["res"][0]["win"], p["res"][0]["ok"], p["res"][0]["n"], p["r"]), (want[0], 2, 3, 1))
api.chat_vote(U["2"], {"d": D, "round": 1, "pick": want[1]}, KO + 902)
api.chat_vote(U["3"], {"d": D, "round": 1, "pick": "Другой / соперник"}, KO + 903)
api.LIVE["goals"].append({"t": 1500, "who": "Дмитрий Яшкин", "mine": False, "us": 1, "them": 1})
p = api.chat_state(D, "3", 0, "3", KO + 1600)["poll"]
expect("гол соперника — угадал «Другой / соперник»", (p["res"][1]["win"], p["res"][1]["ok"], p["res"][1]["my"]), ("Другой / соперник", 1, "Другой / соперник"))

# кнопка под голом: N — сообщений в чате; в чатах болельщиков — ссылка
api.BOT_NAME["v"] = "zvenya_bot"
mk = api.chat_mk(D)
n = api.chat_count(D)
expect("кнопка «Обсудить в чате матча · N»", (mk["reply_markup"]["inline_keyboard"][0][0]["text"], mk["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"].endswith("/#chat-" + D)),
       (f"💬 Обсудить в чате матча · {n}", True))
expect("в группах — ссылка на приложение", mk["gextra"]["reply_markup"]["inline_keyboard"][0][0]["url"], "https://t.me/zvenya_bot?startapp=chat-" + D)

del sent[:]
api.load("groups")["-100"] = {"on": True}
api.sr_assists = lambda d, g, t, who: ["Сучков", "Алалыкин"]
pst = {"pend": [{"t": 872, "who": "Вадим Шипачев", "head": "🚨 ГОЛ «САЛАВАТА»!", "us": 1, "them": 0, "msgs": [[2, 10], [-100, 11]], "t0": KO + 880}]}
api.assists_tick(D, api.calendar()[D], pst, KO + 900)
expect("передачи дописаны, кнопка чата осталась (личные — приложение, группа — ссылка)",
       [(m, kw["chat_id"], "(Сучков, Алалыкин)" in kw["text"], list(kw["reply_markup"]["inline_keyboard"][0][0])[1]) for m, kw in sent],
       [("editMessageText", 2, True, "web_app"), ("editMessageText", -100, True, "url")])
api.load("groups").pop("-100")

# после матча: «Сообщение матча», разбор
api.LIVE["fin"] = True
st = api.chat_state(D, "2", 0, "2", KO + 3 * 3600)
expect("после матча — «Сообщение матча» с реакциями", (st["top"]["tx"], st["top"]["e"], st["top"]["en"]), ("Кузнецов в третьей, наконец-то", "🔥", 1))
expect("после матча опрос закрыт", st["poll"]["open"], False)
expect("строки в разборе", api.chat_razbor(D).split("\n"),
       ["💬 Сообщение матча (🔥 1): @salavat_fan02 — «Кузнецов в третьей, наконец-то»",
        f"🎯 «Кто забьёт следующим»: {want[0].split()[-1]} — угадали 67%; соперник — угадали 50%"])
expect("чата не было — в разборе ничего", api.chat_razbor("2026-12-19"), "")
expect("архив читается, писать нельзя", (api.chat_state(D, "2", 0, "2", KO + 30 * 3600)["open"], api.chat_send(U["2"], {"d": D, "tx": "эй"}, KO + 30 * 3600)[0]), (False, 409))
expect("без даты — ближайший/идущий матч", api.chat_game(None, KO - 600)[0], D)
expect("uid нигде не отдаётся", "1234821" in json.dumps(api.chat_state(D, "2", 0, "2", KO + 3 * 3600), ensure_ascii=False), False)

# ----- чаты «Тороса» и «Толпара» (решение владельца 11.12): свои комнаты, переключатель, «чат открыт», один вечер
SKO = datetime.fromisoformat("2026-12-23T19:00:00").replace(tzinfo=api.MSK).timestamp()  # «Салават» в 21:00 по Уфе
FK = SKO - 2 * 3600  # «Толпар» в 19:00 по Уфе — тот же вечер
TKO = datetime.fromisoformat("2026-12-20T17:00:00").replace(tzinfo=api.MSK).timestamp()  # «Торос» в 19:00 по Уфе, «Салават» не играет
api.calendar = lambda: {"2026-12-21": {"o": "Динамо Мн", "home": True, "kickoff": SKO - 2 * 86400 + 600, "deadline": 0},
                        "2026-12-23": {"o": "Нефтехимик", "home": False, "kickoff": SKO, "deadline": 0}}
api._t_games["tolpar"] = ([{"d": "2026-12-23", "o": "Белые медведи", "home": True, "kickoff": FK, "t": "МХЛ"},
                           {"d": "2026-12-25", "o": "Динамо-Шинник", "home": False, "kickoff": 0, "t": "МХЛ"}],
                          [{"d": "2026-12-19", "o": "Мамонты Югры", "home": True, "us": 3, "them": 2, "x": ""}])
api._t_games["toros"] = ([{"d": "2026-12-20", "o": "ЦСК ВВС", "home": True, "kickoff": TKO, "t": "ВХЛ"}],
                         [{"d": "2026-12-13", "o": "СКА-ВМФ", "home": False, "us": 2, "them": 1, "x": ""}])
for k in ("toros", "tolpar"):
    api.TL[k].clear()
    api.TL[k]["on"] = False
R = "tolpar-2026-12-23"
expect("комната: дата — «Салават», «toros-…»/«tolpar-…» — фарм-клубы, чужое — нет",
       [api.chat_split(x) for x in ("2026-12-23", R, "spartak-2026-12-23", "2026-12-2")],
       [("sal", "2026-12-23"), ("tolpar", "2026-12-23"), (None, None), (None, None)])
cal = api.chat_cal("tolpar")
expect("расписание «Толпара»: время начала, неизвестное — 19:00 по Уфе", (cal["2026-12-23"]["kickoff"], cal["2026-12-25"].get("ko0"),
       datetime.fromtimestamp(cal["2026-12-25"]["kickoff"], api.UFA).strftime("%H:%M")), (FK, True, "19:00"))
expect("чат «Толпара» открывается через сутки после прошлого матча «Толпара»", (api.chat_game(None, FK - 1800, "tolpar")[0], api.chat_from(api.chat_game(R)[1])),
       (R, cal["2026-12-19"]["kickoff"] + 86400))
api.CHAT_LAST.clear()
c, r = api.chat_send(U["2"], {"d": R, "tx": "Вперёд, «Толпар»!"}, FK - 1700)
expect("в чат «Толпара» пишется в свою комнату, чат «Салавата» не задет", (c, api.chat_count(R), api.chat_count("2026-12-23")), (200, 1, 0))
api._cache["lineups"]["2026-12-23"] = api._cache["lineups"][D]
st = api.chat_state(R, "2", 0, "2", FK - 1600)
expect("у «Толпара» нет опроса, у «Салавата» в тот же день — есть", ("poll" in st, "poll" in api.chat_state("2026-12-23", "2", 0, "2", FK - 1600)), (False, True))
expect("ответ чата «Толпара»: команда, лига, соперник", (st["k"], st["t"], st["o"], st["home"]), ("tolpar", "МХЛ", "Белые медведи", True))
api.TL["tolpar"].update(on=True, key="tolpar", d="2026-12-23", o="Белые медведи", home=True, kickoff=FK, us=2, them=1, period=3, x="", fin=False,
                        goals=[{"t": 2472, "p": 3, "who": "Александр Ранерт", "a": ["Дегтярёв", "Карасёв"], "mine": True, "us": 2, "them": 1, "at": FK + 4100}],
                        pens=[{"t": 900, "who": "Иван Иванов", "why": "Подножка", "min": 2, "mine": False, "at": FK + 1500}])
st = api.chat_state(R, "2", 0, "2", FK + 4200)
expect("трансляция «Толпара» в чате: счёт, голы с передачами, удаления", (st["lv"]["us"], st["lv"]["them"], st["lv"]["goals"][0]["a"], st["lv"]["pens"][0]["why"], st["lv"]["on"]),
       (2, 1, ["Дегтярёв", "Карасёв"], "Подножка", True))
tb = st["tabs"]
expect("переключатель: текущий чат каждой команды", ({k: (tb[k] or {}).get("room") for k in tb}, tb["tolpar"]["live"], tb["tolpar"]["us"], tb["tolpar"]["total"]),
       ({"sal": "2026-12-23", "toros": "toros-2026-12-20", "tolpar": R}, True, 2, 1))
expect("до начала «Салавата» общая ссылка ведёт в идущий матч «Толпара»", st["def"], "tolpar")
expect("при пересечении общая ссылка ведёт в «Салават»", api.chat_def(SKO + 3), "sal")
expect("прямая ссылка «Толпара» работает во время «Салавата»", api.chat_state(R, now=SKO+3)["k"], "tolpar")
expect("«Салават» не играет — «Торос», который играет сегодня", api.chat_def(TKO - 3600), "toros")
expect("никто не играет — «Салават»", api.chat_def(TKO + 86400 + 3600), "sal")
expect("без комнаты и без команды — «Салават» (старое приложение)", api.chat_state(None, None, 0, "ip:9", FK - 1600)["d"], "2026-12-23")
expect("t=toros — чат «Тороса»", api.chat_state(None, None, 0, "ip:9", TKO - 600, k="toros")["d"], "toros-2026-12-20")
del sent[:]
api.CHAT_LAST.clear()
mid = api.chat_store(R)["msgs"][0]["id"]
api.chat_send(U["4"], {"d": R, "tx": "Ранерт!", "re": mid}, FK + 4300)
rp = [kw for m, kw in sent if m == "sendMessage"]
expect("«Вам ответили в чате «Толпара»» — кнопка ведёт в чат «Толпара»",
       (rp[0]["text"].split("\n")[0], rp[0]["reply_markup"]["inline_keyboard"][0][0]["text"], rp[0]["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"].endswith("/#chat-" + R)),
       ("💬 Вам ответили в чате «Толпара»", "Открыть чат «Толпара»", True))
expect("кнопки владельца работают и в чате «Толпара»", api.chat_callback({"id": "q", "from": {"id": 900}, "data": f"ch|back|{R}|{mid}", "message": {}}).get("text"), "↩️ Возвращено")
mk = api.chat_farm_mk("tolpar", "2026-12-23")["reply_markup"]["inline_keyboard"][0][0]
sk = api.farm_start_kb("tolpar", "2026-12-23")["inline_keyboard"][0]
expect("кнопки «Толпара»: под голом и рядом с трансляцией", (mk["text"], [b["text"] for b in sk], sk[1]["web_app"]["url"].endswith("/#chat-" + R)),
       ("💬 Обсудить в чате «Толпара» · 2", ["Смотреть трансляцию", "💬 Чат «Толпара» · 2"], True))

# «💬 Чат «Салавата» открыт» за час: «Салават» — у кого «Матч онлайн»; фарм-клуб — у кого «все голы»; при совпадении — один клуб и одна кнопка
api._cache["subs"] = {"11": {"on": True}, "12": {"on": True, "goals": False}, "13": {"on": True, "m_tolpar": "fin", "m_toros": "all"}, "14": {"on": False}}
api._cache["sent"] = {}


def invites(at):
    del sent[:]
    api.chat_invite_tick(at)
    return sorted((kw["chat_id"], kw["text"].split("\n")[0]) for m, kw in sent if m == "sendMessage")


expect("«Толпар» в один вечер с «Салаватом» — своего «чат открыт» нет", (invites(FK - 3000), R + "|chatinv" in api._cache["sent"]), ([], True))
got = invites(SKO - 3000)
expect("«Салават»: «чат открыт» — у кого «Матч онлайн»", got, [(11, "💬 Чат «Салавата» открыт"), (13, "💬 Чат «Салавата» открыт")])
m0 = [kw for m, kw in sent if m == "sendMessage"][0]
expect("в приглашении «Салавата» одна кнопка и нет других клубов",
       ("Толпар" in m0["text"], "Торос" in m0["text"],
        [(b["text"], b["web_app"]["url"]) for row in m0["reply_markup"]["inline_keyboard"] for b in row]),
       (False, False, [("Открыть чат «Салавата»", api.APP + "/#chat-2026-12-23")]))
expect("второй раз не зовём", invites(SKO - 2900), [])
got = invites(TKO - 3000)
expect("«Торос» без «Салавата» — свой «чат открыт»", [t for c, t in got], ["💬 Чат «Тороса» открыт"] * 2)
m0 = [kw for m, kw in sent if m == "sendMessage"][0]
expect("текст и кнопка «Тороса»", (m0["text"], m0["reply_markup"]["inline_keyboard"][0][0]["text"], m0["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"].endswith("/#chat-toros-2026-12-20")),
       ("💬 Чат «Тороса» открыт\nТорос — ЦСК ВВС, сегодня в 19:00 по Уфе.", "Открыть чат «Тороса»", True))
expect("кому «Торос»: не выключен /goals и «все голы»", [c for c, t in got], [11, 13])
k25 = api.chat_cal("tolpar")["2026-12-25"]["kickoff"]
expect("время начала неизвестно — не зовём", invites(k25 - 3000), [])

# в tids рядом с матчами лежат номера онлайн-трансляций («toros|2026-12-11|on» → "123456") — чат не должен на них падать
ids = api.load("tids")
ids["tolpar|2026-12-23|on"] = "654321"
ids["toros|2026-12-21"] = {}
api.save("tids")
cal = api.chat_cal("tolpar")
expect("номер трансляции в tids — не матч, чат и карточки работают", (sorted(cal) == sorted(k for k in cal if re.fullmatch(r"\d{4}-\d\d-\d\d", k)),
       "2026-12-23|on" in cal, api.chat_state(R, "2", 0, "2", FK)["k"], sorted(api.chat_tabs(FK))), (True, False, "tolpar", sorted(api.CHAT_KEYS)))

print("ВСЁ В ПОРЯДКЕ" if ok else "ЕСТЬ ОШИБКИ")
sys.exit(0 if ok else 1)
