"""Проба 2: посты @hcsu61 с составом за последние недели (время, картинки) и блок «Составы команд» на СЭ."""
import gzip, json, os, re, sys, tempfile, urllib.request
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
os.makedirs("out", exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}

def raw(url, binary=False):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        b = r.read()
        return b if binary else b.decode("utf8", "replace")

before, seen, saved = "", 0, 0
for page in range(25):
    try:
        h = raw("https://t.me/s/hcsu61" + (f"?before={before}" if before else ""))
    except Exception as e:
        print("TG ошибка", e); break
    posts = re.findall(r'(?s)<div class="tgme_widget_message_wrap.*?(?=<div class="tgme_widget_message_wrap|\Z)', h)
    if not posts: break
    ids = []
    for p in posts:
        pid = re.search(r'data-post="hcsu61/(\d+)"', p)
        if not pid: continue
        ids.append(int(pid[1]))
        tm = re.search(r'<time[^>]*datetime="([^"]+)"', p)
        txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", (re.search(r'(?s)tgme_widget_message_text[^>]*>(.*?)</div>', p) or [0, ""])[1])).strip()
        ph = re.findall(r"tgme_widget_message_photo_wrap[^>]*background-image:url\('(https?://[^']+)'\)", p)
        if re.search(r"состав|сочетани|звень", txt, re.I):
            print("POST", pid[1], tm and tm[1], "| фото:", len(ph), "|", txt[:120])
            if ph and saved < 14:
                fn = f"out/tg-{pid[1]}.jpg"
                try:
                    open(fn, "wb").write(raw(ph[0], True)); saved += 1
                except Exception as e:
                    print("  не скачалось", e)
    seen += len(ids)
    if not ids: break
    before = min(ids)
print("просмотрено постов:", seen, "до id", before)

for d, opp in (("2026-12-06", "Северсталь"), ("2026-12-04", "Амур")):
    try:
        mid = api.se_match_id(d, opp)
        pg = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
        i = pg.find('"composition":')
        j, dep = i + len('"composition":'), 0
        for k in range(j, len(pg)):
            if pg[k] == "{": dep += 1
            elif pg[k] == "}":
                dep -= 1
                if dep == 0: break
        comp = json.loads(pg[j:k + 1])
        print("SE", d, mid, api.se_state(pg, mid)["code"], "роли:", [(r.get("role"), r.get("title"), len(r.get("homePersons") or []), len(r.get("guestPersons") or [])) for r in comp.get("personsByRole", [])])
        open(f"out/se-comp-{d}.json", "w").write(json.dumps(comp, ensure_ascii=False, indent=1))
    except Exception as e:
        print("SE ошибка", d, e)
