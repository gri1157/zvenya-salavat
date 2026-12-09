import base64, gzip, re, sys
sys.path.insert(0, ".github/server")
import api


def trim(h):
    h = re.sub(r"(?is)<(script|style|svg|noscript)\b.*?</\1>", "", h)
    h = re.sub(r"(?s)<!--.*?-->", "", h)
    return re.sub(r"\s+", " ", h)


import time
g = ""
for _ in range(4):
    try:
        g = api.fetch("https://text.mhl.khl.ru/")
        break
    except Exception as e:
        print("list ERR", e)
        time.sleep(10)
print("links", list(dict.fromkeys(re.findall(r'href="([^"#]+)"', g)))[:60])
i = g.find("Просмотр")
print("RAW", re.sub(r"\s+", " ", g[i - 900:i + 200]))
ids = list(dict.fromkeys(re.findall(r'href="[^"]*?(\d{5,})\.html"', g)))
print("ids", ids)
# прошлые матчи «Толпара»: 6.12 (Динамо М) и 2.12 (Авто) — ищем по номерам ниже сегодняшних
found = {}
if ids:
    lo = min(int(x) for x in ids)
    for gid in range(lo - 1, lo - 90, -1):
        try:
            p = api.fetch(f"https://text.mhl.khl.ru/{gid}.html")
        except Exception as e:
            print("  miss", gid, e)
            continue
        t = re.search(r"<title>([^<]*)", p)
        t = t.group(1) if t else ""
        if "Толпар" in t:
            print("TOLPAR", gid, t)
            found[gid] = p
            if len(found) >= 1:
                break
for gid, p in found.items():
    h = trim(p)
    L = api.text_lines(p)
    txt = " | ".join(L)
    print("TXT", gid, len(L), txt[:1500])
    a = txt.find("Изменение счета")
    print("EV", txt[a - 300:a + 2500])
    k = txt.find("Удаление")
    print("PEN", txt[k - 200:k + 600])
    b = base64.b64encode(gzip.compress(h.encode("utf8"), 9)).decode()
    print("FIX mhl", len(h), len(b))
    for i in range(0, len(b), 700):
        print("B64 mhl", b[i:i + 700])
hl = trim(g)
b = base64.b64encode(gzip.compress(hl.encode("utf8"), 9)).decode()
for i in range(0, len(b), 700):
    print("B64 mhllist", b[i:i + 700])
