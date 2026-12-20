"""Протокол одного открытого матча. Только чтение, без доступа к состоянию Telegram."""
import sys
import threading
import time
from collections import OrderedDict
from datetime import datetime, timedelta

import day_mobile
import day_scores as ds
import day_vhl
import matchdays


def resolve(api, lg, date, home, away, now):
    """Внешние URL определяются только календарём сезона и официальным табло."""
    if lg not in ds.LEAGUES or not home or home == away:
        return None
    days = matchdays.public(api)["days"]
    if date not in days:
        return None
    fixtures = days[date][ds.LEAGUES.index(lg)]
    matches = [m for m in fixtures if m[1:3] == [home, away]]
    if len(matches) != 1:
        return None
    clock, _, _, _, result = matches[0]
    dt = datetime.fromisoformat(date + "T" + (clock or "12:00")).replace(tzinfo=matchdays.UFA)
    msk = dt.astimezone(ds.MSK)
    rows = [r for r in api.season().get(lg, []) if r[0] == msk.date().isoformat() and r[2:4] == [home, away]]
    if len(rows) != 1:
        return None
    row = list(rows[0])
    if clock:
        row[1] = msk.strftime("%H:%M")
    # Расписание не даёт права на запрос вымышленного эфира до вбрасывания.
    upcoming = not result and (dt.timestamp() > now + 60 if clock else date > datetime.fromtimestamp(
        now, matchdays.UFA).date().isoformat())
    return row, upcoming


def _read(lg, row, now):
    if lg != "vhl":
        return day_mobile.load(lg, row, now, ds.fetch)
    key = ds.key(lg, row)
    gids = [gid for gid, info in ds.board.mapping.copy().items() if info[0] == key and gid.isdigit()]
    if len(gids) == 1:
        return day_vhl.load(row, gids[0], now, ds.fetch)


def _verified(game, row, date):
    if not game or [game.get("home"), game.get("away")] != row[2:4]:
        return None
    score = game.get("score")
    if not matchdays._pair(score) or (not game["live"] and score[0] == score[1]):
        return None
    total = list(score)
    if game.get("extra") == "Б" or (game.get("stage") == "Б" and score[0] != score[1]):
        total[int(score[1] > score[0])] -= 1
    game["date"] = date
    for kind in ("goals", "pens"):
        rows = game[kind]
        for event in rows:
            mins, secs = map(int, event["time"].split(":"))
            if mins < 0 or not 0 <= secs < 60 or event["side"] not in (0, 1):
                return None
            event["seconds"] = mins * 60 + secs
            event["period"] = event.get("period") or min(4, 1 + mins // 20)
        rows.sort(key=lambda e:e["seconds"])
    counts = [0, 0]
    for i, event in enumerate(game["goals"]):
        counts[event["side"]] += 1
        event.update(id=i, score=counts[:])
    # Протокол во время видеопросмотра иногда содержит старую цепочку событий.
    # Нельзя выводить неверный промежуточный счёт или приписывать удалённый гол.
    if counts != total:
        game["goals"] = []
        game["partial"] = True
    if not game["pens"] and any(game.get("stats", {}).get("pim", [])):
        game["partial"] = True
    return game


class Details:
    """Один запрос на игру для всех зрителей. Предыдущий снимок доступен во время обновления."""

    def __init__(self, reader=_read):
        self.reader = reader
        self.lock = threading.Lock()
        self.busy = {}
        self.cache = OrderedDict()

    def _refresh(self, key, lg, row, date, now):
        game = None
        try:
            game = _verified(self.reader(lg, row, now), row, date)
        except Exception as exc:
            print("Матчи дня, протокол", lg, type(exc).__name__, file=sys.stderr)
        finally:
            with self.lock:
                last, old, _, _ = self.cache.get(key, (0, None, 0, False))
                if game and (not old or old["live"] or not game["live"]):
                    old, last = game, now
                    yesterday = (datetime.fromtimestamp(now, matchdays.UFA).date() - timedelta(days=1)).isoformat()
                    delay = 12 if game["live"] or game.get("partial") else 60 if date >= yesterday else 21600
                    failed = False
                else:
                    delay, failed = 15, True
                self.cache[key] = last, old, now + delay, failed
                self.cache.move_to_end(key)
                while len(self.cache) > 128:
                    self.cache.popitem(last=False)
                self.busy.pop(key).set()

    def public(self, api, lg, date, home, away, now=None, wait=0.5):
        now = int(time.time()) if now is None else now
        pair = resolve(api, lg, date, home, away, now)
        if not pair:
            return None
        row, upcoming = pair
        if upcoming:
            return dict(game=None, pending=False, stale=False, upcoming=True)
        key = (ds.key(lg, row), date)
        with self.lock:
            last, game, due, failed = self.cache.get(key, (0, None, 0, False))
            task = self.busy.get(key)
            if now >= due and not task:
                if len(self.busy) >= 6:
                    return dict(game=game if game and not game["live"] else None, pending=True, stale=True)
                self.busy[key] = task = threading.Event()
                threading.Thread(target=self._refresh, args=(key, lg, row, date, now),
                                 name="day-protocol", daemon=True).start()
        if task:
            # Не держать HTTP-поток весь тайм-аут лиги и не отдавать старый снимок как новый.
            task.wait(wait)
        with self.lock:
            last, game, _, failed = self.cache.get(key, (0, None, 0, False))
            if game and game["live"] and now - last > ds.FRESH:
                game = None
                failed = True
            return dict(game=game, pending=key in self.busy, stale=failed, updated=last)


cards = Details()
