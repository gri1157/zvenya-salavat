import base64, gzip, re, sys
sys.path.insert(0, ".github/server")
import api


def trim(h):
    h = re.sub(r"(?is)<(script|style|svg|noscript)\b.*?</\1>", "", h)
    h = re.sub(r"(?s)<!--.*?-->", "", h)
    h = re.sub(r"\s+", " ", h)
    return h


for name, u in (("online", "https://online.vhlru.ru/online/904444.html"), ("list", "https://online.vhlru.ru/online/")):
    h = trim(api.fetch(u))
    b = base64.b64encode(gzip.compress(h.encode("utf8"), 9)).decode()
    print("FIX", name, len(h), len(b))
    for i in range(0, len(b), 700):
        print("B64", name, b[i:i + 700])

for u in ("https://text.mhl.khl.ru/", "https://online.mhl.khl.ru/", "https://mhl.khl.ru/online/", "https://text.khl.ru/"):
    try:
        g = api.fetch(u)
        print("MHL", u, "OK", len(g), " | ".join(api.text_lines(g))[:300])
    except Exception as e:
        print("MHL", u, "ERR", e)
