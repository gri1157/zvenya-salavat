import re, urllib.request, html
for u in ("https://kushvsporte.ru/event/7163838-mhk-molot-tolpar",
          "https://sportandbets.com/prognozy-na-hokkey/mkhl/mkhk-molot-tolpar-prognoz-2026-12-13.html",
          "https://stavka.tv/matches/ice-hockey/13-12-2026-jhc-molot-tolpar"):
    try:
        with urllib.request.urlopen(u, timeout=40) as r:
            h = r.read().decode("utf8", "replace")
    except Exception as e:
        print("URL", u, "ERR", str(e)[:150]); continue
    t = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", h)
    t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " | ", t)))
    t = re.sub(r"(\s*\|\s*)+", " | ", t)
    print("URL", u, len(h))
    for m in re.finditer(r"13[ .]декабр\w*|13\.12(\.2026)?|\b\d{1,2}:\d{2}\b|МСК|мск|по московскому|Пермь|Молот-Арена", t):
        print("  HIT", t[max(0, m.start() - 120):m.end() + 120])
    sd = re.findall(r'"startDate"\s*:\s*"([^"]+)"', h)
    print("  startDate", sd[:3])
