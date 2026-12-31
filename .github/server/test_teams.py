#!/usr/bin/env python3
"""Трансляции других команд без сети: python3 .github/server/test_teams.py

Сборная России, «Торос» (ВХЛ) и «Толпар» (МХЛ). Страницы — в вёрстке матч-центра «Спорт-Экспресса» (данные goalsAndPenalties):
у сборной голы с авторами, у ВХЛ и МХЛ сайт даёт только счёт и состояние матча. Голы с авторами и передачами и удаления
обеих команд у «Тороса» и «Толпара» — из онлайн-трансляции лиги (online.vhlru.ru, text.mhl.khl.ru; вёрстка — как на настоящих
страницах 09.12.2026, сами страницы — в fixtures/), запасные источники — протокол vhlru.ru и открытый канал клуба
(t.me/s/toros_hockeyclub, t.me/s/hctolpar). Состав «Тороса» на матч — из той же трансляции ВХЛ: игрок «Салавата» в нём — сообщение.
Проверяются сообщения бота, отключение команд (/toros), /api/public/teams и что «Матч онлайн» «Салавата» и игра не задеваются.
"""
import json
import os
import re
import time
import sys
import tempfile
from datetime import datetime

os.environ["ZV_DATA"] = tempfile.mkdtemp()
os.environ["BOT_TOKEN"] = "test"
os.environ["ZV_SEASON"] = os.path.join(os.environ["ZV_DATA"], "season.json")  # календари лиг — свои в тестах ниже, без настоящего файла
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
     "tolpar": {"goals": [], "code": "not-started"}, "vhl": [], "down": set(), "chan": {"toros_hockeyclub": [], "hctolpar": []},
     "vo": [], "vcomp": {"A": [], "B": []}, "mo": []}


