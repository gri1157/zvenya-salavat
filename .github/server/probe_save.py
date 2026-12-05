"""Сохраняет страницу матча «Спорт-Экспресса» (gzip) — разобрать дома. Запуск: python3 probe_save.py ID"""
import gzip, os, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, os.path.dirname(__file__))
import api

mid = sys.argv[1]
page = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
with gzip.open(f"se-{mid}.html.gz", "wb") as f:
    f.write(page.encode("utf8"))
print("сохранено", len(page))
