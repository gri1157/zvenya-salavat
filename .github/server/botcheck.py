"""Проверка бота снаружи: берёт /api/public/status сервера и печатает, что ушло в Телеграм и что нет.
Код выхода 1, если какая-то проверка не прошла или на сервере старая версия приложения.

    python3 .github/server/botcheck.py https://72-56-92-163.sslip.io
"""
import json
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError
import urllib.request
from datetime import datetime, timedelta, timezone

UFA = timezone(timedelta(hours=5))
host = (sys.argv[1] if len(sys.argv) > 1 else "https://72-56-92-163.sslip.io").rstrip("/")
fmt = lambda ts: datetime.fromtimestamp(ts, UFA).strftime("%d.%m %H:%M")


def read_status():
    # При смене процесса шлюз ненадолго теряет соединение. Повторяем только чтение.
    for delay in (10, 20, 0):
        req = urllib.request.Request(host + "/api/public/status", headers={"Cache-Control": "no-cache"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except HTTPError as e:
            e.close()
            reason = f"HTTP {e.code}"
            transient = e.code in (502, 503, 504)
        except (OSError, IncompleteRead, ValueError) as e:
            cause = e.reason if isinstance(e, URLError) else e
            reason = type(cause).__name__
            transient = isinstance(cause, (TimeoutError, socket.timeout, ConnectionError, IncompleteRead)) or (
                isinstance(cause, socket.gaierror) and cause.errno == socket.EAI_AGAIN)
        if not transient or not delay:
            sys.exit(f"Не удалось прочитать статус бота ({reason})")
        print(f"Статус бота временно недоступен ({reason}). Повторное чтение через {delay} с.")
        time.sleep(delay)


st = read_status()
bad = []
if not isinstance(st.get("now"), (int, float)) or abs(time.time() - st["now"]) > 120:
    sys.exit("Сервер не подтвердил свежесть статуса бота")
print(f"Сервер: версия {st.get('version')}, коммит {st.get('commit')}, версия бота {st.get('bot_version')}, бот запущен {fmt(st['started'])}")
print(f"Последний матч в приложении: {st.get('last_game')}; разбор на сервере: {st.get('razbor')}")
if st.get("next"):
    print(f"Ближайший матч: {st['next']['d']} с {st['next']['o']}, начало {fmt(st['next']['kickoff'])} по Уфе")
for k, v in (st.get("teams") or {}).items():  # сборная, «Торос», «Толпар»: сервер видит их расписание
    if not isinstance(v, dict):
        print(f"Другие команды: {v}")
        continue
    n = v.get("next")
    live = f", трансляция: {v.get('d')} {v['score'][0]}:{v['score'][1]}{' (итог)' if v.get('fin') else ''}" if v.get("on") else ""
    print(f"{k}: ближайший матч — " + (f"{n['d']} с {n['o']}" + (f", начало {fmt(n['kickoff'])} по Уфе" if n.get("kickoff") else ", время не объявлено") if n else "не найден") + live)
# версия на сервере против main (если запущено из репозитория)
try:
    main_v = re.search(r'APP_VERSION="([^"]+)"', Path("index.html").read_text(encoding="utf8")).group(1)
    age = time.time() - int(subprocess.run(["git", "log", "-1", "--format=%ct", "--", "index.html"], capture_output=True, text=True).stdout.strip() or 0)
    if st.get("version") != main_v and age > 40 * 60:
        bad.append(f"на сервере версия {st.get('version')}, в main {main_v} уже {int(age // 60)} мин")
except Exception:
    pass
print("\nПроверки:")
for c in st.get("checks", []):
    print(f"  {'✓' if c['ok'] else '✗'} {c['name']}{'' if c['ok'] or not c.get('detail') else ' — ' + c['detail']}")
    if not c["ok"]:
        bad.append(c["name"] + (f" — {c['detail']}" if c.get("detail") else ""))
if not st.get("checks"):
    print("  (сейчас проверять нечего: матча не было)")
print("\nПоследние рассылки в Телеграм (время по Уфе · подтверждено API/без подтверждения):")
rows = st.get("sent", [])[-25:]
for r in rows:
    print(f"  {fmt(r['t'])} · {r['ok']}/{r['fail']}")
failed = sum(r["fail"] for r in rows)
if failed:
    print(f"::warning::В {sum(bool(r['fail']) for r in rows)} из {len(rows)} рассылок есть отправки без подтверждения Telegram. Всего таких отправок {failed}.")
    if any(r["fail"] and not r["ok"] and time.time() - r["t"] < 3600 for r in rows):
        bad.append("За последний час есть рассылка без единого подтверждения Telegram")
if bad:
    print("\nНЕ ДОШЛО ИЛИ НЕ СДЕЛАНО:")
    for b in bad:
        print(" ! " + b)
    sys.exit(1)
if not rows:
    print("Нет данных о рассылках.")
elif not failed:
    print("В журнале нет неподтверждённых отправок.")
