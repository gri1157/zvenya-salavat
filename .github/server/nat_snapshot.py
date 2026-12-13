"""Резерв ФХР для открытой игры, пока запущенный бот ждёт финальной сирены для обновления."""
import json
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

# Отдельные данные, без доступа к рассылкам и хранилищу бота.
tmp = tempfile.TemporaryDirectory()
os.environ.update(ZV_DATA=tmp.name, BOT_TOKEN="", ZV_PAGE=str(Path(__file__).resolve().parents[2] / "index.html"))
import api


def snapshot(path, now):
    day = datetime.fromtimestamp(now, api.UFA).date().isoformat()
    game = api.nat_calendar().get(day)
    if not game or not 0 <= now - game["kickoff"] <= 4 * 3600:
        return False
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if old.get("d") != day:
        old = {}
    if old.get("fin"):
        return False
    feed = api.fhr_feed(day, game["o"], now)
    if not feed:
        print("Нет ленты ФХР, оставляем предыдущий снимок")
        return True
    goals, pens, us, them = api.nat_events("nat", dict(game, home=feed["home"]), feed, {"goals": []}, now, True)
    new = dict(d=day, o=game["o"], kickoff=game["kickoff"], us=us, them=them, goals=goals, pens=pens,
               period=feed["period"], fin=feed["code"] == "finished", intermission=feed["code"] in api.SE_BREAK_P,
               fhr=feed["fhr"], events=feed["events"], ts=int(now), x=feed["x"])
    if not new["fin"] and (new["period"], new["intermission"]) < (old.get("period", 0), old.get("intermission", False)):
        return True
    if any(old.get(k) != v for k, v in new.items() if k != "ts"):
        path.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(day, us, them, len(goals), len(pens), flush=True)
    return not new["fin"]


if __name__ == "__main__":
    # Время публичного статуса — те же часы, по которым работает сервер игры.
    url = Path(__file__).with_name("host.txt").read_text().strip() + "/api/public/status"
    now = json.loads(api.fetch(url))["now"]
    if not snapshot(Path(sys.argv[1]), now):
        print("DONE")
