import re, sys, html, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (compatible; zvenya-salavata/1.0)", "Accept-Language": "ru"}
def fetch(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode("utf8", "replace")
T = lambda pg: re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<script.*?</script>|<style.*?</style>|<[^>]+>", " ", pg)))
SE = "https://www.sport-express.net"
pg = fetch(f"{SE}/hockey/L/matchcenter/129438/")
t = T(pg); i = t.find("Составы команд"); j = t.find("Все события")
print("SE_TABLE_HEAD::", t[i:i + 250]); k = t.find("Вратари", i + 300)
for m in list(re.finditer(r"(Н|Ф|З)[а-я]+ ?(Н|Ф|З)?", ""))[:0]: pass
for h in re.finditer(r"<th[^>]*>(.*?)</th>", pg): print("TH:", T(h.group(1)).strip(), end=" | ")
print()
SR = "https://www.sports.ru"
sch = fetch(SR + "/hockey/team/salavat-yulaev/calendar/") if False else ""
for u in ("https://www.sports.ru/hockey/tournament/khl/calendar/",):
    try:
        c = fetch(u); ms = [m for m in re.finditer(r'/hockey/match/(\d+)/', c)]
        print("sports.ru matches:", len(ms))
    except Exception as e: print("sr err", e)
for u in ("https://sportmail.ru/hockey-khl/407/match/8129438/",):
    t2 = T(fetch(u)); print("SM булл:", [t2[max(0,m.start()-100):m.start()+200] for m in re.finditer("уллит", t2)][:4])
