import os, re, sys, tempfile, urllib.request
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp()); os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, ".github/server")
import api
def get(u):
    try:
        req = urllib.request.Request(u, headers=api.UA)
        with urllib.request.urlopen(req, timeout=60) as r: return r.read().decode("utf8", "replace")
    except Exception as e: print("ERR", u, repr(e)[:150]); return ""
for u in ["https://www.sport-express.net/hockey/kubok-pervogo-kanala/news/obyavlen-sostav-sbornoy-rossiya-25-na-kubok-pervogo-kanala-v-dekabre-2026-2476130/",
          "https://www.sports.ru/hockey/1117440379-gusev-sharipzyanov-zharovskij-surin-silantev-v-sostave-rossii-na-kpk.html"]:
    L = api.text_lines(get(u))
    print("==", u, len(L))
    for i, x in enumerate(L):
        if re.search(r"Вратари|Защитники|Нападающие|Дронов|Юдин|замен", x):
            for j in range(i, min(i + 2, len(L))):
                for k in range(0, len(L[j]), 250): print(f"[{j}]", L[j][k:k+250])
r = get("https://www.sport-express.net/search/?q=%D0%AE%D0%B4%D0%B8%D0%BD+%D1%81%D0%B1%D0%BE%D1%80%D0%BD%D0%B0%D1%8F")
for x in api.text_lines(r):
    if "Юдин" in x or "Дронов" in x: print("SEARCH", x[:250])
