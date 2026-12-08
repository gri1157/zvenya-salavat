import os, re, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def show(u, pat, n=50):
    try: q = api.fetch(u)
    except Exception as e: print("ERR", u, e); return ""
    xs = list(dict.fromkeys(re.findall(pat, q)))
    print("==", u, len(q), "найдено", len(xs)); [print("   ", x) for x in xs[:n]]
    return q
show("https://www.sport-express.net/hockey/kubok-pervogo-kanala/", r'href="(/hockey/[^"]+)"', 80)
show("https://www.sports.ru/hockey/1117420573-rossiya-sygraet-s-belarusyu-i-kazaxstanom-na-kubke-pervogo-kanala.html", r'href="(https://www\.sports\.ru/hockey/(?:tournament|match|club)/[^"]+|/hockey/(?:tournament|match|club)/[^"]+)"', 60)
for u in ["https://www.sports.ru/hockey/club/russia/calendar/", "https://www.sports.ru/hockey/club/russia/", "https://www.sports.ru/hockey/tournament/channel-one-cup/", "https://www.sports.ru/hockey/tournament/kubok-pervogo-kanala/"]:
    show(u, r'/hockey/match/[^"\s]+', 20)
show("https://www.championat.com/hockey/_russiacup/", r'/hockey/_[a-z0-9]+/tournament/\d+/match/\d+/', 20)
show("https://fhr.ru/", r'href="([^"]*(?:match|game|calendar|kubok)[^"]*)"', 30)
