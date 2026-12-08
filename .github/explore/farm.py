import os, re, sys, tempfile, urllib.request
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def get(u):
    try:
        req = urllib.request.Request(u, headers=api.UA)
        with urllib.request.urlopen(req, timeout=60) as r: return r.read().decode("utf8", "replace")
    except Exception as e: print("ERR", u, repr(e)[:150]); return ""
t = get("https://www.vhlru.ru/teams/15531/")
for m in re.finditer(r'href="([^"]+)"', t):
    u = m.group(1)
    if re.search(r"calendar|report|game|match|schedule", u): print("HREF", u, "|", " ".join(api.text_lines(t[m.end():m.end()+300]))[:100])
for u in ["https://www.vhlru.ru/calendar/1430/00/?team=15531", "https://www.vhlru.ru/teams/15531/calendar/", "https://www.vhlru.ru/teams/15531/schedule/"]:
    r = get(u); ids = list(dict.fromkeys(re.findall(r"idgame=(\d+)", r))); print("==", u, len(r), len(ids), ids[:5], ids[-5:])
    if ids:
        i = r.find("07.12"); print("  near 07.12:", re.findall(r"idgame=(\d+)", r[max(0,i-2000):i+2000])[:6], " ".join(api.text_lines(r[max(0,i-500):i+800]))[:400])
