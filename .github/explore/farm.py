import os, re, sys, tempfile, urllib.request
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def get(u):
    try:
        req = urllib.request.Request(u, headers=api.UA)
        with urllib.request.urlopen(req, timeout=60) as r: return r.read().decode("utf8", "replace")
    except Exception as e: print("ERR", u, repr(e)[:150]); return ""
r = get("https://www.vhlru.ru/report/1430/?idgame=904434")
L = api.text_lines(r)
print("N", len(L))
for i, x in enumerate(L[:400]):
    if re.search(r"\d\d\.\d\d|декабр|Торос|Химик|20\d\d", x): print(i, x[:120])
print("GOALS", api.vhl_goals(r))
t = get("https://www.vhlru.ru/teams/15531/")
for m in re.finditer(r'idgame=(\d+)', t):
    print("CTX", m.group(1), " | ".join(api.text_lines(t[max(0, m.start()-1500):m.start()]))[-260:])
