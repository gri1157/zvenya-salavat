"""Наблюдение за живыми матчами КХЛ на «Спорт-Экспрессе»: какие статусы и что в данных, пока идёт матч и в перерывах.
Пишет наблюдения в obs.txt и раз в 3 минуты отправляет файл в ветку probe/obs. Запуск: python3 probe_monitor.py МИНУТ"""
import json, os, re, subprocess, sys, tempfile, time
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, os.path.dirname(__file__))
import api

mins = int(sys.argv[1]) if len(sys.argv) > 1 else 90
day = sys.argv[2] if len(sys.argv) > 2 else time.strftime("%Y-%m-%d", time.gmtime())
t0 = time.time()
out = open("obs.txt", "a", encoding="utf8")
def log(*a):
    s = time.strftime("%H:%M:%S", time.gmtime()) + " " + " ".join(str(x) for x in a)
    print(s, flush=True); out.write(s + "\n"); out.flush()
def push():
    subprocess.run("git add -f obs.txt && git -c user.name=Claude -c user.email=noreply@anthropic.com commit -qm obs && git push -q -f origin HEAD:probe/obs", shell=True, capture_output=True)

sch = api.fetch(api.SE_SCHEDULE)
teams = {}
for m in re.finditer(r'"(?:homeTeam|guestTeam)":\{"id":(\d+),"name":"([^"]+)","tag":\{"id":(\d+),"_displayName":[^,]*,"name":"([^"]+)"', sch):
    teams[m.group(4)] = (m.group(3), m.group(2))
log("команд:", len(teams))
ids = {}
for slug, (tid, name) in teams.items():
    try:
        p = api.fetch(f"{api.SE}/tag/{slug}-{tid}/schedule/")
    except Exception as e:
        log("расписание", slug, "ошибка", repr(e)[:80]); continue
    for m in re.finditer(r'"id":(\d+),"date":"(' + day + r'T[^"]*)"[^\n]{0,900}?"status":\{"code":"([a-z\-]+)"', p):
        ids[m.group(1)] = (m.group(2), m.group(3), name)
log("матчи дня:", ids)
last = {}
n = 0
while time.time() - t0 < mins * 60:
    for mid in ids:
        try:
            p = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
        except Exception as e:
            continue
        i = p.find(f'"id":{mid},"date":"')
        seg = p[i:i + 4000] if i >= 0 else ""
        st = re.search(r'"status":\{[^{}]*\}', seg)
        per = re.search(r'"periods":\[(.*?)\]\}', seg)
        key = (st.group(0) if st else None, len(re.findall(r'"homeScore"', per.group(1))) if per else None)
        if last.get(mid) != key:
            log(mid, "статус:", st.group(0) if st else None, "| периодов в счёте:", key[1], "| счёт:", re.search(r'"score":\{.{0,400}?"overtime"', seg, re.S).group(0)[-220:] if "score" in seg else None)
            txt = " ".join(api.text_lines(p))
            for w in re.finditer(r"[^.]{0,60}(?:перерыв|окончен период|период окончен|начался \d-й)[^.]{0,60}", txt, re.I):
                log("   текст:", w.group(0)[:140]); break
            last[mid] = key
    n += 1
    if n % 6 == 0:
        push()
    time.sleep(30)
log("конец")
push()
