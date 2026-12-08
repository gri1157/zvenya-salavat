import os, re, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
art = api.fetch("https://www.sport-express.net/hockey/news/kubok-pervogo-kanala-po-hokkeyu-2026-kogda-i-gde-proydet-raspisanie-uchastniki-i-gde-smotret-translyacii-2483339/")
print("tags rossi:", sorted(set(re.findall(r'/tag/[a-z0-9\-]*(?:ross|sborn|russia|kubok|pervogo)[a-z0-9\-]*/', art))))
print("hockey/L links:", sorted(set(re.findall(r'/hockey/L/[a-z0-9\-]+/[a-z0-9\-/]*', art)))[:40])
i = art.find("matchcenter/129454")
print("CTX:", " | ".join(api.text_lines(art[max(0,i-3000):i+500]))[-1500:])
for mid in range(129446, 129457):
    try:
        p = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
    except Exception as e:
        print(mid, "ERR", e); continue
    t = re.search(r"<title>(.*?)</title>", p, re.S)
    print(mid, (t.group(1).strip() if t else "")[:160], "| page_match:", api.page_match(p), "| state:", api.se_state(p, mid))
    if mid == 129454:
        L = api.text_lines(p)
        print("   lines:", len(L)); print("   ", " | ".join(L[:120])[:3000])
        for m in re.finditer(r'"id":%d,"date":"' % mid, p):
            print("   JSON:", p[m.start():m.start()+1500]); break
# сохраним одну страницу в артефакт
open("/tmp/se.html","w").write(api.fetch(f"{api.SE}/hockey/L/matchcenter/129454/"))
