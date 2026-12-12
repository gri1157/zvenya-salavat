import os, sys, re, tempfile, time, urllib.request
os.environ["ZV_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, ".github/server")
import api


def get(u, n=2, to=40):
    for i in range(n):
        try:
            return api.fetch(u)
        except Exception as e:
            print("  ERR", u, str(e)[:120])
            time.sleep(3)
    return ""


for ch in ("mhlrus", "hcmolot", "molot_perm", "mhkmolot", "hc_molot", "molotperm", "molot_prikamie", "hcmolotprikamie", "tolpar_ufa", "hctolpar"):
    posts, url = [], f"https://t.me/s/{ch}"
    for _ in range(5 if ch == "mhlrus" else 3):
        h = get(url, 1)
        ps = api.tg_posts(h)
        if not ps:
            break
        posts += ps
        url = f"https://t.me/s/{ch}?before={min(p['id'] for p in ps)}"
    print("TG", ch, len(posts), "posts", time.strftime("%d.%m", time.gmtime(min(p["ts"] for p in posts))) + "–" + time.strftime("%d.%m %H:%M", time.gmtime(max(p["ts"] for p in posts))) if posts else "")
    for p in sorted(posts, key=lambda p: p["id"]):
        t = p["text"]
        if re.search(r"Толпар|13 декабр|13\.12|воскресень|расписание|анонс", t, re.I) and (ch != "hctolpar" or p["ts"] > time.time() - 3 * 86400):
            print("  POST", ch, p["id"], time.strftime("%d.%m %H:%M", time.gmtime(p["ts"] + 5 * 3600)), "ph", len(p["photos"]), "|", t[:500])
# сайт «Салавата» (анонсы матчей «Толпара»)
for u in ("https://hcsalavat.ru/news/", "https://hcsalavat.ru/news/molot-x-tolpar-nachalo-vstrechi-v-18-30/"):
    try:
        with urllib.request.urlopen(u, timeout=60) as r:
            h = r.read().decode("utf8", "replace")
        L = api.text_lines(h)
        print("SAL", u, len(h), " | ".join(s for s in L if re.search(r"Толпар|Молот|начало|13 декабр", s))[:900])
    except Exception as e:
        print("SAL", u, "ERR", str(e)[:150])