def _clock(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def vhl_ev(e):
    """Событие онлайн-трансляции ВХЛ в вёрстке online.vhlru.ru: ("goal", с, хоз, гост, команда, «97. Фамилия Имя», [передачи]),
    ("pen", с, команда, игрок, мин, нарушение), ("bench", с, команда, отбывал, мин, нарушение), ("txt", «18:30», текст)."""
    pl = lambda n, i: f'<a href="//vhlru.ru/players/{i}/" class="color-black">{n}</a>'
    if e[0] == "goal":
        _, t, h, a, team, who, ast = e
        asts = (", ассистенты: " + ", ".join(f'<strong class="color-black">{pl(x, 2)}</strong>' for x in ast)) if ast else ""
        return (f'<div class="game-event-item game-event-item--go"> <div class="game-event-item__left"> <div class="game-event-item__left-info"> <time class="game-event-item__time"> {_clock(t)} </time> '
                f'<div class="game-event-item__score"> <div class="game-event-item__score-re"> <p class="game-event-item__score-re__num"> <b class="color-primary">{h}</b><span class="game-event-item__score-separator">-</span><b class="color-black">{a}</b> </p> </div> <p class="game-event-item__score-status"> РАВ </p> </div> </div> </div> '
                f'<div class="game-event-item__right"> <p> <strong class="d-block_mob color-primary">Изменение счета:</strong> {team}. <strong class="color-black">{pl(who, 1)}</strong>{asts} </p> <div> <p class="color-black"> В равенстве. </p> </div> </div> </div> ')
    if e[0] in ("pen", "bench"):
        _, t, team, who, mins, why = e
        body = (f'{team}.&nbsp;<a class="color-black roboto-bold" href="//vhlru.ru/players/3/"><b>{who}</b></a>. {mins} мин. {why}.' if e[0] == "pen" else
                f'{team}.<strong class="d-block_mob roboto-bold color-danger">Командный штраф</strong>. {mins} мин. {why}. Отбывал:&nbsp;<a class="color-black roboto-bold" href="//vhlru.ru/players/4/">{who}</a>')
        return (f'<div class="game-event-item game-event-item--pn"><div class="game-event-item__left"><div class="game-event-item__left-info"><time class="game-event-item__time extra_right_">{_clock(t)}</time></div></div>'
                f'<div class="game-event-item__right"><div class="game-event-item__right-row"><p class="color-black"><strong class="d-block_mob color-danger">Удаление. </strong> {body}</p></div></div></div>')
    return f'<div class="game-event-item game-event-item--co"><div class="game-event-item__left"><div class="game-event-item__left-info"><time class="game-event-item__time">{e[1]}</time></div></div><div class="game-event-item__right"><p>{e[2]}</p></div></div> '


def vhl_online():
    comp = "".join(f'<div class="game-composition__group-items-{side}">' + "".join(
        f'<div class="game-composition__person-info"><a href="//vhlru.ru/players/9/" class="game-composition__person-name"> {n}.&nbsp;{last} <span class="game-composition__person-name-first">{first}</span> </a></div>'
        for n, last, first in S["vcomp"][side]) + "</div>" for side in "AB")
    return ("<html><head><title>Хоккей. ВХЛ. Регулярный чемпионат. Игра номер 460 12 дек 2026: СКА-ВМФ-Торос (онлайн трансляция)</title></head><body>"
            + '<div class="game__status">1-й период</div>'
            + "".join(vhl_ev(e) for e in reversed(S["vo"] + [("txt", "17:00", "Начало игры")])) + f'<div class="game-composition">{comp}</div></body></html>')


VHL_LIST = ('<div class="frontpage_calendar__match swiper-slide"><p>ХИМ</p><div class="frontpage_calendar__match-status"> 1 период </div><p>РЯЗ</p>'
            '<div class="slider-item__hover"><a href="905000.html" class="slider-item__hover-link">Просмотр</a></div></div>'
            '<div class="frontpage_calendar__match swiper-slide"><p>СКА</p><div class="frontpage_calendar__match-status"> не начался </div><p>ТРС</p>'
            '<div class="slider-item__hover"><a href="905001.html" class="slider-item__hover-link">Просмотр</a></div></div>')


def mhl_ev(e):
    """Событие онлайн-трансляции МХЛ в вёрстке text.mhl.khl.ru (те же кортежи, что у vhl_ev)."""
    if e[0] == "goal":
        _, t, h, a, team, who, ast = e
        asts = (", ассистенты: " + ", ".join(f'<a href="//mhl.khl.ru/players/2/">{x}</a>' for x in ast)) if ast else ""
        return (f'<li class="b-text_translation_item b-big_round_inside"><div class="b-center_scale_point"><span class="b-big_round b-round_left m-goal"><span class="e-event_time">{_clock(t)}</span>'
                f'<h3><b>{h}</b>—{a}</h3><span class="e-abbr">РАВ</span></span></div><div class="b-right m-goal"><div class="b-txt_block"><div class="m-fr"><a href="//mhl.webcaster.pro/iframe/feed/1" class="videolink"><span class="m-vp"></span>Видео</a></div>'
                f'<p>Изменение счета: {team}. <a href="//mhl.khl.ru/players/1/"><b>{who}</b></a>{asts}</p><p>В равенстве.</p></div></div></li> ')
    _, t, team, who, mins, why = e
    return (f'<li class="b-text_translation_item"><div class="b-center_scale_point"><span class="b-small_round b-round_right m-txt m-del"><span class="e-event_time">{_clock(t)}</span></span></div>'
            f'<div class="b-right m-del"><div class="b-txt_block"><p class="e-action_txt">Удаление. {team}. &nbsp;<a href="//mhl.khl.ru/players/3/"><b>{who}</b></a>. {mins} мин. {why}.</p></div></div></li> ')


MHL_LIST = ('<li class="top_calendar_item"><div>Авто</div><div>3</div><div>Мамонты Югры</div><div>2</div><a href="906000.html">Просмотр</a></li>'
            '<li class="top_calendar_item"><div>МХК Молот</div><div>0</div><div>Толпар</div><div>1</div><a href="906001.html">Просмотр</a></li>')


def chan_page(ch):
    """Открытая лента канала в вёрстке t.me/s/: посты (минута после начала «Толпара», текст)."""
    out = ""
    for i, (mins, text, *ph) in enumerate(S["chan"][ch]):
        ts = datetime.fromtimestamp(KT + mins * 60, api.UFA).isoformat()
        img = "".join(f'<a class="tgme_widget_message_photo_wrap" style="width:800px;background-image:url(\'{u}\')"></a>' for u in ph)
        out += (f'<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message" data-post="{ch}/{100 + i}">{img}'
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
    if url in ("https://allhockey.ru/", "https://www.livesport.ru/hockey/"):
        return ""  # Проверка независимых табло в test_delivery.py
    if url == api.FHR:
        return ""  # Проверка резервной ленты СЭ. ФХР проверяется в test_delivery.py.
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
    if url == "https://online.vhlru.ru/online/":
        return VHL_LIST
    if url == "https://online.vhlru.ru/online/905001.html":
        return vhl_online()
    if url == "https://text.mhl.khl.ru/":
        return MHL_LIST
    if url == "https://text.mhl.khl.ru/906001.html":
        return ("<html><head><title>Хоккей. МХЛ. Регулярный чемпионат. Игра номер 470 12 дек 2026: МХК Молот-Толпар (онлайн трансляция)</title></head><body><ul>"
                + "".join(mhl_ev(e) for e in reversed(S["mo"])) + "</ul></body></html>")
    raise AssertionError(url)


api.fetch = fake_fetch
api.our_surnames = lambda: {"Жаровский", "Вязовой", "Цулыгин"}
api.farm_names = lambda key: {"toros": ["Дмитрий Сидляров", "Олег Седанцов", "Павел Волокитин", "Николай Хворов"],
                              "tolpar": ["Александр Ранерт", "Ярослав Ахметов", "Михаил Шебякин", "Артемий Ласкавый"]}.get(key, [])
kbs, calls = [], []


def fake_tg(method, **kw):
    calls.append((method, kw.get("chat_id"), kw.get("text"), kw.get("disable_notification")))
    if "text" in kw:
        msgs.append((kw["chat_id"], kw["text"]))
    kbs.append(kw.get("reply_markup"))
    return {"ok": True, "result": {"message_id": 1}}


api.tg = fake_tg
api.calendar = lambda: {}
api.nat_calendar = lambda: {D: {"o": "Беларусь", "t": "Кубок Первого канала", "kickoff": KN}}
api._cache["subs"] = {"1": {"on": True, "goals": True}, "2": {"on": True, "goals": False}, "3": {"on": True, "goals": True, "t_toros": False},
                      "4": {"on": False}}


def tick(key, at):
    del msgs[:], calls[:]
    [api._t_page.pop(u) for u in list(api._t_page) if u.startswith(("https://t.me/", "https://online.vhlru.ru/", "https://text.mhl.khl.ru/"))]  # кэш по настоящим часам
    api.team_tick(key, at)
    return [t for c, t in msgs if c == 1]


def who_got(key, at):
    del msgs[:]
    api.team_tick(key, at)
    return sorted({c for c, t in msgs})


# ---------- сборная
expect("сборная: за 2 часа — тишина", (tick("nat", KN - 7200), api.TL["nat"].get("on")), ([], False))
expect("сборная: за 50 минут — тишина, плашка с соперником", (tick("nat", KN - 3000), api.TL["nat"]["o"], api.TL["nat"]["us"]), ([], "Беларусь", 0))
expect("сборная: без напоминания", tick("nat", KN - 1700), [])
expect("сборная: найдена в дневном списке, Россия дома", api.load("tids").get(f"nat|{D}"), {"id": "140001", "home": True, "o": "Беларусь", "kickoff": KN})
S["nat"]["code"] = "1st-period"
expect("сборная: без уведомлений о начале", tick("nat", KN + 30), [])
S["nat"]["goals"] = [(1, 412, "Александр Жаровский", True, ["Ярослав Цулыгин", "Никита Гусев"])]
expect("сборная: без уведомлений об игроках", tick("nat", KN + 500), [])
expect("сборная: повторно не шлём", tick("nat", KN + 530), [])
S["nat"]["code"], S["nat"]["goals"] = "2st-period", S["nat"]["goals"] + [(2, 1500, "Павел Петров", False, [])]
S["nat"]["pens"] = [(2, 1300, "Иван Иванов", "подножка", "Беларусь")]
expect("сборная: без уведомлений о сопернике", tick("nat", KN + 2600), [])
t = api.TL["nat"]
expect("сборная: лента для приложения", ([(g["who"], g["mine"], g["sy"], g["a"]) for g in t["goals"]], [(p["who"], p["mine"]) for p in t["pens"]], t["period"], t["ru"]),
       ([("Александр Жаровский", True, True, ["Ярослав Цулыгин", "Никита Гусев"]), ("Павел Петров", False, False, [])], [("Иван Иванов", False)], 2, 1))
S["nat"]["code"], S["nat"]["goals"] = "finished", S["nat"]["goals"] + [(3, 2950, "Никита Нестеров", True, [])]
tick("nat", KN + 4000)
expect("сборная: архивный итог не рассылается", msgs, [])
expect("сборная: итог второй раз не шлём", tick("nat", KN + 4030), [])
expect("сборная: итог закреплён после окна", (tick("nat", KN + 6 * 3600), api.TL["nat"].get("kept"), api.TL["nat"].get("us")), ([], True, 2))
expect("сборная: через 2 дня итога нет", (api.team_tick("nat", KN + 48 * 3600), api.TL["nat"].get("on")), (False, False))
expect("/api/public/nat = состояние сборной", api.NATL is api.TL["nat"], True)

# ---------- «Торос»: онлайн-трансляция ВХЛ — голы с авторами и передачами и удаления обеих команд; кто выключил /toros, тому не шлём
expect("Торос: до 8 утра не ищем", (tick("toros", KT - 12 * 3600), api.load("tids").get(f"toros|{D}")), ([], None))
expect("Торос: за 2 часа — найден в расписании клуба, ждём", (tick("toros", KT - 7000), api.load("tids").get(f"toros|{D}")),
       ([], {"id": "150001", "home": False, "o": "СКА-ВМФ", "kickoff": KT}))
expect("Торос: за полчаса — трансляция лиги найдена в списке матчей дня (чужой матч не открываем)",
       (tick("toros", KT - 1800), api.load("tids").get(f"toros|{D}|on")), ([], "905001"))
expect("Торос: начало по ВХЛ при 0:0 и задержке СЭ — только тем, у кого не выключен", (who_got("toros", KT + 20), msgs[0][1] if msgs else ""),
       ([1], "🏒 «Торос»: матч начался!\nСКА-ВМФ — Торос\nНе присылать про «Тороса»: /toros · только итог: /settings"))
expect("Торос: кнопка открывает «Торос» во вкладке «Матч»", kbs[-1]["inline_keyboard"][0][0]["web_app"]["url"], api.APP + "/?team=toros#games")
expect("Торос: рядом — кнопка чата «Тороса»", [(b["text"], b["web_app"]["url"]) for b in kbs[-1]["inline_keyboard"][0][1:]],
       [("💬 Чат «Тороса»", api.APP + "/#chat-toros-" + D)])
expect("Торос: период из шапки ВХЛ", api.TL["toros"]["period"], 1)
S["toros"]["code"] = "1st-period"
expect("Торос: после обновления СЭ старт не дублируется", tick("toros", KT + 40), [])
S["toros"]["goals"] = [(1, 0, "", True, [])]
expect("Торос: гол на «Спорт-Экспрессе», в трансляции лиги ещё нет — ждём автора", tick("toros", KT + 330), [])
S["vo"] = [("goal", 310, 1, 0, "СКА-ВМФ", "11. Петров Пётр", []), ("pen", 617, "Торос", "85. Будницкий Виталий", 2, "Подножка")]
expect("Торос: в трансляции лиги — гол соперника с автором и наше удаление", tick("toros", KT + 640),
       ["Гол — СКА-ВМФ\nСКА-ВМФ 1:0 Торос\n🏒 Пётр Петров\n⏱ 5:10 (1-й период)", "⛔ Удаление (Торос)\nВиталий Будницкий — подножка, 2 мин\n⏱ 10:17 (1-й период)"])
expect("Торос: гол соперника — без звука, наше удаление — со звуком", [c[3] for c in calls if c[0] == "sendMessage" and c[1] == 1], [True, False])
S["vo"] += [("goal", 1351, 1, 1, "Торос", "23. Сидляров Дмитрий", ["44. Хворов Николай", "22. Седанцов Олег"]),
            ("bench", 1500, "СКА-ВМФ", "17. Иванов Иван", 2, "Задержка игры")]
expect("Торос: трансляция лиги впереди «Спорт-Экспресса» — наш гол с передачами сразу, командный штраф соперника", tick("toros", KT + 1560),
       ["🚨 Гол «Тороса»!\nСКА-ВМФ 1:1 Торос\n🏒 Дмитрий Сидляров (Николай Хворов, Олег Седанцов)\n⏱ 22:31 (2-й период, 2:31)",
        "⛔ Удаление (СКА-ВМФ · матч «Тороса»)\nКомандный штраф (отбывал Иван Иванов) — задержка игры, 2 мин\n⏱ 25:00 (2-й период, 5:00)"])
expect("Торос: то же ещё раз — не повторяем", tick("toros", KT + 1600), [])
S["toros"]["code"] = "2st-period"
S["toros"]["goals"] += [(2, 0, "", False, []), (2, 0, "", False, [])]
S["down"].add("online.vhlru.ru")
expect("Торос: трансляция лиги не открылась — гол со «Спорт-Экспресса» ждёт автора", tick("toros", KT + 2400), [])
expect("Торос: ещё ждём (2 минуты)", tick("toros", KT + 2520), [])
expect("Торос: через 2,5 минуты уходит без автора", tick("toros", KT + 2560), ["🚨 Гол «Тороса»!\nСКА-ВМФ 1:2 Торос\n⏱ 2-й период"])
expect("Торос: пока трансляции нет — в приложении остаются авторы прежних голов", [g["who"] for g in api.TL["toros"]["goals"]], ["Пётр Петров", "Дмитрий Сидляров", ""])
S["down"].discard("online.vhlru.ru")
S["vo"].append(("goal", 2340, 1, 2, "Торос", "22. Седанцов Олег", ["23. Сидляров Дмитрий"]))
expect("Торос: автор и передача появились — дописаны в то же сообщение", (tick("toros", KT + 2600), [c[0] for c in calls if c[1] == 1]),
       (["🚨 Гол «Тороса»!\nСКА-ВМФ 1:2 Торос\n🏒 Олег Седанцов (Дмитрий Сидляров)\n⏱ 39:00 (2-й период, 19:00)"], ["editMessageText"]))
expect("Торос: при правке кнопка чата «Тороса» не пропадает", (kbs[-1]["inline_keyboard"][0][0]["text"], kbs[-1]["inline_keyboard"][0][0]["web_app"]["url"]),
       ("💬 Обсудить в чате «Тороса»", api.APP + "/#chat-toros-" + D))
expect("Торос: второй раз не правим", tick("toros", KT + 2640), [])
S["toros"]["code"] = "finished"
expect("Торос: итог", tick("toros", KT + 9000), ["🏁 «Торос»: победа!\nСКА-ВМФ 1:2 Торос"])
expect("Торос: в приложении счёт «наши : соперник»", (api.TL["toros"]["us"], api.TL["toros"]["them"], api.TL["toros"]["fin"], api.TL["toros"]["home"]), (2, 1, True, False))
t = api.TL["toros"]
expect("Торос: лента для приложения — авторы, передачи, периоды обеих команд", [(g["who"], g["a"], g["mine"], g["ru"], g["p"]) for g in t["goals"]],
       [("Пётр Петров", [], False, False, 1), ("Дмитрий Сидляров", ["Николай Хворов", "Олег Седанцов"], True, True, 2),
        ("Олег Седанцов", ["Дмитрий Сидляров"], True, True, 2)])
expect("Торос: удаления обеих команд — с минутами и командным штрафом", [(p["who"], p["served"], p["min"], p["why"], p["mine"]) for p in t["pens"]],
       [("Виталий Будницкий", "", 2, "подножка", True), ("", "Иван Иванов", 2, "задержка игры", False)])

# ---------- «Толпар»: время не объявлено (00:00), онлайн-трансляция МХЛ, запасной источник — канал клуба
api._cache["tids"].pop(f"tolpar|{D}", None)
expect("Толпар: время 00:00 — ждём весь день, без ошибки; трансляция МХЛ найдена", (tick("tolpar", KT), api.TL["tolpar"].get("kickoff"), api.load("tids").get(f"tolpar|{D}|on")),
       ([], 0, "906001"))
S["tolpar"]["code"] = "2st-period"
S["tolpar"]["goals"] = [(1, 0, "", False, [])]
S["mo"] = [("goal", 470, 0, 1, "Толпар", "8. Ранерт Александр", ["14. Ахметов Ярослав"])]
expect("Толпар: начало и гол с автором и передачей из трансляции МХЛ", tick("tolpar", KT + 600),
       ["🏒 «Толпар»: матч начался!\nМХК Молот — Толпар\nНе присылать про «Толпара»: /tolpar · только итог: /settings",
        "🚨 Гол «Толпара»!\nМХК Молот 0:1 Толпар\n🏒 Александр Ранерт (Ярослав Ахметов)\n⏱ 7:50 (1-й период)"])
S["mo"] += [("goal", 660, 1, 1, "МХК Молот", "17. Кузнецов Илья", []), ("pen", 700, "МХК Молот", "5. Попов Иван", 2, "Подножка")]
expect("Толпар: гол и удаление соперника — с автором", tick("tolpar", KT + 780),
       ["Гол — МХК Молот\nМХК Молот 1:1 Толпар\n🏒 Илья Кузнецов\n⏱ 11:00 (1-й период)", "⛔ Удаление (МХК Молот · матч «Толпара»)\nИван Попов — подножка, 2 мин\n⏱ 11:40 (1-й период)"])
S["down"].add("text.mhl.khl.ru")
S["tolpar"]["goals"] += [(1, 0, "", True, []), (2, 0, "", False, [])]
S["chan"]["hctolpar"] = [(-40, "Сегодня играем с «Молотом» 🏒 Ранерт в первом звене"), (25, "24’ ЯРОСЛАВ АХМЕТОВ ЗАБИВАЕТ 🚨 1️⃣ ✖️ 2️⃣ Выходим вперёд!")]
expect("Толпар: трансляция МХЛ не открылась — автор из канала клуба", tick("tolpar", KT + 1600),
       ["🚨 Гол «Толпара»!\nМХК Молот 1:2 Толпар\n🏒 Ярослав Ахметов\n⏱ 24-я минута"])
S["tolpar"]["goals"] += [(2, 0, "", False, [])]
expect("Толпар: ни трансляции, ни канала — ждём", tick("tolpar", KT + 1900), [])
expect("Толпар: через 2,5 минуты — без автора", tick("tolpar", KT + 2060), ["🚨 Гол «Толпара»!\nМХК Молот 1:3 Толпар\n⏱ 2-й период"])
t = api.TL["tolpar"]
expect("Толпар: лента для приложения — авторы обеих команд и минута из канала", [(g["who"], g["min"], g["p"], g["mine"]) for g in t["goals"]],
       [("Александр Ранерт", 0, 1, True), ("Илья Кузнецов", 0, 1, False), ("Ярослав Ахметов", 24, 2, True), ("", 0, 2, True)])
expect("Толпар: удаление соперника в приложении", [(p["who"], p["mine"]) for p in t["pens"]], [("Иван Попов", False)])
S["down"].discard("text.mhl.khl.ru")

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
expect("/settings: только три клуба", (len(rows), [b["callback_data"] for b in rows[1]]), (7, ["nt|toros|all", "nt|toros|fin", "nt|toros|off"]))
expect("/settings: без скрытых кнопок сборной", ("Сборн" in str(r), "nt|nat" in str(rows)), (False, False))
expect("/settings: отмечен текущий выбор", ("✅" in rows[0][1]["text"], all("✅" in row[2]["text"] for row in rows[1:3]), "✅" in rows[-2][0]["text"]), (True, True, True))
q = {"id": "q1", "from": {"id": 7}, "data": "nt|toros|fin", "message": {"message_id": 5, "chat": {"id": 7}}}
r = api.bot_update({"callback_query": q})
sb7 = api.load("subs")["7"]
expect("кнопка «только итог» фиксирует только клубы", (r["method"], sb7["m_toros"], sb7["m_tolpar"], "m_nat" in sb7), ("answerCallbackQuery", "fin", "off", False))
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


def ivan_game(gp, goals, assists, last_g, last_a):
    MV["TOROS_F"][1][2:6] = [gp, goals, assists, goals + assists]
    MV["FARM_CHECK"] = {"toros": {"иван иванов": [gp, goals, assists, "2026-12-07", "Химик", last_g, last_a, "13:46"]}}


digest = ("📋 Игроки «Салавата» в фарм-клубах\nПоследняя игра каждого · голы + передачи\n\n"
          "«Торос» · ВХЛ · 07.12 · соперник «Химик»\n• Иван Иванов · на льду 13:46 · за матч ")


def mv_write():
    if "FARM_CHECK" in MV:
        checked = MV["FARM_CHECK"]
        checked["sal"] = {"иван иванов": 5}
        if MV["TOLPAR"][0][3] == 22:
            checked["sal"]["александр ранерт"] = 1
        for k, specs in api.FARM_ROWS.items():
            for table, gi, pi in specs:
                for row in MV[table]:
                    if row[0] == "Иван Иванов":
                        continue
                    g, a = row[gi+1:pi] if pi else (None, None)
                    zero = 0 if pi else None
                    checked.setdefault(k, {})[api.nk(row[0])] = [row[gi], g, a, "2026-12-11", "Алмаз", zero, zero, "9:11"]
    with open(mvpage, "w", encoding="utf8") as f:
        f.write("<script>\n" + "".join(f"const {k}={json.dumps(v, ensure_ascii=False)};\n" for k, v in MV.items()) + "</script>")
    mvt[0] += 10
    os.utime(mvpage, (mvt[0], mvt[0]))


def mv_tick(at):
    del msgs[:]
    api.moves_tick(at)
    return [t for c, t in msgs if c == 1]


real_page, api.PAGE = api.PAGE, mvpage
real_render, api.farm_card.render = api.farm_card.render, lambda *args: None  # запасной текст
NOW = datetime.fromisoformat("2026-12-08T12:00:00").replace(tzinfo=api.UFA).timestamp()
mv_write()
expect("склонение: 1 матч, 3 матча, 11 матчей, 21 очко", [api.pl_ru(n, f) for n, f in ((1, api.GP_RU), (3, api.GP_RU), (11, api.GP_RU), (21, api.PTS_RU))],
       ["1 матч", "3 матча", "11 матчей", "21 очко"])
expect("вызовы: первый запуск — запоминаем, не рассылаем", (mv_tick(NOW), api.load("moves")["sal"], api.load("moves")["last"].get("иван иванов")), ([], "2026-12-04", "sal"))
ivan_game(11, 2, 4, 0, 1)
mv_write()
expect("игрок «Салавата» сыграл за «Торос» — сообщение", mv_tick(NOW + 60),
       ["⬇️ Игрок «Салавата» сыграл за «Торос»\nИван Иванов: в ВХЛ в этом сезоне 11 матчей, 6 очков; за «Салават» в КХЛ — 5 матчей.\nВыключить такие сообщения — /settings."])
expect("кто получил: все с включённым ботом (и без «Матча онлайн»)", sorted({c for c, _ in msgs}), [1, 2, 3])
ivan_game(12, 2, 4, 0, 0)
mv_write()
expect("он же снова за «Торос» — не повторяем «сыграл за», а строка в утренней сводке", mv_tick(NOW + 120),
       [digest + "0+0\n  Сезон — 12 матчей, 6 очков (2+4)\n\nВыключить сводку — /settings."])
expect("игрок без матчей за «Салават» играет за «Торос» — молчим", api.load("moves")["last"].get("олег седанцов"), None)
D8 = "2026-12-08"
api._cache["lineups"] = {D8: {"ok": True, "opp": "Химик", "g": ["Семен Вязовой", "Егор Бай"], "f": [["Олег Седанцов", "Иван Иванов", "Пётр Сидоров"]], "d": [["Александр Алексеев"]]}}
got = mv_tick(NOW + 180)
expect("состав с картинки: вызваны из «Тороса» — по сообщению на игрока", got,
       ["🔁 Вызов из «Тороса»\nВ составе «Салавата» на матч с «Химик» — Егор Бай: в ВХЛ в этом сезоне 21 матч.\nВыключить такие сообщения — /settings.",
        "🔁 Вызов из «Тороса»\nВ составе «Салавата» на матч с «Химик» — Олег Седанцов: в ВХЛ в этом сезоне 29 матчей, 25 очков.\nВыключить такие сообщения — /settings.",
        "🔁 Вызов из «Тороса»\nВ составе «Салавата» на матч с «Химик» — Иван Иванов: в ВХЛ в этом сезоне 12 матчей, 6 очков.\nВыключить такие сообщения — /settings."])
expect("состав второй раз не разбираем", mv_tick(NOW + 240), [])
_original = api._cache["lineups"][D8]
api._cache["lineups"][D8] = dict(ok=True, opp="Химик", revision=2, roster=["Семен Вязовой", "Олег Седанцов", "Иван Иванов"])
expect("уточнение заявки не создаёт ложный переход", mv_tick(NOW + 270), [])
expect("уточнение заявки снимает отозванный вызов", api.load("moves")["last"].get(api.nk("Егор Бай")), "toros")
api._cache["lineups"][D8] = dict(_original, revision=3)
expect("возвращение в ту же заявку не дублирует вызов", mv_tick(NOW + 280), [])
MV["RAW"].append([22, "Олег Седанцов", "F", 1, 0, 0, 0, 0])
MV["GAMES"].append({"d": D8, "o": "Химик", "dr": [0, 1, 2, 3], "gk": ["Семен Вязовой", 20, 19]})
MV["GAMES"].append({"d": "2026-12-10", "o": "Авангард", "dr": [0, 1, 2, 3], "gk": ["Семен Вязовой", 20, 19]})
MV["RAW"].append([8, "Александр Ранерт", "F", 1, 0, 0, 0, 0])
MV["GAMES"][-1]["dr"].append(4)
mv_write()
expect("протокол после матча: о вызванных до матча не повторяем, новый — из «Толпара»", mv_tick(NOW + 3 * 86400),
       ["🔁 Вызов из «Толпара»\nАлександр Ранерт сыграл за «Салават» с «Авангард» (10 декабря): в МХЛ в этом сезоне 21 матч, 25 очков.\nВыключить такие сообщения — /settings."])
ivan_game(13, 2, 4, 0, 0)
mv_write()
expect("вызванный снова сыграл за «Торос» — это новость", [t.split("\n")[0] for t in mv_tick(NOW + 4 * 86400)], ["⬇️ Игрок «Салавата» сыграл за «Торос»"])
# утренняя сводка: игрок «Салавата», который и так в «Тороса», сыграл ещё — одна строка в сводке, не отдельное сообщение
ivan_game(14, 3, 5, 1, 1)
MV["TOLPAR"][0][3] += 1
ranert = ("\n\n«Толпар» · МХЛ · 11.12 · соперник «Алмаз»\n• Александр Ранерт · на льду 9:11 · за матч 0+0"
          "\n  Сезон — 22 матча, 25 очков (12+13)")
mv_write()
got = mv_tick(NOW + 4 * 86400 + 600)
expect("сводка «наши в фарм-клубах»: в полной сводке обе команды, о переходе одно отдельное сообщение",
       got, ["⬇️ Игрок «Салавата» сыграл за «Толпар»\nАлександр Ранерт: в МХЛ в этом сезоне 22 матча, 25 очков; за «Салават» в КХЛ — 1 матч.\n"
             "Выключить такие сообщения — /settings.",
             digest + "1+1\n  Сезон — 14 матчей, 8 очков (3+5)" + ranert + "\n\n"
             "Выключить сводку — /settings."])
expect("сводка — без звука", [c[3] for c in calls if (c[2] or "").startswith("📋")][-1], True)
ivan_game(16, 3, 5, 0, 0)
mv_write()
expect("сводка: после двух игр только последняя по протоколу, отдельно сезон", mv_tick(NOW + 4 * 86400 + 900),
       [digest + "0+0\n  Сезон — 16 матчей, 8 очков (3+5)" + ranert + "\n\nВыключить сводку — /settings."])
expect("повторный опрос не отправляет сводку снова", mv_tick(NOW + 4 * 86400 + 920), [])
r = api.bot_update({"message": {"chat": {"id": 2, "type": "private"}, "text": "/settings"}})
expect("/settings: строки «Вызовы» и «Сводка»", [[b["callback_data"] for b in row] for row in r["reply_markup"]["inline_keyboard"][-2:]],
       [["nt|mv|on", "nt|mv|off"], ["nt|fd|on", "nt|fd|off"]])
api.bot_update({"callback_query": {"id": "q8", "from": {"id": 3}, "data": "nt|fd|off", "message": {"message_id": 3, "chat": {"id": 3}}}})
ivan_game(17, 3, 5, 0, 0)
mv_write()
mv_tick(NOW + 4 * 86400 + 1200)
expect("выключил сводку (3) — не получает, остальные получают", sorted({c for c, t in msgs if t.startswith("📋")}), [1, 2])
api.bot_update({"callback_query": {"id": "q9", "from": {"id": 2}, "data": "nt|mv|off", "message": {"message_id": 3, "chat": {"id": 2}}}})
ivan_game(18, 3, 5, 0, 0)
api.load("moves")["last"]["иван иванов"] = "sal"
mv_write()
mv_tick(NOW + 5 * 86400)
expect("выключил вызовы — не получает", sorted({c for c, _ in msgs}), [1, 3])
# «Мои игроки»: игрок в избранном — сообщения о нём приходят, даже если вызовы или сводка выключены
expect("«Мои игроки»: чужое имя не добавить", api.set_fav("2", {"name": "Пётр Неизвестный", "on": True}), (400, {"error": "нет такого игрока"}))
expect("«Мои игроки»: добавить игрока «Салавата»", api.set_fav("2", {"name": "иван иванов", "on": True}), (200, {"fav": ["Иван Иванов"]}))
api.set_fav("3", {"name": "Иван Иванов", "on": True})
api.set_fav("3", {"name": "Олег Седанцов", "on": True})
api.load("moves")["last"]["иван иванов"] = "sal"
ivan_game(19, 3, 5, 0, 0)
mv_write()
mv_tick(NOW + 5 * 86400 + 60)
expect("«Мои игроки»: вызовы выключены (2), но игрок в избранном — «сыграл за» приходит", sorted({c for c, t in msgs if t.startswith("⬇️")}), [1, 2, 3])
ivan_game(20, 4, 5, 1, 0)
mv_write()
mv_tick(NOW + 5 * 86400 + 120)
expect("«Мои игроки»: сводка выключена (3) — своя сводка только про его игроков, без звука",
       ([t for c, t in msgs if c == 3], [c[3] for c in calls if c[1] == 3][-1]),
       ([digest + "1+0\n  Сезон — 20 матчей, 9 очков (4+5)\n\n"
         "⭐ Это ваши игроки — «Мои игроки» в приложении."], True))
# Уточнение прошлой передачи компенсировало новый гол. Разность сезонных очков равна нулю.
ivan_game(21, 5, 4, 1, 0)
mv_write()
expect("даже при неизменных очках берём 1+0 из протокола", mv_tick(NOW + 5 * 86400 + 180),
       [digest + "1+0\n  Сезон — 21 матч, 9 очков (5+4)" + ranert + "\n\nВыключить сводку — /settings."])
ivan_game(20, 4, 5, 1, 0)
mv_write()
expect("возврат предыдущих данных не рассылается", mv_tick(NOW + 5 * 86400 + 200), [])
ivan_game(21, 5, 4, 1, 0)
mv_write()
expect("восстановление данных после отката не создаёт дубль", mv_tick(NOW + 5 * 86400 + 220), [])
MV["TOROS_F"][1][2] = 22
mv_write()
expect("протокол и число матчей расходятся — молчат и общая сводка, и избранное",
       (mv_tick(NOW + 5 * 86400 + 240), msgs), ([], []))
expect("не считаем неизвестные очки нулём", api.farm_verified(["Имя", 1, 3, 0, 0, 0], 2, 5, None), False)
expect("вратарь без выдуманных голов и передач",
       api.farm_verified(["Вратарь", 1, 7], 2, None, [7, None, None, "2026-12-20", "ЦСК ВВС", None, None, "6:12"]), True)
expect("«Мои игроки»: автор гола на сайте — фамилия или «И. Фамилия»",
       [api.fav_hit({"on": True, "fav": ["Иван Иванов"]}, [w]) for w in ("Иванов", "И. Иванов", "Иван Иванов", "Пётр Иванов", "Петров")],
       [True, True, True, False, False])
expect("«Мои игроки»: бот выключен — не шлём", api.fav_hit({"on": False, "fav": ["Иван Иванов"]}, ["Иван Иванов"]), False)
expect("«Мои игроки»: список — в /settings", [x for x in api.notify_menu("3")[0].split("\n") if x.startswith("⭐")],
       ["⭐ Мои игроки: Иван Иванов, Олег Седанцов — о них пишу всегда; убрать — в карточке игрока в приложении"])
expect("«Мои игроки»: убрать", api.set_fav("3", {"name": "Олег Седанцов", "on": False}), (200, {"fav": ["Иван Иванов"]}))
api.set_fav("2", {"name": "Иван Иванов", "on": False})
expect("путь за сезон: «Салават» → «Торос» по статистике ВХЛ, вызов — снова «Салават»",
       [x[0] for x in api.paths_public().get("Иван Иванов", [])][:3], ["toros", "sal", "toros"])
# состав «Тороса» на матч (онлайн-трансляция ВХЛ): игрок «Салавата» в нём — сразу сообщение и отметка «в Торосе» для приложения
MV["INJ"] = {"Иван Иванов": ["в Торосе", "отправлен в Торос 22.11"]}
mv_write()
api._cache["moves"]["last"]["пётр сидоров"] = "sal"
del msgs[:]
api.farm_lineup("toros", D, {"o": "СКА-ВМФ", "home": False}, ["Егор Бай", "Пётр Сидоров", "Иван Иванов", "Олег Седанцов"], NOW + 7 * 86400)
expect("состав «Тороса»: игроки «Салавата» — по сообщению; кто и так «в Торосе» (INJ) — молча", [t for c, t in msgs if c == 1],
       ["⬇️ Игрок «Салавата» в составе «Тороса»\nПётр Сидоров — в составе на матч с «СКА-ВМФ» (12 декабря); за «Салават» в КХЛ в этом сезоне — 20 матчей.\nВыключить такие сообщения — /settings.",
        "⬇️ Игрок «Салавата» в составе «Тороса»\nОлег Седанцов — в составе на матч с «СКА-ВМФ» (12 декабря); за «Салават» в КХЛ в этом сезоне — 1 матч.\nВыключить такие сообщения — /settings."])
expect("состав «Тороса»: сообщение — по переключателю «вызовы» (2 выключил)", sorted({c for c, _ in msgs}), [1, 3])
expect("состав «Тороса»: для приложения — кто сейчас в «Торосе»", [(x["name"], x["d"], x["o"]) for x in api.farm_sal("toros")],
       [("Пётр Сидоров", D, "СКА-ВМФ"), ("Олег Седанцов", D, "СКА-ВМФ")])
expect("состав «Тороса»: в /api/public/teams — поле from_sal", [x["name"] for x in api.teams_public(NOW + 7 * 86400)["toros"]["from_sal"]], ["Пётр Сидоров", "Олег Седанцов"])
del msgs[:]
api.farm_lineup("toros", D, {"o": "СКА-ВМФ", "home": False}, ["Пётр Сидоров", "Олег Седанцов"], NOW + 7 * 86400 + 60)
expect("состав «Тороса» второй раз — не повторяем", msgs, [])
api._cache["moves"]["last"]["александр алексеев"] = "toros"
api.farm_lineup("toros", "2026-12-13", {"o": "Химик", "home": True}, ["Александр Алексеев"], NOW + 8 * 86400)
expect("уже знали, что он в «Торосе» (статистика ВХЛ), — без сообщения, но в приложении «в Торосе»",
       (msgs, [(x["name"], x["d"]) for x in api.farm_sal("toros")]), ([], [("Пётр Сидоров", D), ("Олег Седанцов", D), ("Александр Алексеев", "2026-12-13")]))
MV["GAMES"].append({"d": "2026-12-14", "o": "Ак Барс", "dr": [2], "gk": ["Семен Вязовой", 20, 19]})
mv_write()
mv_tick(NOW + 9 * 86400)
expect("сыграл снова за «Салават» — из «в Торосе» убираем", [x["name"] for x in api.farm_sal("toros")], ["Олег Седанцов", "Александр Алексеев"])
# трансляция лиги заявку ещё не выложила — картинка «Состав на матч» в канале клуба (распознавание подменено, оно — ниже)
import farm_sostav  # noqa: E402
real_read, real_bytes, keep_chan = farm_sostav.read, api.fetch_bytes, S["chan"]["toros_hockeyclub"]
api._ftg.clear()
api.ftg().clear()
real_run, api.ftg_run = api.ftg_run, lambda f: f()  # разбор в тесте — сразу, без потока (поток проверен ниже)
got = []
farm_sostav.read = lambda b, club, others: (got.append((b, len(club) > 0)), {"names": ["Пётр Сидоров", "Олег Седанцов", "Егор Бай"]} if b == b"IMG" else {"error": "не состав"})[1]
api.fetch_bytes = lambda u: {"https://cdn.test/sostav.jpg": b"IMG", "https://cdn.test/trip.jpg": b"TRIP", "https://cdn.test/fans.jpg": b"FANS"}[u]
cl = lambda: [api._t_page.pop(u) for u in list(api._t_page) if u.startswith("https://t.me/")]
S["chan"]["toros_hockeyclub"] = [(-300, "Наш состав на выездное турне 📝", "https://cdn.test/trip.jpg"), (-50, "Сегодня играем в Санкт-Петербурге 🔥")]
cl()
expect("картинка состава: в канале ещё нет поста «состав на матч» / «сочетания» — ничего не читаем", (api.farm_tg_lineup("toros", D, NOW), got), (None, []))
S["chan"]["toros_hockeyclub"].append((-60, "Бай - в воротах 🔥 В таких сочетаниях выйдем на матч в Санкт-Петербурге.", "https://cdn.test/sostav.jpg"))
cl()
expect("картинка состава: чаще раза в 2 минуты канал не смотрим", api.farm_tg_lineup("toros", D, NOW + 60), None)
cl()
expect("картинка состава: пост «В таких сочетаниях выйдем…» — заявка с картинки", api.farm_tg_lineup("toros", D, NOW + 130), ["Пётр Сидоров", "Олег Седанцов", "Егор Бай"])
cl()
expect("картинка состава: разобрана один раз", (api.farm_tg_lineup("toros", D, NOW + 400), len(got)), (["Пётр Сидоров", "Олег Седанцов", "Егор Бай"], 1))
api._ftg.clear()
api.ftg().clear()
api.load("owner")["id"] = 777
S["chan"]["toros_hockeyclub"][-1] = (-60, "В таких сочетаниях выйдем", "https://cdn.test/trip.jpg")
cl()
expect("картинка не распозналась — заявки нет, ту же картинку второй раз не читаем",
       (api.farm_tg_lineup("toros", D, NOW), api.farm_tg_lineup("toros", D, NOW + 200), len(got)), (None, None, 2))
expect("картинка не распозналась — владельцу сообщение, в /api/public/status — номер поста и причина",
       ([t for c, t in msgs if c == 777][-1:], api.bot_status(NOW)["farm_lineup"]),
       (["⚠️ Заявка «Тороса» с картинки канала (пост 102) не распознана: не состав."], {f"toros|{D}": {"post": 102, "n": 0, "err": "не состав"}}))
api.load("owner").pop("id", None)
_run = api.subprocess.run
def _no_tess(*a, **k):
    raise FileNotFoundError("tesseract")
api.subprocess.run = _no_tess
api._ocr.clear()
expect("на сервере нет tesseract — в /api/public/status видно сразу", {k: v for k, v in api.bot_status(NOW)["ocr"].items() if k != "pil"},
       {"tesseract": False, "rus": False, "ok": False})
api.subprocess.run = lambda *a, **k: api.subprocess.CompletedProcess(a, 0, 'List of all languages available in "/x" (3):\neng\nosd\nrus\n', "")
expect("tesseract поставили без перезапуска — через 10 минут status это видит",
       (api.ocr_status()["tesseract"], (api._ocr.update(t=api._ocr["t"] - 601), api.ocr_status())[1]["rus"]), (False, True))
api.subprocess.run = _run
api._ocr.clear()
api._cache["moves"]["last"][api.nk("Пётр Сидоров")] = "sal"
del msgs[:]
api.farm_lineup("toros", D, {"o": "СКА-ВМФ", "home": False}, ["Пётр Сидоров"], NOW + 7 * 86400 + 120, src="tg")
expect("заявка с картинки: сообщение и источник для приложения", ([t.split("\n")[0] for c, t in msgs if c == 1], [x["src"] for x in api.farm_sal("toros") if x["name"] == "Пётр Сидоров"]),
       (["⬇️ Игрок «Салавата» в составе «Тороса»"], ["tg"]))
api.load("owner")["id"] = 777
# после перезапуска сервера (память пуста) тот же пост не разбираем и владельцу второй раз не пишем
api._ftg.clear()
del msgs[:]
cl()
expect("перезапуск: разобранный пост помним (хранилище ftg) — не читаем и не пишем владельцу снова",
       (api.farm_tg_lineup("toros", D, NOW + 1000), len(got), [t for c, t in msgs if c == 777]), (None, 2, []))
# в посте несколько фото: состав — на втором
api.ftg().clear()
api._ftg.clear()
del got[:]
S["chan"]["toros_hockeyclub"][-1] = (-60, "В таких сочетаниях выйдем", "https://cdn.test/fans.jpg", "https://cdn.test/sostav.jpg")
cl()
expect("в посте два фото — читаем оба, состав со второго; обе картинки — в архиве",
       (api.farm_tg_lineup("toros", D, NOW), api.farm_tg_lineup("toros", D, NOW + 1), [b for b, _ in got],
        [(x["f"], x["err"]) for x in api.farm_img_list()][-2:]),
       (["Пётр Сидоров", "Олег Седанцов", "Егор Бай"],) * 2 + ([b"FANS", b"IMG"],
        [(f"toros-{D}-102-1.jpg", "не состав"), (f"toros-{D}-102-2.jpg", None)],))
expect("картинка из архива лежит на диске (её можно забрать в тесты)", open(os.path.join(api.FARM_IMG, f"toros-{D}-102-2.jpg"), "rb").read(), b"IMG")
# подпись другая: пост с фото за 2 часа до начала — тоже читаем; не состав — владельцу не пишем
api.ftg().clear()
api._ftg.clear()
del got[:], msgs[:]
S["chan"]["toros_hockeyclub"][-1] = (-200, "Утренняя раскатка 📸", "https://cdn.test/trip.jpg")
S["chan"]["toros_hockeyclub"].append((-70, "Сегодня в бой! 🔥", "https://cdn.test/fans.jpg"))
cl()
expect("без подписи «состав»: фото за 2 часа до начала читаем, раскатку утром — нет; не состав — молча",
       (api.farm_tg_lineup("toros", D, NOW, ko=KT), got, [t for c, t in msgs if c == 777]), (None, [(b"FANS", True)], []))
S["chan"]["toros_hockeyclub"].append((-65, "Сегодня в бой! Вот так выходим", "https://cdn.test/sostav.jpg"))
cl()
expect("без подписи «состав»: следующий пост с фото — состав", (api.farm_tg_lineup("toros", D, NOW + 130, ko=KT), api.farm_tg_lineup("toros", D, NOW + 131, ko=KT)),
       (["Пётр Сидоров", "Олег Седанцов", "Егор Бай"],) * 2)
api.ftg().clear()
api._ftg.clear()
cl()
expect("без ko (время начала неизвестно) посты без подписи не трогаем", api.farm_tg_lineup("toros", D, NOW), None)
# в фоне: пока картинка читается, трансляции не ждут, второй разбор не запускается
import threading  # noqa: E402
api.ftg().clear()
api._ftg.clear()
api.ftg_run = real_run
go, slow = threading.Event(), farm_sostav.read
farm_sostav.read = lambda b, club, others: (go.wait(5), slow(b, club, others))[1]
S["chan"]["toros_hockeyclub"][-1] = (-65, "В таких сочетаниях выйдем", "https://cdn.test/sostav.jpg")
cl()
t0 = time.time()
first = api.farm_tg_lineup("toros", D, NOW)
expect("разбор в фоне: ответ сразу, пока читается картинка — новый разбор не начинаем",
       (first, time.time() - t0 < 1, api.farm_tg_lineup("toros", D, NOW + 500)), (None, True, None))
go.set()
for _ in range(50):
    if api.ftg().get(f"toros|{D}", {}).get("names"):
        break
    time.sleep(0.1)
expect("разбор в фоне: потом заявка готова", api.farm_tg_lineup("toros", D, NOW + 600), ["Пётр Сидоров", "Олег Седанцов", "Егор Бай"])
farm_sostav.read = slow
api.load("owner").pop("id", None)
farm_sostav.read, api.fetch_bytes, S["chan"]["toros_hockeyclub"] = real_read, real_bytes, keep_chan
api.ftg_run = real_run
api._ftg.clear()
api.ftg().clear()
api._cache["moves"]["last"][api.nk("Пётр Сидоров")] = "sal"
api._cache["moves"]["farm"].pop(api.nk("Пётр Сидоров"), None)
# заявка «Толпара» (текстовая трансляция МХЛ) — так же: сообщение и «в Толпаре» для приложения
MV["INJ"] = {"Иван Иванов": ["в Торосе", "отправлен в Торос 22.11"], "Егор Бай": ["в Толпаре", "в составе «Толпара» на матч 13.12"]}
mv_write()
del msgs[:]
api.farm_lineup("tolpar", "2026-12-15", {"o": "МХК Молот", "home": True}, ["Олег Седанцов", "Егор Бай", "Пётр Тестов"], NOW + 10 * 86400)
expect("заявка «Толпара»: игрок «Салавата» — сообщение; кто и так «в Толпаре» (INJ) — молча", [t for c, t in msgs if c == 1],
       ["⬇️ Игрок «Салавата» в составе «Толпара»\nОлег Седанцов — в составе на матч с «МХК Молот» (15 декабря); за «Салават» в КХЛ в этом сезоне — 1 матч.\nВыключить такие сообщения — /settings."])
expect("заявка «Толпара»: в приложении «в Толпаре», из «в Торосе» — убран",
       ([x["name"] for x in api.teams_public(NOW + 10 * 86400)["tolpar"]["from_sal"]], [x["name"] for x in api.farm_sal("toros")]),
       (["Олег Седанцов"], ["Александр Алексеев"]))
open(mvpage, "w").write("<html>битый файл</html>")
mvt[0] += 10
os.utime(mvpage, (mvt[0], mvt[0]))
expect("файл приложения не прочитался — тишина, без ошибки", mv_tick(NOW + 6 * 86400), [])
api.PAGE = real_page
api.farm_card.render = real_render

# ---------- объявления владельца (news.json)
real_news = api.NEWS
nw = json.load(open(real_news, encoding="utf8"))
expect("news.json в репозитории читается, время — с часовым поясом", all(datetime.fromisoformat(x["at"]).utcoffset() is not None and x["id"] and (x.get("text") or x.get("caption_html")) for x in nw), True)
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

# ---------- онлайн-трансляции лиг: настоящие страницы 09.12.2026 (fixtures/)
import gzip  # noqa: E402
FX = lambda n: gzip.open(os.path.join(HERE, "fixtures", n + ".html.gz"), "rt", encoding="utf8").read()
vo, mo = FX("vhl-online-904444"), FX("mhl-text-903455")
expect("онлайн ВХЛ: дата и команды из заголовка", api.online_day(vo), ("2026-12-09", "Звезда-Торос"))
r = api.online_parse(vo)
expect("онлайн ВХЛ (Звезда — Торос 4:2): голы по порядку, авторы и передачи обеих команд",
       [(g["h"], g["a"], g["t"], g["team"], g["who"], g["ast"]) for g in r["goals"]][:3] + [len(r["goals"])],
       [(0, 1, 112, "Торос", "Александр Чёрный", ["Олег Седанцов", "Артём Набиев"]), (1, 1, 1596, "Звезда", "Михаил Сидоров", ["Никита Миллер"]),
        (1, 2, 2124, "Торос", "Денис Орлович-Грудков", ["Егор Гунькин", "Ефим Гуркин"]), 6])
expect("онлайн ВХЛ: «Яковлев Егор А.» → «Егор Яковлев»", r["goals"][4]["ast"], ["Егор Яковлев"])
expect("онлайн ВХЛ: удаления — игрок и командный штраф (отбывал)", r["pens"],
       [{"t": 617, "team": "Торос", "who": "Виталий Будницкий", "min": 2, "why": "подножка", "served": ""},
        {"t": 2661, "team": "Торос", "who": "", "min": 2, "why": "задержка игры", "served": "Александр Чёрный"}])
expect("онлайн ВХЛ: состав на матч — хозяева и гости", (len(r["comp"]["A"]), len(r["comp"]["B"]), r["comp"]["B"][:2], "Виталий Будницкий" in r["comp"]["B"]),
       (21, 22, ["Илья Елин", "Егор Бай"], True))
r = api.online_parse(mo)
expect("онлайн МХЛ (Толпар — Динамо М 6:3): 9 голов, 5 удалений, «Ар.» из имени убрано",
       (len(r["goals"]), r["goals"][2]["who"], r["goals"][2]["ast"], r["goals"][-1]["h"], r["goals"][-1]["a"], len(r["pens"]), r["pens"][3]["who"]),
       (9, "Александр Ранерт", ["Ярослав Ахметов", "Артемий Ласкавый"], 6, 3, 5, "Александр Лукин"))
expect("онлайн МХЛ: состав на матч (вкладка «составы») — хозяева и гости, без ударений и инициалов",
       (len(r["comp"]["A"]), len(r["comp"]["B"]), r["comp"]["A"][:2], "Егор Плотников" in r["comp"]["A"], "Никита Макаров" in r["comp"]["A"], r["comp"]["B"][-1]),
       (21, 22, ["Михаил Поваров", "Иван Васильев"], True, True, "Павел Румянцев"))
# картинки «Состав на матч» из каналов клубов (настоящие: «Звезда» — «Торос» 9.12, «Толпар» — «Динамо М» 6.12)
import shutil  # noqa: E402
if shutil.which("tesseract"):
    import farm_sostav  # noqa: E402
    IMG = lambda n: open(os.path.join(HERE, "fixtures", n), "rb").read()
    with open(os.path.join(HERE, "fixtures", "farm-sostav.json"), encoding="utf8") as f:
        FS = json.load(f)["cases"]
    for cs in FS:  # набор настоящих картинок: каждая — кто на ней, без лишних
        r = farm_sostav.read(IMG(cs["img"]), cs["want"] + cs["club_extra"], cs["others"])
        expect("картинка " + cs["note"], sorted(r.get("names", [])) if cs["want"] else "error" in r, sorted(cs["want"]) if cs["want"] else True)
    expect("картинка не состава (другая команда в списке) — ошибка, а не заявка", "error" in farm_sostav.read(IMG("tg-tolpar-sostav-2026-12-06.jpg"), ["Егор Бай", "Илья Елин"]), True)
else:
    print("(tesseract не установлен — картинки состава «Тороса» и «Толпара» не проверены)")
pages = {"https://online.vhlru.ru/online/": FX("vhl-online-list"), "https://online.vhlru.ru/online/904444.html": vo}
real_fetch, api.fetch = api.fetch, lambda u: pages[u] if u in pages else (_ for _ in ()).throw(AssertionError("лишняя страница: " + u))
api._t_try.pop("toros|2026-12-09|on", None)
expect("онлайн ВХЛ: в настоящем списке дня матч «Тороса» находится сразу (сокращение «ТРС»)", api.online_id("toros", "2026-12-09", NOW), "904444")
api.fetch = real_fetch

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

# ---------- соперник из заголовка матч-центра: у клубов ВХЛ/МХЛ «Спорт-Экспресс» повторяет город («Динамо СПб СПб», 11.12.2026)
D0, D = D, "2026-12-20"
pg20 = se_page(150020, "Динамо СПб СПб", "Торос", [], "not-started", "19:00, 20.12.2026")
D = D0
pages = {api.SE + api.TEAMS["toros"]["tag"]: "<p>20.12.2026</p><a href='/hockey/L/matchcenter/150020/'>-:-</a>",
         f"{api.SE}/hockey/L/matchcenter/150020/": pg20}
real_fetch, api.fetch = api.fetch, lambda u: pages[u] if u in pages else (_ for _ in ()).throw(AssertionError("лишняя страница: " + u))
api._t_page.pop(api.SE + api.TEAMS["toros"]["tag"], None)
r20 = api.team_match("toros", "2026-12-20", NOW)
expect("соперник «Тороса» без повтора города: в матче, в строке счёта и в заголовке",
       (r20["o"], api.team_line("toros", r20, 0, 1), api.team_teams("toros", r20)), ("Динамо СПб", "Динамо СПб 0:1 Торос", "Динамо СПб — Торос"))
ids = api.load("tids")
ids["toros|2026-12-21"] = {"id": "150021", "home": False, "o": "Динамо СПб СПб", "kickoff": 0}  # запись прежней версии
fins = api.load("tfin")
fins["toros|2026-12-19"] = {"d": "2026-12-19", "o": "Динамо СПб СПб", "home": False, "us": 1, "them": 3, "fin": True, "kickoff": int(NOW) - 3600}
expect("записи прежней версии — тоже без повтора: матч дня, итог, закреплённый итог, расписание чата",
       (api.team_match("toros", "2026-12-21", NOW)["o"], {r["d"]: r["o"] for r in api.team_games("toros", NOW)[1]}.get("2026-12-19"),
        (api.team_pinned("toros", NOW), api.TL["toros"].get("o"))[1], api.chat_cal("toros")["2026-12-19"]["o"]),
       ("Динамо СПб", "Динамо СПб", "Динамо СПб", "Динамо СПб"))
for k in ("toros|2026-12-20", "toros|2026-12-21"):
    ids.pop(k, None)
fins.pop("toros|2026-12-19", None)
api.TL["toros"].clear()
api.fetch = real_fetch

# ---------- время начала матча «Толпара», которого нет на «Спорт-Экспрессе» (00:00): список МХЛ, пост клуба, farm_ko.json
L12 = FX("mhl-text-list-2026-12-12")  # настоящий список трансляций МХЛ утром 12.12.2026 (матчи ещё не начались)
msk = lambda d, hm: int(datetime.fromisoformat(f"{d}T{hm}:00").replace(tzinfo=api.MSK).timestamp())
ufa = lambda d, hm: int(datetime.fromisoformat(f"{d}T{hm}:00").replace(tzinfo=api.UFA).timestamp())
expect("список МХЛ: время матча команды по Москве; другой день или команды нет — ничего",
       (api.mhl_list_ko("tolpar", "2026-12-12", L12.replace("Динамо-Шинник", "Толпар")), api.mhl_list_ko("tolpar", "2026-12-13", L12.replace("Динамо-Шинник", "Толпар")),
        api.mhl_list_ko("tolpar", "2026-12-12", L12), api.mhl_list_ko("tolpar", "2026-12-09", FX("mhl-text-list"))),
       (msk("2026-12-12", "11:00"), None, None, None))
P6 = "Сегодня нас ждёт встреча против московского «Динамо» 🐺 🏒 Регулярный чемпионат 📍 Уфа 🆚 «Динамо М» ⏰ 13:00 по Уфе 🖥️ ВКонтакте, YouTube #МХЛ"  # @hctolpar, 06.12.2026 09:02
posts6 = [{"id": 14256, "ts": ufa("2026-12-06", "09:02"), "text": P6, "photos": ["x"]},
          {"id": 14267, "ts": ufa("2026-12-06", "12:59"), "text": "Самое время для традиционных кулачков 👊", "photos": []}]
expect("пост клуба в день матча: «⏰ 13:00 по Уфе»; на другой день и без «Сегодня» — ничего",
       (api.club_ko("2026-12-06", posts6), api.club_ko("2026-12-07", posts6), api.club_ko("2026-12-06", [dict(posts6[0], text=P6.replace("Сегодня", "Завтра"))])),
       (ufa("2026-12-06", "13:00"), None, None))
fk = os.path.join(os.environ["ZV_DATA"], "farm_ko.json")
with open(fk, "w", encoding="utf8") as f:
    json.dump({"tolpar|2026-12-19": {"msk": "14:30", "src": "тест"}, "tolpar|2026-12-20": {"msk": "?"}}, f)
FK0, api.FARM_KO = api.FARM_KO, fk
pages = {"https://text.mhl.khl.ru/": L12.replace("Динамо-Шинник", "Толпар"), "https://t.me/s/hctolpar": ""}
api.fetch = lambda u: pages[u] if u in pages else (_ for _ in ()).throw(AssertionError("лишняя страница: " + u))
N12 = ufa("2026-12-12", "08:00")
api._ko_try.clear()
api.load("fko").clear()
got = [api.farm_ko("tolpar", "2026-12-12", N12), api.farm_ko("tolpar", "2026-12-19", N12), api.farm_ko("tolpar", "2026-12-20", N12)]
pages["https://text.mhl.khl.ru/"] = L12  # позже «Толпара» в списке нет (или вместо времени счёт), а пост клуба говорит другое — берём список лиги
pages["https://t.me/s/hctolpar"] = "chan12"
TGP = api.tg_posts
api.tg_posts = lambda h: [{"id": 1, "ts": N12 + 1800, "text": "Сегодня играем в Перми ⏰ 15:00 по Уфе", "photos": []}] if h == "chan12" else []
api._ko_try.clear()
got.append(api.farm_ko("tolpar", "2026-12-12", N12 + 3600))
api.tg_posts = TGP
expect("farm_ko: в день матча — список МХЛ (и помнит его; пост клуба его не перебивает), заранее — farm_ko.json, неверная запись — ничего",
       got, [(msk("2026-12-12", "11:00"), "mhl"), (msk("2026-12-19", "14:30"), "file"), (0, ""), (msk("2026-12-12", "11:00"), "mhl")])
api.save("fko")
api.load("fko").clear()
api._ko_try.clear()
pages["https://text.mhl.khl.ru/"] = L12
api.tg_posts = lambda h: posts6 if h == "chan" else []
pages["https://t.me/s/hctolpar"] = "chan"
expect("farm_ko: в списке МХЛ матча нет — утренний пост клуба", api.farm_ko("tolpar", "2026-12-06", ufa("2026-12-06", "10:00")), (ufa("2026-12-06", "13:00"), "club"))
api.tg_posts = TGP
api.fetch = lambda u: TAG_P.replace("12.12.2026", "19.12.2026") if u == api.SE + api.TEAMS["tolpar"]["tag"] else (_ for _ in ()).throw(AssertionError("лишняя страница: " + u))
api._t_page.pop(api.SE + api.TEAMS["tolpar"]["tag"], None)
expect("ближайший матч и расписание «Толпара»: время «00:00» на «Спорт-Экспрессе» → из farm_ko.json",
       (api.team_next("tolpar", N12)["kickoff"], [g["kickoff"] for g in api.team_games("tolpar", N12)[0]]), (msk("2026-12-19", "14:30"), [msk("2026-12-19", "14:30")]))
api._t_page.pop(api.SE + api.TEAMS["tolpar"]["tag"], None)
api.FARM_KO = FK0
api.load("fko").clear()
api._ko_try.clear()
api.fetch = real_fetch
with open(FK0, encoding="utf8") as f:
    fj = json.load(f)
expect("farm_ko.json в репозитории: ключи «команда|ГГГГ-ММ-ДД», время ЧЧ:ММ по Москве, источник",
       all(re.fullmatch(r"(toros|tolpar)\|\d{4}-\d\d-\d\d", k) and re.fullmatch(r"\d{1,2}:\d{2}", v.get("msk", "")) and v.get("src") for k, v in fj.items()), True)

# ---------- календари сезона лиг (season.json): время всех матчей заранее, город, пояс, местное время
SJ = {"v": 1, "at": {"vhl": "2026-12-12 09:40", "mhl": "2026-12-12 09:40"}, "tz": {"Нефтекамск": 5, "Санкт-Петербург": 3, "Уфа": 5, "Новокузнецк": 7, "Пермь": 5},
      "vhl": [["2026-12-11", "", "Динамо СПб", "Торос", "Санкт-Петербург", 455], ["2026-12-13", "17:00", "СКА-ВМФ", "Торос", "Санкт-Петербург", 470],
              ["2026-12-20", "15:00", "Торос", "ЦСК ВВС", "Нефтекамск", 500], ["2026-12-22", "17:00", "Металлург Нк", "Торос", "Новокузнецк", 510],
              ["2026-12-23", "17:00", "Югра", "Химик", "Ханты-Мансийск", 511], ["bad"], ["2026-12-24", 17, "Торос", "Барс", "Нефтекамск", 520]],
      "mhl": [["2026-12-13", "11:00", "МХК Молот", "Толпар", "Пермь", 470], ["2026-12-23", "16:30", "Толпар", "Белые Медведи", "Уфа", 480],
              ["2026-12-25", "", "Толпар", "Динамо-Шинник", "Уфа", 490]],
      "khl": [["2026-12-15", "17:00", "Салават Юлаев", "Ак Барс", "Уфа", 902349]]}
with open(os.environ["ZV_SEASON"], "w", encoding="utf8") as f:
    json.dump(SJ, f, ensure_ascii=False)
st = api.season_team("toros")
expect("календарь ВХЛ: матчи «Тороса» по датам — время МСК, дома/в гостях, соперник, город, пояс; битые строки и чужие матчи — мимо",
       [(d, g["msk"], g["home"], g["o"], g["city"], g["tz"]) for d, g in sorted(st.items())],
       [("2026-12-11", "", False, "Динамо СПб", "Санкт-Петербург", 3), ("2026-12-13", "17:00", False, "СКА-ВМФ", "Санкт-Петербург", 3),
        ("2026-12-20", "15:00", True, "ЦСК ВВС", "Нефтекамск", 5), ("2026-12-22", "17:00", False, "Металлург Нк", "Новокузнецк", 7)])
expect("календарь КХЛ — «Салават», у сборной календаря лиги нет", (list(api.season_team("sal")), api.season_team("nat")), (["2026-12-15"], {}))
api.load("fko").clear()
api._ko_try.clear()
api.fetch = lambda u: (_ for _ in ()).throw(AssertionError("лишняя страница: " + u))
N11 = ufa("2026-12-11", "08:00")
expect("farm_ko: время из календаря лиги заранее (\"cal\"); в календаре времени нет — ничего",
       (api.farm_ko("tolpar", "2026-12-23", N11), api.farm_ko("toros", "2026-12-20", N11), api.farm_ko("tolpar", "2026-12-25", N11)),
       ((msk("2026-12-23", "16:30"), "cal"), (msk("2026-12-20", "15:00"), "cal"), (0, "")))
with open(fk, "w", encoding="utf8") as f:
    json.dump({"tolpar|2026-12-23": {"msk": "15:00", "src": "тест"}}, f)
api.FARM_KO = fk
expect("farm_ko: запись в farm_ko.json важнее календаря лиги", api.farm_ko("tolpar", "2026-12-23", N11), (msk("2026-12-23", "15:00"), "file"))
api.FARM_KO = FK0
SE_T = TAG_P.replace("12.12.2026", "20.12.2026")
api.fetch = lambda u: SE_T if u == api.SE + api.TEAMS["toros"]["tag"] else (_ for _ in ()).throw(AssertionError("лишняя страница: " + u))
api._t_page.pop(api.SE + api.TEAMS["toros"]["tag"], None)
up, res = api.team_games("toros", N11)
g20 = [g for g in up if g["d"] == "2026-12-20"]
expect("расписание «Тороса»: время, город и пояс — из календаря лиги",
       [(g["kickoff"], g.get("city"), g.get("tz")) for g in g20], [(msk("2026-12-20", "15:00"), "Нефтекамск", 5)])
api.fetch = lambda u: "<html></html>" if u == api.SE + api.TEAMS["toros"]["tag"] else (_ for _ in ()).throw(AssertionError("лишняя страница: " + u))
api._t_page.pop(api.SE + api.TEAMS["toros"]["tag"], None)
up, res = api.team_games("toros", N11)
nx = api.team_next("toros", N11)
expect("«Спорт-Экспресс» пуст — весь календарь сезона впереди и ближайший матч из календаря лиги",
       ([(g["d"], g["o"], g["home"], g["kickoff"], g.get("tz")) for g in up], (nx["d"], nx["o"], nx["kickoff"], nx.get("city"))),
       ([("2026-12-11", "Динамо СПб", False, 0, 3), ("2026-12-13", "СКА-ВМФ", False, msk("2026-12-13", "17:00"), 3),
         ("2026-12-20", "ЦСК ВВС", True, msk("2026-12-20", "15:00"), 5), ("2026-12-22", "Металлург Нк", False, msk("2026-12-22", "17:00"), 7)],
        ("2026-12-11", "Динамо СПб", 0, "Санкт-Петербург")))
api._t_page.pop(api.SE + api.TEAMS["toros"]["tag"], None)
expect("время матча: по Уфе и местное с разницей; в поясе Уфы — только по Уфе",
       (api.ko_line("17:00", 3, "Санкт-Петербург"), api.ko_line("17:00", 7, "Новокузнецк"), api.ko_line("15:00", 5, "Нефтекамск"), api.ko_line("23:30", None), api.ko_line("23:30", 7)),
       ("19:00 по Уфе · местное 17:00 (Санкт-Петербург, −2 ч)", "19:00 по Уфе · местное 21:00 (Новокузнецк, +2 ч)", "17:00 по Уфе", "01:30 по Уфе", "01:30 по Уфе · местное 03:30 (+2 ч)"))
api._t_games["toros"] = ([], [{"d": "2026-12-11", "o": "Динамо СПб", "home": False, "us": 3, "them": 1, "x": "ОТ"}])
ics = api.ics_team("toros")
ev = ics.split("BEGIN:VEVENT")[1:]
expect("календарь .ics «Тороса»: весь сезон из календаря лиги, сыгранный — со счётом (хозяева первыми), время по Москве → UTC, город",
       (len(ev), [x for x in ev[0].split("\r\n") if x.startswith(("SUMMARY", "DTSTART"))],
        [x for x in ev[1].split("\r\n") if x.startswith(("SUMMARY", "DTSTART", "LOCATION", "UID"))]),
       (4, ["SUMMARY:Динамо СПб — Торос 1:3 ОТ", "DTSTART;VALUE=DATE:20261211"],
        ["UID:2026-12-13-toros@zvenya", "SUMMARY:СКА-ВМФ — Торос", "LOCATION:Санкт-Петербург", "DTSTART:20261213T140000Z"]))
expect("календарь .ics «Тороса»: в описании — время по Уфе и местное",
       "19:00 по Уфе · местное 17:00 (Санкт-Петербург\\, −2 ч)" in ics.replace("\r\n ", ""), True)
api._t_games.pop("toros", None)
expect("/api/public/status: когда собраны календари и сколько матчей", api.season_info(), {"at": SJ["at"], "khl": 1, "vhl": 7, "mhl": 3})
os.remove(os.environ["ZV_SEASON"])
expect("нет season.json — календаря нет, ничего не падает", (api.season_team("toros"), api.farm_ko("toros", "2026-12-20", N11), api.season_info()), ({}, (0, ""), {}))
api.load("fko").clear()
api._ko_try.clear()
api.fetch = real_fetch

# ---------- расписание сборной из настоящего index.html
import importlib  # noqa: E402
real = importlib.reload(api)
real.PAGE = os.path.join(HERE, "..", "..", "index.html")
g = real.nat_calendar()
fn = real.farm_names("tolpar"), real.farm_names("toros")
expect("составы «Толпара» и «Тороса» читаются из index.html", (len(fn[0]) > 20, "Александр Ранерт" in fn[0], len(fn[1]) > 20, "Дмитрий Сидляров" in fn[1]), (True,) * 4)
expect("расписание сборной читается из index.html", bool(g) and all(len(d) == 10 and v["o"] and v["kickoff"] for d, v in g.items()), True)
# ---------- календарь матчей для телефона (/calendar, /api/public/calendar.ics)
pg = ('const CAL=[["2026-12-14","19:30","Ак Барс",1],["2026-12-20","","Торпедо",0]];\n'
      'const GAMES=[{"d":"2026-12-14","o":"Ак Барс","h":1,"gf":2,"ga":3,"r":"OTL","x":"ОТ"}];\n')
ics = real.ics_text(pg)
ev = ics.split("BEGIN:VEVENT")[1:]
expect("календарь .ics: сыгранный — со счётом (хозяева первыми), время по Москве → UTC",
       [x for x in ev[0].split("\r\n") if x.startswith(("SUMMARY", "DTSTART", "DTEND", "UID"))],
       ["UID:2026-12-14-salavat@zvenya", "SUMMARY:Салават Юлаев — Ак Барс 2:3 ОТ", "DTSTART:20261214T163000Z", "DTEND:20261214T190000Z"])
expect("календарь .ics: время неизвестно — на весь день; в гостях — соперник первым",
       [x for x in ev[1].split("\r\n") if x.startswith(("SUMMARY", "DTSTART"))], ["SUMMARY:Торпедо — Салават Юлаев", "DTSTART;VALUE=DATE:20261220"])
expect("календарь .ics: строки не длиннее 75 байт, конец строк CRLF, обёртка VCALENDAR",
       (max(len(x.encode()) for x in ics.split("\r\n")) <= 75, ics.startswith("BEGIN:VCALENDAR\r\n"), ics.endswith("END:VCALENDAR\r\n")), (True, True, True))
expect("календарь .ics из настоящего index.html — все матчи CAL", real.ics_text().count("BEGIN:VEVENT") == len(real.calendar()) > 0, True)
real.APP = "https://zv.test"
r = real.bot_update({"message": {"chat": {"id": 5, "type": "private"}, "from": {"id": 5, "first_name": "Т"}, "text": "/calendar"}})
expect("/calendar: ссылки на файлы календаря «Салавата», «Тороса» и «Толпара»", [b["url"] for row in r["reply_markup"]["inline_keyboard"] for b in row],
       ["https://zv.test/api/public/calendar.ics", "https://zv.test/api/public/calendar.ics?t=toros", "https://zv.test/api/public/calendar.ics?t=tolpar"])
cmds = []
real.tg = lambda m, **kw: (cmds.append(kw.get("commands")) if m == "setMyCommands" else None, {"ok": True})[1]
real.TOKEN = "t"
real.bot_setup()
expect("меню бота: без дублей /settings (/goals, /toros, /tolpar, /nat), есть /calendar", [c["command"] for c in cmds[0]],
       ["start", "settings", "check", "table", "calendar", "remind"])

print("ВСЁ В ПОРЯДКЕ" if ok else "ЕСТЬ ОШИБКИ")
sys.exit(0 if ok else 1)
