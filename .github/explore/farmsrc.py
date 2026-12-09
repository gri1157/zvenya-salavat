import json, re, sys, time, urllib.request
sys.path.insert(0, ".github/server")
import api

B = "https://72-56-92-163.sslip.io"
try:
    with urllib.request.urlopen(B + "/api/public/teams", timeout=25) as r:
        T = json.loads(r.read().decode())
    for k in ("toros", "tolpar"):
        t = T.get(k) or {}
        print("== server", k, json.dumps({x: t.get(x) for x in ("on", "d", "o", "fin", "us", "them")}, ensure_ascii=False))
        for g in (t.get("goals") or [])[:4]:
            print("   goal", json.dumps(g, ensure_ascii=False)[:200])
        for p in (t.get("pens") or [])[:4]:
            print("   pen", json.dumps(p, ensure_ascii=False)[:200])
        res = (t.get("res") or t.get("games") or [])
        print("   keys", sorted(t.keys())[:40])
except Exception as e:
    print("server ERR", e)

for k in ("toros", "tolpar"):
    page = api.fetch(api.SE + api.TEAMS[k]["tag"])
    L = api.text_lines(page)
    # последние сыгранные: строки с датой и счётом
    played = []
    for part in re.split(r"(?=\d{2}\.\d{2}\.2026)", page):
        m = re.match(r"(\d{2})\.(\d{2})\.2026", part)
        if not m:
            continue
        ids = re.findall(r"matchcenter/(\d+)", part[:6000])
        if ids and "Протокол" in part[:6000]:
            played.append((f"2026-{m.group(2)}-{m.group(1)}", ids[0]))
    played = sorted(dict(played).items())[-2:]
    print("== SE", k, played)
    for d, mid in played:
        pg = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
        se = api.se_feed(pg, mid)
        print(" ", d, mid, se["code"], se["h"], se["a"], "goals", len(se["goals"]), "pens", len(se["pens"]))
        for g in se["goals"][:5]:
            print("    G", json.dumps(g, ensure_ascii=False)[:220])
        for p in se["pens"][:6]:
            print("    P", json.dumps(p, ensure_ascii=False)[:220])
        gp = api.se_obj(pg, '"goalsAndPenalties":') or {}
        per = ((gp.get("penalties") or {}).get("periods") or [])
        if per and per[0].get("items"):
            print("    raw pen", json.dumps(per[0]["items"][0], ensure_ascii=False)[:700])
        gper = ((gp.get("goals") or {}).get("periods") or [])
        if gper and gper[0].get("items"):
            print("    raw goal", json.dumps(gper[0]["items"][0], ensure_ascii=False)[:700])
        if k == "toros":
            rec = {"o": api.se_name(api._nat_seen.get(mid, ("", "", "", ""))[0]) if False else "", "home": True}
            # протокол ВХЛ: найдём игру по дате
            team = api.fetch(api.TEAMS[k]["vhl"])
            ids = list(dict.fromkeys(re.findall(r"idgame=(\d+)", team)))
            stamp = f"{d[8:10]} {api.VHL_MON[int(d[5:7]) - 1]} {d[:4]}"
            for gid in ids:
                r = api.fetch(f"https://www.vhlru.ru/report/1430/?idgame={gid}")
                RL = api.text_lines(r)
                if stamp in " ".join(RL[:400]):
                    print("    VHL game", gid, "goals", api.vhl_goals(r)[:3])
                    for i, s in enumerate(RL):
                        if re.search(r"Штраф|Удален|штраф", s):
                            print("    VHL line", i, " | ".join(RL[i:i + 30])[:900])
                            break
                    break
