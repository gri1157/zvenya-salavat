"""Какие статусы матча знает фронтенд «Спорт-Экспресса»: ищем в его скриптах. Запуск: python3 probe_js.py ID"""
import os, re, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, os.path.dirname(__file__))
import api

mid = sys.argv[1]
page = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
urls = sorted(set(re.findall(r'<script[^>]*src="([^"]+\.js[^"]*)"', page)))
print("скриптов:", len(urls))
for u in urls:
    if "yandex" in u or "digitaltarget" in u or "24smi" in u:
        continue
    full = ("https:" + u) if u.startswith("//") else (api.SE + u) if u.startswith("/") else u
    try:
        js = api.fetch(full)
    except Exception as e:
        print("!", u, repr(e)[:80]); continue
    hits = [m.start() for m in re.finditer(r"not-started|intermission|in-progress|\bbreak\b'|\"break\"|period-break|перерыв", js)]
    print("==", u, len(js), "совпадений:", len(hits))
    for h in hits[:4]:
        print("   ", re.sub(r"\s+", " ", js[max(0, h - 220):h + 320]))
