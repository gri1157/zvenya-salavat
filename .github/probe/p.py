import re, sys, html, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (compatible; zvenya-salavata/1.0)", "Accept-Language": "ru"}
def fetch(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode("utf8", "replace")
SE = "https://www.sport-express.net"
sch = fetch(SE + "/tag/salavat-yulaev-11/schedule/")
i = sch.find("04.12.2026"); seg = sch[i:i + 6000]
ids = re.findall(r"matchcenter/(\d+)", seg); print("SE ids:", ids[:3])
pg = fetch(f"{SE}/hockey/L/matchcenter/{ids[0]}/")
open("/tmp/se.html", "w").write(pg); print("SE len", len(pg))
txt = re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<script.*?</script>|<style.*?</style>|<[^>]+>", " ", pg)))
for k in ("Статистика матча", "булл", "Буллит", "Вбрасыван", "Силовые", "Блок", "Броски в створ", "Штрафное", "период"):
    for m in list(re.finditer(k, txt))[:3]:
        print("==", k, "::", txt[max(0, m.start() - 150):m.start() + 350]); print()
for k in ("shootout", "bullit", "faceoff", "hits", "shotsOnGoal", "periodScores", "statistics", "stat"):
    js = [m.start() for m in re.finditer(k, pg)][:2]
    for j in js: print("JSON", k, "::", pg[max(0, j - 100):j + 400].replace("\n", " ")); print()
