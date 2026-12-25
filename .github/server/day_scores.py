"""Общие табло КХЛ, ВХЛ и МХЛ. Отдельный читатель без доступа к рассылкам и прогнозам."""
import gzip
import html
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import league_reads

MSK = timezone(timedelta(hours=3))
LEAGUES = ("khl", "vhl", "mhl")
STAGE = {"khl": 1436, "mhl": 1440}
CAL = "https://www.vhlru.ru/calendar/1430/0/"
ONLINE = "https://online.vhlru.ru/online/"
VHL = "https://www.vhlru.ru/"
SEED = Path(__file__).with_name("league_results.json")
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
PERIODS = ("first_period", "second_period", "third_period", "overtime", "bullitt")
FRESH = 150
LIMIT = 10_000_000


def match_title(page, row):
    """Заголовок текстовой трансляции ВХЛ/МХЛ, включая дни 6 и 06."""
    title = re.search(r"<title>(.*?)</title>", page, re.S)
    if not title:
        return False
    d = datetime.fromisoformat(row[0])
    end = f" {MONTHS[d.month - 1][:3]} {d.year}: {row[2]}-{row[3]} (онлайн трансляция)"
    return html.unescape(title[1]).strip().endswith((
        f"Игра номер {row[5]} {d.day}" + end, f"Игра номер {row[5]} {d.day:02d}" + end))


def key(lg, row):
    # Номер ВХЛ/МХЛ может совпадать с номером в другой лиге. При переносе не берём чужой счёт.
    return "|".join((lg, row[0], str(row[5]), row[2], row[3]))


def pair(s):
    m = re.fullmatch(r"(\d{1,2})\s*:\s*(\d{1,2})", str(s).strip())
    return list(map(int, m.groups())) if m else None


def fetch(url, *, timeout=9, limit=LIMIT, urgent=False):
    def download():
        return _download(url, timeout, limit)

    if ("/event_v2.json?id=" in url or "/events_v2.json?" in url or url.startswith((ONLINE, "https://text.mhl.khl.ru/"))
            and url.endswith(".html")):
        data = league_reads.read(url, download, urgent=urgent)
    else:
        data = download()
    if len(data) > limit:
        raise ValueError("response too large")
    return data.decode("utf-8")


def _download(url, timeout, limit):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; ZvenyaCalendar/1.0)",
                                              "Cache-Control": "no-cache", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if url != CAL:
            age = int(r.headers.get("Age") or 0)
            if r.headers.get("Date"):
                age = max(age, time.time() - parsedate_to_datetime(r.headers["Date"]).timestamp())
            if age > FRESH:
                raise ValueError("stale scoreboard")
        stream = gzip.GzipFile(fileobj=r) if r.headers.get("Content-Encoding") == "gzip" else r
        data = stream.read(limit+1)
        if len(data) > limit:
            raise ValueError("response too large")
        return data


def mobile_url(lg, day, through=None):
    start = int(datetime.fromisoformat(day).replace(tzinfo=MSK).timestamp())
    end = int(datetime.fromisoformat(through).replace(tzinfo=MSK).timestamp()) if through else start
    query = urllib.parse.urlencode({"q[start_at_gt_time_from_unixtime]": start-1,
                                    "q[start_at_lt_time_from_unixtime]": end+86400,
                                    "order_direction": "asc"})
    return "https://khl.api.webcaster.pro/api/" + lg + "_mobile/events_v2.json?" + query


def _references(lg, items):
    # Не переносим в справочник счёт, статистику, составы и медиассылки.
    for item in items:
        event = item.get("event") if isinstance(item, dict) else None
        if not isinstance(event, dict) or event.get("outer_stage_id") != STAGE[lg]:
            continue
        ref = {k: event.get(k) for k in ("id", "khl_id", "outer_stage_id", "start_at", "game_state_key")}
        for side in ("team_a", "team_b"):
            team = event.get(side)
            if isinstance(team, dict):
                ref[side] = {k: team.get(k) for k in ("id", "khl_id", "name")}
        if "team_a" in ref and "team_b" in ref:
            yield ref


