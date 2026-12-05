"""Разведка «Спорт-Экспресса»: какие статусы бывают, есть ли блоки соперника. Запуск: python3 probe_se2.py [ID]"""
import json, os, re, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, os.path.dirname(__file__))
import api

mid = sys.argv[1] if len(sys.argv) > 1 else "129438"
page = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
print("размер страницы:", len(page))
i = page.find(f'"id":{mid},"date":"')
print("JSON матча:", page[i:i + 1800] if i >= 0 else "нет")
print("== разные status:", sorted(set(re.findall(r'"status":\{[^{}]*\}', page)))[:20])
print("== коды:", sorted(set(re.findall(r'"code":"([a-z\-]+)"', page))))
for w in ("block", "Блок", "блок", "БлБ", "blocked"):
    for m in list(re.finditer(w, page))[:4]:
        print(f"[{w}]", re.sub(r"\s+", " ", page[max(0, m.start() - 120):m.start() + 160]))
tabs = re.findall(r"(?s)<table.*?</table>", page)
print("таблиц:", len(tabs))
T = lambda s: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()
for k, t in enumerate(tabs[:4]):
    print("TAB", k, "::", [T(r) for r in re.findall(r"(?s)<tr.*?</tr>", t)])
for url in (api.SE + "/hockey/L/matchcenter/", api.SE_SCHEDULE, api.SE + "/hockey/L/"):
    try:
        p = api.fetch(url)
        sts = re.findall(r'"id":(\d+),"date":"([^"]*)"[^\n]{0,600}?"status":\{"code":"([a-z\-]+)"', p)
        print("==", url, len(p), "статусов:", len(sts))
        print("  коды:", sorted(set(s[2] for s in sts)))
        print("  не завершённые:", [s for s in sts if s[2] != "finished"][:12])
    except Exception as e:
        print("==", url, "ошибка", repr(e))

print("== Кобозев/Трушков (вратари Амура) в JSON")
for w in ("Кобозев", "Трушков", "Куликов"):
    for m in list(re.finditer(w, page))[:3]:
        print(f"[{w}]", re.sub(r"\s+", " ", page[max(0, m.start() - 250):m.start() + 350]))
print("== obstructionShots со значениями:", len(re.findall(r'"obstructionShots"', page)))
for m in list(re.finditer(r'"obstructionShots":[^"{}]', page))[:3]:
    print("  >", page[max(0, m.start() - 300):m.start() + 200])
for m in list(re.finditer(r'"faceOffWinning"', page))[:6]:
    print("  FO>", re.sub(r"\s+", " ", page[max(0, m.start() - 100):m.start() + 160]))
