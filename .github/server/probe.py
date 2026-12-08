"""Проверка источников трансляции на живых страницах. Запуск: python3 probe.py ГГГГ-ММ-ДД Соперник [nat|toros|tolpar]"""
import os, re, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, os.path.dirname(__file__))
import api

d, opp = sys.argv[1], sys.argv[2]
if len(sys.argv) > 3 and sys.argv[3] in api.TEAMS:  # сборная, «Торос», «Толпар»: матч ищем так же, как сервер
    import time
    key = sys.argv[3]
    now = time.time()
    rec = api.team_match(key, d, now)
    print(api.TEAMS[key]["title"], "матч:", rec)
    if rec and rec.get("id"):
        page = api.fetch(f"{api.SE}/hockey/L/matchcenter/{rec['id']}/")
        f = api.se_feed(page, rec["id"])
        print("код:", f["code"], "период:", f["period"], "счёт:", f["h"], ":", f["a"], "голов:", len(f["goals"]), "удалений:", len(f["pens"]))
        for g in f["goals"]:
            print("  ", g)
        if api.TEAMS[key].get("vhl"):
            print("протокол ВХЛ:", api.vhl_report(key, d, rec, now))
    print("ближайший:", api.team_next(key, now))
    sys.exit(0 if rec else 1)
try:
    mid = api.se_match_id(d, opp)
    print("SE id:", mid)
    if mid:
        page = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
        r = api.parse_se(page)
        print("SE период:", r["period"], "наш:", r["ours"], "голов:", len(r["goals"]))
        for g in r["goals"]:
            print("  ", g)
        print("SE состояние:", api.se_state(page, mid))
        L = api.text_lines(page)
        print("SE строк текста:", len(L))
        for i, x in enumerate(L):
            if re.search(r"оконч|заверш|буллит|овертайм|период|Счет|Счёт|итог|Лучш", x, re.I) and len(x) < 160:
                print(f"  [{i}] {x}")
except Exception as e:
    print("SE ошибка:", repr(e))
try:
    sid = api.sr_match_id(d, opp)
    print("SR id:", sid)
    if sid:
        page = api.fetch(f"{api.SR}/hockey/match/{sid}/")
        gl = api.parse_goals(page)
        print("SR голов:", len(gl))
        for g in gl:
            print("  ", g)
        L = api.text_lines(page)
        for i, x in enumerate(L):
            if re.search(r"оконч|заверш|буллит|овертайм|Лучш", x, re.I) and len(x) < 160:
                print(f"  [{i}] {x}")
except Exception as e:
    print("SR ошибка:", repr(e))