def mobile(lg, fixtures, events, now):
    """Дату и обе стороны проверяем даже при известном идентификаторе. У МХЛ в календаре порядковый номер."""
    index = {(r[0], r[2], r[3]): r for r in fixtures}
    rows = {}
    for item in events:
        try:
            e = item["event"]
            if e["outer_stage_id"] != STAGE[lg]:
                continue
            start = e["start_at"]/1000
            when = datetime.fromtimestamp(start, MSK)
            home, away = e["team_a"]["name"].strip(), e["team_b"]["name"].strip()
            row = index.get((when.date().isoformat(), home, away))
            if not row or (lg == "khl" and row[5] and e["khl_id"] != row[5]):
                continue
            state = e["game_state_key"]
            if state not in ("finished", "in_progress"):
                continue
            live = state == "in_progress"
            score = pair(e.get("score"))
            if not score or (not live and score[0] == score[1]) or start > now + 300:
                continue
            parts = e.get("scores") or {}
            period = e.get("period")
            if live:
                if period not in (1, 2, 3, 4, 5, 10) and score == [0, 0]:
                    continue
                kind = {1:"1", 2:"2", 3:"3", 4:"ОТ", 5:"Б", 10:"П"}.get(period, "")
            else:
                kind = "Б" if parts.get("bullitt") else "ОТ" if parts.get("overtime") else ""
            per = [pair(parts.get(k)) for k in PERIODS]
            while per and per[-1] is None:
                per.pop()
            if not all(per) or [sum(ps) for ps in zip(*per)] != score:
                per = []
            rows[key(lg, row)] = [when.strftime("%H:%M"), score, kind, per[:4], int(now) if live else 0]
        except (KeyError, TypeError, AttributeError, ValueError, OSError, OverflowError):
            continue
    return rows


def fields(block, css):
    return [" ".join(html.unescape(re.sub("<[^>]+>", " ", s)).split())
            for s in re.findall(r'class="' + css + r'"[^>]*>(.*?)</div>', block, re.S)]


def vhl_calendar(fixtures, page):
    """Официальный календарь связывает номер матча с идентификатором онлайн-табло."""
    by_id = {r[5]: r for r in fixtures}
    mapping, finals = {}, {}
    for group in re.split(r'class="calendar-page__day"', page)[1:]:
        dates = fields(group[:600], "calendar-page__day-date")
        if not dates:
            continue
        bits = dates[0].lower().split()
        if len(bits) < 2 or not bits[0].isdigit() or bits[1] not in MONTHS:
            continue
        suffix = "-%02d-%02d" % (MONTHS.index(bits[1])+1, int(bits[0]))
        for block in re.split(r'<div class="calendar-page__match(?=[ "])', group)[1:]:
            block = block[:8500]
            number = re.search(r'__match-num"[^>]*>\s*№\s*(\d+)', block)
            row = by_id.get(int(number[1])) if number else None
            if not row or not row[0].endswith(suffix) or fields(block, "calendar-page__match-team-name") != row[2:4]:
                continue
            name = key("vhl", row)
            gid = re.search(r'online\.vhlru\.ru/online/(\d+)\.html', block)
            ids = re.findall(r'/teams/ru/1430/(\d+)/', block)
            if gid and len(ids) == 2:
                mapping[gid[1]] = (name, ids)
            total = fields(block, "calendar-page__match-score_total")
            score = pair(total[0]) if total else None
            if not score or score[0] == score[1]:
                continue
            winner = "home" if score[0] > score[1] else "visitor"
            if "__match--win-" + winner not in block[:100]:
                continue
            extra = fields(block, "calendar-page__match-score_type")
            x = extra[0] if extra and extra[0] in ("Б", "ОТ") else ""
            finals[name] = [row[1], score, x, [], 0]
    return mapping, finals


