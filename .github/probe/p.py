import re, html, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (compatible; zvenya-salavata/1.0)", "Accept-Language": "ru"}
pg = urllib.request.urlopen(urllib.request.Request("https://www.sport-express.net/hockey/L/matchcenter/129438/", headers=UA), timeout=30).read().decode("utf8", "replace")
T = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<script.*?</script>|<style.*?</style>|<[^>]+>", " ", s))).strip()
tabs = re.findall(r"(?s)<table.*?</table>", pg)
print("TABLES", len(tabs))
for i, t in enumerate(tabs[:8]):
    rows = re.findall(r"(?s)<tr.*?</tr>", t)
    print("TAB", i, len(rows), "::", T(t)[:160])
i = pg.find("Статистика матча"); print("STATBLOCK::", T(pg[i:i + 3000])[:500])
j = pg.find("Период"); print("PERIODTAB::", T(pg[j - 200:j + 1500])[:500])
for i, t in enumerate(tabs):
    if "Вбр" in t or "ПШ" in t:
        for r in re.findall(r"(?s)<tr.*?</tr>", t)[:40]: print("ROW", i, "::", T(r))
