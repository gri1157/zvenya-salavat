"""Проверка разбора статистики матча на живой странице «Спорт-Экспресса». Запуск: python3 probe_stats.py ГГГГ-ММ-ДД Соперник"""
import json, os, re, sys, tempfile
os.environ.setdefault("ZV_DATA", tempfile.mkdtemp())
os.environ.setdefault("ZV_PAGE", "index.html")
sys.path.insert(0, os.path.dirname(__file__))
import api

d, opp = sys.argv[1], sys.argv[2]
mid = api.se_match_id(d, opp)
print("SE id:", mid)
page = api.fetch(f"{api.SE}/hockey/L/matchcenter/{mid}/")
print("parse_se_stats:", json.dumps(api.parse_se_stats(page), ensure_ascii=False))
print("se_state:", api.se_state(page, mid))
L = api.text_lines(page)
i = next((k for k, x in enumerate(L) if "Статистика матча" in x), -1)
print("строка блока:", i)
print(" | ".join(L[i:i + 40]) if i >= 0 else "блока «Статистика матча» нет")
for k, t in enumerate(re.findall(r"(?s)<table.*?</table>", page)[:10]):
    rows = re.findall(r"(?s)<tr.*?</tr>", t)
    print("TAB", k, len(rows), "::", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", rows[0] if rows else ""))[:200])
