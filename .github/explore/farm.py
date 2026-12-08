import os, re, sys, tempfile, json, urllib.request
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def get(u, h=None):
    try:
        req = urllib.request.Request(u, headers=h or api.UA)
        with urllib.request.urlopen(req, timeout=25) as r: return r.read().decode("utf8", "replace")
    except Exception as e: print("ERR", u, repr(e)[:200]); return ""
v = get("https://www.vhlru.ru/calendar/")
for m in re.finditer(r'idgame=(\d+)', v):
    seg = v[max(0, m.start()-2500):m.start()+300]
    if "Торос" in seg and ("07.12" in seg or "7 декабря" in seg or "2026-12-07" in seg):
        print("VHL cand", m.group(1)); break
ids = [m.group(1) for m in re.finditer(r'idgame=(\d+)', v)]
# найдём игру Тороса 07.12: перебираем отчёты, где Химик и Торос
seen = 0
for gid in dict.fromkeys(ids):
    i = v.find(f"idgame={gid}")
    seg = " ".join(api.text_lines(v[max(0, i-1500):i+200]))
    if "Торос" in seg and "Химик" in seg:
        print("SEG", gid, seg[-300:])
        r = get(f"https://www.vhlru.ru/report/1430/?idgame={gid}")
        L = api.text_lines(r)
        print("REPORT lines", len(L))
        for j, x in enumerate(L):
            if re.search(r"^\d{1,2}:\d{2}$|Гол|Удал|Штраф|Бол|ГБ|ГМ|Торос|Химик", x) and len(x) < 100: print(f"   [{j}] {x}")
            if j > 900: break
        seen += 1
        if seen >= 1: break
B = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
     "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Accept-Language": "ru-RU,ru;q=0.9"}
for u in ["https://mhl.khl.ru/", "https://mhl.khl.ru/calendar/1440/00/"]:
    r = get(u, B); print("== MHL", u, len(r), r[:200].replace("\n", " "))
for u in ["https://www.sport-express.net/tag/toros-1591/schedule/", "https://www.sport-express.net/tag/tolpar-3191/schedule/"]:
    r = get(u)
    L = api.text_lines(r)
    print("== TAG", u, len(r), "ids:", list(dict.fromkeys(re.findall(r"matchcenter/(\d+)", r)))[:8])
    for j, x in enumerate(L):
        if re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", x): print("   ", " | ".join(L[j:j+6])); 
# состав в JSON на странице КХЛ
p = get(f"{api.SE}/hockey/L/matchcenter/129446/")
i = p.find('"players":[')
print("COMPOSITION sample:", re.sub(r'"(tag|photo)":\{[^}]*\}', '', p[i:i+1500]))