def vhl_online(mapping, page, now):
    """При первом вбрасывании отличаем живые 0:0 от ещё не начавшейся игры."""
    rows = {}
    for block in re.split(r'<div class="frontpage_calendar__match ', page)[1:]:
        block = block[:6500]
        gid = re.search(r'(?:href="(?:https?://online\.vhlru\.ru/online/)?(\d+)\.html"|data-video="(\d+)"|/report/1430/\?idgame=(\d+)")', block)
        item = mapping.get(gid[1] or gid[2] or gid[3]) if gid else None
        if not item or re.findall(r'/teams/ru/1430/(\d+)/', block)[:2] != item[1]:
            continue
        score = re.search(r"<span[^>]*>\s*(\d{1,2})\s*</span>\s*:\s*<span[^>]*>\s*(\d{1,2})\s*</span>", block)
        if not score:
            continue
        score = list(map(int, score.groups()))
        status = " ".join(fields(block, "frontpage_calendar__match-status")).lower().replace("ё", "е")
        finished = "заверш" in status or "окончен" in status or "match--past" in block[:125]
        if "отмен" in status or "перенес" in status or "начало" in status or "не начал" in status:
            continue
        period = re.search(r"([1-3])(?:-й)?\s*пер", status)
        kind = "П" if "перерыв" in status else "Б" if "буллит" in status else "ОТ" if "овертайм" in status else period[1] if period else ""
        if finished:
            if score[0] == score[1]:
                continue
            mark = re.search(r'match-ots">\s*(ОТ|Б)\s*<', block)
            kind = mark[1] if mark else kind if kind in ("ОТ", "Б") else ""
        elif not (kind or re.search(r"идет|в игре|период|[0-9]+:[0-9]+", status)
                  or re.search(r"match--(?:live|online|now)", block[:135])):
            continue
        rows[item[0]] = ["", score, kind, [], 0 if finished else int(now)]
    return rows


def read_finals(path):
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
        return {k:v for k, v in rows.items() if isinstance(v, list) and len(v) == 5 and v[4] == 0
                and isinstance(v[0], str) and v[2] in ("", "Б", "ОТ") and isinstance(v[3], list)
                and all(isinstance(p, list) and len(p) == 2 and all(type(i) is int and 0 <= i < 100 for i in p)
                        for p in [v[1], *v[3]]) and v[1][0] != v[1][1]}
    except (AttributeError, OSError, ValueError):
        return {}


