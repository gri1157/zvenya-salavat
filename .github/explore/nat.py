import os, re, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def links(url, pat, n=40):
    try:
        p = api.fetch(url)
    except Exception as e:
        print("ERR", url, e); return ""
    print("==", url, len(p))
    for x in list(dict.fromkeys(re.findall(pat, p)))[:n]:
        print("  ", x)
    return p
P = r'https?://[^"\s]*(?:matchcenter|/tag/)[^"\s]*|/(?:hockey/L/matchcenter|tag)/[^"\s]+'
links("https://www.sport-express.net/hockey/news/kubok-pervogo-kanala-po-hokkeyu-2026-kogda-i-gde-proydet-raspisanie-uchastniki-i-gde-smotret-translyacii-2483339/", P)
links("https://www.sport-express.net/hockey/kubok-pervogo-kanala/", P)
p = links("https://www.sport-express.net/hockey/L/", r'/hockey/L/[a-z\-/0-9]*(?:kubok|pervogo|russia|rossii|sbornaya)[^"\s]*')
for u in ["https://www.sport-express.net/tag/sbornaya-rossii-po-hokkeyu/schedule/", "https://www.sport-express.net/hockey/L/international/"]:
    links(u, P)
links("https://www.sports.ru/hockey/tournament/channel-one-cup/calendar/", r'/hockey/match/[^"\s]+')
links("https://www.sports.ru/hockey/tournament/euro-hockey-tour/calendar/", r'/hockey/match/[^"\s]+')
# ищем на SE в расписании по датам
for d in ["2026-12-10","2026-12-11","2026-12-12","2026-12-13"]:
    links(f"https://www.sport-express.net/live/{d[8:]}.{d[5:7]}.{d[:4]}/", r'/hockey/L/matchcenter/\d+')
