import os, re, sys, tempfile, urllib.request
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def get(u):
    try:
        req = urllib.request.Request(u, headers=api.UA)
        with urllib.request.urlopen(req, timeout=60) as r: return r.read().decode("utf8", "replace")
    except Exception as e: print("ERR", u, repr(e)[:150]); return ""
u0 = "https://www.sport-express.net/hockey/kubok-pervogo-kanala/news/obyavlen-sostav-sbornoy-rossiya-25-na-kubok-pervogo-kanala-v-dekabre-2026-2476130/"
t = get(u0)
links = set()
for m in re.finditer(r'href="([^"]+)"[^>]*>([^<]*(?:Юдин|Самойлов|Моторыгин|Дронов|замен|вместо|Россия 25|сборн)[^<]*)<', t):
    links.add((m.group(1), m.group(2).strip()))
for m in re.finditer(r'"url":"([^"]+)","title":"([^"]*(?:Юдин|Самойлов|Моторыгин)[^"]*)"', t):
    links.add((m.group(1).replace("\\/", "/"), m.group(2)))
for m in re.finditer(r'(/hockey/[^"\s]*(?:yudin|samoylov|motorygin|dronov)[^"\s]*)', t):
    links.add((m.group(1), "?"))
print(links)
for href, ttl in list(links)[:6]:
    u = href if href.startswith("http") else "https://www.sport-express.net" + href
    L = api.text_lines(get(u))
    print("==", ttl, u)
    for x in L:
        if re.search(r"Юдин|Самойлов|Моторыгин|Дронов|Россия 25", x) and len(x) < 600: print("   ", x)