class Board:
    """Единственный писатель. HTTP-потоки получают уже готовый снимок без ожидания сети."""

    def __init__(self, seed=SEED):
        self.rows = read_finals(seed)
        # Резерв на случай, если календарь сезона недоступен в момент перезапуска.
        try:
            self.mapping = json.loads(SEED.with_name("vhl_scoreboard.json").read_text(encoding="utf-8"))
        except (ValueError, OSError):
            self.mapping = {}
        self.fixtures = {}
        self.due = {}
        self.pending_scores = {}
        self.retracted_scores = {}
        self.path = None
        self.dirty = False

    def recent(self, lg, day, now=None):
        """Только привязка к протоколу. Счёт и события из неё не подтверждаем."""
        now = time.time() if now is None else now
        at, events = self.fixtures.get((lg, day), (0, ()))
        return events if 0 <= now - at < FRESH else ()

    def vhl_id(self, row):
        target = key("vhl", row)
        ids = [gid for gid, info in self.mapping.copy().items() if info[0] == target and gid.isdigit()]
        return ids[0] if len(ids) == 1 else None

    def restore(self, directory):
        self.path = Path(directory) / "day_score_finals.json"
        self.rows = {**self.rows, **read_finals(self.path)}

    def merge(self, changes):
        out = {}
        for k, row in changes.items():
            old = self.rows.get(k)
            if old:
                if row[4] and (not old[4] or row[4] <= old[4]):
                    continue
                # В Минске табло на один опрос вернулось к 1:0 после 2:0.
                # Ждём второе снижение той же стороны. Не продлеваем срок
                # старого результата и не задерживаем официальный финал.
                if row[4] and row[4] - old[4] < FRESH:
                    when, prior = self.pending_scores.get(k, (0, set()))
                    if row[4] <= when:
                        continue
                    # Запоздалый ответ с той же разбивкой по периодам не возобновляет
                    # уже сыгранный период. Старый снимок при этом не становится свежее.
                    if (old[2] == "П" and old[3] and row[3] == old[3] and row[1] == old[1]
                            and row[2] == ("ОТ" if len(old[3]) == 4 else str(len(old[3])))):
                        self.pending_scores.pop(k, None)
                        continue
                    lower = {i for i in (0, 1) if row[1][i] < old[1][i]}
                    # После просмотра на 45:09 источник ещё раз вернул снятые 5:2.
                    # Повтор именно этого счёта тоже требует второго опроса.
                    removed, expires = self.retracted_scores.get(k, (None, 0))
                    confirm = {"return"} if row[1] == removed and row[4] < expires else lower
                    if confirm - prior:
                        self.pending_scores[k] = (row[4], confirm)
                        continue
                    if lower:
                        self.retracted_scores[k] = (old[1], row[4] + FRESH)
                    elif row[1] != old[1] or row[4] >= expires:
                        self.retracted_scores.pop(k, None)
                else:
                    self.retracted_scores.pop(k, None)
                self.pending_scores.pop(k, None)
                if not row[0]:
                    row = [old[0], *row[1:]]
                if not old[4] and old[1] == row[1] and old[2] and not row[2]:
                    row = [row[0], row[1], old[2], *row[3:]]
                if row == old:
                    continue
            if not row[4]:
                self.dirty = True
            out[k] = row
        if out:
            self.rows = {**self.rows, **out}

    def persist(self):
        if self.path and self.dirty:
            final = {k:v for k, v in self.rows.items() if not v[4]}
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(final, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, self.path)
            self.dirty = False

    def tick(self, season, now, get=fetch):
        # Для игр на стыке суток учитываем дату начала по Москве и вчерашнюю сетку.
        today = datetime.fromtimestamp(now, MSK).date()
        days = [(today-timedelta(days=1)).isoformat(), today.isoformat()]
        self.fixtures = {k: v for k, v in self.fixtures.items() if k[1] in days}
        if now >= self.due.get("calendar", 0):
            self.due["calendar"] = now + 300
            try:
                mapping, finished = vhl_calendar(season.get("vhl", []), get(CAL))
                if mapping:
                    self.mapping.update(mapping)
                    self.merge(finished)
                    self.due["calendar"] = now + 4*3600
            except Exception as e:
                print("ВХЛ, календарь:", type(e).__name__, file=sys.stderr)
        vhl_rows = {}
        def vhl_feed(url):
            if url not in vhl_rows:
                vhl_rows[url] = vhl_online(self.mapping, get(url), now)
            return vhl_rows[url]

        for lg in LEAGUES:
            for d in days:
                tag = (lg, d)
                if now < self.due.get(tag, 0):
                    continue
                games = [r for r in season.get(lg, []) if r[0] == d]
                if not games:
                    continue
                active = False
                for row in games:
                    state = self.rows.get(key(lg, row))
                    if state and not state[4]:
                        continue
                    if not row[1]:
                        active = d == days[1] or datetime.fromtimestamp(now, MSK).hour < 4
                    else:
                        start = datetime.fromisoformat(d+"T"+row[1].zfill(5)).replace(tzinfo=MSK).timestamp()
                        active = -900 <= now-start < 6*3600
                    if active or (state and state[4] and now-state[4] < FRESH):
                        active = True
                        break
                self.due[tag] = now + (25 if active else 600)
                try:
                    if lg != "vhl":
                        items = json.loads(get(mobile_url(lg, d)))
                        parsed = mobile(lg, games, items, now)
                        self.fixtures[tag] = now, tuple(_references(lg, items))
                    else:
                        # Главная страница лиги сохраняет итоги и после смены игрового дня.
                        if active:
                            try:
                                parsed = vhl_feed(ONLINE)
                            except Exception:
                                parsed = {}
                        else:
                            parsed = {}
                        keys = [key(lg, r) for r in games]
                        # ONLINE иногда закрывает матч без отметки ОТ/Б. Разница в одну
                        # шайбу лишь повод проверить итог на втором табло той же лиги.
                        pending = [k for k in keys if (row := parsed.get(k)) and not row[4]
                                   and not row[2] and abs(row[1][0] - row[1][1]) == 1]
                        if pending or any(k not in parsed for k in keys):
                            try:
                                backup = vhl_feed(VHL)
                                parsed = {**backup, **parsed}
                                for k in pending:
                                    other = backup.get(k)
                                    if (other and not other[4] and other[2] in ("ОТ", "Б")
                                            and other[1] == parsed[k][1]):
                                        parsed[k] = [*parsed[k][:2], other[2], *parsed[k][3:]]
                            except Exception:
                                if not parsed:
                                    raise
                        parsed = {key(lg, r): [r[1], *parsed[key(lg, r)][1:]]
                                  for r in games if key(lg, r) in parsed}
                    self.merge(parsed)
                except Exception as e:
                    print(lg, d, "табло:", type(e).__name__, file=sys.stderr)
        self.persist()


board = Board()


def watch(season, directory):
    board.restore(directory)
    while True:
        try:
            board.tick(season(), time.time())
        except Exception as e:
            print("Обновление матчей дня:", type(e).__name__, file=sys.stderr)
        time.sleep(5)
