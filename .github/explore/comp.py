import sys, re, json
sys.path.insert(0, ".github/server"); import api
def show(mid, label):
    page = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
    comp = api.se_obj(page, '"composition":') or {}
    print("==", label, mid, len(page), "keys", list(comp.keys()))
    for side in ("homeTeam", "guestTeam"):
        t = comp.get(side) or {}
        print(" ", side, t.get("name"), "keys", list(t.keys()))
        for k, v in t.items():
            if isinstance(v, list):
                print("   list", k, len(v), json.dumps(v[:2], ensure_ascii=False)[:600])
            elif isinstance(v, dict):
                print("   dict", k, list(v.keys())[:12], json.dumps(v, ensure_ascii=False)[:600])
# «Торос» 07.12 — из тега
tag = api.fetch(api.SE + api.TEAMS["toros"]["tag"])
row = tag.split("07.12.2026")[1][:6000]
ids = list(dict.fromkeys(re.findall(r"matchcenter/(\d+)", row)))
print("toros 07.12 ids", ids[:3])
if ids: show(ids[0], "Торос 07.12")
tag = api.fetch(api.SE + api.TEAMS["tolpar"]["tag"])
row = tag.split("06.12.2026")[1][:6000]
ids = list(dict.fromkeys(re.findall(r"matchcenter/(\d+)", row)))
if ids: show(ids[0], "Толпар 06.12")
# «Салават» 06.12 — расписание клуба
pg = api.fetch(api.SE_SCHEDULE)
for st in ("06.12.2026", "04.12.2026"):
    parts = pg.split(st)
    if len(parts) > 1:
        ids = list(dict.fromkeys(re.findall(r"matchcenter/(\d+)", parts[1][:6000])))
        print("salavat", st, ids[:3])
        if ids: show(ids[0], "Салават " + st); break
