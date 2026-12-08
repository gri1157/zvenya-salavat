import os, re, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
for d in ["10-12-2026", "11-12-2026", "12-12-2026", "13-12-2026", "06-12-2026"]:
    q = api.fetch(f"https://www.sport-express.net/live/hockey/{d}/")
    ids = list(dict.fromkeys(re.findall(r'matchcenter/(\d+)', q)))
    print("== day", d, len(ids), "ids")
    for mid in ids:
        if d == "06-12-2026" and mid != "129446": continue
        p = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
        t = api.text_lines(p)[0]
        if re.search(r"Росси|Беларус|Казахстан|Салават", t):
            r = api.parse_se(p)
            print("  ", mid, t[:170], "| state:", api.se_state(p, mid), "| period", r["period"], "goals", r["goals"][:3], "pens", r["pens"][:2])
            if mid not in ("129446",):
                open(f"/tmp/se_{mid}.html", "w").write(p)
