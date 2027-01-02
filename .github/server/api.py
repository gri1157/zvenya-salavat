#!/usr/bin/env python3
"""Сервер «Звеньев Салавата» для Telegram Mini App.

Хранит коды составов и прогнозы «Моей игры».
Кто пишет — узнаёт по подписи Телеграма (initData), подделать её без токена бота нельзя.
Прогноз принимается только в день матча и до закрытия приёма (за 10 минут до начала),
изменить отправленный прогноз нельзя — это проверяет сервер, а не телефон.

Ещё он ведёт бота: отвечает на /start кнопкой приложения и в день матча
напоминает подписчикам, до скольких принимается прогноз.

Лиги с друзьями, итоги матча (очки считает GitHub по тем же правилам, что и приложение,
и кладёт их в .github/data/results.json) — тоже здесь.

Запуск: python3 api.py   (переменные окружения: BOT_TOKEN, ZV_DATA, ZV_PAGE, ZV_PORT)
Только стандартная библиотека Python 3.8+.
"""
import hashlib
import hmac
import difflib
import json
import socket
import os
import re
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait as wait_sources
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as HTTPThreads
from urllib.parse import parse_qsl, unquote
import urllib.request

import bot_release
import runtime_history
import goal_media
import group_delivery
import telegram_columns as col
import goal_auto
import khl_replay
import khl_live
import khl_final
import sal_feed
import goal_review
import lineup_match
import lineup_card
import sostav
import farm_card
import matchdays
import day_details
import day_mobile
import day_scores
import owner_center

_THIS = sys.modules[__name__]

TOKEN = os.environ.get("BOT_TOKEN", "").strip()
DATA = os.environ.get("ZV_DATA", "/opt/zvenya/data")
PAGE = os.environ.get("ZV_PAGE", "/opt/zvenya/repo/index.html")
# разбор последнего матча: готовит GitHub (.github/data/razbor_export.js) из самого приложения
RAZBOR = os.environ.get("ZV_RAZBOR", os.path.join(os.path.dirname(PAGE), ".github", "data", "razbor.json"))
ALERTS = os.environ.get("ZV_ALERTS", os.path.join(os.path.dirname(PAGE), ".github", "data", "alerts.json"))
RESULTS = os.environ.get("ZV_RESULTS", os.path.join(os.path.dirname(PAGE), ".github/data/results.json"))
PORT = int(os.environ.get("ZV_PORT", "18787"))
GDEAD = 600  # приём прогнозов закрывается за 10 минут до начала, секунд
MSK = timezone(timedelta(hours=3))
UFA = timezone(timedelta(hours=5))
MAX_BODY = 24000
AUTH_MAX_AGE = 7 * 86400

os.makedirs(DATA, exist_ok=True)
LOCK = threading.RLock()
RELEASE = bot_release.Watch(LOCK)
_cache = {}


def load(name):
    with LOCK:
        if name not in _cache:
            try:
                with open(os.path.join(DATA, name + ".json"), encoding="utf8") as f:
                    _cache[name] = json.load(f)
            except (FileNotFoundError, ValueError):
                _cache[name] = {}
        return _cache[name]


def save(name):
    path = os.path.join(DATA, name + ".json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf8") as f:
        json.dump(_cache[name], f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


# ---------- календарь из самого приложения: const CAL=[["ГГГГ-ММ-ДД","ЧЧ:ММ","Соперник",дома],...]
_cal = {"mtime": 0, "games": {}}


def calendar():
    try:
        m = os.path.getmtime(PAGE)
    except OSError:
        return _cal["games"]
    if m != _cal["mtime"]:
        try:
            with open(PAGE, encoding="utf8") as f:
                txt = f.read()
            row = re.search(r"^const CAL=(\[.*?\]);?\s*$", txt, re.M)
            games = {}
            for g in json.loads(row.group(1)):
                d, t, opp = g[0], g[1] or "23:59", g[2]
                kick = datetime.fromisoformat(f"{d}T{t}:00").replace(tzinfo=MSK).timestamp()
                games[d] = {"o": opp, "home": bool(g[3]) if len(g) > 3 else True, "kickoff": kick, "deadline": kick - GDEAD}
                if not g[1]:
                    games[d]["unknown_time"] = True
            _cal.update(mtime=m, games=games)
        except Exception as e:  # не ломаем сервер из-за календаря
            print("календарь не прочитан:", e, file=sys.stderr)
    return _cal["games"]


def ics_text(page=None):
    """Календарь матчей «Салавата» (iCalendar, RFC 5545): из CAL приложения; сыгранные — со счётом из GAMES.
    Время неизвестно (в CAL пусто) — событие на весь день."""
    if page is None:
        try:
            with open(PAGE, encoding="utf8") as f:
                page = f.read()
        except OSError:
            page = ""
    row = re.search(r"^const CAL=(\[.*?\]);?\s*$", page, re.M)
    cal = json.loads(row.group(1)) if row else []
    res = {g["d"]: g for g in (page_const(page, "GAMES") or []) if isinstance(g, dict) and g.get("d")}
    ev = []
    for g in cal:
        d, t, opp = g[0], g[1], g[2]
        home = bool(g[3]) if len(g) > 3 else True
        title = f"Салават Юлаев — {opp}" if home else f"{opp} — Салават Юлаев"
        r = res.get(d)
        if r and r.get("gf") is not None and r.get("ga") is not None:
            sc = (r["gf"], r["ga"]) if home else (r["ga"], r["gf"])
            title += f" {sc[0]}:{sc[1]}" + (f" {r['x']}" if r.get("x") else "")
        ev.append({"uid": f"{d}-salavat@zvenya", "title": title, "d": d, "t": t,
                   "desc": "КХЛ" + (", дома" if home else ", в гостях") + ". Прогноз и состав — в «Звеньях Салавата»."})
    return ics_doc("Салават Юлаев — матчи", ev)


def ics_doc(name, events):
    """iCalendar из событий {"uid", "title", "desc", "d" (ГГГГ-ММ-ДД), "t" (ЧЧ:ММ по Москве или ""), "loc"?}.
    Время — в UTC: календарь телефона сам покажет его по часам владельца. Без времени — событие на весь день."""
    esc = lambda t: str(t).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//zvenya-salavat//calendar//RU", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
           f"X-WR-CALNAME:{esc(name)}", "X-WR-TIMEZONE:Europe/Moscow", "REFRESH-INTERVAL;VALUE=DURATION:PT12H"]
    for e in events:
        d, t = e["d"], e.get("t")
        out += ["BEGIN:VEVENT", f"UID:{e['uid']}", f"DTSTAMP:{stamp}", f"SUMMARY:{esc(e['title'])}", f"DESCRIPTION:{esc(e['desc'])}"]
        if e.get("loc"):
            out.append(f"LOCATION:{esc(e['loc'])}")
        if t:
            k = datetime.fromisoformat(f"{d}T{t}:00").replace(tzinfo=MSK).astimezone(timezone.utc)
            out += [f"DTSTART:{k.strftime('%Y%m%dT%H%M%SZ')}", f"DTEND:{(k + timedelta(hours=2, minutes=30)).strftime('%Y%m%dT%H%M%SZ')}"]
        else:
            d0 = datetime.strptime(d, "%Y-%m-%d")
            out += [f"DTSTART;VALUE=DATE:{d0.strftime('%Y%m%d')}", f"DTEND;VALUE=DATE:{(d0 + timedelta(days=1)).strftime('%Y%m%d')}"]
        out.append("END:VEVENT")
    out.append("END:VCALENDAR")

    def fold(line):  # строки длиннее 75 байт переносятся (RFC 5545), не разрывая букву
        parts, cur = [], ""
        for ch in line:
            if len((cur + ch).encode()) > (75 if not parts else 74):
                parts.append(cur)
                cur = ""
            cur += ch
        return "\r\n ".join(parts + [cur])
    return "\r\n".join(fold(x) for x in out) + "\r\n"


def deadline_passed(d):
    g = calendar().get(d)
    return bool(g) and time.time() >= g["deadline"]


# ---------- подпись Телеграма
def check_init(init):
    if not TOKEN or not init:
        return None
    pairs = dict(parse_qsl(init, keep_blank_values=True))
    got = pairs.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    want = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(want, got):
        return None
    try:
        if time.time() - int(pairs.get("auth_date", "0")) > AUTH_MAX_AGE:
            return None
        u = json.loads(pairs.get("user", "{}"))
    except ValueError:
        return None
    if not u.get("id"):
        return None
    name = " ".join(x for x in [u.get("first_name", ""), u.get("last_name", "")] if x).strip() or u.get("username", "")
    return {"id": str(u["id"]), "name": name[:60], "u": str(u.get("username") or "")[:40]}


# ---------- участники и доступ к Pro (закрытая бета): заявка → владелец пускает или отказывает
PRO_LAUNCH = "2026-11-28"  # кто сделал прогноз до этого дня включительно, получает Pro сразу
PRO_AGAIN = 7 * 86400  # после отказа новая заявка — через 7 дней


def touch_user(u):
    """Запоминаем, кто открыл приложение: имя, ник, когда пришёл впервые и когда заходил последний раз."""
    now = int(time.time())
    with LOCK:
        us = load("users")
        r = us.get(u["id"])
        if r is None:
            us[u["id"]] = {"n": u["name"], "u": u.get("u", ""), "f": now, "l": now}
            save("users")
        elif now - r.get("l", 0) > 600 or r.get("n") != u["name"] or r.get("u", "") != u.get("u", ""):
            r.update(n=u["name"], u=u.get("u", ""), l=now)
            save("users")


def pro_state(uid):
    """yes — Pro открыт; wait — заявка ждёт; no — отказ или доступ забран; none — заявки не было."""
    if uid and uid == owner_id():
        return "yes"
    r = load("users").get(uid) or {}
    if r.get("pro") in ("yes", "no", "wait"):
        return r["pro"]
    picks = load("game").get(uid, {}).get("picks", {})
    return "yes" if any(d <= PRO_LAUNCH for d in picks) else "none"


def pro_info(uid):
    st = pro_state(uid)
    r = load("users").get(uid) or {}
    again = r.get("rq", 0) + PRO_AGAIN if st == "no" else 0
    return {"pro": st, "again": again if again > time.time() else 0}


def pro_set(uid, st):
    with LOCK:
        us = load("users")
        us.setdefault(uid, {"n": load("names").get(uid, ""), "u": "", "f": int(time.time()), "l": 0})["pro"] = st
        save("users")


def pro_request(u):
    """Заявка на Pro: владельцу приходит сообщение с кнопками «Пустить» и «Отказать»."""
    info = pro_info(u["id"])
    if info["pro"] in ("yes", "wait") or info["again"]:
        return info
    with LOCK:
        us = load("users")
        us.setdefault(u["id"], {"n": u["name"], "u": u.get("u", ""), "f": int(time.time()), "l": int(time.time())})
        us[u["id"]].update(pro="wait", rq=int(time.time()))
        save("users")
    o = owner_id()
    if o:
        nick = f" @{u['u']}" if u.get("u") else ""
        tg("sendMessage", chat_id=int(o), text=f"🔑 Заявка на Pro: {u['name'] or 'без имени'}{nick} (id {u['id']})",
           reply_markup={"inline_keyboard": [[{"text": "✅ Пустить", "callback_data": f"pro|ok|{u['id']}"},
                                              {"text": "✖️ Отказать", "callback_data": f"pro|no|{u['id']}"}]]})
    return pro_info(u["id"])


def pro_callback(q):
    """Кнопки владельца: пустить, отказать, забрать Pro. Человеку бот пишет ответ."""
    ans = {"method": "answerCallbackQuery", "callback_query_id": q.get("id")}
    if str((q.get("from") or {}).get("id") or "") != owner_id():
        return dict(ans, text="Это может только автор приложения")
    try:
        _, act, uid = (q.get("data") or "").split("|")
    except ValueError:
        return ans
    name = (load("users").get(uid) or {}).get("n") or load("names").get(uid) or uid
    if act == "ok":
        pro_set(uid, "yes")
        tg("sendMessage", chat_id=int(uid), text="🔓 Pro открыт! Открой приложение и нажми «Pro».", reply_markup=kb("Открыть Pro", ""))
        done = f"✅ {name}: Pro открыт"
    elif act == "no":
        pro_set(uid, "no")
        tg("sendMessage", chat_id=int(uid), text="Pro пока в закрытой бете — напишем, когда откроем его для всех. "
           "Повторную заявку можно отправить через 7 дней. Lite и «Моя игра» работают как обычно.")
        done = f"✖️ {name}: отказано"
    elif act == "off":
        pro_set(uid, "no")
        tg("sendMessage", chat_id=int(uid), text="Доступ к Pro закрыт. Lite и «Моя игра» работают как раньше.")
        done = f"🔒 {name}: Pro забран"
    else:
        return ans
    m = q.get("message") or {}
    if m.get("message_id") and act in ("ok", "no"):
        tg("editMessageText", chat_id=m["chat"]["id"], message_id=m["message_id"], text=(m.get("text") or "") + f"\n{done}")
    return dict(ans, text=done)


def users_text():
    """/users: последние 20 участников — имя, ник, когда пришёл, есть ли Pro; кнопки «Забрать Pro»."""
    us, names = load("users"), load("names")
    rows = dict(us)
    for uid, n in names.items():  # кто писал боту, но приложение ещё не открывал
        rows.setdefault(uid, {"n": n, "u": "", "f": 0})
    order = sorted(rows.items(), key=lambda kv: -kv[1].get("f", 0))[:20]
    mark = {"yes": "Pro ✓", "wait": "Pro ⏳ заявка", "no": "—", "none": "—"}
    lines = [f"👥 Участников: {len(rows)} (открывали приложение: {len(us)})", ""]
    btn = []
    for i, (uid, r) in enumerate(order, 1):
        st = pro_state(uid)
        f = datetime.fromtimestamp(r["f"], UFA).strftime("%d.%m") if r.get("f") else "бот"
        nick = f" @{r['u']}" if r.get("u") else ""
        lines.append(f"{i}. {r.get('n') or 'без имени'}{nick} · {f} · {mark[st]}")
        if st == "yes" and uid != owner_id() and len(btn) < 10:
            btn.append([{"text": f"🔒 Забрать Pro: {(r.get('n') or uid)[:24]}", "callback_data": f"pro|off|{uid}"}])
        if st == "wait" and len(btn) < 10:
            btn.append([{"text": f"✅ Пустить: {(r.get('n') or uid)[:24]}", "callback_data": f"pro|ok|{uid}"}])
    return "\n".join(lines), ({"inline_keyboard": btn} if btn else None)


# ---------- проверка содержимого
S = lambda x, n=60: x[:n] if isinstance(x, str) and x else None


def clean_pick(p, d):
    if not isinstance(p, dict) or p.get("w") not in ("S", "O"):
        return None
    # Старые клиенты присылали счёт строками. Не округляем дробные значения до целых шайб.
    if any(isinstance(n, bool) or isinstance(n, float) and not n.is_integer() for n in (p.get("gf"), p.get("ga"))):
        return None
    try:
        gf, ga = int(p.get("gf")), int(p.get("ga"))
    except (TypeError, ValueError, OverflowError):
        return None
    if not (0 <= gf <= 20 and 0 <= ga <= 20) or gf == ga or (p["w"] == "S") != (gf > ga):
        return None
    if p.get("ot") == "y" and abs(gf - ga) != 1:
        return None
    if (p.get("fg") == "S" and gf == 0) or (p.get("fg") == "O" and ga == 0):
        return None
    return {"w": p["w"], "gf": gf, "ga": ga, "f": pad(p.get("f"), 4, 3), "d": pad(p.get("d"), 4, 2),
            "g": S(p.get("g")), "a": S(p.get("a")), "o": calendar().get(d, {}).get("o") or S(p.get("o")),
            # быстрый режим «Моей игры»: кто забьёт первым, будет ли овертайм, броски «Салавата» 30+ (необязательно)
            "fg": p.get("fg") if p.get("fg") in ("S", "O") else None,
            "ot": p.get("ot") if p.get("ot") in ("y", "n") else None,
            "sh": p.get("sh") if p.get("sh") in ("hi", "lo") else None,
            # виртуальный матч полного режима (Lite): счёт розыгрыша, шанс победы состава по модели, события
            "sim": clean_sim(p.get("sim")),
            "ts": int(time.time() * 1000)}


def clean_sim(s):
    if not isinstance(s, dict):
        return None
    try:
        gf, ga, pw = int(s.get("gf")), int(s.get("ga")), float(s.get("p"))
    except (TypeError, ValueError):
        return None
    if not (0 <= gf <= 20 and 0 <= ga <= 20 and gf != ga and 0 < pw < 1):
        return None
    ev = []
    for e in (s.get("ev") if isinstance(s.get("ev"), list) else [])[:16]:
        if not isinstance(e, list) or len(e) < 3:
            continue
        try:
            t = round(float(e[0]), 1)
        except (TypeError, ValueError):
            continue
        ev.append([t, 1 if e[1] else 0, S(e[2]) or "", 1 if len(e) > 3 and e[3] else 0, 1 if len(e) > 4 and e[4] else 0])
    return {"gf": gf, "ga": ga, "x": s.get("x") if s.get("x") in ("ОТ", "Б") else "", "p": round(pw, 3), "ev": ev}


def pad(v, k, w):
    r = lineup(v, k, w)
    return r + [[None] * w for _ in range(k - len(r))]


def lineup(v, k, w):
    v = v if isinstance(v, list) else []
    out = []
    for i in range(min(len(v), k)):
        r = v[i] if isinstance(v[i], list) else []
        out.append([S(r[j]) if j < len(r) else None for j in range(w)])
    return out


# ---------- бот: приветствие, команды, напоминания
def site_host():
    try:
        with open("/etc/caddy/zvenya.caddy", encoding="utf8") as f:
            return f.read().split()[0]
    except (OSError, IndexError):
        return os.environ.get("ZV_HOST", "")


HOST = site_host()
APP = "https://" + HOST if HOST else ""
HOOK_SECRET = hmac.new(TOKEN.encode(), b"zvenya-webhook", hashlib.sha256).hexdigest()[:48] if TOKEN else ""
WELCOME = ("<b>🏒 Звенья Салавата</b>\n\n"
           "<b>Заходи в игру, выставляй свой состав и своего топового игрока!</b>\n"
           "🎯 Угадывай счёт матча\n"
           "🏆 Получай очки и соревнуйся с другими болельщиками\n\n"
           "🔔 В день матча напомню о прогнозе — /remind\n"
           "⚡ Во время матча пришлю голы, периоды и итог (выключить — /goals)\n"
           "👥 Добавь меня в чат болельщиков — буду вести матч и там")
DESCRIPTION = ("🏒 Звенья Салавата — игра для болельщиков «Салавата Юлаева»\n\n"
               "▶️ Заходи в игру\n"
               "🧩 Выставляй свой состав на матч\n"
               "⭐ Выбирай своего топового игрока\n"
               "🎯 Угадывай счёт\n"
               "🏆 Получай очки и соревнуйся с другими болельщиками\n\n"
               "Жми «Запустить» 👇")
SHORT_DESCRIPTION = "🏒 Собирай состав, выбирай топового игрока, получай очки и соревнуйся с болельщиками «Салавата»!"


def kb(text="Открыть Звенья", frag="", style="success"):
    """Кнопка приложения; style: success — зелёная, primary — синяя, danger — красная."""
    b = {"text": text, "web_app": {"url": APP + "/" + frag}}
    if style:
        b["style"] = style
    return {"inline_keyboard": [[b]]}


class SendSlots:
    """Общий темп Telegram. В очередях только метки ожидающих потоков, без сообщений."""
    OTHER, LIVE, EVENT = range(3)

    def __init__(self):
        self.ready = threading.Condition()
        self.events = deque()
        self.live = deque()
        self.other = deque()
        self.streak = 0
        self.event_streak = 0
        self.ticket = 0
        self.next_at = 0.0

    def _next(self):
        # В начале конкуренции голы и удаления получают до 8 слотов вне очереди.
        # Потом игровые сообщения обслуживаются по порядку ожидания, пока
        # не опустеет одна из очередей. Фон по-прежнему получает каждый 25-й слот.
        if self.other and self.streak >= 24:
            return self.other
        if self.events and (not self.live or self.event_streak < 8 or self.events[0] < self.live[0]):
            return self.events
        return self.live or self.other

    def acquire(self, urgent=OTHER):
        queue = (self.other, self.live, self.events)[urgent]
        with self.ready:
            self.ticket += 1
            ticket = self.ticket
            queue.append(ticket)
            try:
                while True:
                    if self._next()[0] != ticket:
                        self.ready.wait()
                        continue
                    now = time.monotonic()
                    if now >= self.next_at:
                        self.next_at = now + 0.04
                        self.streak = self.streak + 1 if urgent and self.other else 0
                        if queue is self.events and self.live:
                            self.event_streak += 1
                        return
                    # Гол может прийти до следующего разрешённого запроса.
                    self.ready.wait(self.next_at - now)
            finally:
                queue.remove(ticket)
                if not self.live or (queue is self.live and not self.events):
                    self.event_streak = 0
                self.ready.notify_all()


send_slot = SendSlots().acquire


def _tg_payload(params):
    """Фото загружается вместе с запросом Telegram. Остальным методам оставляем JSON."""
    params = col.payload(params)
    if not isinstance(params.get("photo"), bytes):
        return json.dumps(params, ensure_ascii=False).encode(), "application/json"
    boundary = "lineup-" + os.urandom(16).hex()
    parts = []
    for field, value in params.items():
        header = f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"'
        if field == "photo":
            parts.extend([(header + '; filename="lineup.png"\r\nContent-Type: image/png\r\n\r\n').encode(), value])
        else:
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            parts.append((header + "\r\n\r\n" + text).encode())
        parts.append(b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), "multipart/form-data; boundary=" + boundary


def tg(method, *, _urgent=SendSlots.OTHER, **params):
    if not TOKEN:
        return None
    payload, content_type = _tg_payload(params)
    # urllib запрашивает тело после установки HTTPS-соединения и отправки заголовков.
    # До первого чтения тела Telegram точно не получил текст. После него повтор опасен.
    def body():
        nonlocal started
        started = True
        yield payload

    for attempt in range(3):
        started = False
        req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{method}", data=body(),
                                     headers={"Content-Type": content_type, "Content-Length": str(len(payload))})
        if method in ("sendMessage", "sendPhoto", "sendVideo", "editMessageMedia", "editMessageCaption", "editMessageText"):
            send_slot(_urgent)
        try:
            try:
                response = urllib.request.urlopen(req, timeout=20)
            except urllib.error.HTTPError as e:
                response = e  # Telegram возвращает JSON и при отказе
            with response:
                try:
                    result = json.loads(response.read())
                except ValueError:
                    if isinstance(response, urllib.error.HTTPError):
                        return {"ok": False, "error_code": response.code}
                    raise
            if not isinstance(result, dict):
                raise ValueError("unexpected response")
        except Exception as e:
            # При таймауте Telegram уже мог принять сообщение. Не дублируем его.
            reason = getattr(e, "reason", e)
            if attempt < 2 and not started and isinstance(reason, (socket.gaierror, ConnectionRefusedError, ConnectionResetError)):
                time.sleep(0.5 * (attempt + 1))
                continue
            cause = type(reason).__name__
            print("telegram:", method, cause, file=sys.stderr)
            return {"ok": False, "description": "нет подтверждения Telegram: " + cause}
        if not attempt and result.get("error_code") == 429:
            params429 = result.get("parameters")
            wait = params429.get("retry_after") if isinstance(params429, dict) else None
            if isinstance(wait, int) and 1 <= wait <= 10:
                time.sleep(wait)
                continue
        return result


def set_sub(uid, on):
    with LOCK:
        subs = load("subs")
        if bool(subs.get(uid, {}).get("on")) != on or subs.get(uid, {}).get("remind_only"):
            sb = subs.setdefault(uid, {})
            sb.pop("remind_only", None)
            sb.update(on=on, ts=int(time.time()))
            save("subs")


# В публичном статусе только результаты проверки запуска, без адресов и идентификаторов.
BOT_SETUP = {}


def bot_setup():
    if not (TOKEN and APP):
        print("бот не настроен: нет токена или адреса сайта", file=sys.stderr)
        return
    r = tg("setWebhook", url=APP + "/api/tg/hook", secret_token=HOOK_SECRET,
           allowed_updates=["message", "my_chat_member", "callback_query"])
    print("webhook:", (r or {}).get("ok"), (r or {}).get("description", ""), flush=True)
    # /goals, /toros, /tolpar работают как раньше, но в меню их нет: всё то же — в /settings
    commands = [
        {"command": "start", "description": "Открыть приложение"},
        {"command": "settings", "description": "Уведомления: что присылать по каждой команде"},
        {"command": "check", "description": "Проверить подписку и доставку"},
        {"command": "table", "description": "Рейтинг прогнозистов"},
        {"command": "calendar", "description": "Матчи «Салавата» в календарь телефона"},
        {"command": "remind", "description": "Напоминания о прогнозах: включить или выключить"},
    ]
    menu = {"type": "web_app", "text": "Играть", "web_app": {"url": APP + "/"}}
    tg("setMyCommands", commands=commands)
    tg("setChatMenuButton", menu_button=menu)
    # Сверяем фактическое состояние через Bot API, не отправляя тестовых сообщений.
    hook = tg("getWebhookInfo") or {}
    registered = tg("getMyCommands") or {}
    button = tg("getChatMenuButton") or {}
    BOT_SETUP.update(webhook=bool(hook.get("ok") and (hook.get("result") or {}).get("url") == APP + "/api/tg/hook"),
                     commands=bool(registered.get("ok") and registered.get("result") == commands),
                     menu=bool(button.get("ok") and button.get("result") == menu), checked=int(time.time()))
    tg("setMyShortDescription", short_description=SHORT_DESCRIPTION)
    tg("setMyDescription", description=DESCRIPTION)


# ---------- чаты болельщиков: бот, добавленный в группу, ведёт матч и там
def kb_url(text="🏒 Играть", param="game"):
    """В группах кнопка-приложение запрещена Телеграмом, поэтому обычная ссылка на бота."""
    n = bot_name()
    if not n:
        return None
    return {"inline_keyboard": [[{"text": text, "url": f"https://t.me/{n}?startapp={param}", "style": "success"}]]}


def send_error(r):
    return str((r or {}).get("description") or (r or {}).get("error_code") or "нет ответа Telegram")


def _notify(cid, text, silent, video, extra):
    """Отказ в ролике не должен скрыть счёт. После таймаута повтор опасен."""
    if "_card" in extra:
        extra = dict(extra)
        card = extra.pop("_card")
        if card:
            r = tg("sendPhoto", chat_id=cid, photo=card["photo"], caption=card["caption"],
                   disable_notification=silent, **extra)
            if (r or {}).get("ok"):
                photos = (r.get("result") or {}).get("photo")
                if photos and photos[-1].get("file_id"):
                    with LOCK:
                        card["photo"] = photos[-1]["file_id"]
                return r
            # Только явный отказ в фото позволяет отправить текст. Таймаут неоднозначен.
            if card.get("photo_only") or (r or {}).get("error_code") != 400:
                return r
    if video and video["file"] and len(text) <= 1024:
        r = tg("sendVideo", chat_id=cid, video=video["file"], caption=text,
               supports_streaming=True, disable_notification=silent, **extra)
        if (r or {}).get("ok"):
            with LOCK:
                video["sent"].add(cid)
            return r
        if (r or {}).get("error_code") not in (400, 403):
            # Текст ошибки Telegram может содержать file_id. В публичный журнал его не пишем.
            return {"ok": False, "description": "Видео без подтверждения Telegram"}
    return tg("sendMessage", chat_id=cid, text=text, disable_notification=silent, **extra)


def delivery_begin(key, targets):
    """Короткий журнал отправки. Закрытые задания не хранят список адресатов."""
    if not key:
        return None
    with LOCK:
        runs = load("delivery_runs")
        if key in runs:
            return runs[key]
        now = int(time.time())
        for name in [k for k, r in runs.items() if now - r["at"] > 7 * 86400]:
            del runs[name]
        runs[key] = dict(at=now, targets=list(targets), attempts={})
        group_delivery.snapshot(_THIS, runs[key])
        save("delivery_runs")
        return runs[key]


def delivery_end(job, news=False):
    if job is not None:
        with LOCK:
            if news:
                # Сводка из квитанций по уникальным чатам до удаления адресатов.
                attempts = job["attempts"]
                job["summary"] = dict(targets=len(job["targets"]), attempted=len(attempts),
                                      confirmed=sum(bool(v[0]) for v in attempts.values()))
            job.pop("attempts", None)
            job.pop("targets", None)
            job.pop("group_access", None)
            job["done"] = True
            save("delivery_runs")


def deliver_once(job, cid, text, silent, video, extra):
    if job is None:
        return _notify(cid, text, silent, video, extra)
    uid = str(cid)
    with LOCK:
        sent = job["attempts"]
        if uid in sent:
            mid, tag, error = sent[uid]
            if tag and video and tag == _video_tag(video["file"]):
                video["sent"].add(cid)
            return {"result": {"message_id": mid}} if mid else {"description": error}
        # Обрыв до ответа Telegram неоднозначен. Этому чату второй пуш не отправляем.
        sent[uid] = [None, "", "Нет подтверждения после перезапуска"]
        save("delivery_runs")
    r = _notify(cid, text, silent, video, extra) or {}
    mid = (r.get("result") or {}).get("message_id")
    with LOCK:
        tag = _video_tag(video["file"]) if video and cid in video["sent"] else ""
        sent[uid] = [mid, tag, "" if mid else send_error(r)[:96]]
        save("delivery_runs")
    return r


@RELEASE.work
def group_push(text, silent=False, log=True, video=None, job=None, delivery_key=None, **extra):
    """Сообщение во все чаты болельщиков; возвращает [(чат, номер сообщения)] — по ним потом дописываем передачи."""
    out, n, errors, receipts = [], 0, [], {}
    if delivery_key:
        with LOCK:
            job = delivery_begin(delivery_key, [cid for cid, gr in load("groups").items() if gr.get("on")])
            if job.get("done"):
                return []
    with LOCK:
        candidates = list(load("groups"))
    for cid in candidates:
        with LOCK:
            gr = load("groups").get(cid, {})
            if not group_delivery.eligible(cid, gr, job) or (job is not None and cid not in job["targets"]):
                continue
            before = gr.get("event")
        n += 1
        r = deliver_once(job, int(cid), text, silent, video, extra)
        if r and r.get("error_code") == 403:
            group_delivery.forbidden(_THIS, cid, before)
        mid = ((r or {}).get("result") or {}).get("message_id")
        receipts[cid] = "" if mid else send_error(r)[:96]
        if mid:
            out.append([int(cid), mid])
        else:
            errors.append(send_error(r))
        time.sleep(0.05)
    if log and n:
        try:
            record_delivery("[чаты] " + text, "groups", None, receipts)
            botlog_add("[чаты болельщиков] " + text, len(out), n - len(out), sorted(set(errors))[:3])
        except Exception as e:
            print("журнал рассылок:", e, file=sys.stderr)
    if delivery_key:
        delivery_end(job)
    return out


def ranking_names():
    with LOCK:
        names = load("names").copy()
        uid = configured_owner()
        alias = load("control").get("ranking_alias", {})
        if uid and alias.get("uid") == uid and alias.get("value"):
            names[uid] = alias["value"]
        return names


def season_table(limit=10):
    """Рейтинг сезона по подсчитанным матчам: [(имя, очки, матчей)]."""
    by = uid_by_pid()
    names = ranking_names()
    tot = {}
    for d, m in results().items():
        for p, x in m.get("s", {}).items():
            t = tot.setdefault(p, [0, 0])
            t[0] += x["tot"]
            t[1] += 1
    rows = sorted(tot.items(), key=lambda kv: -kv[1][0])[:limit]
    return [(names.get(by.get(p, ""), "") or "Болельщик", v[0], v[1]) for p, v in rows]


def table_text():
    rows = season_table()
    if not rows:
        return "🏆 Рейтинг прогнозистов пока пуст: очки появятся после первого подсчитанного матча.\nСделай прогноз на ближайший матч 👇"
    medals = {0: "🥇", 1: "🥈", 2: "🥉"}
    return "🏆 Рейтинг прогнозистов сезона\n" + "\n".join(
        f"{medals.get(i, str(i + 1) + '.')} {n} — {pts} {ru_pts(pts)} ({gp} м.)" for i, (n, pts, gp) in enumerate(rows))


def configured_owner():
    owner = str(os.environ.get("ZV_OWNER_ID") or load("owner").get("id") or "").strip()
    return owner if re.fullmatch(r"[1-9][0-9]{0,15}", owner) else ""


def owner_id():
    # Никаких прав по порядку регистрации, имени, роли Pro или модерации.
    return configured_owner() or None


def admin_text():
    names, subs, game = load("names"), load("subs"), load("game")
    on = sum(1 for v in subs.values() if remind_enabled(v))
    live = sum(1 for v in subs.values() if v.get("on") and v.get("goals", True))
    groups = load("groups")
    per = {}
    for uid, v in game.items():
        for d in v.get("picks", {}):
            per[d] = per.get(d, 0) + 1
    last = sorted(per.items())[-6:]
    cal = calendar()
    now = time.time()
    nxt = min((g for g in cal.items() if g[1]["kickoff"] > now), key=lambda g: g[1]["kickoff"], default=None)
    lines = ["📊 Панель владельца",
             f"Открыли бота: {len(names)}",
             f"Получают напоминания: {on}",
             f"Матч онлайн включён: {live}",
             f"Чаты болельщиков: {sum(1 for g in groups.values() if g.get('on'))}",
             f"Лиги: {len(load('leagues'))}",
             f"Сделали хотя бы один прогноз: {sum(1 for v in game.values() if v.get('picks'))}",
             "", "Прогнозов по матчам:"]
    lines += [f"• {d[8:10]}.{d[5:7]} {cal.get(d, {}).get('o', '')}: {n}" for d, n in last] or ["• пока нет"]
    mv = load("mvp")
    if mv:
        d = max(mv)
        lines += ["", f"Голосов за лучшего игрока {d[8:10]}.{d[5:7]}: {len(mv[d].get('v', {}))}"]
    if nxt:
        k = datetime.fromtimestamp(nxt[1]["kickoff"], UFA).strftime("%d.%m в %H:%M")
        lines += ["", f"Следующий матч: {nxt[1]['o']}, {k} по Уфе; прогнозов уже {per.get(nxt[0], 0)}"]
    try:
        age = int((now - os.path.getmtime(PAGE)) / 3600)
        lines.append(f"Данные приложения обновлены {age} ч назад")
    except OSError:
        pass
    return "\n".join(lines)


# ---------- лучший игрок матча: голосование кнопками после финальной сирены
def mvp_markup(d, cands):
    return {"inline_keyboard": [[{"text": c, "callback_data": f"mvp|{d}|{i}"}] for i, c in enumerate(cands)]}


def mvp_tally(d):
    mv = load("mvp").get(d)
    if not mv:
        return None
    cnt = [0] * len(mv["c"])
    for i in mv.get("v", {}).values():
        if 0 <= i < len(cnt):
            cnt[i] += 1
    order = sorted(range(len(cnt)), key=lambda i: -cnt[i])
    return {"d": d, "o": mv.get("o", ""), "total": sum(cnt), "open": time.time() - mv.get("ts", 0) < 20 * 3600,
            "c": [{"name": mv["c"][i], "n": cnt[i]} for i in order]}


def mvp_vote(q):
    """Нажатие кнопки голосования → ответ-всплывашка."""
    ans = {"method": "answerCallbackQuery", "callback_query_id": q.get("id")}
    try:
        _, d, i = (q.get("data") or "").split("|")
        i = int(i)
    except ValueError:
        return ans
    uid = str((q.get("from") or {}).get("id") or "")
    with LOCK:
        mv = load("mvp").get(d)
        if not mv or not uid or not 0 <= i < len(mv["c"]):
            return dict(ans, text="Голосование не найдено")
        if time.time() - mv.get("ts", 0) > 20 * 3600:
            return dict(ans, text="Голосование уже закрыто")
        mv.setdefault("v", {})[uid] = i
        save("mvp")
    t = mvp_tally(d)
    lead = t["c"][0]
    return dict(ans, text=f"Голос принят: {mv['c'][i]}.\nЛидирует {lead['name']} — {lead['n']} из {t['total']}")


def mgr_points(pk, us, them):
    """Очки генменеджера по счёту — те же правила, что в приложении: победитель 100, точный счёт 50, иначе разница 20."""
    win = "S" if us > them else "O"
    pts, why = 0, []
    try:
        gf, ga = int(pk.get("gf")), int(pk.get("ga"))
    except (TypeError, ValueError):
        return 0, []
    if pk.get("w") == win:
        pts += 100
        why.append("победитель +100")
    if gf == us and ga == them:
        pts += 50
        why.append("точный счёт +50")
    elif pk.get("w") == win and gf - ga == us - them:
        pts += 20
        why.append("разница +20")
    return pts, why


def final_whistle(d, g, us, them, suffix, scorers, glist="", periods=(), events=()):
    """Матч окончен: итог всем (со списком шайб — кто забил и кто отдал), предварительные очки участникам,
    голосование за лучшего игрока."""
    line = score_line(g, us, them) + (f" ({suffix})" if suffix else "")
    if suffix == "Б":
        try:
            so = so_winner(d, g, [], us > them)
            if so:
                line += f"\n🎯 Победный буллит: {so['who']}"
        except Exception as e:
            print("победный буллит:", e, file=sys.stderr)
    mood = "Победа «Салавата»! 🎉" if us > them else "Поражение. Играем дальше."
    names = ranking_names()
    scored = []
    for uid, v in load("game").items():
        pk = v.get("picks", {}).get(d)
        if pk:
            pts, why = mgr_points(pk, us, them)
            scored.append((uid, pk, pts, why))
    scored.sort(key=lambda r: -r[2])
    top = "\n".join(f"{'🥇🥈🥉'[i]} {names.get(u, '') or 'Болельщик'} — {p} {ru_pts(p)}" for i, (u, _, p, _) in enumerate(scored[:3]) if p > 0)
    text = f"🏁 Матч окончен!\n{line}\n{mood}" + (f"\n\n{glist}" if glist else "")
    card = col.Card("🏁", "Победа «Салавата»!" if us > them else mood).score(*sal_board(g, us, them))
    if suffix:
        card.line("По буллитам" if suffix == "Б" else "В овертайме" if suffix == "ОТ" else suffix)
    played = events
    if suffix == "Б":
        if events and events[-1][1] == 3900 and len(events) == us + them:
            played = events[:-1]
        if "\n" in line:
            card.line(line.split("\n", 1)[1])
        elif len(played) < len(events) and events[-1][3]:
            card.line("🎯 Победный буллит — " + events[-1][3])
    card.periods(periods).goals(played)
    if glist and not events:
        card.blank().line(glist)
    text = card.build(text)
    push(text, groups=False, kind="final", delivery_key=f"sal|{d}|final")
    group_push(col.note(text, f"\n\nЛучшие прогнозы на счёт:\n{top}" if top else ""),
               delivery_key=f"groups|{d}|final", _urgent=SendSlots.LIVE, reply_markup=kb_url("🏆 Рейтинг и прогнозы"))
    job = delivery_begin(f"sal|{d}|forecast", [uid for uid, *_ in scored if load("subs").get(uid, {}).get("on") is not False])
    allowed = set(job.get("targets", []))
    receipts = {}
    for rank, (uid, pk, pts, why) in enumerate(scored, 1):
        if uid not in allowed or load("subs").get(uid, {}).get("on") is False:
            continue  # прогноз участвует в рейтинге, но после /stop писать нельзя
        mine = f"{pk.get('gf')}:{pk.get('ga')}" if g.get("home") else f"{pk.get('ga')}:{pk.get('gf')}"
        msg = (f"🎯 Твой прогноз {mine}: генменеджер — {pts} {ru_pts(pts)}"
               + (f" ({', '.join(why)})" if why else "") + f".\nПо счёту ты {rank}-й из {len(scored)}.\n"
               "Очки тренера и агента придут утром, когда появится протокол матча.")
        exact = mine == (f"{us}:{them}" if g.get("home") else f"{them}:{us}")
        title = "Ты угадал точный счёт!" if exact else "Ты угадал победителя!" if pts else "Итог прогноза"
        card = col.Card("🎯", title).score(*sal_board(g, us, them))
        if suffix:
            card.line("По буллитам" if suffix == "Б" else "В овертайме")
        if not exact:
            card.line(f"Твой прогноз  {mine}", bold=mine)
        card.blank().line(f"Генменеджер · {pts} {ru_pts(pts)}", bold=True)
        for reason in why:
            label, bonus = reason.rsplit(" ", 1)
            card.row(bonus, label.capitalize())
        place = f"{rank}-е место из {len(scored)}"
        card.blank().line(f"{place} по счёту", bold=place)
        card.blank().line("Очки тренера и агента придут утром после публикации протокола.")
        msg = card.build(msg)
        r = deliver_once(job, int(uid), msg, False, None, dict(reply_markup=kb("Моя игра", "#game")))
        receipts[uid] = "" if ((r or {}).get("result") or {}).get("message_id") else send_error(r)[:96]
        if r and r.get("error_code") == 403:
            set_sub(uid, False)
        time.sleep(0.05)
    record_delivery("Предварительные очки · " + line, "sal", "forecast", receipts)
    delivery_end(job)
    cands = list(dict.fromkeys(scorers))[:6] + ["🧤 Вратарь «Салавата»"]
    with LOCK:
        cands = load("mvp").setdefault(d, {"c": cands, "v": {}, "ts": int(time.time()), "o": g["o"]})["c"]
        save("mvp")
    push("⭐ Кто лучший игрок «Салавата» в этом матче? Голосуй — итог покажу в приложении.",
         silent=True, kind="final", delivery_key=f"sal|{d}|mvp", reply_markup=mvp_markup(d, cands))


def bot_update(u):
    """Ответ на сообщение боту — сразу в ответе вебхука, без лишних запросов."""
    if u.get("callback_query"):
        if str(u["callback_query"].get("data") or "").startswith("clips|"):
            return goal_auto.callback(_THIS, u["callback_query"])
        if str(u["callback_query"].get("data") or "").startswith("pro|"):
            return pro_callback(u["callback_query"])
        if str(u["callback_query"].get("data") or "").startswith("nt|"):
            return notify_callback(u["callback_query"])
        if str(u["callback_query"].get("data") or "").startswith("ch|"):
            return chat_callback(u["callback_query"])
        return mvp_vote(u["callback_query"])
    cm = u.get("my_chat_member")
    if cm and cm.get("chat", {}).get("type") == "private":
        st = cm.get("new_chat_member", {}).get("status")
        set_sub(str(cm["chat"]["id"]), st == "member")
        return None
    if cm and cm.get("chat", {}).get("type") in ("group", "supergroup"):
        if group_delivery.membership(_THIS, cm, u.get("update_id")):
            return {"method": "sendMessage", "chat_id": cm["chat"]["id"],
                    "text": ("🏒 Привет, болельщики! Я «Звенья Салавата».\n"
                             "Буду вести здесь матчи «Салавата»: начало, голы, периоды, итог и лучшие прогнозы.\n"
                             "Рейтинг прогнозистов — /table. Свой прогноз делай в приложении 👇"),
                    "reply_markup": kb_url()}
        return None
    m = u.get("message") or {}
    chat = m.get("chat") or {}
    if chat.get("type") in ("group", "supergroup"):
        text = (m.get("text") or "").strip()
        cmd = text.split()[0].split("@")[0].lower() if text else ""
        cid = str(chat["id"])
        if cmd and cid not in load("groups"):
            with LOCK:
                load("groups")[cid] = {"on": True, "title": (chat.get("title") or "")[:80], "ts": int(time.time())}
                save("groups")
        if cmd in ("/table", "/top"):
            return {"method": "sendMessage", "chat_id": chat["id"], "text": table_text(), "reply_markup": kb_url()}
        if cmd == "/start":
            return {"method": "sendMessage", "chat_id": chat["id"],
                    "text": "🏒 Я веду здесь матчи «Салавата» и считаю прогнозы. Рейтинг — /table.", "reply_markup": kb_url()}
        return None
    if chat.get("type") != "private":
        return None
    menu = goal_auto.menu(_THIS, m)
    if menu:
        return menu
    if goal_media.bot_message(_THIS, m):
        return None
    uid = str(chat["id"])
    fr = m.get("from") or {}
    name = " ".join(x for x in [fr.get("first_name", ""), fr.get("last_name", "")] if x).strip()
    if name:
        with LOCK:
            names = load("names")
            if names.get(uid) != name[:60]:
                names[uid] = name[:60]
                save("names")
    text = (m.get("text") or "").strip()
    cmd = text.split()[0].split("@")[0].lower() if text else ""
    if cmd == "/start":
        set_sub(uid, True)
        return {"method": "sendMessage", "chat_id": chat["id"], "text": WELCOME, "parse_mode": "HTML", "reply_markup": kb("🏒 ИГРАТЬ")}
    if cmd == "/check":
        text, mk = check_message(uid)
        return {"method": "sendMessage", "chat_id": chat["id"], "text": text, "reply_markup": mk}
    if cmd in ("/admin", "/delivery", "/users") and not (
            uid == str(fr.get("id")) == configured_owner() and not fr.get("is_bot")):
        return {"method": "sendMessage", "chat_id": chat["id"], "text": "Эта команда доступна только владельцу бота."}
    if cmd == "/delivery":
        return {"method": "sendMessage", "chat_id": chat["id"], "text": delivery_report(), "protect_content": True}
    if cmd == "/admin":
        ans = {"method": "sendMessage", "chat_id": chat["id"], "protect_content": True}
        markup = owner_center.button(_THIS, uid)
        if markup:
            ans["reply_markup"] = markup
        try:
            ans["text"] = (admin_text() + server_panel())[:3800] + "\n\n/goal — как приложить видео к голу"
        except Exception as exc:
            print("обзор владельца:", type(exc).__name__, file=sys.stderr)
            ans["text"] = "Центр управления"
        if markup:
            ans["text"] += "\n\nКнопка действует 30 минут. Для нового входа отправьте /admin."
        return ans
    if cmd == "/users":
        text, mk = users_text()
        ans = {"method": "sendMessage", "chat_id": chat["id"], "text": text}
        return dict(ans, reply_markup=mk) if mk else ans
    if cmd in ("/table", "/top"):
        return {"method": "sendMessage", "chat_id": chat["id"], "text": table_text(), "reply_markup": kb("Моя игра", "#game")}
    if cmd == "/goals":
        on = not load("subs").get(uid, {}).get("goals", True)
        set_goals(uid, on)
        msg = "⚡ Матч онлайн включён: напишу о начале матча, каждого периода и овертайма и о каждом изменении счёта." if on else \
            "Матч онлайн выключен: во время матчей писать не буду. Включить снова — /goals."
        sb = load("subs").get(uid, {})
        if on and "events_sal" in sb:
            msg = "⚡ Матч онлайн включён. Восстановил выбранные события."
        if any("m_" + k in sb for k in CHAT_FARM):  # команды уже настроены в /settings — /goals их не трогает
            msg = msg.replace("Матч онлайн", "Матч онлайн «Салавата»", 1).replace("во время матчей писать не буду", "про матчи «Салавата» писать не буду")
            msg += "\nДругие команды — как выбрано в /settings."
        else:
            msg += "\nНастроить по командам («Торос», «Толпар») — /settings."
        return {"method": "sendMessage", "chat_id": chat["id"], "text": msg}
    if cmd in ("/calendar", "/ics"):
        url = APP + "/api/public/calendar.ics"
        return {"method": "sendMessage", "chat_id": chat["id"],
                "text": "📅 Все матчи сезона — файлом для календаря телефона: откройте ссылку и нажмите «Добавить» (iPhone) "
                        "или откройте файл календарём (Android).\nВремя календарь покажет ваше местное. "
                        "Перенесли матч — откройте ссылку ещё раз.",
                "reply_markup": {"inline_keyboard": [[{"text": "📅 «Салават» — в календарь", "url": url}],
                                                     [{"text": "📅 «Торос»", "url": url + "?t=toros"}, {"text": "📅 «Толпар»", "url": url + "?t=tolpar"}]]}}
    if cmd in ("/settings", "/notify", "/nat"):  # старая команда открывает только действующие настройки
        text, mk = notify_menu(uid)
        return {"method": "sendMessage", "chat_id": chat["id"], "text": text, "reply_markup": mk}
    tk = {"/toros": "toros", "/tolpar": "tolpar"}.get(cmd)
    if tk:
        on = team_mode(load("subs").get(uid, {}), tk) == "off"
        set_team_mode(uid, tk, "all" if on else "off")
        t = TEAMS[tk]
        msg = (f"⚡ Буду присылать матчи {t['gen']}: начало, голы и итог. Выключить — {t['cmd']}." if on else
               f"Матчи {t['gen']} присылать не буду. Включить снова — {t['cmd']}.") + "\nТолько итог или другие команды — /settings."
        return {"method": "sendMessage", "chat_id": chat["id"], "text": msg}
    if cmd in ("/remind", "/stop"):
        if cmd == "/stop":
            set_sub(uid, False)
            msg = "🔕 Все рассылки выключены. Возобновить — /start."
        else:
            on = not remind_enabled(load("subs").get(uid, {}))
            set_remind(uid, on)
            msg = ("🔔 Напоминания о прогнозе включены. Выключить — /remind." if on else
                   "🔕 Напоминания о прогнозе выключены. Включить снова — /remind.\nВсе рассылки выключает /stop.")
        return {"method": "sendMessage", "chat_id": chat["id"], "text": msg}
    return {"method": "sendMessage", "chat_id": chat["id"],
            "text": "Я открываю «Звенья Салавата» — жми кнопку 👇\nНапоминания о прогнозах: /remind", "reply_markup": kb()}


def match_line(g):
    return f"Салават Юлаев — {g['o']}" if g.get("home") else f"{g['o']} — Салават Юлаев"


def remind_enabled(sb):
    return bool((sb.get("on") or sb.get("remind_only")) and sb.get("remind", True))


def set_remind(uid, enabled):
    with LOCK:
        sb = load("subs").setdefault(uid, {})
        sb["remind"] = enabled
        if enabled and not sb.get("on"):
            sb.update(remind_only=True, ts=int(time.time()))
        else:
            sb.pop("remind_only", None)
        save("subs")


def remind_targets(subs, picks, d, owner):
    """Кому слать напоминания на матч d: подписанным без прогноза; владельцу — всегда (с пометкой, что прогноз уже есть)."""
    out = []
    for uid, sb in subs.items():
        if not remind_enabled(sb):
            continue
        has = d in picks.get(uid, {}).get("picks", {})
        if has and str(uid) != str(owner):
            continue
        out.append((uid, has))
    return out


REMINDER_LOCK = threading.Lock()


@RELEASE.work
def reminder_tick(now):
    """Отмечаем каждую попытку до сетевого вызова. При рестарте продолжаем с нетронутых адресатов."""
    d = datetime.fromtimestamp(now, UFA).date().isoformat()
    g = calendar().get(d)
    if not (g and not g.get("unknown_time") and TOKEN and APP and owner_center.features(_THIS)["vote"]):
        return False
    left = g["deadline"] - now
    kind = "last" if 0 < left <= 45 * 60 else "day" if 55 * 60 <= left <= 4 * 3600 else None
    if not kind:
        return False
    key = d + kind
    start = time.monotonic()
    with REMINDER_LOCK:
        with LOCK:
            if load("sent").get(key):
                return False
            jobs = load("reminder_jobs")
            if key not in jobs:
                users = [uid for uid, _ in remind_targets(load("subs"), load("game"), d, owner_id())]
                groups = [cid for cid, gr in load("groups").items() if gr.get("on")] if kind == "day" else []
                jobs.clear()
                jobs[key] = {"targets": users + groups, "receipts": {}}
                group_delivery.snapshot(_THIS, jobs[key])
                save("reminder_jobs")
            job = jobs[key]
        k = datetime.fromtimestamp(g["kickoff"], UFA).strftime("%H:%M")
        dl = datetime.fromtimestamp(g["deadline"], UFA).strftime("%H:%M")
        if kind == "day":
            text = f"🏒 Сегодня {match_line(g)}, начало в {k} по Уфе.\nПрогноз принимается до {dl}. Собери состав и угадай счёт!"
            card = col.Card("🏒", "Сегодня играем дома" if g.get("home") else "Сегодня играем в гостях")
        else:
            text = f"⏰ Скоро закроется приём прогнозов на {match_line(g)} (до {dl} по Уфе). Успевай!"
            card = col.Card("⏰", "Скоро закроется приём прогнозов")
        card.teams(*sal_board(g, 0, 0)[:2]).blank().line("Время по Уфе", bold=True)
        card.row(dl, "Конец приёма прогнозов").row(k, "Начало матча")
        reminder = card.build(text, "Собери состав и угадай счёт!" if kind == "day" else "Успевай!")
        accepted = "✅ Твой прогноз уже принят."
        confirmed = card.build(text + "\n\n" + accepted, accepted)
        receipts = job["receipts"]
        for uid in job["targets"]:
            if uid in receipts:
                continue
            if time.monotonic() - start >= left:
                break
            if not owner_center.features(_THIS)["vote"]:
                return False
            group = int(uid) < 0
            with LOCK:
                has = False
                if group:
                    gr = load("groups").get(uid, {})
                    if not group_delivery.eligible(uid, gr, job):
                        continue
                    before = gr.get("event")
                else:
                    targets = remind_targets({uid: load("subs").get(uid, {})}, load("game"), d, owner_id())
                    if not targets:
                        continue
                    has = targets[0][1]
                receipts[uid] = "Нет подтверждения после перезапуска"
                save("reminder_jobs")
            r = tg("sendMessage", chat_id=int(uid),
                   text=confirmed if has else reminder,
                   reply_markup=kb_url("🎯 Сделать прогноз") if group else
                   kb("Посмотреть прогноз" if has else "Сделать прогноз", "#game")) or {}
            with LOCK:
                if r.get("error_code") == 403:
                    if group:
                        group_delivery.forbidden(_THIS, uid, before)
                    else:
                        set_sub(uid, False)
                receipts[uid] = "" if (r.get("result") or {}).get("message_id") else send_error(r)[:96]
                save("reminder_jobs")
        for group in (False, True):
            batch = {uid: err for uid, err in receipts.items() if (int(uid) < 0) == group}
            if batch:
                title = ("[чаты] " if group else "") + text
                record_delivery(title, "groups" if group else "sal", "remind", batch)
                errors = [err for err in batch.values() if err]
                botlog_add(title, len(batch) - len(errors), len(errors), sorted(set(errors))[:3])
        with LOCK:
            load("sent")[key] = int(now)
            save("sent")
            jobs.pop(key)
            save("reminder_jobs")
        return True


def reminders():
    while True:
        try:
            reminder_tick(time.time())
        except Exception as e:
            print("напоминания:", e, file=sys.stderr)
        try:
            announce()
        except Exception as e:
            print("итоги:", e, file=sys.stderr)
        try:
            razbor_tick(time.time())
        except Exception as e:
            print("разбор:", e, file=sys.stderr)
        try:
            shootout_tick(time.time())
        except Exception as e:
            print("серия буллитов:", e, file=sys.stderr)
        try:
            alerts_tick(time.time())
        except Exception as e:
            print("тревоги:", e, file=sys.stderr)
        try:
            ci_tick(time.time())
        except Exception as e:
            print("GitHub-запуски:", e, file=sys.stderr)
        try:
            lineup_tick(time.time())
        except Exception as e:
            print("состав на матч:", e, file=sys.stderr)
        try:
            news_tick(time.time())
        except Exception as e:
            print("объявления:", e, file=sys.stderr)
        time.sleep(60)


def alerts_tick(now):
    """Новые тревоги (alerts.json готовит GitHub из приложения) — одним сообщением владельцу, с 9:00 до 22:00 по Уфе.
    Ключ тревоги содержит дату начала серии, поэтому об одной и той же серии бот пишет один раз."""
    if not TOKEN:
        return False
    try:
        with open(ALERTS, encoding="utf8") as f:
            a = json.load(f)
    except (FileNotFoundError, ValueError):
        return False
    t = datetime.fromtimestamp(now, UFA)
    try:
        age = (t.date() - datetime.strptime(a.get("d") or "", "%Y-%m-%d").date()).days
    except ValueError:
        return False
    if age < 0 or age > 3 or t.hour < 9 or t.hour >= 22:
        return False
    owner = owner_id()
    sent = load("sent")
    new = [x for x in a.get("items", []) if x.get("k") and x.get("text") and not sent.get("al:" + x["k"])]
    if not owner or not new:
        return False
    with LOCK:
        for x in new:
            sent["al:" + x["k"]] = int(now)
        save("sent")
    tg("sendMessage", chat_id=int(owner), text="⚠ Тревоги «Звеньев Салавата»\n" + "\n".join("• " + x["text"] for x in new),
       reply_markup=kb("Открыть «Форму»", "#form"))
    return True


REPO = os.environ.get("ZV_REPO", "gri1157/zvenya-salavat")
_ci = {"t": 0}


def gh_json(path):
    req = urllib.request.Request("https://api.github.com/repos/" + REPO + path,
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": "zvenya-salavata"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf8"))


@RELEASE.work
def ci_tick(now, get=None):
    """Раз в 10 минут с 8:00 до 23:00 по Уфе смотрит запуски GitHub Actions в main (репозиторий открытый, пароль не нужен).
    Одно оповещение на непрерывный сбой шага. Новое падение после успеха важно,
    даже когда оба запуска прошли между опросами. Пропуски и отмены не закрывают сбой."""
    if not TOKEN:
        return False
    t = datetime.fromtimestamp(now, UFA)
    if t.hour < 8 or t.hour >= 23 or now - _ci["t"] < 600:
        return False
    _ci["t"] = now
    get = get or gh_json
    try:
        runs = get("/actions/runs?branch=main&per_page=50").get("workflow_runs", [])
    except Exception as e:
        print("GitHub:", e, file=sys.stderr)
        return False
    last, successes = {}, {}
    for r in runs:  # GitHub отдаёт новые первыми
        if (r.get("status") != "completed" or r.get("event") in ("pull_request", "pull_request_target")
                or not r.get("name") or not r.get("id") or r.get("conclusion") not in ("failure", "success")):
            continue
        last.setdefault(r["name"], r)
        if r["conclusion"] == "success":
            successes.setdefault(r["name"], r.get("created_at") or "")
    owner = owner_id()
    if not owner:
        return False
    sent = load("sent")
    out = []
    for name, r in last.items():
        try:
            age = now - datetime.strptime(r["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
        except (KeyError, ValueError):
            continue
        key, fk, state = "ci:" + str(r["id"]), "cifail:" + name, "ciwatch:" + name
        previous = sent.get(state, {})
        if (r["conclusion"] == "failure" and 0 <= age < 36 * 3600
                and not sent.get(key) and previous.get("id") != r["id"]):
            step = ""
            try:
                for j in get(f"/actions/runs/{r['id']}/jobs").get("jobs", []):
                    bad = [s_["name"] for s_ in j.get("steps", []) if s_.get("conclusion") == "failure"]
                    if bad:
                        step = bad[0]
                        break
            except Exception:
                pass
            # Прежние версии сохраняли только время начала тревоги. Сохраняем их защиту.
            opened = sent.get(fk, 0)
            since = datetime.fromtimestamp(opened, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            repeat = (opened and successes.get(name, "") <= since and
                      (not step or not previous.get("step") or previous["step"] == step))
            with LOCK:
                sent[state] = {"id": r["id"], "step": step or previous.get("step", "")}
                if not repeat:
                    sent[key] = sent[fk] = int(now)
                save("sent")
            if repeat:
                continue
            when = datetime.fromtimestamp(now - age, UFA).strftime("%d.%m %H:%M")
            trigger = {"schedule": "по расписанию", "workflow_run": "после другой проверки",
                       "push": "после обновления", "workflow_dispatch": "ручной запуск"}.get(r.get("event"), "GitHub")
            out.append(f"⚠️ Не прошёл запуск «{name}» ({when} по Уфе, {trigger})" +
                       (f", шаг «{step}»" if step else "") + "\n" + r.get("html_url", ""))
        elif r.get("conclusion") == "success" and sent.get(fk):
            out.append(f"✅ «{name}» снова прошёл.")
            with LOCK:
                sent.pop(fk, None)
                sent.pop(state, None)
                save("sent")
    message = ""
    for line in out:
        if message and len(message) + len(line) > 3800:
            tg("sendMessage", chat_id=int(owner), text=message, disable_web_page_preview=True)
            message = ""
        message = (message + "\n\n" + line).strip()
    if message:
        tg("sendMessage", chat_id=int(owner), text=message, disable_web_page_preview=True)
    return bool(out)


_so = {"mtime": 0, "sos": {}, "games": {}}


def so_data():
    """Серии буллитов (const SOS) и матчи (const GAMES) из самого приложения; перечитываем при смене файла."""
    try:
        m = os.path.getmtime(PAGE)
    except OSError:
        return _so
    if m != _so["mtime"]:
        try:
            with open(PAGE, encoding="utf8") as f:
                txt = f.read()
            a = re.search(r"^const SOS=(\{.*\});?[ \t]*$", txt, re.M)
            b = re.search(r"^const GAMES=(\[.*\]);?[ \t]*$", txt, re.M)
            _so.update(mtime=m, sos=json.loads(a.group(1)) if a else {},
                       games={g["d"]: g for g in json.loads(b.group(1))} if b else {})
        except Exception as e:
            print("серии буллитов не прочитаны:", e, file=sys.stderr)
    return _so


def shootout_text(g, rec):
    """Одно сообщение со всей серией: кто бил, кто забил, кто не забил. rec = {"r": [[наш 1/0, игрок, вратарь, гол 1/0]], "s": [наши, чужие]}."""
    home = bool(g.get("h"))
    gf, ga = g["gf"], g["ga"]
    us, them = rec["s"]
    won = us > them
    score = f"Салават Юлаев {gf}:{ga} {g['o']}" if home else f"{g['o']} {ga}:{gf} Салават Юлаев"
    card = col.Card("🎯", "Победа по буллитам!" if won else "Поражение по буллитам")
    game = dict(home=home, o=g["o"])
    card.score(*sal_board(game, gf, ga)).blank().line("Серия буллитов", bold=True)
    card.score(*sal_board(game, us, them))
    lines = [f"🎯 Серия буллитов · {score} · {'победа' if won else 'поражение'} по буллитам", f"Серия: Салават {us}:{them} {g['o']}", ""]
    a = b = 0
    last = None
    for ours, who, gk, hit in rec["r"]:
        if hit:
            if ours:
                a += 1
            else:
                b += 1
            if ours == won:
                last = who
        side = "Салават" if ours else g["o"]
        if card.quote is None:
            card.fold("Все попытки")
        h, v = board_pair(game, (a, b))
        card.row(f"{h}:{v}", ("✅ " if hit else "❌ ") + side)
        card.line(who, bold=True)
        if gk and not hit:
            card.line("Вратарь — " + gk)
        lines.append(f"{'✅' if hit else '❌'} {side} — {who}" + (f" (вр. {gk})" if gk and not hit else "") + f" · {a}:{b}")
    if last:
        lines += ["", f"Победный буллит — {last}" + ("" if last.endswith(".") else ".")]
    return card.build("\n".join(lines), "🎯 Победный буллит — " + last if last else "")


@RELEASE.work
def shootout_tick(now):
    """Через серию буллитов матч попадает в приложение (Сборщик берёт протокол khl.ru): тогда один раз присылаем всю серию.
    Только матч за последние трое суток, с 9:00 до 22:00 по Уфе."""
    if not TOKEN:
        return False
    t = datetime.fromtimestamp(now, UFA)
    if t.hour < 9 or t.hour >= 22:
        return False
    data = so_data()
    for d in sorted(data["sos"], reverse=True)[:3]:
        try:
            age = (t.date() - datetime.strptime(d, "%Y-%m-%d").date()).days
        except ValueError:
            continue
        g = data["games"].get(d)
        rec = data["sos"][d]
        if age < 0 or age > 2 or not g or not rec.get("r"):  # матч вносят на следующий день, иногда позже
            continue
        sent = load("sent")
        key = d + "shootout"
        if sent.get(key):
            continue
        text = shootout_text(g, rec)
        push(text, groups=False, kind="recap", delivery_key=key, reply_markup=kb("📊 Открыть разбор", "#razbor"))
        group_push(text, delivery_key="groups|" + key, reply_markup=kb_url("📊 Открыть разбор", "razbor"))
        with LOCK:
            sent[key] = int(now)
            save("sent")
        return True
    return False


TG_CHANNEL = "https://t.me/s/hcsu61"  # открытая лента канала клуба: там примерно за час до игры выходит картинка с составом
LINEUP_POST = lineup_match.POST
_lineup_try = {"t": 0}


def tg_posts(page):
    """Посты открытой ленты канала: [{"id", "ts", "text", "photos"}]."""
    out = []
    for p in re.findall(r'(?s)<div class="tgme_widget_message_wrap.*?(?=<div class="tgme_widget_message_wrap|\Z)', page):
        pid = re.search(r'data-post="[^"/]+/(\d+)"', p)
        tm = re.search(r'<time[^>]*datetime="([^"]+)"', p)
        if not pid or not tm:
            continue
        txt = re.search(r'(?s)tgme_widget_message_text[^>]*>(.*?)</div>', p)
        try:
            ts = datetime.fromisoformat(tm.group(1)).timestamp()
        except ValueError:
            continue
        out.append({"id": int(pid.group(1)), "ts": ts,
                    "text": _html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", txt.group(1) if txt else ""))).strip(),
                    "photos": re.findall(r"tgme_widget_message_photo_wrap[^>]*background-image:url\('(https?://[^']+)'\)", p)})
    return out


def lineup_post(posts, d):
    """Пост с картинкой состава на матч дня d (по Уфе): самый поздний подходящий за этот день."""
    day0 = datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=UFA).timestamp()
    ok = [p for p in posts if day0 <= p["ts"] < day0 + 86400 and p["photos"] and LINEUP_POST.search(p["text"]) and not lineup_match.EXCLUDE.search(p["text"])]
    return max(ok, key=lambda p: p["id"]) if ok else None


def fetch_bytes(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


@RELEASE.work
def lineup_tick(now, get=None, get_bytes=None, readers=None):
    """Проверяем новые посты и правки той же карточки вплоть до игры, затем сверяем замены."""
    day = datetime.fromtimestamp(now, UFA).date().isoformat()
    game = calendar().get(day)
    if not game or game.get("unknown_time") or not game["kickoff"] - 3*3600 <= now <= game["kickoff"] + 2*3600:
        return False
    if (LIVE.get("d") == day and (LIVE.get("fin") or LIVE.get("cancelled"))) or not lineup_match.COORD.acquire(False):
        return False
    try:
        if now - _lineup_try["t"] < 120:
            return False
        _lineup_try["t"] = now
        return lineup_match.refresh(_THIS, day, game, now, get or fetch, get_bytes or fetch_bytes, readers)
    finally:
        lineup_match.COORD.release()


_ocr = {}


def ocr_status():
    """Есть ли на сервере чем распознавать картинки составов («Салавата», «Тороса», «Толпара»): tesseract с русским языком
    и Pillow (их ставит setup.sh, на старый сервер — вручную). Для /api/public/status. Пока чего-то нет — проверяем заново
    не чаще раза в 10 минут: пакеты могли поставить без перезапуска сервера."""
    if not _ocr or (not _ocr["ok"] and time.time() - _ocr["t"] > 600):
        try:
            r = sostav.tesseract(["--list-langs"], timeout=10)
            tess, rus = True, "rus" in (r.stdout + r.stderr).split()
        except (OSError, subprocess.SubprocessError):
            tess = rus = False
        try:
            import PIL  # noqa: F401
            pil = True
        except ImportError:
            pil = False
        _ocr.update(t=time.time(), tesseract=tess, rus=rus, pil=pil, ok=tess and rus and pil)
    return {k: v for k, v in _ocr.items() if k != "t"}


def bot_status(now=None):
    """Что бот должен был прислать и что прислал: версия, последние рассылки и проверки. Для задачи «Проверка бота» на GitHub
    (она краснеет, и владельцу приходит сообщение) и для ручной проверки: /api/public/status. Без id и имён получателей."""
    now = now or time.time()
    t = datetime.fromtimestamp(now, UFA)
    out = {"now": int(now), "started": int(_BOT_T0), "bot_version": RUN_VERSION,
           "version_sync": dict(RELEASE.status),
           "telegram_setup": dict(BOT_SETUP), "backup_today": load("monitor").get("day") == t.date().isoformat()}
    try:
        with open(PAGE, encoding="utf8") as f:
            page = f.read()
        out["version"] = (re.search(r'APP_VERSION="([^"]+)"', page) or [None, None])[1]
        gi = page.find("const GAMES=")
        out["last_game"] = (re.findall(r'\{"?d"?:"(\d{4}-\d\d-\d\d)"', page[gi:page.find("\n", gi)]) or [None])[-1] if gi >= 0 else None
    except Exception:
        page = ""
    try:
        out["commit"] = subprocess.run(["git", "-c", "safe.directory=*", "-C", os.path.dirname(PAGE), "log", "-1", "--format=%h %cI %s"],
                                       capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        pass
    with LOCK:
        rows = list(BOTLOG) or list(load("botlog").get("rows", []))
    out["sent"] = rows[-60:]
    out["group_delivery"] = group_delivery.summary(_THIS)
    out["farm_lineup"] = {k: {"post": v.get("post"), "n": len(v.get("names") or []), "err": v.get("err")} for k, v in ftg().items() if v.get("post")}
    out["farm_img"] = farm_img_list()[-20:]
    out["farm_ko"] = {"found": load("fko"), "file": ko_file()}
    out["season"] = season_info()
    out["ocr"] = ocr_status()
    sent = load("sent")
    checks = []

    def chk(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    cal = calendar()
    def awaiting_finish(d, game):
        live = LIVE if LIVE.get("d") == d else {}
        return (live.get("on") and live.get("period") and not sal_finished(d)
                and now - live.get("ts", 0) < 300 and now - game["kickoff"] < 6 * 3600)

    past = sorted(d for d, g in cal.items() if g["kickoff"] + 3 * 3600 < now and not awaiting_finish(d, g))
    last = past[-1] if past else None
    out["forecast"] = None
    if last:
        g, live = cal[last], sent.get(last + "live") or {}
        age = (t.date() - datetime.strptime(last, "%Y-%m-%d").date()).days
        # В статусе только счётчики. Даже при утрате псевдонима учитываем сам
        # прогноз, но не создаём новый pid и не засчитываем чужой результат.
        with LOCK:
            pids = load("pids")
            expected = [pids.get(uid) for uid, game in load("game").items()
                        if now >= g.get("deadline", g["kickoff"]) and last in game.get("picks", {})]
        scores = results().get(last, {}).get("s") or {}
        scored = sum(1 for pid in set(expected) if pid and isinstance(scores.get(pid), dict)
                     and type(scores[pid].get("tot")) in (int, float))
        missing = len(expected) - scored
        out["forecast"] = dict(d=last, closed=len(expected), scored=scored, missing=missing,
                               sent=bool(sent.get(last + "res")))
        if expected and (age > 1 or (age == 1 and (t.hour, t.minute) >= (15, 40))):
            chk(f"{last}: очки за все закрытые прогнозы", missing == 0,
                f"Начислено {scored} из {len(expected)}, пропущено {missing}")
        after = [r for r in rows if g["kickoff"] <= r["t"] < g["kickoff"] + 12 * 3600]
        has = lambda w: any(w in r["text"] for r in after)
        log_from = min([r["t"] for r in rows] or [now])
        if age <= 2 and log_from <= g["kickoff"] + 300:  # журнал вёлся с начала матча, иначе по нему судить нельзя
            chk(f"{last}: начало матча", has("Матч начинается") or has("Матч онлайн подключился"))
            chk(f"{last}: «Матч окончен»", has("Матч окончен"), "" if live.get("fin") else "бот не увидел конец матча")
            chk(f"{last}: итоги матча за весь матч", has("Итоги матча"))
            bad = [r for r in after if r["ok"] == 0 and r["fail"] > 0]
            chk(f"{last}: нет рассылок без единого подтверждения", not bad, "; ".join(f"{r['text'][:40]} — {', '.join(r.get('err') or [])}" for r in bad[:3]))
            ln = load("lineups").get(last) or {}
            chk(f"{last}: подтверждённая заявка на матч", ln.get("ok"), ln.get("error") or ("" if ln else "нет подтверждённой заявки"))
        if age == 1 and t.hour >= 14 and owner_center.features(_THIS)["recap"]:
            chk(f"{last}: разбор утром", sent.get(last + "razbor"), "разбор не ушёл: проверь razbor.json в репозитории сервера")
    rd = None
    try:
        with open(RAZBOR, encoding="utf8") as f:
            r = json.load(f)
        rd = r.get("d")
        out["razbor"] = {"d": rd, "full": r.get("full"), "sent": bool(sent.get(f"{rd}razbor"))}
    except Exception:
        out["razbor"] = None
    if last and (t.date() - datetime.strptime(last, "%Y-%m-%d").date()).days == 1 and t.hour >= 12:
        chk("на сервере разбор последнего матча", rd == last, f"в razbor.json матч {rd}")
        chk("на сервере последний матч в приложении", out.get("last_game") == last, f"в приложении последний {out.get('last_game')}")
    nxt = sorted(d for d, g in cal.items() if g["kickoff"] + 3 * 3600 >= now or awaiting_finish(d, g))
    if nxt:
        g = cal[nxt[0]]
        out["next"] = {"d": nxt[0], "o": g["o"], "kickoff": int(g["kickoff"])}
        d = nxt[0]
        if not g.get("unknown_time") and g["kickoff"] - 1800 <= now <= g["kickoff"] + 3 * 3600:
            ln = load("lineups").get(nxt[0]) or {}
            chk(f"{nxt[0]}: состав на матч (за 30 минут до начала)", ln.get("ok"), ln.get("error") or "нет подтверждённой заявки")
            notice = load("lineup_notices").get(d) or {}
            if ln.get("ok") and notice.get("done") and notice.get("receipts"):
                chk(f"{d}: Telegram подтвердил отправку состава", "" in notice["receipts"].values(),
                    "нет подтверждённых получателей" if all(notice["receipts"].values()) else "")
        if (not g.get("unknown_time") and g["kickoff"] + 600 <= now < g["kickoff"] + 3 * 3600
                and _BOT_T0 <= g["kickoff"] and any(wants(v, "sal", "start") for v in list(load("subs").values()))):
            chk(f"{d}: рассылка начала матча", any(g["kickoff"] <= r["t"] <= now and
                ("Матч начинается" in r["text"] or "Матч онлайн подключился" in r["text"]) and r.get("ok") for r in rows))
    try:  # другие команды: ближайший матч (видно, что сервер достаёт расписания) и идёт ли трансляция
        out["teams"] = {k: {"next": v.get("next"), "on": v.get("on"), "fin": v.get("fin"), "d": v.get("d"), "score": [v.get("us"), v.get("them")]}
                        for k, v in teams_public(now).items() if k in CHAT_FARM}
    except Exception as e:
        out["teams"] = {"error": str(e)[:200]}
    for warning in live_warnings(now):
        if "нет подтверждённой заявки" not in warning:
            chk(warning, False)
    issue = RELEASE.problem(now)
    if issue or RELEASE.status.get("checked"):
        chk("Автоматическое обновление бота", not issue, issue)
    setup = out["telegram_setup"]
    if setup.get("checked"):
        chk("Telegram подтвердил вебхук, команды и кнопку «Играть»",
            all(setup.get(k) for k in ("webhook", "commands", "menu")))
    out["checks"] = checks
    out["ok"] = all(c["ok"] for c in checks)
    try:  # объявления из news.json: какие запланированы и ушли ли
        with open(NEWS, encoding="utf8") as f:
            out["news"] = [news_status(x) for x in json.load(f)]
    except (OSError, ValueError, AttributeError):
        out["news"] = []
    return out


def public_lineup(now=None):
    """Состав на ближайший или только что сыгранный матч (не старше трёх дней) — для вкладки «Состав»."""
    t = datetime.fromtimestamp(now or time.time(), UFA).date()
    for d, rec in sorted(load("lineups").items(), reverse=True):
        try:
            age = (t - datetime.strptime(d, "%Y-%m-%d").date()).days
        except ValueError:
            continue
        if rec.get("ok") and -1 <= age <= 3:
            return {k: rec[k] for k in ("date", "opp", "post", "at", "src", "sources", "revision",
                                            "changes", "roster", "starters", "units", "g", "f", "d", "cap") if k in rec}
    return {}


@RELEASE.work
def razbor_tick(now):
    """Утром после матча — разбор в Telegram (тем, у кого включён «Матч онлайн», и в чаты болельщиков).
    Только вчерашний или сегодняшний матч, с 9:00 до 22:00 по Уфе. Ждёт полный протокол игроков до 13:00,
    потом шлёт то, что есть. Один раз на матч."""
    if not TOKEN or not owner_center.features(_THIS)["recap"]:
        return False
    try:
        with open(RAZBOR, encoding="utf8") as f:
            r = json.load(f)
    except (FileNotFoundError, ValueError):
        return False
    d, text = r.get("d"), r.get("text")
    if not d or not text:
        return False
    t = datetime.fromtimestamp(now, UFA)
    try:
        age = (t.date() - datetime.strptime(d, "%Y-%m-%d").date()).days
    except ValueError:
        return False
    if age < 0 or age > 1 or t.hour < 9 or t.hour >= 22 or (not r.get("full") and t.hour < 13):
        return False
    sent = load("sent")
    key = d + "razbor"
    if sent.get(key):
        return False
    try:
        extra = chat_razbor(d)
    except Exception as e:
        print("чат в разборе:", e, file=sys.stderr)
        extra = ""
    if extra:
        text = text.rstrip() + "\n\n" + extra
    push(text, groups=False, kind="recap", delivery_key=key, reply_markup=kb("📊 Открыть разбор", "#razbor"))
    group_push(text, delivery_key="groups|" + key, reply_markup=kb_url("📊 Открыть разбор", "razbor"))
    with LOCK:
        sent[key] = int(now)
        save("sent")
    return True


# ---------- псевдонимы: в открытой выдаче для GitHub нет ни id, ни имён
import secrets
import subprocess


def pid_of(uid):
    with LOCK:
        pids = load("pids")
        if uid not in pids:
            taken = set(pids.values())
            while True:
                x = secrets.token_hex(5)
                if x not in taken:
                    break
            pids[uid] = x
            save("pids")
        return pids[uid]


def uid_by_pid():
    return {v: k for k, v in load("pids").items()}


def public_seal():
    """Закрытые прогнозы последних 60 дней для подсчёта очков на GitHub."""
    out = {}
    cal = calendar()
    # Один срез для всех участников, даже если при обработке запроса закрылся приём.
    with LOCK:
        now = time.time()
        games = list(load("game").items())
    cut = now - 60 * 86400
    for uid, v in games:
        for d, x in v.get("picks", {}).items():
            g = cal.get(d)
            if g and now >= g["deadline"] and g["kickoff"] >= cut:
                pick = {k: x.get(k) for k in ("w", "gf", "ga", "f", "d", "g", "a")}
                # score.js вызывает scorePick из приложения. Передаём ответы и числа розыгрыша,
                # но не текст событий, время отправки или личные данные участника.
                for field, choices in (("fg", ("S", "O")), ("ot", ("y", "n")), ("sh", ("hi", "lo"))):
                    if x.get(field) in choices:
                        pick[field] = x[field]
                sim = x.get("sim")
                if isinstance(sim, dict) and all(type(sim.get(k)) in (int, float) for k in ("gf", "ga", "p")):
                    pick["sim"] = {k: sim[k] for k in ("gf", "ga", "p")}
                out.setdefault(d, {})[pid_of(uid)] = pick
    return out


# ---------- итоги матча: results.json с GitHub -> сообщения участникам
_res = {"mtime": 0, "data": {}}


def results():
    try:
        m = os.path.getmtime(RESULTS)
    except OSError:
        return _res["data"]
    if m != _res["mtime"]:
        try:
            with open(RESULTS, encoding="utf8") as f:
                _res.update(mtime=m, data=json.load(f))
        except ValueError:
            pass
    return _res["data"]


def ru_pts(n):
    n = abs(int(n))
    return "очко" if n % 10 == 1 and n % 100 != 11 else "очка" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "очков"


NEWS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "news.json")
NEWS_LOCK = threading.Lock()


def news_status(item):
    key = "news|" + str(item.get("id"))
    with LOCK:
        info = dict(id=item.get("id"), at=item.get("at"), sent=bool(load("sent").get(key)))
        summary = load("delivery_runs").get(key, {}).get("summary")
        if summary:
            info.update({k: summary[k] for k in ("targets", "attempted", "confirmed")})
        return info


def photo_news(item, key, now):
    # Старый процесс видит новый JSON раньше обновления кода. У открытки нет
    # поля text, поэтому он не отправит подпись отдельно от изображения.
    caption = item.get("caption_html")
    if (not isinstance(caption, str) or not caption.strip() or len(caption) > 1024
            or not re.fullmatch(r"[a-z0-9-]{1,64}", item["id"])):
        return
    with NEWS_LOCK:
        if load("sent").get(key):
            return
        path = os.path.join(os.path.dirname(NEWS), "news-" + item["id"] + ".png")
        with open(path, "rb") as f:
            image = f.read(10_000_001)
        if (len(image) > 10_000_000 or not image.startswith(b"\x89PNG\r\n\x1a\n")
                or hashlib.sha256(image).hexdigest() != item.get("photo_sha256")):
            raise ValueError("Проверьте файл открытки")
        card = dict(photo=image, caption=caption, photo_only=True)
        push(re.sub(r"<[^>]+>", "", caption), groups=False, kind="news", delivery_key=key,
             silent=item.get("silent") is True, _card=card, parse_mode="HTML")
        # До завершения защиту обеспечивает deliver_once. При обрыве остальным
        # адресатам доступна только первая попытка из исходного списка.
        with LOCK:
            load("sent")[key] = int(now)
            save("sent")


@RELEASE.work
def news_tick(now):
    """Объявления владельца из news.json (лежит в репозитории, меняется через PR): [{"id", "at", "text", "button"?, "frag"?}].
    В назначенное время ("at" с часовым поясом, например 2026-12-09T10:00:00+05:00) — один раз всем, у кого бот включён.
    Опоздали больше чем на 6 часов (сервер не работал) — не шлём: старое объявление хуже, чем никакого."""
    try:
        with open(NEWS, encoding="utf8") as f:
            items = json.load(f)
    except FileNotFoundError:
        return
    sent = load("sent")
    for it in items:
        key = "news|" + str(it.get("id") or "")
        try:
            at = datetime.fromisoformat(it["at"]).timestamp()
        except (KeyError, TypeError, ValueError):
            continue
        if not it.get("id") or sent.get(key) or not (at <= now < at + 6 * 3600):
            continue
        if "photo_sha256" in it:
            photo_news(it, key, now)
            continue
        if not it.get("text"):
            continue
        with LOCK:  # сначала отмечаем: если сервер упадёт посреди рассылки, второй раз не пошлём
            sent[key] = int(now)
            save("sent")
        mk = {"reply_markup": kb(it["button"], it.get("frag", ""))} if it.get("button") else {}
        out = push(it["text"], groups=False, kind="news", **mk)
        o = owner_id()
        if o:
            tg("sendMessage", chat_id=int(o), text=f"📣 Объявление «{it['id']}» разослано: {pl_ru(len(out), ('получатель', 'получателя', 'получателей'))}.")


@RELEASE.work
def announce():
    res = results()
    if not res or not (TOKEN and APP):
        return
    by = uid_by_pid()
    names = ranking_names()
    sent = load("sent")
    today = datetime.now(UFA).date()
    for d, m in sorted(res.items()):
        try:
            age = (today - datetime.strptime(d, "%Y-%m-%d").date()).days
        except ValueError:
            continue
        if not 0 <= age <= 3 or sent.get(d + "res") or not m.get("s"):
            continue
        sc = m["s"]
        with LOCK:
            audience = [by[p] for p in sc if p in by and load("subs").get(by[p], {}).get("on") is not False]
            chats = [cid for cid, gr in load("groups").items() if gr.get("on")]
            job = delivery_begin("sal|" + d + "|results", audience + chats)
            if job.get("done"):
                sent[d + "res"] = int(time.time())
                save("sent")
                continue
            allowed = set(job["targets"])
        order = sorted(sc, key=lambda p: -sc[p]["tot"])
        season = {}
        for dd, mm in res.items():
            if dd <= d:
                for p, x in mm.get("s", {}).items():
                    season[p] = season.get(p, 0) + x["tot"]
        season_rank = {p: i for i, p in enumerate(sorted(season, key=lambda p: -season[p]), 1)}
        board = sal_board({"o": m["o"], "home": m.get("h")}, m["gf"], m["ga"])
        line = f"Салават Юлаев {m['gf']}:{m['ga']} {m['o']}" if m.get("h") else f"{m['o']} {m['ga']}:{m['gf']} Салават Юлаев"
        if m.get("x"):
            line += f" ({m['x']})"
        top = order[0]
        top_name = names.get(by.get(top, ""), "") or "Болельщик"
        receipts = {}
        for rank, p in enumerate(order, 1):
            uid = by.get(p)
            if uid not in allowed or load("subs").get(uid, {}).get("on") is False:
                continue
            x = sc[p]
            mine = f"{x['gf']}:{x['ga']}" if m.get("h") else f"{x['ga']}:{x['gf']}"
            text = (f"🏁 {line}\n"
                    f"Твой прогноз {mine} — {x['tot']} {ru_pts(x['tot'])} "
                    f"(генменеджер {x['mgr']}, тренер {x['coach']}, агент {x['agent']}).\n"
                    f"За матч: {rank}-е место из {len(order)}. "
                    f"В сезоне: {season_rank[p]}-е место, {season[p]} {ru_pts(season[p])}.")
            card = col.Card("🏆", f"За матч — {x['tot']} {ru_pts(x['tot'])}").score(*board)
            if m.get("x"):
                card.line("По буллитам" if m["x"] == "Б" else "В овертайме")
            card.line(f"Твой прогноз  {mine}", bold=mine).blank().line("Начисления", bold=True)
            for key, role in (("mgr", "Генменеджер"), ("coach", "Тренер"), ("agent", "Агент")):
                card.row(str(x[key]).rjust(3, "\u2007"), role)
            card.blank().line("Рейтинг", bold=True)
            place = f"{rank}-е место"
            medal = "🥇 " if p == top else ""
            card.line(f"{medal}{place} из {len(order)} за матч", bold=place)
            place = f"{season_rank[p]}-е место"
            card.line(f"{place} в сезоне", bold=place)
            points = f"{season[p]:,} {ru_pts(season[p])}".replace(",", "\u00a0")
            card.line(f"За сезон  {points}", bold=points)
            if p != top:
                best_player = f"Лучший за матч — {top_name}: {sc[top]['tot']} {ru_pts(sc[top]['tot'])}."
                text += "\n" + best_player
                card.blank().line(best_player)
            else:
                text += "\n🥇 Ты лучший за матч!"
            text = card.build(text)
            r = deliver_once(job, int(uid), text, False, None, dict(reply_markup=kb("Рейтинг и разбор очков", "#game")))
            receipts[uid] = "" if ((r or {}).get("result") or {}).get("message_id") else send_error(r)[:96]
            if r and r.get("error_code") == 403:
                set_sub(uid, False)
            time.sleep(0.05)
        try:
            record_delivery(f"Очки за матч · {line}", "sal", "results", receipts)
        except OSError as e:
            print("журнал итогов:", type(e).__name__, file=sys.stderr)
        best = "\n".join(f"{'🥇🥈🥉'[i]} {names.get(by.get(p, ''), '') or 'Болельщик'} — {sc[p]['tot']} {ru_pts(sc[p]['tot'])}"
                         for i, p in enumerate(order[:3]))
        mv = mvp_tally(d)
        star = f"\n\n⭐ Лучший игрок по версии болельщиков: {mv['c'][0]['name']} ({mv['c'][0]['n']} из {mv['total']})" if mv and mv["total"] else ""
        table = table_text()
        card = col.Card("📊", "Очки за матч подсчитаны").score(*board)
        if m.get("x"):
            card.line("По буллитам" if m["x"] == "Б" else "В овертайме")
        text = card.blank().line(best + star).blank().line(table).build(
            f"📊 Очки за матч подсчитаны\n{line}\n\n{best}{star}\n\n{table}")
        group_push(text, job=job, reply_markup=kb_url("🏆 Рейтинг и прогнозы"))
        with LOCK:
            delivery_end(job)
            sent[d + "res"] = int(time.time())
            save("sent")


# ---------- лиги с друзьями
def my_leagues(uid):
    return [{"id": k, "name": v["name"], "members": v["members"], "owner": v["owner"] == uid}
            for k, v in load("leagues").items() if uid in v["members"]]


BOT_NAME = {"v": ""}


def bot_name():
    if not BOT_NAME["v"] and TOKEN:
        r = tg("getMe") or {}
        BOT_NAME["v"] = (r.get("result") or {}).get("username", "")
    return BOT_NAME["v"]


# ---------- голы онлайн: текстовая трансляция Sports.ru (страница матча отдаётся обычным HTML)
import html as _html

SR = "https://www.sports.ru"
UA = {"User-Agent": "Mozilla/5.0 (compatible; zvenya-salavata/1.0)", "Accept-Language": "ru"}
MONTHS = {"января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6, "июля": 7,
          "августа": 8, "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12}
# фамилия: «Галиев», «Обе-Кюбель» (заглавная после дефиса), «О'Делл»; может быть с именем
NAMEW = r"[А-ЯЁA-Z][а-яёa-zA-Z']+(?:-[А-ЯЁA-Zа-яёa-z][а-яёa-zA-Z']*)*"
SURNAME = NAMEW + r"(?: " + NAMEW + r")?"


def fetch(url):
    if re.fullmatch(r"https://(?:online\.vhlru\.ru/online/|text\.mhl\.khl\.ru/)\d{5,9}\.html", url):
        return day_scores.fetch(url, timeout=20, urgent=True)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf8", "replace")


def text_lines(page):
    page = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", page)
    page = re.sub(r"(?s)<[^>]+>", "\n", page)
    return [x for x in (re.sub(r"\s+", " ", _html.unescape(l)).strip() for l in page.split("\n")) if x]


def sur(name):
    """Фамилия из любого написания: «Галиев Р.» (Спорт-Экспресс), «Данияр Галиев», «Галиев» (Sports.ru)."""
    w = [x for x in str(name or "").replace(".", ". ").split() if not re.fullmatch(r"[A-ZА-ЯЁ]\.?", x)]
    return w[-1] if w else ""


def same_sur(a, b):
    """Одна и та же фамилия, даже если сайты пишут её по-разному: «Родеволд» и «Родуолд», «Броссо» и «Бросо»."""
    a, b = sur(a).lower().replace("ё", "е"), sur(b).lower().replace("ё", "е")
    if not a or not b:
        return False
    if a == b:
        return True
    return min(len(a), len(b)) >= 5 and a[:2] == b[:2] and difflib.SequenceMatcher(None, a, b).ratio() >= 0.75


def is_ours(name, ours):
    """Игрок «Салавата»? None — если список наших не прочитался."""
    if not ours:
        return None
    return any(same_sur(name, o) for o in ours)


def our_surnames():
    try:
        with open(PAGE, encoding="utf8") as f:
            row = re.search(r"^const RAW=(\[.*?\]);[ \t]*$", f.read(), re.M | re.S)  # массив кончается «]];» в конце строки
        return {r[1].split()[-1] for r in json.loads(row.group(1))}
    except Exception:
        return set()


def parse_goals(page):
    """Голы из текста страницы: [(секунда матча, автор, [ассистенты])], по времени, без повторов."""
    L = text_lines(page)
    out = []
    for i, x in enumerate(L):
        if not re.fullmatch(r"Гол!?", x):
            continue
        t = None
        for j in range(max(0, i - 4), i):
            m = re.fullmatch(r"(\d{1,3}):(\d{2})", L[j])
            if m:
                t = int(m.group(1)) * 60 + int(m.group(2))
        if t is None or i + 1 >= len(L) or not re.fullmatch(SURNAME, L[i + 1]):
            continue
        who = L[i + 1]
        ast = []
        if i + 2 < len(L) and re.fullmatch(SURNAME + r"(?:, " + SURNAME + r")?", L[i + 2]):
            ast = [a.strip() for a in L[i + 2].split(",")]
        if any(o[1] == who and abs(o[0] - t) <= 30 for o in out):
            continue
        out.append((t, who, sal_feed.clean_assists(ast, "")))
    return sorted(out)


def page_match(page):
    """Дата и есть ли «Салават» на странице матча."""
    txt = " ".join(text_lines(page)[:400])
    m = re.search(r"(\d{1,2}) (" + "|".join(MONTHS) + r") (\d{4})", txt)
    d = f"{m.group(3)}-{MONTHS[m.group(2)]:02d}-{int(m.group(1)):02d}" if m else ""
    return d, "Салават" in txt, txt


def sr_match_id(d, opp):
    """Номер матча на Sports.ru: ищем в календаре клуба, проверяем дату и соперника, запоминаем."""
    ids = load("srids")
    if d in ids:
        return ids[d]
    cal = fetch(SR + "/hockey/club/salavat/calendar/")
    # С ноября 2026 Sports.ru даёт матчам ссылки-слаги (/hockey/match/dynamo-minsk-vs-salavat/) вместо номеров.
    # В строке календаря сначала идёт ссылка-дата /hockey/match/2026-11-26/, следом — ссылка на сам матч.
    i = cal.find(f"/hockey/match/{d}/")
    if i >= 0:
        for mid in re.findall(r"/hockey/match/([a-z0-9][a-z0-9\-]*)/", cal[i + 20:i + 4000]):
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", mid):
                break  # дошли до следующей строки календаря
            try:
                pd, sal, txt = page_match(fetch(f"{SR}/hockey/match/{mid}/"))
            except Exception:
                break
            if pd == d and sal:
                with LOCK:
                    ids[d] = mid
                    save("srids")
                return mid
            break
    seen = load("srseen")
    for mid in dict.fromkeys(re.findall(r"/hockey/match/(\d+)/", cal)):
        if mid in seen:
            continue
        try:
            pd, sal, txt = page_match(fetch(f"{SR}/hockey/match/{mid}/"))
        except Exception:
            continue
        with LOCK:
            seen[mid] = pd
            save("srseen")
            if sal and pd:
                ids.setdefault(pd, mid)
                save("srids")
        if pd == d and sal and opp.split()[0] in txt:
            return mid
        time.sleep(1)
    return ids.get(d)


def sr_goals_tick(d, g, now):
    """Запасной путь: голы по трансляции Sports.ru (если Спорт-Экспресс недоступен)."""
    mid = sr_match_id(d, g["o"])
    if not mid:
        return
    goals = [x for x in parse_goals(fetch(f"{SR}/hockey/match/{mid}/")) if x[0] <= 3900]  # без серии буллитов
    ours = our_surnames()
    sent = load("sent")
    st = sent.get(d + "live") or {}
    # У Sports.ru нет независимого табло в этой ленте. Неполный ответ не
    # подтверждает ни отмену, ни перенос гола к другой команде.
    if not goals or not ours or st.get("fin"):
        return
    prior = sal_feed.prior_score(st, LIVE if LIVE.get("d") == d else {}, g["home"])
    count = sum(bool(is_ours(who, ours)) for _, who, _ in goals)
    if (any(t <= 0 for t, _, _ in goals) or count < prior.get("us", 0)
            or len(goals) - count < prior.get("them", 0)):
        return
    keys, us = [], 0
    for i, (_, who, _) in enumerate(goals, 1):
        us += int(bool(is_ours(who, ours)))
        keys.append(sal_feed.score_key(us, i-us, g["home"]))
    previous = st.get("goals", [])
    if previous != keys[:len(previous)] or any(goal_review.repeated(st, k, row[0])
                                               for k, row in zip(keys, goals) if k not in previous):
        return
    key = d + "goals"
    done = sent.get(key)
    if done is None:  # первый раз видим матч: если он давно идёт, старые голы не шлём
        done = [f"{t}|{w}" for t, w, _ in goals] if now - g["kickoff"] > 900 else []
    us = them = 0
    feed = []
    for t, who, ast in goals:
        ast = sal_feed.clean_assists(ast, g["o"])
        mine = bool(is_ours(who, ours))
        us, them = (us + 1, them) if mine else (us, them + 1)
        feed.append({"t": t, "who": who, "mine": mine, "us": us, "them": them})
        k = f"{t}|{who}"
        if ast:
            st.setdefault("ast", {})[k] = ast
        if k in done or us + them <= len(previous):
            continue
        done.append(k)
        ot = " В ОВЕРТАЙМЕ" if t > 3600 else ""
        head = f"🚨 ГОЛ «САЛАВАТА»{ot}!" if mine else f"Гол {g['o']}{ot.lower()}"
        text = goal_text(g, head, us, them, who, t, ast)
        if us + them <= st.get("reserve_total", 0):
            msgs = _score_details("sal", d, us, them, text)
        else:
            msgs = push(text, silent=not mine, kind="goal", goal=(d, us, them), about=[who] if mine else None, **sal_goal_mk(d, us, them))
        if ast:
            st.setdefault("ast", {})[k] = ast
        else:  # передачи допишем, когда появятся
            st.setdefault("pend", []).append({"t": t, "who": who, "head": head, "us": us, "them": them, "msgs": msgs, "t0": now})
    if st.get("pend"):
        assists_tick(d, g, st, now)
    st.update(srfeed=feed, goals=keys)
    live_set(d, g, now, us, them, LIVE.get("period", 0) if LIVE.get("d") == d else 0, feed, st=st)
    with LOCK:
        sent[key] = done
        if st:
            sent[d + "live"] = st
        save("sent")


# ---------- матч онлайн: счёт и периоды со страницы матча «Спорт-Экспресса» (обычный HTML)
SE = "https://www.sport-express.net"
SE_SCHEDULE = SE + "/tag/salavat-yulaev-11/schedule/"
SE_WORD = r"[А-ЯЁA-Z][А-Яа-яЁёA-Za-z'\.\-]*"
SE_WHO = SE_WORD + r"(?: " + SE_WORD + r"){0,3}"
SE_KIND = r"(?i:гол!?|штраф)"
# время, игрок, «ГОЛ!» или «штраф»; после гола — счёт (но не время следующего события)
SE_EV = re.compile(r"(?<![\d:])(\d{1,3}):(\d{2})\s+(" + SE_WHO + r")\s+(" + SE_KIND + r")"
                   r"(?:\s+(\d{1,2})\s*:\s*(\d{1,2})(?![\d:])(?!\s+" + SE_WHO + r"\s+" + SE_KIND + r"))?"
                   r"(?:\s*[-–—]\s*([а-яё][а-яё ,\.\-]*?)(?=\s*(?:\d|$|[А-ЯЁ])))?")
SE_PER = re.compile(r"(?<![\d:])([1-3])(?:-й)?\s+период\s+\d{1,2}\s*:\s*\d{1,2}(?![\d:])", re.I)
SE_OT = re.compile(r"(?<![а-яё])(?:овертайм|ОТ)\s+\d{1,2}\s*:\s*\d{1,2}(?![\d:])", re.I)
SE_SO = re.compile(r"(?<![а-яё])(?:буллиты|серия буллитов|послематчевые буллиты)\s+\d{1,2}\s*:\s*\d{1,2}(?![\d:])", re.I)
PERIOD_NAME = {1: "1-й период", 2: "2-й период", 3: "3-й период", 4: "Овертайм", 5: "Буллиты"}
LIVE = {"on": False}
_se_try = {}


def parse_se(page):
    """Страница матча «Спорт-Экспресса» → период (0 — не начался, 1–3, 4 — овертайм, 5 — буллиты)
    и голы по времени: [(секунда матча, автор, счёт хозяев, счёт гостей)]."""
    txt = " ".join(text_lines(page))
    period = 0
    for m in SE_PER.finditer(txt):
        period = max(period, int(m.group(1)))
    goals, pens = [], []
    for m in SE_EV.finditer(txt):
        t = int(m.group(1)) * 60 + int(m.group(2))
        period = max(period, 1 if t <= 1200 else 2 if t <= 2400 else 3 if t <= 3600 else 4)
        if m.group(4).lower().startswith("гол") and m.group(5) is not None:
            row = (t, m.group(3), int(m.group(5)), int(m.group(6)))
            if row not in goals:
                goals.append(row)
        elif m.group(4).lower() == "штраф":
            row = (t, m.group(3), (m.group(7) or "").strip(" .,-"))
            if row[:2] not in [x[:2] for x in pens]:
                pens.append(row)
    goals.sort(key=lambda r: (r[0], r[2] + r[3]))
    pens.sort()
    if SE_OT.search(txt):
        period = max(period, 4)
    if SE_SO.search(txt):
        period = 5
    return {"period": period, "goals": goals, "pens": pens, "ours": "Салават" in txt}


def se_state(page, mid):
    """Статус и счёт нашего матча из данных страницы: code — not-started / finished / идёт, счёт, овертаймы."""
    for m in re.finditer(r'"id":%s,"date":"' % mid, page):
        seg = page[m.start():m.start() + 4000]
        nxt = re.search(r'"id":\d+,"date":"', seg[20:])
        if nxt:
            seg = seg[:nxt.start() + 20]
        st = re.search(r'"status":\{"code":"([^"]+)"', seg)
        sc = re.search(r'"homeScore":(\d+),"guestScore":(\d+),"scoreType":"([^"]*)","overtime":(\d+)', seg)
        if st:
            return {"code": st.group(1), "home": int(sc.group(1)) if sc else None, "guest": int(sc.group(2)) if sc else None,
                    "type": sc.group(3) if sc else "", "ot": int(sc.group(4)) if sc else 0}
    return None


def se_match_id(d, opp):
    """Номер матча в матч-центре «Спорт-Экспресса»: строка расписания клуба с нужной датой и соперником."""
    ids = load("seids")
    if d in ids:
        return ids[d]
    if time.time() - _se_try.get(d, 0) < 300:  # расписание не дёргаем чаще раза в 5 минут
        return None
    _se_try[d] = time.time()
    page = fetch(SE_SCHEDULE)
    stamp = f"{d[8:10]}.{d[5:7]}.{d[:4]}"
    for part in page.split(stamp)[1:]:
        nxt = re.search(r"\d{2}\.\d{2}\.\d{4}", part)
        row = part[:nxt.start()] if nxt else part[:6000]
        m = re.search(r"matchcenter/(\d+)", row)
        if not m or opp.split()[0] not in " ".join(text_lines(row)):
            continue
        pd, sal, _ = page_match(fetch(f"{SE}/hockey/L/matchcenter/{m.group(1)}/"))
        if pd == d and sal:
            with LOCK:
                ids[d] = m.group(1)
                save("seids")
            return m.group(1)
    return None


def club_board(name, rec, us, them):
    return (name, rec["o"], us, them) if rec.get("home") else (rec["o"], name, them, us)


def sal_board(g, us, them):
    return club_board("Салават Юлаев", g, us, them)


def score_notice(head, line, board):
    icon, title = head.split(" ", 1)
    return col.Card(icon, title).score(*board).build(head + "\n" + line)


def score_line(g, us, them):
    return f"Салават Юлаев {us}:{them} {g['o']}" if g.get("home") else f"{g['o']} {them}:{us} Салават Юлаев"


BOTLOG = []  # последние рассылки: что ушло и скольким дошло (без id и имён получателей) — для /api/public/status
_BOT_T0 = time.time()


def botlog_add(text, ok, fail, err=None):
    rec = {"t": int(time.time()), "text": text[:400], "ok": ok, "fail": fail}
    if err:
        rec["err"] = err
    with LOCK:
        if not BOTLOG:
            BOTLOG.extend(load("botlog").get("rows", []))
        BOTLOG.append(rec)
        del BOTLOG[:-300]
        load("botlog")["rows"] = list(BOTLOG)
        save("botlog")


# Персональные записи доступны только в личном чате. В публичный botlog попадают лишь суммы.
EVENTS = {"lineup": "Состав", "start": "Начало матча", "goal": "Голы и отмены", "pen": "Удаления",
          "period": "Периоды", "final": "Итог", "recap": "Подробный разбор", "chatinv": "Чат · приглашения и ответы"}
CLUBS = {"sal": "Салават", "toros": "Торос", "tolpar": "Толпар", "nat": "Россия"}


def team_events(key):
    if key == "nat":
        return {}
    return {ev: name for ev, name in EVENTS.items() if ev != "chatinv" or key in CHAT_KEYS}


def chosen_events(sb, key):
    if key == "nat":
        return set()
    custom = sb.get("events_" + key)
    if custom is not None:
        return set(custom).intersection(team_events(key))
    mode = team_mode(sb, key) if key != "sal" else ("all" if sb.get("goals", True) else "off")
    if mode != "all":
        return {"final"} if mode == "fin" else set()
    # Существующим подписчикам не включаем новые рассылки без их выбора.
    flags = {"start", "goal", "final"}
    flags.update(("pen", "chatinv"))
    if key == "sal":
        flags.update(("period", "recap"))
    return flags


def event_menu(uid, key):
    selected = chosen_events(load("subs").get(uid, {}), key)
    rows = [[{"text": ("✅ " if ev in selected else "▫️ ") + title,
              "callback_data": f"nt|{key}|{ev}.{int(ev not in selected)}"}] for ev, title in team_events(key).items()]
    rows.append([{"text": "← Все команды", "callback_data": "nt|menu|back"}])
    return (f"🔔 {CLUBS[key]} · выбрано {len(selected)} из {len(team_events(key))}\n"
            "Изменения сохраняются сразу. Состав и статистика приходят при наличии данных.",
            {"inline_keyboard": rows})


def event_setting(uid, key, ev, enabled):
    if key == "nat":
        return
    with LOCK:
        sb = load("subs").setdefault(uid, {"on": True, "ts": int(time.time())})
        for t in CHAT_FARM:
            sb.setdefault("m_" + t, team_mode(sb, t))
        flags = chosen_events(sb, key)
        (flags.add if enabled else flags.discard)(ev)
        sb.pop("saved_events_" + key, None)
        sb["events_" + key] = sorted(flags)
        if key == "sal":
            sb["goals"] = bool(flags)
        else:
            sb["m_" + key] = "off" if not flags else "fin" if flags == {"final"} else "all"
        if enabled:
            sb["on"] = True
        save("subs")


def optional_notice(key, kind, text, **extra):
    # Не посылаем в группы и не пишем пустую рассылку в журнал.
    if any(wants(sb, key, kind) for sb in list(load("subs").values())):
        push(text, groups=False, team=key, kind=kind, silent=True, **extra)


def record_delivery(text, team, kind, receipts):
    if not receipts:
        return
    with LOCK:
        rows = load("delivery").setdefault("rows", [])
        rows.append({"t": int(time.time()), "title": text.split("\n")[0][:85], "team": team or "sal",
                     "kind": kind, "ok": [uid for uid, value in receipts.items() if not value],
                     "failed": {uid: value for uid, value in receipts.items() if value}})
        del rows[:-100]
        save("delivery")


def ufa_time(ts):
    return datetime.fromtimestamp(ts, UFA).strftime("%d.%m %H:%M")


def check_message(uid):
    with LOCK:
        sb = load("subs").get(uid, {})
        lines = ["🔔 Моя подписка", "Включена" if sb.get("on") else "Выключена · включить /start",
                 "Напоминания о прогнозе · " + ("вкл" if remind_enabled(sb) else "выкл")]
        for key in CHAT_KEYS:
            name = CLUBS[key]
            selected = chosen_events(sb, key)
            lines.append(name + " — " + (", ".join(v.lower() for e, v in EVENTS.items() if e in selected) or "выкл"))
        for r in reversed(load("delivery").get("rows", [])):
            if uid in r["ok"] or uid in r["failed"]:
                lines += ["", ufa_time(r["t"]) + " · " + r["title"],
                          "Telegram принял сообщение" if uid in r["ok"] else "Без подтверждения · " + r["failed"][uid]]
                break
        else:
            lines.append("\nВ журнале ещё нет ваших рассылок.")
    lines.append("Настроить события — /settings. Бот не видит, прочитано ли сообщение.")
    return "\n".join(lines), {"inline_keyboard": [[{"text": "Проверить доставку", "callback_data": "nt|test|send"}]]}


def self_test(uid):
    with LOCK:
        checks = load("selftests")
        now = int(time.time())
        if now - checks.get(uid, 0) < 30:
            return "Проверка уже запущена. Повторить можно через 30 секунд."
        checks[uid] = now
        save("selftests")
    result = tg("sendMessage", chat_id=int(uid), text="🏒 Тестовое уведомление. Если видите этот текст, сообщение дошло.")
    return "Telegram принял тест" if (result or {}).get("ok") else "Нет подтверждения от Telegram"


def delivery_report():
    lines = ["📬 Последние рассылки · время Уфы"]
    with LOCK:
        rows = list(load("delivery").get("rows", []))
    for r in reversed(rows[-10:]):
        lines += ["", ufa_time(r["t"]) + " · " + r["title"],
                  f"Принято {len(r['ok'])} · без подтверждения {len(r['failed'])}"]
        for uid, why in list(r["failed"].items())[:8]:
            lines.append(f"Чат {uid} · {why[:64]}")
    return ("\n".join(lines) if rows else "Журнал пока пуст.")[:3900]


def live_warnings(now):
    warnings = []
    today = datetime.fromtimestamp(now, UFA).date()
    days = (today.isoformat(), (today - timedelta(days=1)).isoformat())
    games = calendar()
    game = games.get(days[0]) or {}
    if (game.get("kickoff") and not game.get("unknown_time") and -1800 <= now - game["kickoff"] < 0
            and not load("lineups").get(days[0], {}).get("ok")):
        warnings.append("Салават — за 30 минут до матча нет подтверждённой заявки")
    for key in CHAT_KEYS:
        live = dict(LIVE if key == "sal" else TL.get(key, {}))
        ko = live.get("kickoff")
        if not live.get("on") or (live.get("d") and live["d"] not in days) or (ko and now - ko > 5 * 3600):
            cal = games if key == "sal" else season_team(key)
            for day in days:
                game = cal.get(day) or {}
                expected = game.get("kickoff") or (ko_at(day, game["msk"]) if game.get("msk") else None)
                if (expected and not game.get("unknown_time") and 600 <= now - expected <= 3 * 3600
                        and not (key == "sal" and sal_finished(day))):
                    warnings.append(CLUBS[key] + " — матч по расписанию без трансляции")
                    break
            continue
        if live.get("fin") or not ko or not 600 <= now - ko <= 5 * 3600:
            continue
        if not live.get("period") or now - live.get("ts", 0) > 300:
            warnings.append(CLUBS[key] + " — нет свежего табло")
        elif live.get("sync") == "conflict" and now - live.get("conflict_since", now) > 120:
            warnings.append(CLUBS[key] + " — расходятся источники")
        elif not live.get("intermission") and now - live.get("activity", now) > 25 * 60:
            warnings.append(CLUBS[key] + " — 25 минут без изменений, проверьте эфир")
    return warnings


def server_panel():
    with LOCK:
        history = load("monitor")
        counts = history.get("counts", {})
        before = counts.get((datetime.now(UFA).date() - timedelta(days=1)).isoformat())
        count = sum(bool(v.get("on")) for v in load("subs").values())
        backup = history.get("backup")
        issues = history.get("issues", [])
        last = load("delivery").get("rows", [])[-1:]
    lines = ["", "🩺 Сервер работает · бот " + (RUN_VERSION or "—") + " · приложение " + (page_version() or "—"),
             f"Подписчики {count}" + (f" · со вчера {count - before:+d}" if before is not None else ""),
             "Копия данных · " + (ufa_time(backup) if backup else "пока нет")]
    for key in CHAT_KEYS:
        l = dict(LIVE if key == "sal" else TL.get(key, {}))
        status = "завершён" if l.get("fin") else "в эфире" if l.get("period") else "ожидание"
        lines.append(CLUBS[key] + " · " + (f"{status} {l.get('us', 0)}:{l.get('them', 0)}" if l.get("on") else "нет матча"))
        if l.get("sources"):
            lines.append(" · ".join(s["name"] + " " + s["score"] for s in l["sources"]))
    for r in last:
        lines.append(f"Последняя рассылка · принято {len(r['ok'])}, без подтверждения {len(r['failed'])}")
    return "\n".join(lines + ["⚠️ " + s for s in issues] + ["/delivery — журнал · /check — тест"])


def daily_backup(now):
    # Сервису разрешена запись только в ZV_DATA. Архивируем JSON из корня без самих копий.
    import zipfile
    dest = os.path.join(DATA, "snapshots")
    os.makedirs(dest, mode=0o700, exist_ok=True)
    name = datetime.fromtimestamp(now, UFA).strftime("%Y-%m-%d.zip")
    path = os.path.join(dest, name)
    with LOCK:
        files = {f: open_bytes(os.path.join(DATA, f)) for f in os.listdir(DATA)
                 if f.endswith(".json") and not os.path.islink(os.path.join(DATA, f))}
    if not files:
        return
    with zipfile.ZipFile(path + ".tmp", "w", zipfile.ZIP_DEFLATED) as z:
        for f, data in files.items():
            json.loads(data)
            z.writestr(f, data)
    with zipfile.ZipFile(path + ".tmp") as z:
        if z.testzip():
            raise ValueError("Повреждён архив")
    os.replace(path + ".tmp", path)
    for old in sorted(f for f in os.listdir(dest) if re.fullmatch(r"\d{4}-\d\d-\d\d\.zip", f))[:-14]:
        os.unlink(os.path.join(dest, old))
    return True


def open_bytes(path):
    with open(path, "rb") as f:
        return f.read()


@RELEASE.work
def monitor_tick(now):
    day = datetime.fromtimestamp(now, UFA).date().isoformat()
    monitor = load("monitor")
    issues = live_warnings(now)
    if monitor.get("day") != day:
        try:
            if daily_backup(now):
                monitor.update(day=day, backup=int(now))
        except (OSError, ValueError, RuntimeError) as e:
            issues.append("Не создана резервная копия · " + type(e).__name__)
    with LOCK:
        rows = list(load("delivery").get("rows", []))
        recent = [r for r in rows if now - r["t"] < 900 and r["failed"]]
        if recent:
            issues.append("Есть сообщения без подтверждения Telegram · /delivery")
        counts = monitor.setdefault("counts", {})
        counts[day] = sum(bool(sb.get("on")) for sb in load("subs").values())
        for old in sorted(counts)[:-32]:
            del counts[old]
        # Один сигнал до исчезновения проблемы. Отложенные и отключённые не помечаем.
        announced = [s for s in monitor.get("announced", []) if s in issues]
        fresh = [s for s in issues if s not in announced]
        monitor["issues"] = issues
        owner = configured_owner()
        alert = owner and fresh and load("control").get("alerts", True) and now - monitor.get("last_alert", 0) >= 1800
        monitor["announced"] = issues if alert else announced
        if alert:
            monitor["last_alert"] = int(now)
        save("monitor")
    if alert:
        tg("sendMessage", chat_id=int(owner), text="⚠️ Проверка бота\n" + "\n".join(fresh))


def group_access_loop():
    # Отдельный поток: запросы прав не блокируют табло, рассылку или мониторинг.
    if not TOKEN:
        return
    while True:
        try:
            group_delivery.refresh(_THIS)
        except Exception as e:
            print("проверка прав в группах:", type(e).__name__, file=sys.stderr)
        time.sleep(600)


def monitor_loop():
    while True:
        try:
            monitor_tick(time.time())
        except Exception as e:
            print("мониторинг:", type(e).__name__, file=sys.stderr)
        time.sleep(60)


def wants(sb, team, kind):
    """Прислать ли подписчику: «Салават» — «Матч онлайн» (/goals); другие команды — режим из /settings: все голы, только итог, выкл."""
    if team == "nat" or not sb.get("on"):
        return False
    if kind == "news":  # объявление владельца (news.json) — всем, у кого бот включён
        return True
    if kind == "move":  # вызовы между «Салаватом», «Торосом» и «Толпаром» — свой переключатель в /settings
        return sb.get("mv", True)
    if kind == "farmday":  # утренняя сводка: как сыграли игроки «Салавата» в «Торосе» и «Толпаре»
        return sb.get("fd", True)
    if kind in EVENTS:
        return kind in chosen_events(sb, team or "sal")
    if not team or team == "sal":
        return sb.get("goals", True)
    m = team_mode(sb, team)
    return m == "all" or (m == "fin" and kind == "final")


_LIVE_PUSH = {team: threading.Lock() for team in CLUBS}


@RELEASE.work
def push(text, silent=False, groups=True, team=None, kind=None, gextra=None, about=None, goal=None, delivery_key=None, variants=None, **extra):
    """Сообщение всем, у кого включён «Матч онлайн» (включён по умолчанию, выключается /goals), и в чаты болельщиков.
    about — о каких игроках сообщение (полные имена; для гола «Салавата» — автор, как на сайте): его получат и те, у кого
    этот игрок в «Моих игроках», даже если такие сообщения у них выключены.
    Шлёт в 4 потока (до ~25 сообщений в секунду, лимит Telegram — 30), чтобы последний подписчик не ждал минуту.
    Возвращает [(чат, номер сообщения)]."""
    if team == "nat":  # до создания задания, групп и обработки избранных игроков
        return []
    if kind in ("goal", "pen"):
        urgent = SendSlots.EVENT
    elif kind in ("start", "period", "final"):
        urgent = SendSlots.LIVE
    else:
        urgent = SendSlots.OTHER
    # Не даём голу обогнать уже начатое сообщение о старте своего матча.
    # В общий лимит одновременно попадают разные клубы и фоновые операции.
    with _LIVE_PUSH[team or "sal"] if urgent else nullcontext():
        return _push_batch(text, silent, groups, team, kind, gextra, about, goal, delivery_key, variants, extra, urgent)


def _push_batch(text, silent, groups, team, kind, gextra, about, goal, delivery_key, variants, extra, urgent):
    uids = [uid for uid, sb in list(load("subs").items()) if wants(sb, team, kind)
            or (variants and uid in variants and sb.get("on"))
            or (about and fav_hit(sb, about) and not (kind in EVENTS and "events_" + (team or "sal") in sb))]
    photo_announcement = kind == "news" and bool(delivery_key)
    if photo_announcement:
        # Только канонические личные адреса, даже если в subs попала группа.
        uids = [u for u in uids if re.fullmatch(r"[1-9][0-9]{0,15}", u)]

    errs, receipts = [], {}
    target = (team or "sal", *goal) if goal else None
    if target:
        delivery_key = _notice_key(*target)
    with LOCK:
        chats = [cid for cid, gr in load("groups").items() if gr.get("on")] if groups and delivery_key else []
        job = delivery_begin(delivery_key, uids + chats)
        if job is not None:
            if job.get("done"):
                prev = load("goal_notices").get(delivery_key, {}) if target else {}
                return [[int(uid), m[0]] for uid, m in prev.get("sent", {}).items()]
            old = set(job["targets"])
            uids = [u for u in uids if u in old]
    video = None
    if target:
        with LOCK:
            video = dict(file=_goal_file(*target), sent=set(), owner=configured_owner(), done=threading.Event())
            _GOAL_SENDING[target] = video

    def one(uid):
        body, params = (variants or {}).get(uid, (text, extra))
        if urgent:
            params = dict(params, _urgent=urgent)
        r = deliver_once(job, int(uid), body, silent, video, params)
        if not photo_announcement and r and r.get("error_code") == 403:
            set_sub(uid, False)
        mid = ((r or {}).get("result") or {}).get("message_id")
        if mid and video and uid == video["owner"]:
            with LOCK:
                video["mid"] = mid
        time.sleep(0.05)
        if not mid:
            errs.append(send_error(r))
        receipts[uid] = "" if mid else send_error(r)[:96]
        return [int(uid), mid] if mid else None

    try:
        with ThreadPoolExecutor(max_workers=4) as ex:
            out = [x for x in ex.map(one, uids) if x]
        n_ok = len(out)
        group_extra = extra if gextra is None else gextra
        if groups:
            out += group_push(text, silent=silent, log=True, video=video, job=job, _urgent=urgent, **group_extra)
        if target and out:
            try:
                _remember_goal(target, text, out, extra, group_extra, about, video)
            except Exception as e:
                print("журнал повторов:", type(e).__name__, file=sys.stderr)
        delivery_end(job, news=photo_announcement)
    finally:
        if target:
            with LOCK:
                _GOAL_SENDING.pop(target, None)
                video["done"].set()
    try:
        record_delivery(text, team, kind, receipts)
        botlog_add(text, n_ok, len(uids) - n_ok, sorted(set(errs))[:3] or None)
    except Exception as e:
        print("журнал рассылок:", e, file=sys.stderr)
    return out


FAV_MAX = 15


def fav_hit(sb, about):
    """Есть ли среди «Моих игроков» подписчика (sb["fav"], бот включён) кто-то из about: полное имя — точно, иначе по фамилии."""
    fav = sb.get("fav") or []
    if not sb.get("on") or not fav:
        return False
    for a in about:
        if " " in a and not re.search(r"\b[А-ЯЁA-Z]\.", a):
            if any(nk(f) == nk(a) for f in fav):
                return True
        elif any(same_sur(f, a) for f in fav):
            return True
    return False


def fav_names():
    """Кого можно добавить в «Мои игроки»: игроки «Салавата» (RAW и вратари GAMES) и «Тороса» и «Толпара» — ключ nk → полное имя."""
    D = moves_data() or {}
    out = dict(D.get("names") or {})
    for k in (D.get("farm") or {}):
        for n, r in D["farm"][k].items():
            out.setdefault(n, r["name"])
    return out


def set_fav(uid, b):
    """POST /api/fav {"name", "on"}: добавить игрока в «Мои игроки» или убрать. Добавил — бот включается."""
    name, on = str((b or {}).get("name") or ""), bool((b or {}).get("on"))
    names = fav_names()
    if on and nk(name) not in names:
        return 400, {"error": "нет такого игрока"}
    with LOCK:
        sb = load("subs").setdefault(uid, {"ts": int(time.time())})
        fav = [x for x in sb.get("fav") or [] if nk(x) != nk(name)]
        if on:
            if len(fav) >= FAV_MAX:
                return 400, {"error": f"не больше {FAV_MAX} игроков"}
            fav.append(names[nk(name)])
            sb["on"] = True
        sb["fav"] = fav
        save("subs")
    return 200, {"fav": fav}


def goal_time(t):
    """Время гола: минута матча и время внутри периода — «7:55 (1-й период)», «27:18 (2-й период, 7:18)»."""
    if t > 3600:
        p, r = "овертайм", t - 3600
    else:
        n = min(3, (t - 1) // 1200 + 1) if t > 0 else 1
        p, r = f"{n}-й период", t - (n - 1) * 1200
    if p == "1-й период":
        return f"{t // 60}:{t % 60:02d} (1-й период)"
    return f"{t // 60}:{t % 60:02d} ({p}, {r // 60}:{r % 60:02d})"


def goal_text(g, head, us, them, who, t, ast, shootout=False):
    """Сообщение о голе — одинаковое для наших шайб и шайб соперника: автор, передачи, время."""
    original = f"{head}\n{score_line(g, us, them)}\n🏒 {who}{' (' + ', '.join(ast) + ')' if ast else ''}\n⏱ {goal_time(t)}"
    if shootout:
        card = col.Card("🎯", "Победный буллит").score(*sal_board(g, us, them))
        if who:
            card.blank().line(who, bold=True)
        return card.build(original)
    own = head.startswith("🚨")
    title = "Гол «Салавата»" if own else f"Гол «{g['o']}»"
    title += " в овертайме" if t > 3600 else ""
    return col.goal(original, title + ("!" if own else ""), sal_board(g, us, them), who, ast, t)


# Приватные квитанции к голам живут отдельно от ленты и публичного журнала.
# На одну команду одновременно правим либо авторов, либо видео: новая подпись не затрёт передачи.
_GOAL_LOCK = {team: threading.Lock() for team in CLUBS}
_GOAL_SENDING = {}  # Владелец может ответить раньше, чем рассылка дошла до последнего подписчика.
_NOTICE_TTL = 7 * 86400


def _notice_key(team, d, us, them):
    return f"{team}|{d}|{us}|{them}"


def _goal_file(team, d, us, them):
    try:
        item = goal_media.lookup(_THIS, team, d, us, them)
        if item.get("file_id"):
            return item["file_id"]
        if APP.startswith("https://") and goal_media._available(_THIS, item):
            return APP + "/api/public/goal/" + item["id"] + ".mp4"
        return ""
    except Exception as e:
        print("повтор гола:", type(e).__name__, file=sys.stderr)
        return ""


def _video_tag(file_id):
    return hashlib.sha256(file_id.encode()).hexdigest()[:16] if file_id else ""


def _remember_goal(target, text, msgs, extra, group_extra, about, video):
    now = int(time.time())
    tag = _video_tag(video["file"])
    sent = {str(cid): [mid, tag if cid in video["sent"] else ""] for cid, mid in msgs}
    with LOCK:
        rows = load("goal_notices")
        for k in [k for k, r in rows.items() if now - r["at"] > _NOTICE_TTL]:
            del rows[k]
        rows[_notice_key(*target)] = dict(at=now, text=str(text), sent=sent, about=about,
                                         view=col.payload(dict(caption=text)),
                                         extra=extra, group=group_extra)
        save("goal_notices")


def replay_target(chat_id, message_id):
    """Только ответ на конкретное сообщение в том же чате. Номер локален для чата."""
    with LOCK:
        for target, job in _GOAL_SENDING.items():
            if job["owner"] == str(chat_id) and message_id and job.get("mid") == message_id:
                return target
        for key, r in reversed(load("goal_notices").items()):
            msg = r["sent"].get(str(chat_id))
            if msg and msg[0] == message_id and time.time() - r["at"] <= _NOTICE_TTL:
                team, d, us, them = key.split("|")
                return team, d, int(us), int(them)


def replay_known(team, d, us, them):
    with LOCK:
        if (team, d, us, them) in _GOAL_SENDING:
            return True
        r = load("goal_notices").get(_notice_key(team, d, us, them))
        return bool(r and time.time() - r["at"] <= _NOTICE_TTL)


def goal_edit_allowed(uid, team, notice):
    if team == "nat":
        return False
    if int(uid) < 0:
        return bool(load("groups").get(uid, {}).get("on"))
    sb = load("subs").get(uid, {})
    return wants(sb, team, "goal") or ("events_" + team not in sb and fav_hit(sb, notice.get("about") or []))


def replay_attached(team, d, us, them):
    """Добавить ролик в уже пришедшее сообщение. Новый пуш и новая аудитория исключены."""
    with LOCK:
        job = _GOAL_SENDING.get((team, d, us, them))
    if job:  # Ждёт только фоновый поток обработки ролика. Вебхук и матч продолжают работу.
        job["done"].wait()
    if team in CHAT_FARM and sal_priority(time.time()):
        return 0
    with _GOAL_LOCK[team]:
        file_id = _goal_file(team, d, us, them)
        r = load("goal_notices").get(_notice_key(team, d, us, them))
        if not file_id or not r or time.time() - r["at"] > _NOTICE_TTL or len(r["text"]) > 1024:
            return 0
        tag = _video_tag(file_id)
        media = dict(type="video", media=file_id, supports_streaming=True, **r.get("view", {"caption": r["text"]}))
        edits = []
        for uid, msg in r["sent"].items():
            if msg[1] == tag:
                continue
            if goal_edit_allowed(uid, team, r):
                edits.append((int(uid), msg))

        def attach(item, first=False):
            nonlocal media
            cid, msg = item
            result = tg("editMessageMedia", chat_id=cid, message_id=msg[0], media=media,
                        **(r["group"] if cid < 0 else r["extra"])) or {}
            # Однократная загрузка с нашего HTTPS-сервера. Для остальных Telegram уже знает этот ролик.
            payload = result.get("result")
            if first and result.get("ok") and isinstance(payload, dict):
                reusable = (payload.get("video") or {}).get("file_id")
                if reusable:
                    media = dict(media, media=reusable)
            # После обрыва повторная правка того же сообщения безопасна.
            if result.get("ok") or "message is not modified" in str(result.get("description", "")).lower():
                return msg

        # Как и у исходной рассылки, не больше четырёх запросов в работе.
        # Общий темп правок и уведомлений ограничивает send_slot в tg().
        if not edits:
            return 0
        changed = []
        if len(edits) > 1 and file_id.startswith("https://"):
            first = attach(edits.pop(0), first=True)
            if first:
                changed.append(first)
        with ThreadPoolExecutor(max_workers=4) as ex:
            changed.extend(msg for msg in ex.map(attach, edits) if msg)
        if changed:
            with LOCK:
                for msg in changed:
                    msg[1] = tag
                save("goal_notices")
        return len(changed)


def _edit_goal(team, d, us, them, msgs, text):
    """Авторы и передачи в исходное сообщение. У части получателей мог остаться только текст."""
    with _GOAL_LOCK[team]:
        with LOCK:
            r = load("goal_notices").get(_notice_key(team, d, us, them))
            if r:
                r["text"] = str(text)
                r["view"] = col.payload(dict(caption=text))
                save("goal_notices")
        if not r:  # сообщение отправлено старой версией бота
            mk = chat_mk(d) if team == "sal" else chat_farm_mk(team, d) if team in CHAT_FARM else {}
            r = dict(sent={}, group=mk.pop("gextra", {}), extra=mk)
        for cid, mid in msgs:
            if not goal_edit_allowed(str(cid), team, r):
                continue
            msg = r["sent"].get(str(cid))
            extra = r["group"] if cid < 0 else r["extra"]
            if msg and msg[0] == mid and msg[1]:
                tg("editMessageCaption", chat_id=cid, message_id=mid, caption=text, **extra)
            else:
                tg("editMessageText", chat_id=cid, message_id=mid, text=text, **extra)


def _score_details(team, d, us, them, text):
    """Протокол догнал табло. Дополним первое сообщение без повторной рассылки."""
    with LOCK:
        r = load("goal_notices").get(_notice_key(team, d, us, them))
        msgs = [[int(uid), m[0]] for uid, m in r["sent"].items()] if r else []
    if msgs and r.get("text") != text:
        _edit_goal(team, d, us, them, msgs, text)
    return msgs


def _cancel_goal(team, d, us, them):
    """Новый гол с тем же счётом не должен получить старый повтор и старые квитанции."""
    with _GOAL_LOCK[team], LOCK:
        if load("delivery_runs").pop(_notice_key(team, d, us, them), None):
            save("delivery_runs")
        notice = load("goal_notices").pop(_notice_key(team, d, us, them), None)
        if notice:
            save("goal_notices")
        goal_media.cancel(_THIS, team, d, us, them)
        if team == "sal":
            goal_auto.block_cancelled(_THIS, d, us, them)
    # Счёт может повториться. В старом сообщении больше нельзя открывать этот повтор.
    if team == "sal" and notice:
        rows = notice.get("extra", {}).get("reply_markup", {}).get("inline_keyboard", [])
        keep = [[b for b in row if "#replay-" not in b.get("web_app", {}).get("url", "")] for row in rows]
        if rows != keep:
            for uid, msg in notice.get("sent", {}).items():
                if int(uid) > 0 and goal_edit_allowed(uid, team, notice):
                    tg("editMessageReplyMarkup", chat_id=int(uid), message_id=msg[0],
                       reply_markup={"inline_keyboard": [row for row in keep if row]})


def _correct_replays(team, d, st, home, gone):
    """Убираем привязки и задачи дописывания передач по отменённым голам."""
    for k in gone:
        h, a = map(int, k.split(":"))
        us, them = (h, a) if home else (a, h)
        _cancel_goal(team, d, us, them)
        if "pend" in st:
            st["pend"] = [p for p in st["pend"] if (p["us"], p["them"]) != (us, them)]
        for key in ("gm", "nat_messages"):
            st.get(key, {}).pop(k, None)


def _score_correction(team, d, st, home, h, a):
    if "agreed_scores" in st:
        us, them = (h, a) if home else (a, h)
        st["agreed_scores"] = [s for s in st["agreed_scores"] if s[0] <= us and s[1] <= them]
    gone = {k for k in st["goals"] if any(int(n) > end for n, end in zip(k.split(":"), (h, a)))}
    st["goals"] = [k for k in st["goals"] if k not in gone]
    # И на резервном табло мог быть повтор без рассылки (играл «Салават»).
    scores = [s for s in (st.get("last_score"), st.get("reserve_score")) if s]
    scores.extend(goal_media.scores(_THIS, team, d))
    with LOCK:
        for k in load("goal_notices"):
            if k.startswith(team + "|" + d + "|"):
                scores.append(tuple(map(int, k.split("|")[2:])))
    for us, them in scores:
        x, y = (us, them) if home else (them, us)
        if x > h or y > a:
            gone.add(f"{x}:{y}")
    goal_review.cancel(st, gone)
    _correct_replays(team, d, st, home, gone)
    if team == "sal":
        for name in ("protocol_goals", "srfeed"):
            if name in st:
                st[name] = st[name][:h+a]


def assists_tick(d, g, st, now):
    """Голы, у которых ещё нет передач: раз в 20 секунд спрашиваем Sports.ru и дописываем передачи в уже
    отправленные сообщения (сам гол уходит сразу, не дожидаясь их). Sports.ru иногда пишет о голе с опозданием,
    поэтому ищем 40 минут. Найденные передачи запоминаем — они попадут в итог матча."""
    keep = []
    for p in st.get("pend", []):
        if now - p["t0"] > 2400:
            continue
        if now - p.get("nt", 0) < 20:
            keep.append(p)
            continue
        p["nt"] = now
        ast = sr_assists(d, g, p["t"], p["who"])
        if not ast:
            keep.append(p)
            continue
        st.setdefault("ast", {})[f"{p['t']}|{p['who']}"] = ast
        text = goal_text(g, p["head"], p["us"], p["them"], p["who"], p["t"], ast)
        _edit_goal("sal", d, p["us"], p["them"], p["msgs"], text)
    st["pend"] = keep


def goals_list(d, g, st, rows, events=None):
    """Все шайбы матча для итогового сообщения: счёт, автор, передачи, время. Передачи — те, что уже нашли во время
    матча; для шайб без передач (наших и соперника) ещё раз смотрим трансляцию Sports.ru."""
    if not rows:
        return ""
    known = dict(st.get("ast", {}))
    need = [r for r in rows if f"{r[1]}|{r[2]}" not in known]  # и наши шайбы, и шайбы соперника
    if need:
        try:
            mid = sr_match_id(d, g["o"])
            sr = parse_goals(fetch(f"{SR}/hockey/match/{mid}/")) if mid else []
        except Exception as e:
            print("передачи к итогу:", e, file=sys.stderr)
            sr = []
        for k, t, who, *_ in need:
            for st_, sw, ast in sr:
                if abs(st_ - t) <= 90 and same_sur(sw, who) and ast:
                    known[f"{t}|{who}"] = sal_feed.clean_assists(ast, g["o"])
    out = []
    for k, t, who, mine, us, them in rows:
        ast = known.get(f"{t}|{who}", [])
        if events is not None:
            side = "Салават" if mine else g["o"] if mine is False else ""
            events.append((k, t, side, who, ast))
        mark = "🏒" if mine else "·"
        out.append(f"{mark} {k} {who}{' (' + ', '.join(ast) + ')' if ast else ''}, {t // 60}:{t % 60:02d}")
    return "Шайбы:\n" + "\n".join(out)


def ast_fill(d, g, st, rows, now):
    """Передачи для ленты в приложении — ко всем голам, и к тем, о которых бот не писал (подключился посреди матча).
    Sports.ru спрашиваем не чаще раза в минуту и только если у какого-то гола передач ещё нет."""
    known = st.setdefault("ast", {})
    need = [r for r in rows if f"{r[1]}|{r[2]}" not in known]
    if not need or now - st.get("astchk", 0) < 60:
        return
    st["astchk"] = now
    sr = []
    try:
        mid = sr_match_id(d, g["o"])
        sr = parse_goals(fetch(f"{SR}/hockey/match/{mid}/")) if mid else []
    except Exception as e:
        print("передачи для ленты (Sports.ru):", e, file=sys.stderr)
    try:
        sr += sm_goals(d)
    except Exception as e:
        print("передачи для ленты (Спорт Mail):", e, file=sys.stderr)
    for r in need:
        for st_, sw, ast in sr:
            if abs(st_ - r[1]) <= 90 and same_sur(sw, r[2]) and ast:
                known[f"{r[1]}|{r[2]}"] = sal_feed.clean_assists(ast, g["o"])
                break


# ---------- статистика по периодам: «Спорт-Экспресс» отдаёт накопленные цифры, период считаем разностью снимков
SE_STAT = (("sog", "Броски в створ"), ("pp", "Голы в большинстве"), ("hit", "Силовые приемы"), ("pim", "Штрафное время"))
# (ключ, значок, подпись) — порядок строк в сообщениях и в приложении; везде «Салават» первым
PER_ROWS = (("sog", "🎯", "Броски в створ"), ("pim", "⛔", "Штраф, мин"), ("pp", "⚡", "Голы в большинстве"),
            ("fo", "🔄", "Вбрасывания выиграны"), ("hit", "💥", "Силовые приёмы"), ("blk", "🛡", "Блоки"))


def _cells(row):
    return [re.sub(r"\s+", " ", _html.unescape(re.sub(r"(?s)<[^>]+>", " ", c))).strip() for c in re.findall(r"(?s)<t[dh][^>]*>(.*?)</t[dh]>", row)]


SE_REC = re.compile(r'"player":\{"id":(\d+),.{0,800}?"team":\{"id":\d+,"name":"([^"]+)".{0,300}?"paramsValue":\[(.*?)\]\}')
SE_PV = {"obstructionShots": "blk", "faceOff": "fo", "faceOffWinning": "won"}


def se_team_sums(page):
    """Игроки обеих команд из служебных данных страницы «Спорт-Экспресса» (в таблицах на странице видны только игроки
    «Салавата», а в данных — все): {команда: {n игроков, blk — блокированные броски, fo — вбрасывания, won — выиграно}}.
    Игрок учитывается один раз. Команды, где меньше 5 игроков с цифрами (лидеры, турнирная таблица), отбрасываем."""
    recs = {}
    for m in SE_REC.finditer(page):
        recs[(m.group(1), m.group(2))] = m.group(3)
    out = {}
    for (_, team), body in recs.items():
        d = out.setdefault(team, {"n": 0, "blk": 0, "fo": 0, "won": 0})
        d["n"] += 1
        for code, key in SE_PV.items():
            m = re.search(r'"code":"%s","value":(\d+)' % code, body)
            if m:
                d[key] += int(m.group(1))
    return {t: d for t, d in out.items() if d["n"] >= 5}


def parse_se_stats(page, name="Салават"):
    """Накопленная статистика матча со страницы «Спорт-Экспресса»: {ключ: [салават, соперник]}.
    Блок «Статистика матча» — по обеим командам (броски в створ, голы в большинстве, силовые, штраф).
    Блоки (БлБ — броски, которые заблокировали игроки команды) и вбрасывания (ВВбр — выиграно) — суммы по игрокам
    из служебных данных страницы, по обеим командам. Нет этих данных — запасной путь: таблицы игроков «Салавата»
    (блоки соперника тогда None, выиграно у соперника — всё, что не выиграли мы). Нет блока со статистикой
    (матч не начался) — None."""
    txt = re.sub(r"\s+", " ", " ".join(text_lines(page)))
    i = txt.find("Статистика матча")
    if i < 0:
        return None
    seg = txt[i:i + 600]
    head = seg[len("Статистика матча"):seg.find("Броски в створ")] if "Броски в створ" in seg else ""
    if name != "Салават" and name not in head:
        return None
    ours_first = head.strip().startswith(name)
    out = {}
    for key, label in SE_STAT:
        m = re.search(re.escape(label) + r"\s+(\d+)\s+(\d+)", seg)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            out[key] = [a, b] if ours_first else [b, a]
    if "sog" not in out:
        return None
    sums = se_team_sums(page)
    ours = next((d for t, d in sums.items() if t.startswith(name)), None)
    opps = [d for t, d in sums.items() if not t.startswith(name)]
    if ours and len(opps) == 1:
        out["blk"] = [ours["blk"], opps[0]["blk"]]
        if ours["fo"] and opps[0]["fo"]:
            out["fo"] = [ours["won"], opps[0]["won"]]
        return out
    if name != "Салават":
        return out
    blk = fo_all = fo_won = 0
    seen = False
    for t in re.findall(r"(?s)<table.*?</table>", page):
        rows = re.findall(r"(?s)<tr.*?</tr>", t)
        if not rows:
            continue
        hd = _cells(rows[0])
        if "БлБ" not in hd or "Вбр" not in hd or "ВВбр" not in hd:
            continue
        ib, ia, iw = hd.index("БлБ"), hd.index("Вбр"), hd.index("ВВбр")
        for r in rows[1:]:
            c = _cells(r)
            if len(c) != len(hd):
                continue
            seen = True
            num = lambda k: int(c[k]) if c[k].isdigit() else 0
            blk, fo_all, fo_won = blk + num(ib), fo_all + num(ia), fo_won + num(iw)
    if seen:
        out["blk"] = [blk, None]
        if fo_all:
            out["fo"] = [fo_won, fo_all - fo_won]
    return out


def per_delta(snaps, p):
    """Цифры за период p: снимок после периода минус снимок после предыдущего. Нет предыдущего (бот подключился
    посреди матча) — None: показываем только всего."""
    cur = snaps.get(str(p))
    if not cur:
        return None
    prev = snaps.get(str(p - 1)) if p > 1 else {}
    if prev is None:
        return None
    out = {}
    for k, v in cur.items():
        pv = prev.get(k, [None, None]) if p > 1 else [0, 0]
        out[k] = [None if x is None or y is None or x < y else x - y for x, y in zip(v, pv)]
    return out


def period_score(rows, p, final, shootout=False):
    """Счёт (наши, их) после периода p по голам матча; после овертайма — итоговый счёт без буллитов."""
    if p >= 4:
        # В итоговом счёте победителю серии добавлена одна шайба уже после ОТ.
        return (min(final),) * 2 if shootout else final
    before = [r for r in rows if r[1] <= p * 1200]
    return (before[-1][4], before[-1][5]) if before else (0, 0)


PER_TITLE = {1: "1-го периода", 2: "2-го периода", 3: "3-го периода", 4: "овертайма"}
PER_SHORT = {1: "1-й", 2: "2-й", 3: "3-й", 4: "ОТ"}
dash = lambda v: "—" if v is None else str(v)


def board_pair(g, pair):
    # Протокол хранит «мы, они». В сообщении все числа следуют за командами в шапке.
    return pair if g.get("home") else pair[::-1]


def sal_period_scores(g, rows, final, shootout, last):
    # Неполная хронология не доказывает даже нулей за первый период.
    play = (min(final),) * 2 if shootout else final
    if shootout and rows and rows[-1][1] == 3900 and len(rows) == sum(play) + 1:
        rows = rows[:-1]
    if (len(rows) != sum(play) or any(not r[1] for r in rows)
            or (rows and tuple(rows[-1][4:6]) != tuple(play))):
        return []
    return [(PERIOD_NAME[p], board_pair(g, period_score(rows, p, final, shootout))) for p in range(1, last + 1)]


def board_stats(rec, stats):
    return {k: board_pair(rec, stats[k]) for k, _, _ in PER_ROWS
            if stats.get(k) and any(v is not None for v in stats[k])}


def period_card(board, p, delta, total):
    card = col.Card("📊", "Итоги " + PER_TITLE[p]).score(*board)
    if delta:
        card.blank().line("За " + PERIOD_NAME[p].lower(), bold=True).stats(delta, PER_ROWS)
        if p > 1 and total:
            card.fold("С начала матча").stats(total, PER_ROWS)
    else:
        card.blank().line("С начала матча", bold=True).stats(total, PER_ROWS)
        card.line("Отдельных данных за период нет.")
    return card


def period_text(g, p, snaps, score):
    """Сводка за период и (в скобках) весь матч в порядке команд на табло."""
    d, tot = per_delta(snaps, p), snaps.get(str(p)) or {}
    lines = []
    for k, ic, name in PER_ROWS:
        if k not in tot:
            continue
        total = board_pair(g, tot[k])
        period = board_pair(g, d[k]) if d else None
        a = f"{dash(period[0])} : {dash(period[1])} " if period else ""
        lines.append(f"{ic} {name}: {a}({'всего ' if d else 'за матч '}{dash(total[0])} : {dash(total[1])})")
    order = "«Салават» : соперник" if g.get("home") else "Соперник : «Салават»"
    original = (f"📊 Итоги {PER_TITLE[p]}\n{score_line(g, *score)}\n\n" + "\n".join(lines)
            + (f"\n\n{order}. В скобках — за весь матч." if d else "\n\nПо периоду цифр нет (бот подключился позже), показан весь матч."))
    return period_card(sal_board(g, *score), p, board_stats(g, d or {}), board_stats(g, tot)).build(original)


def periods_table(g, snaps, rows, final, shootout=False):
    """Итог матча по периодам: одна строка на показатель — 1-й · 2-й · 3-й · ОТ · всего."""
    ps = {p: per_delta(snaps, p) for p in (1, 2, 3, 4) if str(p) in snaps}
    if not ps:
        return ""
    # Для итога достаточно последнего снимка. Пропущенный перерыв мешает
    # вычислить разность за период, но не отменяет накопленные цифры.
    total = snaps[str(max(ps))]
    out = []
    for k, ic, name in PER_ROWS:
        if k not in total:
            continue
        cells = []
        for p, v in ps.items():
            if v and k in v:
                a, b = board_pair(g, v[k])
                cells.append(f"{PER_SHORT[p]} {dash(a)}:{dash(b)}")
        t = board_pair(g, total[k])
        cells.append(f"всего {dash(t[0])}:{dash(t[1])}")
        out.append(f"{ic} {name}: " + " · ".join(cells))
    scores = []
    for p in ps:
        a, b = board_pair(g, period_score(rows, p, final, shootout))
        scores.append(f"{PER_SHORT[p]} {a}:{b}")
    sc = " · ".join(scores)
    so = "\nНичья в основное время и овертайме — победителя определила серия буллитов (её пришлём отдельно)." if shootout or final[0] == final[1] else ""
    original = f"📊 Итоги матча — сводка за весь матч\n{score_line(g, *final)}{so}\nСчёт после периодов: {sc}\n\n" + "\n".join(out) + (
        "\n\n«Салават» : соперник." if g.get("home") else "\n\nСоперник : «Салават».")
    card = col.Card("📊", "Статистика матча").score(*sal_board(g, *final))
    if so:
        card.line(so.strip())
    card.blank().line("За весь матч", bold=True).stats(board_stats(g, total), PER_ROWS)
    card.periods(sal_period_scores(g, rows, final, shootout, max(ps)))
    details = [(PERIOD_NAME[p], board_stats(g, v)) for p, v in ps.items() if v]
    return card.by_period(details, PER_ROWS).build(original)


def per_for_app(snaps, rows, final, now_stats=None, shootout=False):
    """Для приложения: ps — по периодам {p, sc: счёт после периода, v: цифры за период}, now — весь матч на сейчас."""
    ps = []
    for p in (1, 2, 3, 4):
        d = per_delta(snaps, p)
        if d:
            ps.append({"p": p, "sc": list(period_score(rows, p, final, shootout)), "v": d})
    if not ps and not now_stats and not snaps:
        return None
    return {"ps": ps, "now": now_stats or snaps.get(str(max((int(k) for k in snaps), default=0))) or {}}


BREAK_RE = re.compile(r"break|interm|pause|перерыв", re.I)
# коды статуса из скриптов «Спорт-Экспресса» (его матч-центр так называет состояния матча): период идёт — «1st-period»,
# «2st-period» (так и пишут), «3st-period», «overtime», «bullet_series»; перерыв — «break_first» … «break_fourth»
# (после овертайма), просто «break» — без номера
SE_BREAK_P = {"break_first": 1, "break_second": 2, "break_third": 3, "break_fourth": 4}
SE_CODE_P = {"1st-period": 1, "2st-period": 2, "3st-period": 3, "overtime": 4, "bullet_series": 5}


def period_tick(d, g, st, se, stt, rows, now, late):
    """Сводка по периоду: когда матч ушёл на перерыв (статус страницы) или начался следующий период — снимок
    накопленных цифр и сообщение «Итоги N-го периода». Снимок нужен и при подключении посреди матча: разности
    считаются от предыдущего снимка, а если его нет — шлём только цифры за матч."""
    snap = se.get("stats")
    code = stt.get("code") or ""
    if code and code not in st.setdefault("codes", []) and len(st["codes"]) < 12:
        st["codes"].append(code)  # какие статусы отдаёт страница — для проверки «перерыва»
    league = se.get("league")
    if code == "finished" or (not snap and not league):
        return
    cur, done = max(se["period"], SE_CODE_P.get(code, 0)), st.get("pdone", 0)
    target = None
    if code in SE_BREAK_P:  # номер перерыва известен точно — не зависим от разбора текста страницы
        target = SE_BREAK_P[code] if done < SE_BREAK_P[code] else None
    elif BREAK_RE.search(code) and 1 <= cur <= 3 and done < cur:
        target = cur
    if target is None and done < min(cur, 5) - 1 and done < 4:
        target = done + 1  # перерыв пропустили: период уже следующий
    if target is None:
        return
    if league:
        snap = league["snapshots"].get(str(target))
        if not snap or (target >= 3 and league["h"] != league["a"] and cur == target):
            return
    st.setdefault("snap", {})[str(target)] = snap
    st["pdone"] = target
    if late:
        return
    final = (rows[-1][4], rows[-1][5]) if rows else (0, 0)
    text = period_text(g, target, st["snap"], period_score(rows, target, final))
    if se.get("provisional"):
        text = col.note(text, "\nПредварительные данные «Спорт-Экспресса».")
    push(text, silent=True, kind="period",
         delivery_key=f"sal|{d}|stats|{target}")


def period_final(d, g, st, se, rows, us, them, now, late):
    """Конец матча: последний период берёт итоговые цифры страницы (они точнее снимка в перерыве). Если после него не
    было перерыва (матч закончился в основное время или голом в овертайме), сначала уходит его сводка, потом — одно
    сообщение «Итоги матча» за весь матч (по периодам и всего)."""
    snap = se.get("stats")
    if not snap:
        return
    shootout = se["period"] == 5 or "bul" in ((se.get("state") or {}).get("type") or "").lower()
    last = 4 if se["period"] >= 4 or shootout else 3
    sn = st.setdefault("snap", {})
    sent_last = st.get("pdone", 0) >= last  # сводка последнего периода уходит в перерыве после него; если перерыва не было — сейчас
    sn[str(last)] = snap
    st["pdone"] = last
    if late:
        return
    note = "\nПредварительные данные «Спорт-Экспресса»." if se.get("provisional") else ""
    if not sent_last:
        push(col.note(period_text(g, last, sn, period_score(rows, last, (us, them), shootout)), note), silent=True, kind="period",
             delivery_key=f"sal|{d}|stats|{last}")
    text = periods_table(g, sn, rows, (us, them), shootout)
    if text:
        push(col.note(text, note), silent=True, kind="recap", delivery_key=f"sal|{d}|stats|full")


def pen_seen(keys, t, who):
    """Это удаление уже было? Ключи «секунда|игрок». Страница пишет одного игрока по-разному: «Броссо Д.», «Devin Brosseau»,
    «Девин Броссо» — одно удаление, если та же секунда и та же фамилия (или одна запись латиницей, другая по-русски)."""
    cyr = lambda w: bool(re.search(r"[А-Яа-яЁё]", w))
    for k in keys:
        kt, kw = k.split("|", 1)
        if int(kt) == t and (kw == who or same_sur(kw, who) or cyr(kw) != cyr(who)):
            return True
    return False


def live_pens(raw, ours):
    """Удаления для ленты в приложении: без нулевых минут и без дублей одного удаления (страница иногда пишет
    игрока дважды: латиницей или «Фамилия И.» и полным именем по-русски)."""
    cyr = lambda w: bool(re.search(r"[А-Яа-яЁё]", w))
    out = []
    for t, who, why in sorted(raw):
        if t <= 0:
            continue
        dup = next((x for x in out if x["t"] == t and (same_sur(x["who"], who) or cyr(x["who"]) != cyr(who))), None)
        if dup:
            if (cyr(who), len(who)) > (cyr(dup["who"]), len(dup["who"])):
                dup["who"] = who
                dup["mine"] = is_ours(who, ours)
            dup["why"] = dup["why"] or why
            continue
        out.append({"t": t, "who": who, "why": why or "", "mine": is_ours(who, ours)})
    return out[-40:]


def live_set(d, g, now, us, them, period, feed, pens=None, st=None, x=None, per=None):
    """Состояние для /api/public/live: счёт, период, все голы с передачами и удаления — лента трансляции в приложении.
    x — как закончился матч: «Б» (буллиты), «ОТ» (овертайм) или "" (основное время)."""
    if pens is None:
        pens = LIVE.get("pens", []) if LIVE.get("d") == d else []
    st = st if st is not None else load("sent").get(d + "live", {})
    ast = st.get("ast", {})
    seen = st.setdefault("seen", {})  # когда событие появилось (время по часам) — для ленты чата матча

    def at(k, t):
        if k not in seen:
            guess = g["kickoff"] + min(t, 3600) // 1200 * 53 * 60 + min(t, 3600) % 1200 * 1.75 + max(0, t - 3600) * 1.5
            seen[k] = int(now if now - guess < 1800 else guess)  # бот подключился поздно — примерное время
        return seen[k]
    goals = [dict(f, a=ast.get(f"{f['t']}|{f['who']}", []), at=at(f"{f['t']}|{f['who']}", f["t"])) for f in feed[-30:]]
    pens = [dict(x, at=at(f"p|{x['t']}|{x['who']}", x["t"])) for x in (pens or [])]
    per = per or (LIVE.get("per") if LIVE.get("d") == d else None) or load("finals").get(d, {}).get("per")  # страница могла перестать отдавать цифры
    prev = dict(LIVE)
    LIVE.clear()
    if x is None:
        x = "Б" if period == 5 else "ОТ" if period == 4 else ""
    LIVE.update(on=True, d=d, o=g["o"], home=bool(g.get("home")), us=us, them=them, period=period, x=x,
                goals=goals, pens=pens, kickoff=int(g["kickoff"]),
                fin=bool(st.get("fin")), ts=int(now))
    LIVE.update(st.get("verification", {}))
    # Долгая игра, овертайм или буллиты сами по себе не означают финала.
    # Для старых страниц без статуса оставляем закрепление застывшего итога.
    if (now > g["kickoff"] + 4 * 3600 and not st.get("board_code") and us != them
            and prev.get("d") == d and (prev.get("us"), prev.get("them")) == (us, them)
            and now - prev.get("activity", now) > 3600):
        LIVE["fin"] = True
    feed_meta(LIVE, prev, now)
    if per:
        LIVE["per"] = per
    if LIVE["fin"] and x == "Б":
        LIVE["so"] = load("finals").get(d, {}).get("so") or so_winner(d, g, goals, None if us == them else us > them)
    if LIVE["fin"]:
        fix_tie(d, LIVE)
    if period or feed:
        sal_feed.remember(st, LIVE["us"], LIVE["them"], period or 1)
        goal_review.remember(st, feed, g.get("home"))
    if LIVE["fin"]:  # итог закрепляем: приложение показывает его, пока «Сборщик матча» не внесёт матч
        keep = {k: v for k, v in LIVE.items() if k not in ("on", "ts")}
        with LOCK:
            fins = load("finals")
            if {k: v for k, v in fins.get(d, {}).items() if k != "ts"} != keep:
                fins[d] = dict(keep, ts=int(now))
                save("finals")


def so_winner(d, g, goals, won):
    """Автор победного буллита. Трансляции пишут его голом на 65:00 («Гол! (3:2) Шайбу забросил Маджо М.»):
    берём из ленты, иначе со Спорт Mail, иначе с Sports.ru. Не нашли — None, попробуем при следующем опросе."""
    cands = [f["who"] for f in goals if f.get("t", 0) >= 3900]
    if not cands:
        try:
            cands = [w for t, w, _ in sm_goals(d) if t >= 3900]
        except Exception as e:
            print("победный буллит (Спорт Mail):", e, file=sys.stderr)
    if not cands:
        try:
            mid = sr_match_id(d, g["o"])
            cands = [w for t, w, _ in parse_goals(fetch(f"{SR}/hockey/match/{mid}/")) if t >= 3900] if mid else []
        except Exception as e:
            print("победный буллит (Sports.ru):", e, file=sys.stderr)
    if not cands:
        return None
    who = cands[-1]
    mine = is_ours(who, our_surnames())
    if mine is None and won is None:
        return None  # счёт ещё равный и принадлежность игрока неизвестна, проверим позже
    return {"who": who, "mine": won if mine is None else mine}


def fix_tie(d, rec):
    """Матч окончен, а счёт ничейный — значит, всё решила серия буллитов, которую лента не видит (04.12: страница
    отдала 2:2 и «овертайм»). Победителя и счёт берём по автору победного буллита. Не нашли — оставляем как есть."""
    if not rec.get("fin") or rec.get("us") != rec.get("them"):
        return False
    so = rec.get("so") or so_winner(d, {"o": rec.get("o", "")}, rec.get("goals", []), None)
    if not so or so.get("mine") is None:
        return False
    rec["x"], rec["so"] = "Б", so
    if so["mine"]:
        rec["us"] += 1
    else:
        rec["them"] += 1
    return True


_tie_try = {}
PIN_H = 48  # сколько часов после начала матча держать закреплённый итог


def live_pinned(now):
    """Закреплённый итог последнего матча (счёт, буллиты/овертайм, голы) — до 48 часов после начала."""
    fins = load("finals")
    d = max((k for k, f in fins.items() if now - f.get("kickoff", 0) < PIN_H * 3600), default=None)
    if d and fins[d].get("us") == fins[d].get("them") and now - _tie_try.get(d, 0) > 120:
        _tie_try[d] = now  # ничья в закреплённом итоге: раз в 2 минуты ищем автора победного буллита
        with LOCK:
            if fix_tie(d, fins[d]):
                fins[d]["ts"] = int(now)
                save("finals")
    LIVE.clear()
    if d:
        LIVE.update(fins[d], on=True, fin=True, kept=True)
    else:
        LIVE["on"] = False


SM = "https://sportmail.ru"
SM_TEAM = SM + "/team/534/"  # «Салават Юлаев» на Спорт Mail


def sm_match_url(d):
    """Страница матча на Спорт Mail: ищем на странице «Салавата» ссылку на матч с этой датой, проверяем и запоминаем.
    Спорт Mail ведёт текстовую трансляцию с передачами, когда у Sports.ru её нет (29.11 со СКА)."""
    ids = load("smids")
    if d in ids:
        return ids[d]
    dd = f"{d[8:10]}.{d[5:7]}.{d[:4]}"
    page = fetch(SM_TEAM)
    urls = []
    for m in re.finditer(r'"url":"(https://sportmail\.ru/hockey-khl/\d+/match/\d+/)"', page):
        if f'"date":"{dd}"' in page[m.end():m.end() + 400]:
            urls.append(m.group(1))
    for u in list(dict.fromkeys(urls))[:5]:
        try:
            mp = fetch(u)
        except Exception:
            continue
        if dd in mp and "/team/534/" in mp:
            with LOCK:
                ids[d] = u
                save("smids")
            return u
    return None


def parse_sm(page):
    """Голы из текстовой трансляции Спорт Mail: [(секунда, автор, [ассистенты])]. Строка выглядит так:
    5:19 «Гол! (1:0) Шайбу забросил Журавлев Ю. (Голдобин Н., Дишковский Н.)»."""
    out = []
    for chunk in page.split('data-qa="TranslationTableRow"')[1:]:
        chunk = chunk.split("</article>")[0]
        tm = re.search(r"<time[^>]*>\s*(\d{1,3}):(\d{2})\s*</time>", chunk)
        if not tm:
            continue
        txt = re.sub(r"\s+", " ", _html.unescape(re.sub(r"(?s)<!--.*?-->|<[^>]+>", " ", chunk))).strip()
        m = re.search(r"Гол!.*?Шайбу забросил\s+(.+?)(?:\s*\(([^()]*)\))?\s*$", txt)
        if not m:
            continue
        who = m.group(1).strip()
        ast = [a.strip() for a in (m.group(2) or "").split(",") if a.strip()]
        out.append((int(tm.group(1)) * 60 + int(tm.group(2)), who, ast))
    return sorted(out)


def sm_goals(d):
    u = sm_match_url(d)
    return parse_sm(fetch(u)) if u else []


def sr_assists(d, g, t, who):
    """Передачи к голу из трансляции Sports.ru, если она уже успела написать о нём."""
    try:
        mid = sr_match_id(d, g["o"])
        if mid:
            for st, sw, ast in parse_goals(fetch(f"{SR}/hockey/match/{mid}/")):
                if abs(st - t) <= 90 and same_sur(sw, who) and ast:
                    return sal_feed.clean_assists(ast, g["o"])
    except Exception as e:
        print("передачи:", e, file=sys.stderr)
    try:
        for st, sw, ast in sm_goals(d):
            if abs(st - t) <= 90 and same_sur(sw, who) and ast:
                return ast
    except Exception as e:
        print("передачи (Спорт Mail):", e, file=sys.stderr)
    return []


def sal_live_game(now):
    # Время начала хранится по Москве. В Уфе овертайм или буллиты могут перейти на следующий день.
    day = datetime.fromtimestamp(now, UFA).date()
    games = calendar()
    for d in (day.isoformat(), (day - timedelta(days=1)).isoformat()):
        g = games.get(d)
        if not g or g.get("unknown_time"):
            continue
        end = 4 if d in load("finals") else 12
        if -300 <= now - g["kickoff"] <= end * 3600:
            return d, g
    return None, None


@RELEASE.work
def live_tick(now):
    d, g = sal_live_game(now)
    if not g:
        live_pinned(now)
        return False
    sent = load("sent")
    st = sent.get(d + "live")
    late = st is None and now - g["kickoff"] > 900  # сервер запустили посреди матча: старое не рассылаем
    if st is None:
        st = {"kick": False, "p": 0, "goals": [], "src": "", "down": 0, "catch": not late}
    st.setdefault("pens", [])
    st.setdefault("pend", [])
    teams = f"Салават Юлаев — {g['o']}" if g.get("home") else f"{g['o']} — Салават Юлаев"
    if not st["kick"] and not st.get("fin") and now >= g["kickoff"]:
        st["kick"] = True
        if not late:
            text = col.Card("🏒", "Матч начинается!").teams(*sal_board(g, 0, 0)[:2])
            push(text.build(f"🏒 Матч начинается!\n{teams}"), kind="start", delivery_key=f"sal|{d}|start", **chat_mk(d))
    def express():
        mid = se_match_id(d, g["o"])
        if not mid:
            return None
        page = fetch(f"{SE}/hockey/L/matchcenter/{mid}/")
        parsed = parse_se(page)
        if not parsed["ours"]:
            return None
        parsed["state"] = se_state(page, mid)
        try:
            parsed["stats"] = parse_se_stats(page)
        except (ValueError, TypeError, KeyError):
            parsed["stats"] = None
        return parsed

    jobs = {"СЭ": express}
    if now >= g["kickoff"]:
        jobs["КХЛ"] = lambda: khl_live.read(d, g)
        jobs.update(extra_sources("sal", d, g["o"]))
    responses = read_sources("sal", d, jobs)
    live = dict(LIVE) if LIVE.get("d") == d and LIVE.get("ts", 0) <= now else {}
    if not live:
        goal_review.reset(st)
    prior = sal_feed.prior_score(st, live, g["home"])
    se, fallback = sal_feed.select(st, responses, prior, g["home"], now, choose_board, SE_CODE_P, SE_BREAK_P)
    verification = st["verification"]
    code = ((se or {}).get("state") or {}).get("code")
    league = (se or {}).get("league")
    if se and now >= g["kickoff"] - 60:
        home = bool(g.get("home"))
        rows = []  # (ключ, секунда, автор, наш ли гол, наши, их)
        ph = pa = 0
        for t, who, h, a in se["goals"]:
            mine = (h > ph) == home if (h > ph) != (a > pa) else None
            ph, pa = h, a
            us, them = (h, a) if home else (a, h)
            rows.append((f"{h}:{a}", t, who, mine, us, them))
        srfeed = st.get("srfeed") or []
        if verification.get("correction"):
            st.update(src="se", lag=0)
        elif st["src"] == "sr" and srfeed and len(rows) >= len(srfeed) and all(
                (r[4], r[5]) == (f["us"], f["them"]) for r, f in zip(rows, srfeed)):
            # Протокол догнал Sports.ru. Старые голы уже уведомлены, поэтому
            # принимаем их ключи по хронологии счёта, даже если автор уточнён.
            st.update(src="se", goals=[r[0] for r in rows[:len(srfeed)]], lag=0)
        elif st["src"] != "sr" or not srfeed:
            st["src"] = "se"
        # «Спорт-Экспресс» иногда отстаёт на десятки минут (26.11: 0:1 при счёте 1:2). Раз в 30 секунд сверяемся
        # с Sports.ru: если там два раза подряд больше голов, берём их оттуда, пока СЭ не догонит.
        if (st["src"] == "se" and not league and not late and not st.get("fin") and not verification.get("correction")
                and code != "finished" and now - st.get("srchk", 0) >= 30):
            st["srchk"] = now
            try:
                smid = sr_match_id(d, g["o"])
                srg = [x for x in parse_goals(fetch(f"{SR}/hockey/match/{smid}/")) if x[0] <= 3900] if smid else []
            except Exception as e:
                print("сверка с Sports.ru:", e, file=sys.stderr)
                srg = []
            st["lag"] = st.get("lag", 0) + 1 if len(srg) > len(rows) else 0
            if st["lag"] >= 2:
                st["src"] = "sr"
                with LOCK:  # голы, о которых уже написали, второй раз не шлём
                    sent[d + "goals"] = [f"{t}|{w}" for t, w, _ in srg[:len(st["goals"])]]
                    save("sent")
                print("матч онлайн: Спорт-Экспресс отстал, голы — со Sports.ru", file=sys.stderr)
        if se["period"] > st["p"]:
            p = se["period"]
            st["p"] = p
            if not late and not st.get("fin") and code != "finished":
                src_rows = [(None, f["t"], f["who"], f["mine"], f["us"], f["them"]) for f in st.get("srfeed", [])] if st["src"] == "sr" else rows
                before = [r for r in src_rows if r[1] <= (p - 1) * 1200] if p < 5 else src_rows
                us, them = (before[-1][4], before[-1][5]) if before else (0, 0)
                head = {4: "⏱ Начался овертайм!", 5: "🎯 Серия буллитов!"}.get(p, f"▶️ Начался {p}-й период")
                push(score_notice(head, score_line(g, us, them), sal_board(g, us, them)), kind="period",
                     delivery_key=f"sal|{d}|period|{p}")
        if st["src"] == "se":
            if verification.get("correction"):
                h, a = se["goals"][-1][2:] if rows else (0, 0)
                _score_correction("sal", d, st, home, h, a)
                st["reserve_total"] = min(st.get("reserve_total", 0), h + a)
                st["corrections"] = st.get("corrections", 0) + 1
                if not late:
                    us, them = (h, a) if home else (a, h)
                    push(score_notice("❌ Гол отменён", score_line(g, us, them), sal_board(g, us, them)), kind="goal",
                         delivery_key=f"sal|{d}|cancel|{st['corrections']}")
            if league:
                st["pend"] = []
            for i, (key, t, who, mine, us, them) in enumerate(rows):
                known = key in st["goals"]
                if not known:
                    st["goals"].append(key)
                ast = []
                if league:
                    ast = league["goals"][i]["a"]
                    st.setdefault("ast", {})[f"{t}|{who}"] = ast
                if late or (known and not league) or goal_review.repeated(st, key, t):
                    continue
                ot = " В ОВЕРТАЙМЕ" if t > 3600 else ""
                head = f"🚨 ГОЛ «САЛАВАТА»{ot}!" if mine else f"Гол {g['o']}{ot.lower()}"
                deciding = t == 3900 and se.get("period") == 5 and i == len(rows) - 1
                text = goal_text(g, head, us, them, who, t, ast, shootout=deciding)
                # Исправление времени, автора или передач меняет только существующее сообщение.
                if known or st.get("fin") or us + them <= st.get("reserve_total", 0):
                    msgs = _score_details("sal", d, us, them, text)
                else:
                    msgs = push(text, silent=mine is False, kind="goal", goal=(d, us, them), **sal_goal_mk(d, us, them))
                if not league and not st.get("fin"):
                    st["pend"].append({"t": t, "who": who, "head": head, "us": us, "them": them, "msgs": msgs, "t0": now})
            st.pop("reserve_score", None)
        # удаления обеих команд
        ours = our_surnames()
        fin_now = st.get("fin") or (se.get("state") or {}).get("code") == "finished"
        penalties = st["protocol_pens"] if league else sal_feed.penalties(st, live_pens(se.get("pens", []), ours))
        for pen in penalties:
            t, who, why = pen["t"], pen["who"], pen["why"]
            k = f"{t}|{who}"
            if pen_seen(st["pens"], t, who):
                if k not in st["pens"]:
                    st["pens"].append(k)
                continue
            newest = max((int(x.split("|", 1)[0]) for x in st["pens"]), default=0)
            st["pens"].append(k)
            # после сирены и для удалений, которые старше уже присланных больше чем на 5 минут, не шлём: это не новость,
            # а страница переписала протокол (06.12 после игры пачкой пришли все удаления матча второй раз)
            if late or fin_now or t < newest - 300 or (t >= 3600 and code in SE_BREAK_P):
                continue
            mine = pen["mine"]
            team = " («Салават Юлаев»)" if mine else f" ({g['o']})" if mine is False else ""
            original = f"⛔ Удаление{team}\n{who}{' — ' + why if why else ''}, {t // 60}:{t % 60:02d}"
            side = "Салават Юлаев" if mine else g["o"] if mine is False else ""
            push(col.penalty(original, side, pen), silent=mine is False, kind="pen")
        if st["pend"]:
            assists_tick(d, g, st, now)
        try:
            period_tick(d, g, st, se, se.get("state") or {}, rows, now, late)
        except Exception as e:
            print("итоги периода:", e, file=sys.stderr)
        if st["src"] == "sr" and st.get("srfeed"):  # первый ответ Sports.ru ещё может не прийти
            rows = [(f"{f['us']}:{f['them']}" if home else f"{f['them']}:{f['us']}", f["t"], f["who"], f["mine"], f["us"], f["them"])
                    for f in st.get("srfeed", [])]
        us, them = (rows[-1][4], rows[-1][5]) if rows else (0, 0)
        try:
            ast_fill(d, g, st, rows, now)
        except Exception as e:
            print("передачи для ленты:", e, file=sys.stderr)
        stt = se.get("state") or {}
        if st.get("catch") is not True and not st.get("fin") and stt.get("code") != "finished":
            # бот подключился посреди матча: старые события по одному не шлём, но одно сообщение с текущим счётом
            # и всеми шайбами — чтобы подписчики не остались без трансляции; дальше всё как обычно
            st["catch"] = True
            per = PERIOD_NAME.get(se["period"], "")
            events = []
            glist = goals_list(d, g, st, rows, events)
            original = (f"📡 Матч онлайн подключился{(' — ' + per) if per else ''}\n{score_line(g, us, them)}"
                        + (f"\n{glist}" if glist else ""))
            card = col.Card("📡", "Матч онлайн подключился").score(*sal_board(g, us, them))
            if per:
                card.line(per)
            push(card.goals(events).build(original), kind="start")
        fx = None
        if stt.get("code") == "finished":
            # СЭ может вернуть только голы до серии. На каждом опросе учитываем
            # также итоговое табло, иначе следующий тик затрёт счёт после буллитов.
            fx = "Б" if se["period"] == 5 or "bul" in (stt.get("type") or "").lower() else "ОТ" if se["period"] == 4 or stt.get("ot") else ""
            if stt.get("home") is not None and stt.get("guest") is not None:
                us, them = (stt["home"], stt["guest"]) if home else (stt["guest"], stt["home"])
            if us == them:
                saved = load("finals").get(d, {})
                if saved.get("x") == "Б" and saved.get("us") != saved.get("them"):
                    us, them, fx = saved["us"], saved["them"], "Б"
                else:
                    rec = {"fin": True, "us": us, "them": them, "o": g["o"], "goals": []}
                    if fix_tie(d, rec):
                        us, them, fx = rec["us"], rec["them"], "Б"
            if not st.get("fin"):
                st.update(fin=True, wait_winner=not late, wait_stats=not late)
            notify_final = us != them and st.get("wait_winner")
            notify_stats = us != them and se.get("stats") and st.get("wait_stats")
            if notify_final or notify_stats:
                with LOCK:
                    sent[d + "live"] = st
                    save("sent")
            if notify_final:
                events = []
                glist = goals_list(d, g, st, rows, events)
                periods = sal_period_scores(g, rows, (us, them), fx == "Б", 4 if fx else 3)
                final_whistle(d, g, us, them, fx, [r[2] for r in rows if r[3]], glist, periods, events)
                st.pop("wait_winner", None)
            if se.get("stats") and (notify_stats or late):
                try:
                    summary = dict(se, period=5) if fx == "Б" else se
                    period_final(d, g, st, summary, rows, us, them, now, late)
                    st.pop("wait_stats", None)
                except Exception as e:
                    print("матч по периодам:", e, file=sys.stderr)
        per = per_for_app(st.get("snap", {}), rows, (us, them), se.get("stats"), shootout=fx == "Б")
        if per and se.get("provisional"):
            per["provisional"] = True
        live_set(d, g, now, us, them, se["period"],
                 [{"t": r[1], "who": r[2], "mine": r[3], "us": r[4], "them": r[5]} for r in rows],
                 pens=penalties, st=st, x=fx, per=per)
    elif not st.get("fin") and st["src"] != "se" and now > g["kickoff"] + 600:
        st["src"] = "sr"  # «Спорт-Экспресс» не отвечает с начала матча — голы берём со Sports.ru
    with LOCK:
        sent[d + "live"] = st
        save("sent")
    if st["src"] == "sr" and not fallback and not st.get("fin"):
        try:
            sr_goals_tick(d, g, now)
        except Exception as e:
            print("Sports.ru:", type(e).__name__, file=sys.stderr)
    elif not se and not LIVE.get("on") and now >= g["kickoff"]:
        if st.get("fin"):
            live_pinned(now)
        else:
            live_set(d, g, now, prior.get("us", 0), prior.get("them", 0), prior.get("period", 0), [])
    if fallback and (not st.get("fin") or (st.get("wait_winner") and fallback["code"] == "finished")):
        us, them = (fallback["h"], fallback["a"]) if g["home"] else (fallback["a"], fallback["h"])
        visible = dict(LIVE) if LIVE.get("d") == d else prior
        if us >= visible.get("us", 0) and them >= visible.get("them", 0):
            prev_score = st.get("reserve_score", [prior.get("us", 0), prior.get("them", 0)])
            final = fallback["code"] == "finished"
            if not late and [us, them] != prev_score and [us, them] != [visible.get("us"), visible.get("them")] and not final:
                push(score_notice("🏒 Счёт по табло", score_line(g, us, them), sal_board(g, us, them)), kind="goal",
                     goal=(d, us, them), **sal_goal_mk(d, us, them))
            p = fallback["period"]
            if p > st["p"] and not late and not final and not st.get("fin") and p > 1:
                head = {4: "⏱ Начался овертайм!", 5: "🎯 Серия буллитов!"}.get(p, f"▶️ Начался {p}-й период")
                push(score_notice(head, score_line(g, us, them), sal_board(g, us, them)), kind="period",
                     delivery_key=f"sal|{d}|period|{p}")
            st["p"] = max(st["p"], p)
            st["reserve_score"] = [us, them]
            st["reserve_total"] = us + them
            st["fin"] = final
            if final:
                st["wait_stats"] = not late
                st["wait_winner"] = not late
            keep = [r for r in visible.get("goals", []) if r["us"] <= us and r["them"] <= them]
            live_set(d, g, now, us, them, fallback["period"], keep, st=st, x=fallback["x"])
            LIVE["score_only"] = True
            with LOCK:
                sent[d + "live"] = st
                save("sent")
            if final and not late and us != them:
                final_whistle(d, g, us, them, fallback["x"], [r["who"] for r in keep if r.get("mine")])
                with LOCK:
                    st.pop("wait_winner", None)
                    save("sent")
    return True


@RELEASE.work
def mvp_catchup(now):
    """Голосование за лучшего игрока, если итог матча не ушёл (26.11 так и было): на следующий день с 9 утра по Уфе,
    пока не прошло 24 часа после начала. Кандидаты — авторы наших голов, которых бот видел во время матча."""
    if datetime.fromtimestamp(now, UFA).hour < 9:
        return
    cal, sent, mv = calendar(), load("sent"), load("mvp")
    for d, g in cal.items():
        st = sent.get(d + "live")
        if not st or st.get("fin") or d in mv or not (g["kickoff"] + 3 * 3600 < now < g["kickoff"] + 24 * 3600):
            continue
        ours = our_surnames()
        who = [f["who"] for f in st.get("srfeed", []) if f.get("mine")]
        who += [k.split("|", 1)[1] for k in sent.get(d + "goals", []) if is_ours(k.split("|", 1)[1], ours)]
        cands = list(dict.fromkeys(sur(w) for w in who if sur(w)))[:6] + ["🧤 Вратарь «Салавата»"]
        with LOCK:
            st["fin"] = True
            load("mvp")[d] = {"c": cands, "v": {}, "ts": int(now), "o": g["o"]}
            save("mvp")
            save("sent")
        push(f"⭐ Кто лучший игрок «Салавата» в матче с «{g['o']}» {d[8:10]}.{d[5:7]}? Голосуй — итог покажу в приложении.",
             silent=True, kind="final", reply_markup=mvp_markup(d, cands))


def live_loop():
    """Во время матча раз в 10 секунд читает страницу матча и рассылает начало периодов и голы."""
    while True:
        on = False
        try:
            on = bool(TOKEN) and live_tick(time.time())
            if on:
                goal_auto.schedule(_THIS, time.time())
            if TOKEN and not on:
                mvp_catchup(time.time())
                khl_final.refresh(_THIS, time.time())
        except Exception as e:
            print("матч онлайн:", e, file=sys.stderr)
        owner_center.WAKE_SAL.wait(10 if on else 60)
        owner_center.WAKE_SAL.clear()


# ----- Другие команды: сборная России, «Торос» (ВХЛ) и «Толпар» (МХЛ). Только трансляция — прогнозов и очков нет.
# Матч находим на «Спорт-Экспрессе»: сборную — в дневном списке хоккейных матчей (расписание — const NAT в index.html),
# «Торос» и «Толпар» — в расписании клуба (/tag/…/schedule/). Счёт, голы и удаления — из данных страницы матча
# (goalsAndPenalties), для КХЛ-вёрстки — ещё и из текста трансляции (parse_se). У ВХЛ и МХЛ «Спорт-Экспресс» не пишет
# авторов голов: для «Тороса» берём их из протокола на vhlru.ru, если он открывается.
# Всё своё: TL (/api/public/teams), файлы tids и tfin, ключи «…t-<команда>» в sent. «Матч онлайн» клуба, игра и очки не трогаются.
TEAMS = {
    "nat": {"name": "Россия", "title": "Сборная России", "gen": "сборной России", "cmd": "/nat", "first": True},
    "toros": {"name": "Торос", "title": "«Торос»", "gen": "«Тороса»", "cmd": "/toros", "tag": "/tag/toros-1591/schedule/",
              "league": "ВХЛ", "cal": "vhl", "vhl": "https://www.vhlru.ru/teams/15531/", "abbr": "ТРС", "tg": "toros_hockeyclub",
              "roster": ("TOROS_F", "TOROS_D", "TOROS_G", "TOROS_ZERO")},
    "tolpar": {"name": "Толпар", "title": "«Толпар»", "gen": "«Толпара»", "cmd": "/tolpar", "tag": "/tag/tolpar-3191/schedule/",
               "league": "МХЛ", "cal": "mhl", "tg": "hctolpar", "roster": ("TOLPAR", "TOLPAR_G")},
}
TL = {k: {"on": False} for k in TEAMS}
NATL = TL["nat"]  # /api/public/nat — для приложения версии 1.115.148
NAT_TEAM = "Россия"
_nat = {"mtime": 0, "games": {}}
_t_try = {}
_t_page = {}  # кэш страниц расписания: адрес → (время, текст)
_nat_seen = {}  # номер матча → названия команд (страницу каждого чужого матча открываем один раз)
NAT_TITLE = re.compile(r"Онлайн трансляция (.+?) - (.+?), \d{1,2} [а-яё]+ \d{4}")
SE_KO = re.compile(r'"code":"date","title":"[^"]*","value":"(\d{1,2}):(\d{2}), (\d{2})\.(\d{2})\.(\d{4})"')


def nat_calendar():
    try:
        m = os.path.getmtime(PAGE)
    except OSError:
        return _nat["games"]
    if m != _nat["mtime"]:
        games = {}
        try:
            with open(PAGE, encoding="utf8") as f:
                row = re.search(r"^const NAT=(\[.*?\]);?\s*$", f.read(), re.M)
            for g in json.loads(row.group(1)) if row else []:
                kick = datetime.fromisoformat(f"{g[0]}T{g[1]}:00").replace(tzinfo=MSK).timestamp()
                games[g[0]] = {"o": g[2], "t": g[3] if len(g) > 3 else "", "kickoff": kick}
        except Exception as e:
            print("расписание сборной не прочитано:", e, file=sys.stderr)
        _nat.update(mtime=m, games=games)
    return _nat["games"]


def team_is(key, name):
    n = TEAMS[key]["name"]
    return name == n or name.startswith(n + " ")


def se_obj(page, key):
    """JSON-объект, который идёт на странице сразу за key (например '"goalsAndPenalties":'). Нет или битый — None."""
    i = page.find(key)
    if i < 0:
        return None
    s = page.find("{", i)
    if s < 0 or s - i > len(key) + 3:
        return None
    depth, q, j = 0, False, s
    while j < len(page):
        c = page[j]
        if q:
            if c == "\\":
                j += 1
            elif c == '"':
                q = False
        elif c == '"':
            q = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(page[s:j + 1])
                except ValueError:
                    return None
        j += 1
    return None


def _pname(p):
    p = p or {}
    if (p.get("lastName") or "") in ("", "Unknown"):
        return ""
    return f"{p.get('firstName') or ''} {p['lastName']}".strip()


def se_feed(page, mid):
    """Страница матча «Спорт-Экспресса» → состояние, период, голы и удаления (с какой стороны — хозяева или гости).
    goals: [{t, p, who, ast, home, h, a}] по ходу счёта; pens: [{t, who, why, min, home}]. Время 0 — сайт его не дал."""
    st = se_state(page, mid) or {}
    gp = se_obj(page, '"goalsAndPenalties":') or {}
    comp = se_obj(page, '"composition":') or {}
    hn = ((comp.get("homeTeam") or {}).get("name") or "")
    goals = []
    for per in ((gp.get("goals") or {}).get("periods") or []):
        for it in per.get("items") or []:
            try:
                goals.append({"t": int(it.get("time") or 0), "p": int(per.get("num") or 0), "who": _pname(it.get("player")),
                              "ast": [x for x in (_pname(p.get("player")) for p in it.get("passes") or []) if x],
                              "home": bool(it.get("isHomeGoal")), "h": int(it["homeScore"]), "a": int(it["guestScore"]),
                              "pp": it.get("parity") or ""})
            except (KeyError, TypeError, ValueError):
                continue
    goals.sort(key=lambda g: (g["h"] + g["a"], g["t"]))
    pens = []
    for per in ((gp.get("penalties") or {}).get("periods") or []):
        for it in per.get("items") or []:
            tn = ((it.get("team") or {}).get("name") or "")
            pens.append({"t": int(it.get("time") or 0), "who": _pname(it.get("player")), "why": it.get("description") or "",
                         "min": it.get("penaltyTime") or 0, "home": (tn == hn) if hn and tn else None})
    # КХЛ-вёрстка: текст трансляции бывает свежее данных — берём то, где голов больше
    txt = parse_se(page)
    if len(txt["goals"]) > len(goals):
        goals, ph, pa = [], 0, 0
        for t, who, h, a in txt["goals"]:
            goals.append({"t": t, "p": 1 if t <= 1200 else 2 if t <= 2400 else 3 if t <= 3600 else 4, "who": who, "ast": [],
                          "home": h > ph, "h": h, "a": a, "pp": ""})
            ph, pa = h, a
    code = st.get("code") or ""
    period = SE_CODE_P.get(code) or SE_BREAK_P.get(code) or 0
    if not period and code not in ("not-started", "finished", ""):
        period = max([g["p"] for g in goals] + [txt["period"], 1])
    if code == "finished":
        period = max([g["p"] for g in goals] + [txt["period"], 3])
    elif not period:
        period = txt["period"] if code != "not-started" else 0
    h, a = (goals[-1]["h"], goals[-1]["a"]) if goals else (0, 0)
    if st.get("home") is not None and (code == "finished" or st["home"] + st["guest"] > h + a):
        h, a = st["home"], st["guest"]
    return {"code": code, "period": period, "goals": goals, "pens": pens, "h": h, "a": a,
            "x": "Б" if period == 5 or "bul" in (st.get("type") or "").lower() else "ОТ" if period == 4 or st.get("ot") else "",
            "ko": se_kickoff(page)}


def se_kickoff(page):
    """Начало матча со страницы («Время, дата: 18:30, 07.12.2026», по Москве). 00:00 — время не объявлено: None."""
    m = SE_KO.search(page)
    if not m or (m.group(1), m.group(2)) in (("0", "00"), ("00", "00")):
        return None
    return datetime(int(m.group(5)), int(m.group(4)), int(m.group(3)), int(m.group(1)), int(m.group(2)), tzinfo=MSK).timestamp()


def page_cached(url, ttl):
    t, txt = _t_page.get(url, (0, ""))
    if time.time() - t > ttl or not txt:
        txt = fetch(url)
        _t_page[url] = (time.time(), txt)
    return txt


def team_match(key, d, now):
    """Матч команды в день d: {"id", "home", "o", "kickoff"} или None. Нашли — запоминаем в tids."""
    ids = load("tids")
    k = f"{key}|{d}"
    if ids.get(k):
        r = ids[k]
        if r and r.get("o"):  # записи до v1.115.171: «Динамо СПб СПб» из заголовка «Спорт-Экспресса»
            r["o"] = se_name(r["o"])
        return r
    if now - _t_try.get(k, 0) < 300:  # источники не дёргаем чаще раза в 5 минут
        return None
    _t_try[k] = now
    stamp = f"{d[8:10]}.{d[5:7]}.{d[:4]}"
    if key == "nat":
        g = nat_calendar().get(d)
        if not g:
            return None
        day = fetch(f"{SE}/live/hockey/{d[8:10]}-{d[5:7]}-{d[:4]}/")
        cands = list(dict.fromkeys(re.findall(r"matchcenter/(\d+)", day)))
        opp = g["o"]
    else:
        page = page_cached(SE + TEAMS[key]["tag"], 300 if d in season_team(key) else 3 * 3600)
        cands = []
        for part in page.split(stamp)[1:]:
            nxt = re.search(r"\d{2}\.\d{2}\.\d{4}", part)
            row = part[:nxt.start()] if nxt else part[:6000]
            cands += re.findall(r"matchcenter/(\d+)", row)
        cands = list(dict.fromkeys(cands))
        opp = ""
        if not cands:  # в этот день команда не играет
            with LOCK:
                ids[k] = {}
                save("tids")
            return None
    for mid in cands:
        if mid not in _nat_seen:
            try:
                pg = fetch(f"{SE}/hockey/L/matchcenter/{mid}/")
            except Exception:
                continue
            m = NAT_TITLE.search(" ".join(text_lines(pg)[:3]))
            pd = page_match(pg)[0]
            _nat_seen[mid] = (m.group(1).strip(), m.group(2).strip(), pd, se_kickoff(pg)) if m else ("", "", pd, None)
        h, a, pd, ko = _nat_seen[mid]
        mine_h, mine_a = team_is(key, h), team_is(key, a)
        if not (mine_h or mine_a) or (pd and pd != d):
            continue
        other = se_name(a if mine_h else h)  # в заголовке «Спорт-Экспресса» у клубов ВХЛ/МХЛ город повторяется: «Динамо СПб СПб»
        if opp and opp.split()[0] not in other:
            continue
        rec = {"id": mid, "home": mine_h, "o": other, "kickoff": ko}
        with LOCK:
            ids[k] = rec
            save("tids")
        return rec
    return None


def team_line(key, rec, h, a):
    """Счёт для сообщения: сборная — «Россия 2:1 Беларусь», клубы — как на табло (хозяева первыми)."""
    me = TEAMS[key]["name"]
    us, them = (h, a) if rec["home"] else (a, h)
    if TEAMS[key].get("first"):
        return f"{me} {us}:{them} {rec['o']}"
    return f"{me} {h}:{a} {rec['o']}" if rec["home"] else f"{rec['o']} {h}:{a} {me}"


def team_score_notice(key, rec, head, h, a):
    line = team_line(key, rec, h, a)
    if key not in ONLINE:
        return head + "\n" + line
    names = club_board(TEAMS[key]["name"], rec, 0, 0)[:2]
    return score_notice(head, line, (*names, h, a))


def team_teams(key, rec):
    me = TEAMS[key]["name"]
    return f"{me} — {rec['o']}" if rec["home"] or TEAMS[key].get("first") else f"{rec['o']} — {me}"


VHL_GOAL = re.compile(r"^(\d{1,3}):(\d{2})$")


def vhl_goals(page):
    """Протокол игры vhlru.ru → [(секунда, «хозяева:гости», автор, [ассистенты])]. Строки: 25:53 · 0:1 · рав. · 34.Тагиров Кирилл(2) · …"""
    L = text_lines(page)
    out = []
    pick = lambda s: re.sub(r"\(\d+\)$", "", re.sub(r"^\d+\.\s*", "", s)).strip()
    for i in range(len(L) - 3):
        m = VHL_GOAL.match(L[i])
        if not m or not re.fullmatch(r"\d{1,2}:\d{1,2}", L[i + 1]) or not re.fullmatch(r"[а-яё\.\- ]{2,12}", L[i + 2]):
            continue
        if not re.fullmatch(r"\d+\.\s*[^()]+\(\d+\)", L[i + 3]):
            continue
        ast = [pick(x) for x in L[i + 4:i + 6] if re.fullmatch(r"\d+\.\s*[^()]+\(\d+\)", x)]
        flip = lambda s: " ".join(s.split()[1:2] + s.split()[:1]) if len(s.split()) >= 2 else s  # «Тагиров Кирилл» → «Кирилл Тагиров»
        out.append((int(m.group(1)) * 60 + int(m.group(2)), L[i + 1], flip(pick(L[i + 3])), [flip(x) for x in ast]))
    return out


_farm = {"m": None, "n": {}}


def farm_names(key):
    """Полные имена игроков команды из приложения (TOROS_*, TOLPAR*): по ним узнаём автора в посте канала клуба."""
    try:
        m = os.path.getmtime(PAGE)
        if _farm["m"] != m:
            with open(PAGE, encoding="utf8") as f:
                txt = f.read()
            _farm["n"] = {}
            for k, t in TEAMS.items():
                names = []
                for c in t.get("roster", ()):
                    row = re.search(r"^const " + c + r"=(\[.*?\]);[ \t]*$", txt, re.M)
                    if row:
                        names += [r if isinstance(r, str) else r[0] for r in json.loads(row.group(1))]
                _farm["n"][k] = list(dict.fromkeys(names))
            _farm["m"] = m
        return _farm["n"].get(key, [])
    except Exception as e:
        print("состав команды:", e, file=sys.stderr)
        return []


GOAL_POST = re.compile(r"🚨|го+л\b|забива|забил|забрасыва", re.I)


def chan_score(text):
    """Счёт из поста канала: «1️⃣ ✖️ 2️⃣», «2️⃣ ➖ 1️⃣», «3:2» → "1:2" (хозяева:гости, как пишут оба клуба). Последний в тексте."""
    t = text.replace("\ufe0f", "").replace("\u20e3", "").replace("🔟", "10")
    m = re.findall(r"(?<![\d’'])(\d{1,2})\s*(?:✖|➖|:|—|-)\s*(\d{1,2})(?!\d)", t)
    return f"{int(m[-1][0])}:{int(m[-1][1])}" if m else ""


def chan_author(text, names):
    """Игрок команды, названный в посте первым (фамилия в любом регистре, можно с падежным окончанием). Не узнали — ""."""
    low = text.lower().replace("ё", "е")
    hits = []
    for n in names:
        w = n.lower().replace("ё", "е").split()
        m = re.search(r"(?<![а-я])" + re.escape(w[-1]) + r"(?:а|у|ым|ом|е)?(?![а-я])", low)
        if m:
            hits.append((m.start(), n, w[0]))
    if not hits:
        return ""
    first = min(h[0] for h in hits)
    c = [h for h in hits if h[0] == first]
    if len(c) > 1:  # однофамильцы: решает имя
        c = [h for h in c if re.search(r"(?<![а-я])" + re.escape(h[2]) + r"(?![а-я])", low)]
    return c[0][1] if len(c) == 1 else ""


def chan_goals(key, d, ko, now):
    """Авторы голов из текстовой трансляции в открытом канале клуба (t.me/s/…): {"h:a": (имя, минута)}. Не открылся — {}."""
    ch = TEAMS[key].get("tg")
    if not ch:
        return {}
    try:
        posts = tg_posts(page_cached(f"https://t.me/s/{ch}", 40))
    except Exception as e:
        print("канал клуба:", e, file=sys.stderr)
        return {}
    day0 = datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=UFA).timestamp()
    names, out = farm_names(key), {}
    for p in sorted(posts, key=lambda p: p["id"]):
        if not (day0 <= p["ts"] < day0 + 86400) or (ko and p["ts"] < ko - 1800) or not GOAL_POST.search(p["text"]):
            continue
        sc = chan_score(p["text"])
        who = chan_author(p["text"], names) if sc else ""
        if who and sc not in out:  # повтор поста с тем же счётом — первый остаётся
            mm = re.match(r"\s*(\d{1,2})\s*[’']", p["text"])
            out[sc] = (who, int(mm.group(1)) if mm else 0)
    return out


VHL_MON = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]


def vhl_report(key, d, rec, now):
    """Протокол матча «Тороса» на vhlru.ru (номер игры ищем на странице клуба по дате и сопернику). Не открылся — []."""
    url = TEAMS[key].get("vhl")
    if not url:
        return []
    st = load("tids")
    k = f"{key}|{d}|vhl"
    gid = st.get(k)
    try:
        if gid is None:
            if now - _t_try.get(k, 0) < 600:
                return []
            _t_try[k] = now
            team = page_cached(url, 1800)  # календарь лиги на странице клуба: матчи последних дней, «07 | Дек | ХИМ … ТРС»
            stamps = (f"{d[8:10]}.{d[5:7]}.{d[:4]}", f"{d[8:10]} {VHL_MON[int(d[5:7]) - 1]} {d[:4]}")  # «07 Декабрь 2026, Понедельник, 18:30»
            ids, ours, prev = [], set(), 0
            for m in re.finditer(r"idgame=(\d+)", team):  # сначала матчи, где рядом стоит сокращение клуба
                ids.append(m.group(1))
                if TEAMS[key].get("abbr", "?") in text_lines(team[prev:m.start()]):
                    ours.add(m.group(1))
                prev = m.end()
            for g in sorted(dict.fromkeys(ids), key=lambda g: g not in ours):
                r = fetch(f"https://www.vhlru.ru/report/1430/?idgame={g}")
                head = " ".join(text_lines(r)[:400])
                if any(x in head for x in stamps) and rec["o"].split()[0] in head:
                    gid = g
                    with LOCK:
                        st[k] = g
                        save("tids")
                    break
            if gid is None:
                return []
        return vhl_goals(fetch(f"https://www.vhlru.ru/report/1430/?idgame={gid}"))
    except Exception as e:
        print("протокол ВХЛ:", e, file=sys.stderr)
        return []


# Онлайн-трансляции лиг (проверено 09.12.2026): ВХЛ — online.vhlru.ru/online/<номер>.html, МХЛ — text.mhl.khl.ru/<номер>.html.
# Номер — из списка матчей дня (та же страница без номера). В ленте — голы с авторами и передачами и удаления обеих команд,
# у ВХЛ ещё и состав на матч (по пятёркам). «Спорт-Экспресс» в ВХЛ и МХЛ даёт только счёт и состояние матча.
ONLINE = {"toros": "https://online.vhlru.ru/online/", "tolpar": "https://text.mhl.khl.ru/"}
RU_MON3 = {"янв": 1, "фев": 2, "мар": 3, "апр": 4, "май": 5, "мая": 5, "июн": 6, "июл": 7, "авг": 8, "сен": 9, "окт": 10, "ноя": 11, "дек": 12}
_O_EVENT = re.compile(r'<(?:li|div) class="(?:b-text_translation_item|game-event-item)\b')
_O_PLAYER = re.compile(r'<a\b[^>]*href="[^"]*/players/\d+/?"[^>]*>(.*?)</a>', re.S)


def _otext(h):
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"(?s)<[^>]+>", " ", h))).strip()


def online_name(s):
    """«97. Чуркин Алексей», «Яковлев Егор А.» → «Алексей Чуркин», «Егор Яковлев» (как в составах приложения)."""
    w = [x for x in re.sub(r"^\s*\d+\.\s*", "", _otext(s).replace("\u0301", "")).split() if not re.fullmatch(r"[А-ЯЁA-Z][а-яёa-z]?\.", x)]
    return " ".join(w[1:] + w[:1]) if len(w) >= 2 else " ".join(w)


def online_day(page):
    """Заголовок «… Игра номер 449 09 дек 2026: Звезда-Торос (онлайн трансляция)» → ("2026-12-09", "Звезда-Торос")."""
    m = re.search(r"<title>[^<]*?(\d{1,2}) ([а-я]{3})[а-я]* (\d{4}):\s*([^<(]+)", page)
    if not m or m.group(2) not in RU_MON3:
        return None, ""
    return f"{m.group(3)}-{RU_MON3[m.group(2)]:02d}-{int(m.group(1)):02d}", m.group(4).strip()


def online_parse(page):
    """Страница онлайн-трансляции ВХЛ или МХЛ → {"goals": [{t, h, a, team, who, ast}], "pens": [{t, team, who, min, why, served}],
    Заявка хозяев (A) и гостей (B) с номерами, звеньями, амплуа и капитанскими отметками."""
    goals, pens = {}, {}
    for b in _O_EVENT.split(page)[1:]:
        b = b[b.find(">") + 1:]  # хвост открывающего тега события
        txt = _otext(b)
        m = re.match(r"(\d{1,3}):(\d{2})\b", txt)
        if not m:
            continue
        t = int(m.group(1)) * 60 + int(m.group(2))
        ps = [online_name(x) for x in _O_PLAYER.findall(b)]
        if "Изменение счета" in txt:
            sc = re.search(r"(\d+)\s*[-—–]\s*(\d+)", txt[m.end():])
            tm = re.search(r"Изменение счета:\s*(.+?)\.(?:\s|$)", txt)
            if sc and tm:
                h, a = int(sc.group(1)), int(sc.group(2))
                goals[(h, a)] = {"t": t, "h": h, "a": a, "team": tm.group(1).strip(), "who": ps[0] if ps else "", "ast": ps[1:3]}
        elif re.search(r"Удаление\.", txt):
            tm = re.search(r"Удаление\.\s*(.+?)\.(?:\s|$)", txt)
            mn = re.search(r"(\d+)\s*мин\.?\s*([^.]*)", txt)
            bench = "Командный штраф" in txt
            p = {"t": t, "team": tm.group(1).strip() if tm else "", "who": "" if bench else (ps[0] if ps else ""),
                 "min": int(mn.group(1)) if mn else 0, "why": (mn.group(2).strip() if mn else "").lower(), "served": ps[0] if bench and ps else ""}
            pens[(t, p["who"] or p["served"], p["team"])] = p
    comp = {"A": [], "B": []}
    shirts = {"A": {}, "B": {}}
    units = {"A": {}, "B": {}}
    roles = {"A": {}, "B": {}}
    caps = {"A": {}, "B": {}}
    reserve = {"A": [], "B": []}

    def add(side, block, unit, spare=False):
        # ВХЛ переносит атрибуты span на следующую строку, МХЛ помечает запасного <b class="muted">.
        # Читаем текст только внутри карточки одного игрока.
        text = _otext(block).replace("\u0301", "")
        m = re.match(r"(\d+)\.\s*([\w-]+)\s+([\w-]+)", text)
        if not m:
            return
        n = m[3] + " " + m[2]
        if n in shirts[side]:
            return
        comp[side].append(n)
        shirts[side][n] = int(m[1])
        if unit:
            units[side][n] = unit
        if unit == "Вратари":
            roles[side][n] = "g"
            if spare or re.search(r'<b\s+class="muted"', block):
                reserve[side].append(n)
        elif "нападающий" in text:
            roles[side][n] = "f"
        elif "защитник" in text:
            roles[side][n] = "d"
        mark = re.search(r"\(([КА])\)", text)
        if mark:
            caps[side][n] = mark[1]

    # Сохраняем границы из заявки лиги. В четвёртой пятёрке бывает меньше пяти человек.
    marker = r'class="(?:game-composition__group-title|e-command_list_name)">\s*([^<]*)'
    i = page.find('id="tab-game-teams"')
    vhl = 'class="game-composition__group-items-' in page
    if vhl or i >= 0:
        if not vhl:
            j = page.find('id="tab-game-', i + 10)
            page = page[i:j if j > 0 else len(page)]
        parts = [""] + re.split(marker, page)
        for label, section in zip(parts[::2], parts[1::2]):
            unit = {"вратари": "Вратари", "первые пятерки": "1-я пятёрка", "вторые пятерки": "2-я пятёрка",
                    "третьи пятерки": "3-я пятёрка", "четвертые пятерки": "4-я пятёрка"}.get(nk(label))
            if vhl:
                blocks = re.split(r'class="game-composition__group-items-([AB])"', section)
                for side, chunk in zip(blocks[1::2], blocks[2::2]):
                    for person in re.split(r'<div\s+class="game-composition__person(?=[ "])', chunk):
                        for block in person.split('class="game-composition__person-info">')[1:]:
                            add(side, block, unit, "person--no-ig" in person)
            else:
                for part in section.split('<div class="b-short_lg_block')[1:]:
                    side = "B" if "m-tr" in part[:part.find('"')] else "A"
                    for block in part.split('class="b-command_list">')[1:]:
                        add(side, block.partition("</table>")[0], unit)
    return {"goals": sorted(goals.values(), key=lambda g: (g["h"] + g["a"], g["t"])), "pens": sorted(pens.values(), key=lambda p: p["t"]),
            "comp": comp, "shirts": shirts, "units": units, "roles": roles, "caps": caps, "reserve": reserve}


def _online_candidates(team, day, now, base):
    league = team["cal"]
    rows = [r for r in season().get(league, []) if r[0] == day and team["name"] in r[2:4]]
    hint = None
    if len(rows) == 1:
        row = rows[0]
        if league == "vhl":
            hint = day_scores.board.vhl_id(row)
        else:
            ids = day_mobile.lookup(league, row, day_scores.board.recent(league, day, now))
            if ids:
                hint = str(ids[1])
        if hint:
            yield hint, row

    # Нет привязки в календаре или протокол её не подтвердил.
    lst = fetch(base)
    cands, prev = [], 0
    for m in re.finditer(r'href="(?:[^"]*/)?(\d{5,})\.html"', lst):
        near = text_lines(lst[prev:m.start()])
        cands.append((not any(team["name"] in s or s == team.get("abbr") for s in near), m.group(1)))
        prev = m.end()
    seen = {hint}
    for _, gid in sorted(cands):
        if gid not in seen:
            seen.add(gid)
            yield gid, rows[0] if len(rows) == 1 else None


def online_id(key, d, now):
    """Номер из календаря либо списка лиги. До записи сверяем саму страницу матча."""
    base = ONLINE.get(key)
    if not base:
        return None
    ids, k = load("tids"), f"{key}|{d}|on"
    if ids.get(k):
        return ids[k]
    if now - _t_try.get(k, 0) < 300:
        return None
    _t_try[k] = now
    T = TEAMS[key]
    try:
        for gid, row in _online_candidates(T, d, now, base):
            try:
                pg = fetch(base + gid + ".html")
            except (OSError, ValueError):
                continue
            day, teams = online_day(pg)
            if row and not day_scores.match_title(pg, row):
                continue
            if day == d and re.search(r"(?:^|-)" + re.escape(T["name"]) + r"(?:-|$)", teams):
                with LOCK:
                    ids[k] = gid
                    save("tids")
                _t_page[base + gid + ".html"] = (time.time(), pg)
                return gid
    except Exception as e:
        print(f"{T['title']} — онлайн-трансляция лиги:", e, file=sys.stderr)
    return None


_on_last = {}  # последняя удачная лента трансляции лиги: «команда|день» → разбор (сайт не открылся — показываем её, old=True)


def online_feed(key, d, now):
    """Лента онлайн-трансляции лиги для матча команды в день d (раз в 20 секунд) или None."""
    gid = online_id(key, d, now)
    if not gid:
        return None
    try:
        page = page_cached(ONLINE[key] + gid + ".html", 20)
    except Exception as e:
        print(f"{TEAMS[key]['title']} — онлайн-трансляция лиги:", e, file=sys.stderr)
        old = _on_last.get(f"{key}|{d}")
        return dict(old, old=True) if old else None
    if online_day(page)[0] != d:
        return None
    r = online_parse(page)
    clubs = online_day(page)[1]
    title = TEAMS[key]["name"]
    if clubs.startswith(title + "-"):
        r["teams"] = [title, clubs[len(title)+1:]]
    elif clubs.endswith("-" + title):
        r["teams"] = [clubs[:-len(title)-1], title]
    else:
        return None
    r["board"] = league_header(page, key)
    r["stats"] = league_stats(page)
    r["clock"] = protocol_clock(page)
    # На странице ВХЛ есть ещё карусель чужих матчей. Читаем статус только из шапки игры.
    status = re.search(r'class="game__status">\s*([123])(?:-й)?\s+период\s*<', page)
    if key == "toros" and status:
        r["period"] = int(status[1])
    _on_last[f"{key}|{d}"] = r
    return r


def push_team(key, text, silent=False, kind=None, **extra):
    """Как push(), но по режиму этой команды у подписчика (/settings); kind: start, goal, final («только итог» — final)."""
    return push(text, silent=silent, groups=False, team=key, kind=kind, **extra)


FHR = "https://online.fhr.ru/ru/"


def fhr_parse(page, day, opponent, gid):
    """ФХР: сверяем обе команды и дату, читаем игровые часы, а не время на арене."""
    if online_day(page)[0] != day:
        return None
    clubs = [_otext(x).upper() for x in re.findall(r'<h3 class="e-club_name">(.*?)</h3>', page, re.S)]
    if len(clubs) != 2 or opponent.upper() not in clubs:
        return None
    home = clubs[1] == opponent.upper()
    if clubs[0 if home else 1] not in ("РОССИЯ", "РОССИЯ 25"):
        return None
    lineup = []
    for part in page.split('class="b-short_lg_block')[1:]:
        if ("m-tr" in part.split('"', 1)[0]) != home:
            for player in re.findall(r'class="b-command_user_info"><b[^>]*>([^<]+)</b>', part):
                name = online_name(player)
                if name and name not in lineup:
                    lineup.append(name)
    score = re.search(r'class="b-total_score".*?<h3>(.*?)</h3>', page, re.S)
    state = re.search(r'class="b-period_score">(.*?)</dd>', page, re.S)
    if lineup and state and re.search("не нач|ожида|до начала", _otext(state[1]), re.I):
        return dict(ko=None, period=0, code="not-started", lineup=lineup, goals=[], pens=[], home=home, h=0, a=0, x="")
    if not score or not state:
        return None
    pair = re.fullmatch(r"(\d+)\s*[–—:-]\s*(\d+)", _otext(score[1]))
    if not pair:
        return None
    h, a = map(int, pair.groups())
    status = _otext(state[1]).lower().replace("ё", "е")
    part = re.search(r"([123])(?:-й)?\s*(период|перерыв)", status)
    if "завершен" in status or "окончен" in status:
        period, code = 3, "finished"
    elif "овертайм" in status:
        period, code = 4, "overtime"
    elif "буллит" in status:
        period, code = 5, "bullet_series"
    elif part:
        period = int(part[1])
        code = ("break_first", "break_second", "break_third")[period-1] if part[2] == "перерыв" else ("1st-period", "2st-period", "3st-period")[period-1]
    elif "перерыв" in status:
        ends = re.findall(r"Окончание ([123]) периода", page)
        if not ends:
            return None
        period = max(map(int, ends))
        code = ("break_first", "break_second", "break_third")[period-1]
    else:
        return None

    goals, pens, events = {}, {}, []
    player = r"\d{1,3}\.\s*([А-ЯЁA-Zа-яёa-z-]+\s+[А-ЯЁA-Zа-яёa-z-]+)"
    for item in _O_EVENT.split(page)[1:]:
        block = item.split(">", 1)[-1].split("</li>", 1)[0]
        if "e-event_time" not in block or "glyphicon-time" in block:
            continue
        text = _otext(block).replace("счёта", "счета")
        clock = re.match(r"(\d{1,3}):([0-5]\d)\s+(.+)", text)
        if not clock:
            continue
        t = int(clock[1]) * 60 + int(clock[2])
        body = clock[3]
        if "Изменение счета:" in body:
            sc = re.match(r"(\d+)\s*[–—:-]\s*(\d+)", body)
            side, _, names = body.split("Изменение счета:", 1)[1].strip().partition(".")
            if not sc or side.upper() not in clubs:
                continue
            x, y = map(int, sc.groups())
            scorer, _, passes = names.partition("ассистенты:")
            who = re.search(player, scorer)
            strength = next((k for k in ("БОЛ", "МЕН", "РАВ") if k in body[:25]), "")
            goals[x, y] = dict(t=t, p=min(5, max(1, (t-1)//1200+1)), home=side.upper() == clubs[0],
                               h=x, a=y, who=online_name(who[1]) if who else "",
                               ast=[online_name(n) for n in re.findall(player, passes)[:2]],
                               strength=strength, empty="пустые ворота" in body.lower())
        elif body.startswith("Удаление."):
            side, _, detail = body[len("Удаление."):].strip().partition(".")
            if side.upper() not in clubs:
                continue
            name = re.search(player, detail)
            who = online_name(name[1]) if name else ""
            mins = re.search(r"(\d+)\s*мин\.?\s*([^.]*)", detail)
            duration, why = (int(mins[1]), mins[2].strip().lower()) if mins else (0, "")
            bench = "командный штраф" in detail.lower()
            pens[t, side, who, duration, why] = dict(t=t, home=side.upper() == clubs[0], who="" if bench else who,
                                                     min=duration, why=why, served=who if bench else "")
        else:
            for marker, kind in (("в полном составе", "full"), ("Проброс", "icing"), ("вне игры", "offside"),
                                 ("Замена вратаря на экстра", "pull"), ("Вратарь в воротах", "return"),
                                 ("Тайм-аут", "timeout"), ("Видеопросмотр", "review")):
                if marker in body:
                    side = next((c for c in clubs if c in body.upper()), None)
                    events.append(dict(t=t, kind=kind, mine=(side == clubs[0]) == home if side else None))
                    break

    ordered = sorted(goals.values(), key=lambda g: g["h"] + g["a"])
    # Не принимаем чужие/неполные фрагменты или отменённые шайбы за действующую цепочку счёта.
    x = y = 0
    for goal in ordered:
        x += int(goal["home"])
        y += int(not goal["home"])
        if (x, y) != (goal["h"], goal["a"]):
            return None
    if (x, y) != (h, a):
        return None
    if code == "finished" and ordered:
        period = max(period, ordered[-1]["p"])
    return dict(code=code, period=period, h=h, a=a, goals=ordered, pens=sorted(pens.values(), key=lambda p: p["t"]),
                x="ОТ" if period == 4 else "Б" if period == 5 else "", ko=None, events=events[:60],
                fhr=gid, home=home, stats=league_stats(page), lineup=lineup, clock=protocol_clock(page))


def fhr_feed(day, opponent, now):
    """Номер матча из списка ФХР. Учитываем только подтверждённую пару команд."""
    key = f"nat|{day}|fhr"
    ids = load("tids")
    gid = ids.get(key)
    try:
        if gid:
            return fhr_parse(page_cached(FHR + gid + ".html", 15), day, opponent, gid)
        if now - _t_try.get(key, 0) < 90:
            return None
        _t_try[key] = now
        listing = fetch(FHR)
        for card in listing.split('class="b-feed_matches_item')[1:]:
            m = re.search(r'href="(?:/ru/)?(\d{5,})\.html"', card)
            if not m or "РОССИЯ" not in card.upper() or opponent.upper() not in card.upper():
                continue
            gid = m[1]
            feed = fhr_parse(page_cached(FHR + gid + ".html", 15), day, opponent, gid)
            if feed:
                with LOCK:
                    ids[key] = gid
                    save("tids")
                return feed
    except Exception as e:
        print("Лента ФХР:", e, file=sys.stderr)
    return None


def nat_scoreboard(page, mid):
    """Дневное табло СЭ. У карточки даже в перерыве бывает CSS-класс not-started."""
    row = re.search(r'<a\b[^>]*href=["\'][^"\']*/matchcenter/' + re.escape(str(mid)) + r'/?["\'][^>]*>(.*?)</a>', page, re.S)
    if not row:
        return None

    def field(name):
        m = re.search(r'<div class="se-matchcenter-matches__match-' + name + r'">(.*?)</div>', row[1], re.S)
        return " ".join(text_lines(m[1])) if m else ""

    score = re.fullmatch(r"(\d+)\s*:\s*(\d+)", field("score"))
    status = field("status").lower().replace("ё", "е")
    part = re.fullmatch(r"([123])-й (период|перерыв)", status)
    if not score:
        return None
    if part:
        period = int(part[1])
        code = ("break_first", "break_second", "break_third")[period - 1] if part[2] == "перерыв" else ("1st-period", "2st-period", "3st-period")[period - 1]
    elif status in ("завершен", "овертайм", "буллиты"):
        period, code = {"завершен": (3, "finished"), "овертайм": (4, "overtime"), "буллиты": (5, "bullet_series")}[status]
    else:
        return None
    return {"period": period, "code": code, "h": int(score[1]), "a": int(score[2]),
            "goals": [], "pens": [], "x": "", "ko": None, "score_only": True}


def nat_source(d, rec, se):
    # После восстановления страница матча иногда ещё отстаёт от табло.
    prev = dict(NATL)
    if se and se["code"] == "finished":
        return se
    if se and (se["period"] or se["goals"]):
        if not (prev.get("d") == d and prev.get("score_only") and
                (prev["period"] > se["period"] or prev["us"] + prev["them"] > se["h"] + se["a"])):
            return se
    try:
        page = page_cached(f"{SE}/live/hockey/{d[8:10]}-{d[5:7]}-{d[:4]}/", 15)
        board = nat_scoreboard(page, rec["id"])
        if board and prev.get("d") == d and board["code"] != "finished":
            # Кэш источника иногда возвращает предыдущий период после начала следующего.
            if prev.get("fin") or board["period"] < prev.get("period", 0):
                return None
            if prev.get("intermission") and board["period"] == prev["period"] and board["code"] not in SE_BREAK_P:
                return None
        return board
    except Exception as e:
        print("Табло сборной:", e, file=sys.stderr)
        return None


# Отдельные сайты не должны задерживать появление события из уже ответившего источника.

_source_pool = ThreadPoolExecutor(max_workers=12)
_source_jobs = {}


def read_sources(key, day, jobs, timeout=3):
    pending = {}
    with LOCK:
        for ident, task in list(_source_jobs.items()):
            if ident[1] != day and task.done():
                _source_jobs.pop(ident)
        for name, fn in jobs.items():
            ident = (key, day, name)
            if ident not in _source_jobs:
                _source_jobs[ident] = _source_pool.submit(fn)
            pending[name] = _source_jobs[ident]
    wait_sources(list(pending.values()), timeout=timeout)
    out = {}
    for name, task in pending.items():
        if not task.done():
            continue
        with LOCK:
            _source_jobs.pop((key, day, name), None)
        try:
            out[name] = task.result()
        except Exception as e:
            print("Источник", key, name, type(e).__name__, file=sys.stderr)
    return out


def board_state(status, h, a, end_period=0):
    status = status.lower().replace("ё", "е")
    part = re.search(r"([123])(?:-й)?\s*(?:период|перерыв)", status)
    suffix = "Б" if "буллит" in status or status.startswith("б ") else "ОТ" if "овертайм" in status or status.startswith("от ") else ""
    if "завершен" in status or "окончен" in status:
        p, code = 5 if suffix == "Б" else 4 if suffix else 3, "finished"
    elif suffix:
        p, code = (5, "bullet_series") if suffix == "Б" else (4, "overtime")
    elif part or ("перерыв" in status and end_period):
        p = int(part[1]) if part else end_period
        code = ("break_first", "break_second", "break_third")[p-1] if "перерыв" in status else ("1st-period", "2st-period", "3st-period")[p-1]
    else:
        return None
    return dict(code=code, period=p, h=int(h), a=int(a), x=suffix, goals=[], pens=[], ko=None, score_only=True)


def side_match(key, first, second, opponent):
    norm = lambda n: re.sub(r"[\s.‑–—-]+", "", n.casefold().replace("ё", "е"))
    names = {"sal": ["Салават Юлаев", "Салават Юл"], "nat": ["Россия", "Россия 25"],
             "toros": ["Торос"], "tolpar": ["Толпар"]}[key]
    for home, us, them in [(True, first, second), (False, second, first)]:
        if norm(us) in {norm(n) for n in names} and norm(them) == norm(opponent):
            return home
    return None


def allhockey_board(page, key, day, opponent):
    stamp = datetime.strptime(day, "%Y-%m-%d").strftime("%d.%m.%Y")
    league = {"sal": "khl", "nat": "international", "toros": "vhl", "tolpar": "mhl"}[key]
    for path, body in re.findall(r'<noscript>\s*<a href="/stat/([^/]+)/[^"]+/match/[^"]+">([^<]+)</a>', page):
        if path != league:
            continue
        m = re.fullmatch(r"(\d{2}\.\d{2}\.\d{4}) (\d{1,2}:\d\d) (?:[A-Z]+|Сборная|[КМВ]ХЛ) (.+?) - (.+?) \((\d+):(\d+)\) (.+)", " ".join(body.split()))
        if not m or m[1] != stamp:
            continue
        home = side_match(key, m[3], m[4], opponent)
        board = board_state(m[7], m[5], m[6])
        if board and home is not None:
            return dict(board, home=home, ko=ko_at(day, m[2]))


def livesport_board(page, key, day, opponent):
    # В верхней карусели нет даты. Берём только явно датированную строку в календаре.
    for block in re.findall(r'<section class="m-t m-t-date">(.*?)</section>', page, re.S):
        current = False
        for kind, body in re.findall(r'<li class="([^"]+)">(.*?)</li>', block, re.S):
            if kind == "m-date":
                m = re.match(r"(\d{1,2}) ([а-я]{3})", _otext(body))
                current = m and int(m[1]) == int(day[8:]) and RU_MON3.get(m[2]) == int(day[5:7])
            elif current:
                m = re.search(r'<u>([^<]+)</u><b>([^<]+)</b><i>(\d+):(\d+)</i><b>([^<]+)</b>', body)
                if m:
                    home = side_match(key, m[2], m[5], opponent)
                    board = board_state("окончен" if kind == "m-ok" else m[1], m[3], m[4])
                    if board and home is not None:
                        return dict(board, home=home)


def extra_sources(key, day, opponent):
    jobs = {"AllHockey": lambda: allhockey_board(page_cached("https://allhockey.ru/", 20), key, day, opponent)}
    if key in ("nat", "sal"):
        jobs["LiveSport"] = lambda: livesport_board(page_cached("https://www.livesport.ru/hockey/", 30), key, day, opponent)
    return jobs


def league_stats(page):
    # У лиг текстовые протоколы идут от новых событий к старым, цифры «за два периода» не равны второму периоду.
    fields = {"Броски в створ": "sog", "Вбрасывания": "fo", "Блокированные броски": "blk",
              "Силовые приемы": "hit", "Штраф": "pim", "Голы": "goals"}
    result = {}
    for s in re.findall(r"Статистика (?:матча|овертайма|[1234](?:-го)? периода|за два периода):[^<]{0,40}(?:</(?:strong|b)>)?[^<]{1,660}", page):
        line = _otext(s).replace("ё", "е")
        p = re.match(r"Статистика (\d)", line)
        row = {}
        for label, field in fields.items():
            m = re.search(label + r":\s*(\d+)\s*[-–—]\s*(\d+)", line)
            if m:
                row[field] = [int(m[1]), int(m[2])]
        if row:
            period = "4" if line.startswith("Статистика овертайма") else p[1] if p else "now"
            result.setdefault(period, row)
    return result


def league_header(page, key):
    if key == "toros":
        status = re.search(r'class="game__status">([^<]+)', page)
        score = re.search(r'class="game__score">(.*?)</div>', page, re.S)
        pair = re.search(r"(\d+)\s*:\s*(\d+)", _otext(score[1])) if score else None
    else:
        status = re.search(r'class="game_info_score-byperiod_val[^"]*">([^<]+)', page)
        pair = re.search(r'class="game_info_score-item game_info_score-item-h[^"]*">(\d+)</div>.{0,260}?class="game_info_score-item game_info_score-item-v[^"]*">(\d+)</div>', page, re.S)
    if status and pair:
        ends = re.findall(r"Окончание ([123]) периода", page)
        board = board_state(status[1].strip(), pair[1], pair[2], max(map(int, ends), default=0))
        # После сирены заголовок ВХЛ меняется на «Матч завершен» без указания овертайма.
        if board and board["code"] == "finished" and not board["x"]:
            if re.search(r"Окончание серии (?:буллитов|бросков)|Статистика серии буллитов", page, re.I):
                board.update(period=5, x="Б")
            elif re.search(r"(?:Окончание|Статистика) овертайма", page, re.I):
                board.update(period=4, x="ОТ")
        return board


def period_stats(stats, home):
    def orient(row):
        return {k: v if home else v[::-1] for k, v in row.items()}
    ps = []
    for p in "1234":
        row = orient(stats.get(p, {}))
        if row:
            ps.append({"p": int(p), "sc": row.pop("goals", []), "v": row})
    total = orient(stats.get("now", {}))
    return {"now": total, "ps": ps} if total or ps else None


def orient_board(board, home):
    if board.get("home", home) == home:
        return board
    return dict(board, home=home, h=board["a"], a=board["h"],
                goals=[dict(g, h=g["a"], a=g["h"], home=not g["home"]) for g in board["goals"]],
                pens=[dict(p, home=None if p["home"] is None else not p["home"]) for p in board["pens"]])


def choose_board(candidates, previous, home, st, now):
    # Не считаем кэш и два представления одного сайта независимыми голосами.
    active = [(name, orient_board(b, home)) for name, b in candidates if b and b.get("period") and not b.get("old")]
    if not active:
        goal_review.reset(st)
        return None, {}
    def score(b):
        return (b["h"], b["a"]) if home else (b["a"], b["h"])
    rows = [{"name": name, "score": "%d:%d" % score(b), "period": b["period"],
             "break": b["code"] in SE_BREAK_P, "final": b["code"] == "finished"} for name, b in active]
    scores = [score(b) for _, b in active]
    mode = "single" if len(active) == 1 else "agree" if len(set(scores)) == 1 else "conflict"
    info = {"sync": mode, "sources": rows}
    if mode == "conflict":
        info["conflict_since"] = previous.get("conflict_since") or int(now)
    usable = [(n, b) for n, b in active if (not previous.get("fin") or b["code"] == "finished")
              and (b["code"] == "finished" or b["period"] >= previous.get("period", 0))]
    if not usable:
        goal_review.reset(st)
        return None, info
    # Приоритет протоколу. Резерв заменяет отставший источник при двух совпавших показаниях
    # или после устойчивого перехода к следующему периоду.
    scores = [score(b) for _, b in usable]
    name, best = usable[0]
    for n, b in usable[1:]:
        # Запоздавшие табло, на которых игра ещё идёт, не отменяют финальную сирену лиги.
        if name in goal_review.LEAGUES and any(x < y for x, y in zip(score(b), score(best))):
            continue
        if name in goal_review.LEAGUES and best["code"] == "finished" and b["code"] != "finished":
            continue
        votes, best_votes = scores.count(score(b)), scores.count(score(best))
        advanced = best["code"] != "finished" and (b["period"] > best["period"] or b["code"] == "finished")
        if (votes >= 2 and votes > best_votes) or (advanced and score(b) == score(best)):
            name, best = n, b
    prior = (previous["us"], previous["them"]) if previous.get("period") else None
    if prior and mode == "conflict" and score(best) == prior and scores.count(prior) == 1:
        ahead = [(n, b) for n, b in usable if min(x-y for x, y in zip(score(b), prior)) >= 0 and sum(score(b)) > sum(prior)]
        if ahead and best["code"] != "finished":
            n, b = ahead[0]
            key = n + str(score(b))
            if st.get("ahead") != key:
                st.update(ahead=key, ahead_at=now)
            if now - st["ahead_at"] >= 40:
                name, best = n, b
        else:
            st.pop("ahead", None)
    else:
        st.pop("ahead", None)
    if prior and any(x < y for x, y in zip(score(best), prior)):
        if mode == "conflict":
            goal_review.reset(st)
            return None, info
        if not goal_review.confirm(st, previous, prior, score(best), usable, now, SE_BREAK_P, home):
            return None, info
        info["correction"] = True
    goal_review.reset(st)
    if prior and sum(score(best)) > sum(prior) and best["code"] != "finished":
        key = f"{best['h']}:{best['a']}"
        if goal_review.repeated(st, key, None):
            proofs = [b["proof"] for _, b in usable if score(b) == score(best) and b.get("proof")]
            if not proofs or any(goal_review.repeated(st, key, proof.get(key)) for proof in proofs):
                return None, info
    info["source"] = name
    # При одинаковом счёте протокол дополняет табло. Не смешиваем авторов разных голов.
    same = [b for _, b in usable if score(b) == score(best)]
    detail = next((b for b in same if b.get("goals") or b.get("pens")), best)
    if detail is not best:
        best = dict(best, goals=detail["goals"], pens=detail["pens"], score_only=False)
    return best, info


def protocol_clock(page):
    # На сайте лиги время начала периода на арене выглядит так же, как игровое.
    # Часы с иконкой часов и служебные строки начала/конца не включаем.
    seconds = []
    for item in _O_EVENT.split(page)[1:]:
        block = item.split(">", 1)[-1].split("</li>", 1)[0]
        if "glyphicon-time" in block:
            continue
        text = _otext(block)
        match = re.match(r"(\d{1,2}):([0-5]\d)\s+(?!Начало|Окончание)", text)
        if match:
            seconds.append(int(match[1]) * 60 + int(match[2]))
    return max(seconds, default=0)


def strength_at(live):
    t = live.get("clock", 0)
    if not t or live.get("fin") or live.get("intermission") or live.get("period", 0) > 3:
        return None
    if not (live["period"]-1)*1200 <= t <= live["period"]*1200:
        return None
    active = []
    for pen in live.get("pens", []):
        length = pen.get("min")
        if length not in (2, 4, 5) or pen.get("mine") is None or not pen["t"]:
            continue
        left = pen["t"] + length*60 - t
        if not 0 < left <= length*60:
            continue
        if length == 4:
            return None
        if any(e.get("kind") == "full" and e.get("mine") == pen["mine"] and e["t"] > pen["t"] for e in live.get("events", [])):
            continue
        if length == 2 and any(g["t"] > pen["t"] and g["mine"] != pen["mine"] for g in live.get("goals", [])):
            continue
        active.append(dict(t=t, left=left, ours=not pen["mine"]))
    return active[0] if len(active) == 1 else None


def feed_meta(live, prev, now):
    if not live.get("period") or live.get("wait"):
        return
    if live.get("d") != prev.get("d"):
        prev = {}

    def signature(l):
        return [(e.get("t"), e.get("who"), e.get("why"), e.get("a")) for e in l.get("goals", []) + l.get("pens", []) + l.get("events", [])]
    def state(l):
        return (l.get("us"), l.get("them"), l.get("period"), l.get("intermission"), l.get("fin"), l.get("clock"))
    power = strength_at(live)
    if power:
        live["power"] = power
    changed = signature(live) != signature(prev)
    live["activity"] = int(now) if changed or state(live) != state(prev) else prev.get("activity", int(now))
    if signature(live):
        live["event_ts"] = int(now) if changed else prev.get("event_ts", int(now))


def team_sources(key, d, now, nat, pinned=None):
    scheduled = pinned or nat or season_team(key).get(d)
    ko = (scheduled or {}).get("kickoff")
    if scheduled and scheduled.get("msk"):
        ko = ko_at(d, scheduled["msk"])
    def express():
        rec = team_match(key, d, now)
        if not rec:
            return None, None
        kickoff = rec.get("kickoff") or ko
        if not pinned and kickoff and not kickoff - 3600 <= now <= kickoff + 18000:
            return rec, None
        try:
            page = fetch(f"{SE}/hockey/L/matchcenter/{rec['id']}/")
            se = se_feed(page, rec["id"])
        except Exception:
            page, se = "", None
        if se and page:
            try:
                se["totals"] = parse_se_stats(page, TEAMS[key]["name"])
            except (ValueError, TypeError, KeyError):
                pass
        if key == "nat" and ko and now >= ko:
            se = nat_source(d, rec, se)
        return rec, se

    jobs = {"СЭ": express}
    if scheduled and (pinned or not ko or ko - 3600 <= now <= ko + 18000):
        if nat:
            jobs["ФХР"] = lambda: fhr_feed(d, nat["o"], now)
        elif not nat:
            jobs["лига"] = lambda: online_feed(key, d, now)
        if not ko or now >= ko:
            jobs.update(extra_sources(key, d, scheduled["o"]))
    reads = read_sources(key, d, jobs)
    rec, se = reads.get("СЭ") or (None, None)
    official, on = reads.get("ФХР"), reads.get("лига")
    if not rec and scheduled:
        rec = dict(scheduled, home=scheduled.get("home", (official or {}).get("home", True)), kickoff=ko)
    if not rec:
        if not pinned:
            goal_review.reset(load("sent").get(d + "t-" + key, {}))
        return None, None, None, {}
    if scheduled and "o" in rec and side_match(key, CLUBS[key] if key != "sal" else SAL, rec["o"], scheduled["o"]) is None:
        # Изменённый календарь СЭ не смешиваем с прежней парой команд.
        reads, on, official = {}, None, None
    elif ko and not rec.get("kickoff"):
        rec = dict(rec, kickoff=ko)
    if key in ONLINE and "лига" not in jobs and (not rec.get("kickoff") or rec["kickoff"]-3600 <= now <= rec["kickoff"]+18000):
        on = online_feed(key, d, now)
    if on and on.get("teams") and side_match(key, *on["teams"], rec["o"]) != rec["home"]:
        on = None
    primary = official if nat else (on or {}).get("board") if not (on or {}).get("old") else None
    name = "ФХР" if nat else TEAMS[key]["league"]
    if primary:
        primary = orient_board(primary, rec["home"])
        rows = primary.get("goals") if nat else on.get("goals")
        primary = dict(primary, proof=goal_review.protocol(primary, rows))
    if se and se.get("period") and not se.get("score_only"):
        se = dict(se, proof=goal_review.protocol(se, se.get("goals")))
    candidates = [(name, primary), ("Спорт-Экспресс", se)] + [(n, reads.get(n)) for n in ("AllHockey", "LiveSport")]
    previous = TL[key] if not pinned and TL[key].get("d") == d else {}
    state = {} if pinned else load("sent").get(d + "t-" + key, {})
    if not previous.get("period"):
        goal_review.reset(state)
    previous = sal_feed.prior_score(state, previous, rec["home"])
    chosen, info = choose_board(candidates, previous, rec["home"], state, now)
    if official and official.get("lineup") and ko and now < ko:
        se = dict(se or official, lineup=official["lineup"])
    totals = (se or {}).get("totals")
    if chosen:
        if not nat:
            # Протоколы клубов обрабатываются отдельно. Сохраняем также данные из карточки СЭ.
            chosen = dict(chosen, score_only=info["source"] in ("AllHockey", "LiveSport"),
                          goals=(se or {}).get("goals", []), pens=(se or {}).get("pens", []))
            if on and on.get("goals") and on.get("board"):
                on = dict(on, goals=[g for g in on["goals"] if g["h"] <= chosen["h"] and g["a"] <= chosen["a"]])
        se = chosen
    elif info:
        se = None
        on = None
    if (on and on.get("stats")) or (official and official.get("stats")):
        stats = period_stats((on or official)["stats"], (official or {}).get("home", rec["home"]))
        if stats:
            info["per"] = stats
    if (on or official) and not (on or official).get("old"):
        info["clock"] = (on or official).get("clock", 0)
    if totals:
        stats = info.setdefault("per", {"now": {}, "ps": []})
        info["stat_diff"] = sorted(k for k in stats["now"] if k in totals and stats["now"][k] != totals[k])
        stats["now"] = dict(totals, **stats["now"])
    if info.get("source") and info["source"] != name:
        info["fallback"] = True
    return rec, se, on, info


def _new_penalties(st, pens, national=False):
    """Уточнение фамилии не создаёт новое удаление. Различаем одновременные штрафы и 2+10."""
    legacy = st.setdefault("pen_keys" if national else "pens", [])
    people = st.setdefault("penalty_people", {})
    prior = set(legacy) if not people else set()
    slots = [f"{p['t']}|{p['mine']}|{p['min']}|{nk(p['why'])}" for p in pens]
    for p, slot in zip(pens, slots):
        name = p["who"] or p.get("served") or ""
        # Продолжаем читать и записывать ключи прежней версии при смене кода в ходе матча.
        if national:
            prefix = f"{p['t']}|{p['mine']}|{p['min']}|"
            old, unnamed = prefix + (p["who"] or ""), prefix
        else:
            old = f"{p['t']}|{name}|{int(p['mine'])}"
            unnamed = f"{p['t']}||{int(p['mine'])}"
        if old not in legacy:
            legacy.append(old)
        known = people.setdefault(slot, [])
        person = nk(name)
        if person in known:
            continue
        single = slots.count(slot) == 1
        if single and len(known) == 1 and (not known[0] or not person):
            if person:
                known[0] = person
            continue
        known.append(person)
        if old not in prior and not (single and unnamed in prior):
            yield p


def farm_periods(per, us, them, extra):
    play = [us, them]
    if extra == "Б":
        play[int(them > us)] -= 1
    # В тексте лиги складываем только полный набор периодов до сирены, без победного буллита.
    rows = (per or {}).get("ps", [])
    if ([r["p"] for r in rows] == ([1, 2, 3, 4] if extra else [1, 2, 3])
            and all(matchdays._pair(r["sc"]) for r in rows)
            and [sum(r["sc"][i] for r in rows) for i in (0, 1)] == play):
        return rows
    return []


def farm_final_stats(key, d, rec, us, them, extra, per, now):
    """Дополнительные цифры берём только из уже запрошенных данных."""
    fields = ("sog", "fo", "pim")
    rows = farm_periods(per, us, them, extra)
    totals = {}
    for field, _, _ in PER_ROWS:
        if rows and all(matchdays._pair(r["v"].get(field)) for r in rows):
            totals[field] = [sum(r["v"][field][i] for r in rows) for i in (0, 1)]
    if all(k in totals for k in fields):
        return totals

    # Итоговые счётчики лиги могут появиться до строк последнего периода.
    # Используем тот же проверенный протокол и общий кэш, что и в «Матчах дня».
    fixture = season_team(key).get(d)
    if (not fixture or fixture.get("home") != rec["home"] or not fixture.get("o")
            or fixture["o"].casefold() != rec["o"].casefold()):
        return totals
    team = TEAMS[key]
    home, away = team["name"], fixture["o"]
    if not rec["home"]:
        home, away = away, home
    try:
        card = day_details.cards.public(_THIS, team["cal"], d, home, away, now=now) or {}
        game = card.get("game") or {}
        if (card.get("pending") or card.get("stale") or not 0 <= now - card.get("updated", 0) <= day_scores.FRESH
                or game.get("live") is not False or game.get("partial") or game.get("date") != d
                or game.get("league") != team["league"] or (game.get("home"), game.get("away")) != (home, away)
                or game.get("extra", "") != extra or game.get("score") != ([us, them] if rec["home"] else [them, us])):
            return totals
        verified = {}
        for field, _, _ in PER_ROWS:
            pair = game["stats"].get(field)
            if matchdays._pair(pair):
                verified[field] = pair if rec["home"] else pair[::-1]
        # При отсутствии счётчиков команд оба источника могут повторить одну
        # строку второй паузы. Совпадение счёта само по себе её не подтверждает.
        last = (game.get("periodStats") or [{}])[-1]
        previous = (per or {}).get("now", {})
        play = [min(us, them)] * 2 if extra == "Б" else [us, them]
        if (previous.get("goals") == play and not any(k in last for k in fields)
                and all(previous.get(k) == verified[k] for k in fields if k in verified)):
            return totals
        totals.update(verified)
    except Exception as exc:
        print("Сводка фарм-клуба", key, type(exc).__name__, file=sys.stderr)
    return totals


def farm_period_scores(rec, rows):
    # ВХЛ и МХЛ отдают голы за период. В шапке нужен накопленный счёт.
    scores = []
    us = them = 0
    for row in rows:
        us += row["sc"][0]
        them += row["sc"][1]
        scores.append((PERIOD_NAME[row["p"]], board_pair(rec, (us, them))))
    return scores


def farm_recap(key, rec, us, them, extra, per, stats, feed):
    name = TEAMS[key]["name"]
    card = col.Card("📊", "Статистика матча").score(*club_board(name, rec, us, them))
    if extra:
        card.line("По буллитам" if extra == "Б" else "В овертайме")
    if stats:
        card.blank().line("За весь матч", bold=True).stats(board_stats(rec, stats), PER_ROWS)
    rows = farm_periods(per, us, them, extra)
    card.periods(farm_period_scores(rec, rows))
    events = []
    for goal in feed:
        if goal.get("who"):
            h, a = board_pair(rec, (goal["us"], goal["them"]))
            side = name if goal.get("mine") else rec["o"] if goal.get("mine") is False else ""
            events.append((f"{h}:{a}", goal.get("t"), side, goal["who"], goal["a"]))
    card.goals(events)
    details = [(PERIOD_NAME[r["p"]], board_stats(rec, r["v"])) for r in rows if r["v"]]
    return card.by_period(details, PER_ROWS)


def more_notices(key, rec, se, st, feed, pens, us, them, now, late, per, d):
    current = se["period"]
    label = CLUBS[key] + " — " + rec["o"]
    score = f"{label} · {us}:{them}"
    if key == "nat":
        for p in _new_penalties(st, pens, national=True):
            if not late and not st["fin"] and se["code"] != "finished":
                who = p["who"] or p["served"] or "Командный штраф"
                side = CLUBS[key] if p["mine"] else rec["o"] if p["mine"] is False else label
                optional_notice(key, "pen", f"⛔ Удаление · {side}\n{who} · {p['min']} мин · {p['why']}\n{goal_time(p['t'])}")
    if not late and not st["fin"] and se["code"] != "finished":
        ended = current if se["code"] in SE_BREAK_P else current-1
        if ended > st.get("end_period", 0) and ended > 0:
            last = [g for g in feed if g.get("p", 0) <= ended]
            sc = f"{last[-1]['us']}:{last[-1]['them']}" if last else "0:0" if not (us or them) else ""
            if current == ended:
                sc = f"{us}:{them}"
            text = f"⏱ {label} · {ended}-й период завершён" + (f"\nСчёт {sc}" if sc else "")
            if key in ONLINE:
                name = TEAMS[key]["name"]
                title = PERIOD_NAME.get(ended, f"{ended}-й период") + " завершён"
                card = col.Card("⏱", title)
                if sc:
                    board = club_board(name, rec, *sc.split(":"))
                    card.score(*board)
                    data = next((r["v"] for r in (per or {}).get("ps", []) if r["p"] == ended), None)
                    delta = board_stats(rec, data or {})
                    if delta and ended in PER_TITLE:
                        card = period_card(board, ended, delta, None)
                else:
                    card.teams(*club_board(name, rec, us, them)[:2])
                text = card.build(text)
            optional_notice(key, "period", text)
    st["end_period"] = max(st.get("end_period", 0), current if se["code"] in SE_BREAK_P else current-1)
    if se["code"] == "finished" and not late and not st["fin"]:
        lines = ["📊 " + score]
        for g in feed:
            if g["who"]:
                lines.append(f"{g['us']}:{g['them']} · " + g["who"] + (" (" + ", ".join(g["a"]) + ")" if g["a"] else ""))
        farm = key in ONLINE
        stats = (farm_final_stats(key, d, rec, us, them, se.get("x", ""), per, now)
                 if farm else (per or {}).get("now", {}))
        for k, title in (("sog", "Броски в створ"), ("fo", "Вбрасывания"), ("pim", "Штраф")):
            pair = stats.get(k)
            if pair:
                lines.append(title + " · %s:%s" % tuple(pair))
        if len(lines) > 1:
            text = "\n".join(lines)
            if farm:
                text = farm_recap(key, rec, us, them, se.get("x", ""), per, stats, feed).build(text)
            optional_notice(key, "recap", text, delivery_key=f"{key}|{d}|recap" if farm else None)


def merge_farm(key, rec, se, on, correction):
    """Дополняем протокол карточкой того же матча, не создавая второй экземпляр события."""
    rows = (on or {}).get("goals", [])
    goals = [dict(g) for g in rows if not correction or (g["h"] <= se["h"] and g["a"] <= se["a"])]
    pens = list((on or {}).get("pens", []))
    for g in se["goals"]:
        if g["h"] > se["h"] or g["a"] > se["a"] or not g["who"]:
            continue
        match = next((v for v in goals if (v["h"], v["a"]) == (g["h"], g["a"])), None)
        if match:
            if not match["who"]:
                match["who"] = g["who"]
            if match["who"] == g["who"] and not match["ast"]:
                match["ast"] = g["ast"]
        elif g["h"] + g["a"] == len(goals) + 1 and g["t"]:
            goals.append(dict(g, team=CLUBS[key] if g["home"] == rec["home"] else rec["o"]))
    for p in se["pens"]:
        if p["home"] is None or not p["t"]:
            continue
        team = CLUBS[key] if p["home"] == rec["home"] else rec["o"]
        if not any(abs(v["t"] - p["t"]) <= 2 and team_is(key, v["team"]) == (team == CLUBS[key])
                   and (not v["who"] or not p["who"] or v["who"] == p["who"]) for v in pens):
            pens.append(dict(p, team=team, served=""))
    return dict(on or {"old": True}, goals=goals, pens=pens) if goals or pens or on else None


def team_live_day(key, now):
    """Дату матча сохраняем до сирены, даже если в Уфе уже следующий день."""
    local = datetime.fromtimestamp(now, UFA)
    today = local.date().isoformat()
    national = nat_calendar() if key == "nat" else {}
    if key != "nat" and local.hour >= 8:
        return today, None  # днём ищем карточку на сайтах даже при неполном календаре лиги
    for d in (today, (local.date() - timedelta(days=1)).isoformat()):
        if key == "nat":
            ko = national.get(d, {}).get("kickoff")
        else:
            # В ночные часы используем только локальные сведения о начале.
            cached = TL[key] if TL[key].get("d") == d else {}
            ref = key + "|" + d
            ko = (cached.get("kickoff") or (load("tids").get(ref) or {}).get("kickoff")
                  or (load("fko").get(ref) or {}).get("ko"))
            if not ko:
                hm = (season_team(key).get(d) or {}).get("msk")
                ko = ko_at(d, hm) if hm else None
        if ko and -3600 <= now - ko <= 5 * 3600:
            return d, national.get(d)
    return None, None


def farm_lineup_notice(key, d, rec, ko, now, st, on, se, names):
    """Единственная предматчевая отправка. Смена источника не создаёт нового события."""
    from farm_sostav import MIN_SEEN
    if (st.get("lineup") or not ko or ko - now > 3600 or rec.get("unknown_time")
            or datetime.fromtimestamp(ko, UFA).date().isoformat() != d):
        return
    if (now >= ko or st.get("kick") or st.get("fin") or st.get("p")
            or any(b.get("period") or b.get("goals") or b.get("pens") or b.get("code") == "finished"
                   for b in (on, on.get("board") or {}, se))):
        st["lineup"] = True
        return
    side = "A" if rec["home"] else "B"
    comp = on.get("comp", {}).get(side, [])
    roster = comp or names or se.get("lineup", [])
    if not MIN_SEEN <= len(roster) <= 24 or len(set(map(nk, roster))) != len(roster):
        return
    numbers = on.get("shirts", {}).get(side, {}) if comp else {}
    caps = on.get("caps", {}).get(side, {}) if comp else {}
    if numbers and (set(numbers) != set(comp) or len(set(numbers.values())) != len(comp)):
        return
    groups = farm_card.formation(comp, on, side) if comp else None
    # Ранний список из канала клуба не должен закрыть ещё не опубликованные звенья.
    if not groups and ko - now > (900 if comp else 300):
        return
    team = TEAMS[key]
    when = datetime.fromtimestamp(ko, UFA)
    source = "Заявка " + team["league"] if comp else "Канал клуба" if names else "Спорт-Экспресс"
    caption = (f"📋 {team_teams(key, rec)}\n{when:%d.%m · %H:%M} по Уфе"
               f" · Состав {team['gen']}\n{pl_ru(len(roster), PLAYER_RU)} · {source}")
    text = caption + "\n" + "\n".join(f"{numbers[n]}. {n}" if numbers.get(n) else n for n in roster)
    card = farm_card.render(farm_card.lineup, caption, key, ko, rec, roster, numbers, caps, groups)
    # Приоритет «Салавата» не закрывает явную подписку на предматчевую карточку без звука.
    optional_notice(key, "lineup", text, delivery_key=f"{key}|{d}|lineup", _card=card)
    st["lineup"] = True


@RELEASE.work
def team_tick(key, now):
    """Раз в 10 секунд во время матча команды: счёт, голы, удаления → TL[key]; сообщения в бот: начало, голы, итог
    (для сборной ещё напоминание за 30 минут). Возвращает True, пока идёт матч (опрашивать чаще)."""
    T = TEAMS[key]
    d, nat = team_live_day(key, now)
    if not d:
        return team_pinned(key, now)
    rec, se, on, info = team_sources(key, d, now, nat)
    ko = (nat or {}).get("kickoff") or (rec or {}).get("kickoff")
    if (not rec and TL[key].get("d") == d and TL[key].get("period") and not TL[key].get("fin")
            and 0 <= now - (TL[key].get("kickoff") or 0) <= 5 * 3600):
        TL[key]["wait"] = True
        return True
    if key != "nat" and (not rec or (ko and not (ko - 3600 <= now <= ko + 5 * 3600))):
        return team_pinned(key, now)
    sent = load("sent")
    sk = d + "t-" + key
    st = sent.get(sk)
    # Ленту и отметки обработанных событий ведём даже в тишине, иначе после сирены придут старые голы.
    quiet = key in CHAT_FARM and sal_priority(now)
    late = quiet or ((not st or not st.get("kick")) and ko and now - ko > 900)
    if st is None:
        st = {"pre": False, "kick": False, "goals": [], "fin": False, "p": 0, "wait": {}}
    st.setdefault("wait", {})
    off = f"\nНе присылать про {T['gen']}: {T['cmd']} · только итог: /settings"
    if key == "nat" and rec and now >= ko:
        # Не откатываемся на предыдущий период или на кэш до финала.
        prev = NATL if NATL.get("d") == d else {}
        if se and se["code"] != "finished" and (prev.get("fin") or prev.get("period", 0) > se["period"]
                or (prev.get("intermission") and prev["period"] == se["period"] and se["code"] not in SE_BREAK_P)):
            se = None
        # После сбоя не рассылаем запоздалый старт и старые голы.
        late = late or (not st["kick"] and now - ko > 900)
    if se and se["ko"] and not ko:
        ko = se["ko"]
    side = "A" if rec and rec["home"] else "B"
    comp = on["comp"][side] if on else []
    names = []
    try:
        if comp:
            farm_lineup(key, d, rec, comp, now)
        elif key in ONLINE and rec and T.get("tg"):  # трансляция лиги заявку ещё не выложила — картинка «Состав на матч» в канале клуба
            names = farm_tg_lineup(key, d, now, ko)
            if names:
                farm_lineup(key, d, rec, names, now, src="tg")
    except Exception as e:
        print(f"{T['title']} — источник состава:", e, file=sys.stderr)
    try:
        if key in CHAT_FARM:
            farm_lineup_notice(key, d, rec, ko, now, st, on or {}, se or {}, names)
    except Exception as e:
        print(f"{T['title']} — состав на матч:", e, file=sys.stderr)
    if (on and on.get("period") and not on.get("old") and (not ko or now >= ko)
            and (not se or se["code"] in ("not-started", ""))):
        period = on["period"]
        last = on["goals"][-1] if on["goals"] else {}
        se = dict(se or {"goals": [], "pens": [], "h": last.get("h", 0), "a": last.get("a", 0), "x": "", "ko": None},
                  period=period, code=("1st-period", "2st-period", "3st-period")[period - 1])
    if not se and on and not on.get("old") and on["goals"]:  # «Спорт-Экспресс» не открылся, а трансляция лиги идёт: счёт — из неё
        tl = max(x["t"] for x in on["goals"] + on["pens"])
        se = {"code": "", "period": min(4, max(1, (tl - 1) // 1200 + 1)), "goals": [], "pens": [], "h": on["goals"][-1]["h"],
              "a": on["goals"][-1]["a"], "x": "", "ko": None}
    if se and not info.get("source") and se.get("code") != "not-started" and not info.get("correction"):
        # Лента без заголовка тоже не должна снижать счёт в обход сверки.
        prev = sal_feed.prior_score(st, TL[key] if TL[key].get("d") == d else {}, rec["home"])
        pair = (se["h"], se["a"]) if rec["home"] else (se["a"], se["h"])
        if (prev.get("period") and (pair[0] < prev["us"] or pair[1] < prev["them"] or
                (sum(pair) > prev["us"] + prev["them"] and goal_review.repeated(st, f"{se['h']}:{se['a']}", None)))):
            se = on = None
    if not se or (se["code"] in ("not-started", "") and not (on and (on["goals"] or on["pens"]))):
        if ko and now >= ko:
            se = None
        team_set(key, d, rec, nat, now, None, ko, wait=not se)
        if not TL[key].get("period") and rec:
            TL[key].update(sal_feed.prior_score(st, {}, rec["home"]))
        if info:
            TL[key].update(info)
        with LOCK:
            sent[sk] = st
            save("sent")
        return bool(ko and now >= ko - 120)
    started = se["code"] not in ("not-started", "") or bool(se["goals"]) or bool(on and (on["goals"] or on["pens"]))
    if not st["kick"] and started:
        st["kick"] = True
        if not late:
            text = f"🏒 {T['title']}: матч начался!\n{team_teams(key, rec)}" + ("" if key == "nat" else off)
            if key in ONLINE:
                names = club_board(T["name"], rec, 0, 0)[:2]
                card = col.Card("🏒", "Матч начался!").teams(*names)
                card.blank().line(f"Не присылать про {T['gen']}  {T['cmd']}").line("Только итог  /settings")
                text = card.build(text)
            push_team(key, text, kind="start", delivery_key=f"{key}|{d}|start",
                      **({} if key == "nat" else {"reply_markup": farm_start_kb(key, d)}))
    if info.get("correction"):
        _score_correction(key, d, st, rec["home"], se["h"], se["a"])
        st["wait"] = {}
        st.pop("seq", None)
        st["board_total"] = se["h"] + se["a"]
        st["corrections"] = st.get("corrections", 0) + 1
        if not late and not st["fin"]:
            push_team(key, team_score_notice(key, rec, "❌ Исправление счёта", se["h"], se["a"]), kind="goal",
                      delivery_key=f"{key}|{d}|cancel|{st['corrections']}")
    if key in ONLINE and se.get("score_only"):
        # Одно табло не даёт хронологии. Не придумываем последовательность голов.
        previous = TL[key] if TL[key].get("d") == d else {}
        us, them = (se["h"], se["a"]) if rec["home"] else (se["a"], se["h"])
        feed = [g for g in previous.get("goals", []) if g["us"] <= us and g["them"] <= them]
        pens = previous.get("pens", [])
    elif key in ONLINE:
        on = merge_farm(key, rec, se, on, info.get("correction"))
        feed, pens, us, them = farm_events(key, d, rec, se, on, st, now, late, ko)
    else:
        feed, pens, us, them = nat_events(key, rec, se, st, now, late, d)
    more_notices(key, rec, se, st, feed, pens, us, them, now, late, info.get("per"), d)
    if se.get("score_only") and not info.get("correction"):
        # Когда играет «Салават», фарм-клубам не приходят даже квитанции Telegram.
        # Запоминаем только реально наблюдавшиеся и сверенные ступени счёта.
        if info.get("sync") == "agree" and us + them:
            agreed = st.setdefault("agreed_scores", [])
            if [us, them] not in agreed:
                agreed.append([us, them])
        previous = st.get("last_score")
        if previous is not None and previous != [us, them] and not late and not st["fin"] and se["code"] != "finished":
            push_team(key, team_score_notice(key, rec, "🏒 Счёт по табло", se["h"], se["a"]), kind="goal",
                      goal=(d, us, them), **(chat_farm_mk(key, d) if key in CHAT_FARM else {}))
        st["board_total"] = us + them
    st["last_score"] = [us, them]
    if se["code"] == "finished" and not st["fin"]:
        st["fin"] = True
        if not late:
            res = "победа" if us > them else "поражение" if us < them else "матч окончен"
            if us != them and se["x"]:
                res += " по буллитам" if se["x"] == "Б" else " в овертайме"
            sy = list(dict.fromkeys(f["who"] for f in feed if f["sy"]))
            h, a = (us, them) if rec["home"] else (them, us)
            text = (f"🏁 {T['title']}: {res}!\n{team_line(key, rec, h, a)}"
                      + (f"\n💚 Голы игроков «Салавата»: {', '.join(sy)}" if sy else "")
                      + ("\nМатч сборной — очки в игре не начисляются." if key == "nat" else ""))
            if key in ONLINE:
                title = "Победа" if us > them else "Поражение" if us < them else "Матч окончен"
                if us != them:
                    title += " " + T["gen"]
                    if se["x"]:
                        title += " по буллитам" if se["x"] == "Б" else " в овертайме"
                card = col.Card("🏁", title + "!").score(*club_board(T["name"], rec, us, them))
                card.periods(farm_period_scores(rec, farm_periods(info.get("per"), us, them, se["x"])))
                if sy:
                    card.blank().line("💚 Голы игроков «Салавата»", bold=True)
                    for player in sy:
                        card.line(player)
                text = card.build(text)
            push_team(key, text, kind="final",
                      delivery_key=f"{key}|{d}|final" if key in ONLINE else None)
    sal_feed.remember(st, us, them, se["period"])
    goal_review.remember(st, feed, rec["home"])
    team_set(key, d, rec, nat, now, {**info, "fhr": se.get("fhr"), "events": se.get("events", []),
                                     "score_only": bool(se.get("score_only")), "intermission": se["code"] in SE_BREAK_P,
                                     "us": us, "them": them, "period": se["period"], "x": se["x"], "goals": feed[-40:], "pens": pens[-40:],
                                     "fin": se["code"] == "finished"}, ko)
    with LOCK:
        sent[sk] = st
        save("sent")
    return not st["fin"]


def nat_events(key, rec, se, st, now, late, d=None):
    """Сборная: ФХР или СЭ. В ленту все эпизоды, в рассылку только новые голы."""
    T, ours = TEAMS[key], our_surnames()
    d = d or datetime.fromtimestamp(now, UFA).strftime("%Y-%m-%d")
    feed = []
    for g in se["goals"]:
        mine = g["home"] == rec["home"]
        us, them = (g["h"], g["a"]) if rec["home"] else (g["a"], g["h"])
        feed.append({"t": g["t"], "p": g["p"], "min": 0, "who": g["who"], "a": g["ast"], "mine": mine, "ru": mine, "us": us, "them": them,
                     "strength": g.get("strength", ""), "empty": g.get("empty", False),
                     "sy": bool(mine and g["who"] and is_ours(g["who"], ours))})
    sent_goals = st.setdefault("nat_messages", {})
    for g, f in zip(se["goals"], feed):
        gk = f"{g['h']}:{g['a']}"
        head = "🚨 ГОЛ СБОРНОЙ РОССИИ!" if f["mine"] else f"Гол — {rec['o']}"
        who = f["who"] + (f" ({', '.join(f['a'])})" if f["a"] else "") if f["who"] else ""
        mark = " — игрок «Салавата Юлаева»! 💚" if f["sy"] else ""
        when = goal_time(f["t"]) if f["t"] else (PERIOD_NAME.get(f["p"]) or "")
        text = f"{head}\n{team_line(key, rec, g['h'], g['a'])}" + (f"\n🏒 {who}{mark}" if who else "") + (f"\n⏱ {when}" if when else "")
        if gk in st["goals"]:
            old = sent_goals.get(gk)
            if old and who and old["text"] != text and now - old["at"] < 1800 and len(f["a"]) >= old["n"]:
                _edit_goal(key, d, f["us"], f["them"], old["ids"], text)
                old.update(text=text, n=len(f["a"]))
            continue
        st["goals"].append(gk)
        if late or st["fin"] or goal_review.repeated(st, gk, f["t"]):
            continue
        if g["h"] + g["a"] <= st.get("board_total", 0):
            ids = _score_details(key, d, f["us"], f["them"], text)
        else:
            ids = push_team(key, text, silent=not f["mine"], kind="goal", goal=(d, f["us"], f["them"]))
        if ids:
            sent_goals[gk] = dict(ids=ids, text=text, at=now, n=len(f["a"]))
    pens = [{"t": p["t"], "who": p["who"], "why": p["why"], "min": p.get("min", 0), "served": p.get("served", ""),
             "mine": None if p["home"] is None else p["home"] == rec["home"],
             "sy": bool(p["home"] == rec["home"] and p["who"] and is_ours(p["who"], ours))} for p in se["pens"]]
    us, them = (se["h"], se["a"]) if rec["home"] else (se["a"], se["h"])
    return feed, pens, us, them


GOAL_WAIT = 150  # сколько ждём автора гола (трансляция лиги, канал клуба), потом шлём без него и допишем, когда появится


def farm_goal_text(key, rec, g):
    T, mine = TEAMS[key], g["home"] == rec["home"]
    head = f"🚨 Гол {T['gen']}!" if mine else f"Гол — {rec['o']}"
    who = g["who"] + (f" ({', '.join(g['ast'])})" if g["ast"] else "") if g["who"] else ""
    when = goal_time(g["t"]) if g["t"] else f"{g['min']}-я минута" if g.get("min") else (PERIOD_NAME.get(g["p"]) or "")
    original = f"{head}\n{team_line(key, rec, g['h'], g['a'])}" + (f"\n🏒 {who}" if who else "") + (f"\n⏱ {when}" if when else "")
    title = f"Гол {T['gen']}!" if mine else f"Гол «{rec['o']}»"
    names = (T["name"], rec["o"]) if rec["home"] else (rec["o"], T["name"])
    if g.get("p") == 5:
        return col.goal(original, title, (*names, g["h"], g["a"]), g["who"], [], 0, "Буллиты")
    return col.goal(original, title, (*names, g["h"], g["a"]), g["who"], g["ast"], g["t"], when)


def complete_protocol(goals, se):
    """Финальный счёт и каждая ступень счёта в протоколе должны совпадать."""
    if se.get("code") != "finished" or len(goals) != se["h"] + se["a"]:
        return False
    h = a = 0
    for g in goals:
        if not g.get("t") or (g["h"] - h, g["a"] - a) not in ((1, 0), (0, 1)):
            return False
        h, a = g["h"], g["a"]
    return (h, a) == (se["h"], se["a"])


def farm_events(key, d, rec, se, on, st, now, late, ko):
    """«Торос» и «Толпар»: голы обеих команд с авторами и передачами и удаления обеих команд. Источники: онлайн-трансляция лиги
    (всё сразу), счёт «Спорт-Экспресса» (гол виден, даже если трансляция лиги отстаёт), канал клуба (авторы наших голов),
    у «Тороса» ещё протокол ВХЛ. Гол без автора ждёт его GOAL_WAIT секунд, потом уходит; автора и передачи допишем в то же
    сообщение, когда они появятся (30 минут). Удаления — сразу, у соперника без звука."""
    T = TEAMS[key]
    goals = []
    for x in (on or {}).get("goals", []):
        home = rec["home"] if team_is(key, x["team"]) else not rec["home"]
        goals.append({"t": x["t"], "h": x["h"], "a": x["a"], "home": home, "who": x["who"], "ast": list(x["ast"]), "min": 0})
    # счёт после каждого гола, как его видели: из трансляции лиги, дальше — по счёту «Спорт-Экспресса» (он бывает впереди)
    seq = st.setdefault("seq", [])
    if complete_protocol(goals, se):
        # После сирены не добавляем к полному протоколу отменённые голы с промежуточного табло.
        seq.clear()
    if goals:
        lh, la = goals[-1]["h"], goals[-1]["a"]
        seq[:] = [[g["h"], g["a"]] for g in goals] + [x for x in seq if x[0] + x[1] > lh + la and x[0] >= lh and x[1] >= la]
    H, A = se["h"], se["a"]
    lh, la = seq[-1] if seq else (0, 0)
    if not goals and H + A < lh + la:  # гол отменили
        seq[:] = [x for x in seq if x[0] <= H and x[1] <= A]
        lh, la = seq[-1] if seq else (0, 0)
    while lh < H or la < A:
        lh, la = (lh + 1, la) if lh < H else (lh, la + 1)
        seq.append([lh, la])
    ph, pa = (goals[-1]["h"], goals[-1]["a"]) if goals else (0, 0)
    for h, a in seq[len(goals):]:  # голы, которых в трансляции лиги ещё нет (или её нет вовсе)
        goals.append({"t": 0, "h": h, "a": a, "home": h > ph, "who": "", "ast": [], "min": 0})
        ph, pa = h, a
    H, A = (seq[-1][0], seq[-1][1]) if seq else (0, 0)
    per = st.setdefault("per", {})
    for g in goals:
        gk = f"{g['h']}:{g['a']}"
        g["p"] = (5 if g["t"] > 3900 else min(4, (g["t"] - 1) // 1200 + 1)) if g["t"] else per.setdefault(gk, se["period"] or 1)
    if (on is None or on.get("old")) and key == "toros" and any(not g["who"] for g in goals):
        rep = {sc: (t, who, ast) for t, sc, who, ast in vhl_report(key, d, rec, now)}
        for g in goals:
            r = rep.get(f"{g['h']}:{g['a']}")
            if r and not g["who"]:
                g["t"], g["who"], g["ast"] = r[0], r[1], r[2]
                if r[0]:
                    g["p"] = min(4, (r[0] - 1) // 1200 + 1)
    if T.get("tg") and any(not g["who"] and g["home"] == rec["home"] for g in goals):
        ch = chan_goals(key, d, ko, now)
        for g in goals:
            r = ch.get(f"{g['h']}:{g['a']}")
            if r and not g["who"] and g["home"] == rec["home"]:
                g["who"], g["min"] = r
                if r[1] and not g["t"]:
                    g["p"] = min(4, (r[1] - 1) // 20 + 1)
    gm = st.setdefault("gm", {})  # отправленные сообщения о голах: счёт → {m: [(чат, номер)], x: текст, t0}
    for k in [k for k, x in gm.items() if now - x["t0"] > 1800]:
        gm.pop(k)
    first = st.setdefault("seen", {})  # когда событие появилось (по часам) — его место в ленте чата «Тороса»/«Толпара»

    def at(ek, t):
        if ek not in first:
            guess = (ko or now) + min(t, 3600) // 1200 * 53 * 60 + min(t, 3600) % 1200 * 1.75 + max(0, t - 3600) * 1.5
            first[ek] = int(now if not t or now - guess < 1800 else guess)  # бот подключился поздно — примерное время
        return first[ek]

    feed = []
    for g in goals:
        mine = g["home"] == rec["home"]
        us, them = (g["h"], g["a"]) if rec["home"] else (g["a"], g["h"])
        feed.append({"t": g["t"], "p": g["p"], "min": g["min"], "who": g["who"], "a": g["ast"], "mine": mine, "ru": mine, "us": us, "them": them, "sy": False,
                     "at": at(f"g|{g['h']}:{g['a']}", g["t"])})
        gk, text = f"{g['h']}:{g['a']}", farm_goal_text(key, rec, g)
        if gk in st["goals"]:
            x = gm.get(gk)
            if not late and x and g["who"] and x["x"] != text:  # автор, передачи или точное время появились позже — дописываем в то же сообщение
                _edit_goal(key, d, us, them, x["m"], text)
                x["x"] = text
            continue
        if late or st["fin"] or g["p"] == 5 or goal_review.repeated(st, gk, g["t"]):
            st["goals"].append(gk)
            continue
        if g["h"] + g["a"] <= st.get("board_total", 0):
            st["goals"].append(gk)
            gm[gk] = {"m": _score_details(key, d, us, them, text), "x": text, "t0": now}
            continue
        if (not g["who"] and (on is not None or key == "toros" or (T.get("tg") and mine))
                and now - st["wait"].setdefault(gk, now) < GOAL_WAIT and not _goal_file(key, d, us, them)):
            continue
        st["goals"].append(gk)
        ids = push_team(key, text, silent=not mine, kind="goal", goal=(d, us, them), **chat_farm_mk(key, d))
        gm[gk] = {"m": ids, "x": text, "t0": now}
    pens = []
    newest = max((int(x.split("|", 1)[0]) for x in st.get("pens", [])), default=0)
    for p in (on or {}).get("pens", []):
        mine = team_is(key, p["team"])
        k = f"{p['t']}|{p['who'] or p['served']}|{int(mine)}"
        pens.append({"t": p["t"], "who": p["who"], "why": p["why"], "min": p["min"], "served": p["served"], "mine": mine, "sy": False, "at": at("p|" + k, p["t"])})
    for p in _new_penalties(st, pens):
        mine = p["mine"]
        # после сирены и для удалений много старше уже присланных не шлём: это не новость, а переписанная лента
        if late or st["fin"] or p["t"] < newest - 300:
            continue
        who = p["who"] or "Командный штраф" + (f" (отбывал {p['served']})" if p["served"] else "")
        side = T["name"] if mine else f"{rec['o']} · матч {T['gen']}"
        original = (f"⛔ Удаление ({side})\n{who}{' — ' + p['why'] if p['why'] else ''}"
                  + (f", {p['min']} мин" if p["min"] else "") + f"\n⏱ {goal_time(p['t'])}")
        text = col.penalty(original, T["name"] if mine else rec["o"] if mine is False else "",
                           p, "" if mine else f"Матч {T['gen']}")
        push_team(key, text, silent=not mine, kind="pen")
    us, them = (H, A) if rec["home"] else (A, H)
    return feed, pens, us, them


def team_set(key, d, rec, nat, now, live, ko, wait=False):
    """Состояние для приложения. live=None — матч ещё не начался (или страница не найдена)."""
    t = TL[key]
    prev = dict(t)
    t.clear()
    o = (rec or {}).get("o") or (nat or {}).get("o") or ""
    t.update(on=True, key=key, d=d, o=o, home=bool((rec or {}).get("home", True)), t=(nat or {}).get("t") or TEAMS[key].get("league", ""),
             kickoff=int(ko or 0), ts=int(now), us=0, them=0, period=0, x="", goals=[], pens=[], fin=False)
    if live:
        t.update(live)
        if prev.get("d") == d:
            if prev.get("per") and not t.get("per"):
                t["per"] = prev["per"]
            if not t.get("correction"):
                prev_goals = {(g["us"], g["them"]): g for g in prev.get("goals", [])}
                for g in t["goals"]:
                    old = prev_goals.get((g["us"], g["them"]))
                    if old and (not g["who"] or g["who"] == old["who"]):
                        for field in ("who", "a", "t", "strength"):
                            if not g.get(field) and old.get(field):
                                g[field] = old[field]
                if not t.get("pens") and prev.get("pens") and t.get("fallback"):
                    t["pens"] = prev["pens"]
        if key == "nat" and prev.get("d") == d and prev.get("fhr") and not t.get("fhr"):
            # Резервное табло может знать новый счёт, но не содержит фамилий.
            if t["us"] >= prev["us"] and t["them"] >= prev["them"]:
                if t.get("score_only"):
                    t["goals"] = prev["goals"]
                if not t["pens"]:
                    t["pens"] = prev["pens"]
                t.update(events=prev.get("events", []), fhr=prev["fhr"])
    elif prev.get("d") == d and prev.get("period"):  # источник пропал посреди матча: показываем последнее, что видели
        t.update(prev)
        wait = True
    if wait:
        t["wait"] = True
    feed_meta(t, prev, now)
    t["ru"] = t["us"]  # для приложения 1.115.148
    if t["fin"]:
        keep = {k: v for k, v in t.items() if k not in ("on", "ts", "wait")}
        with LOCK:
            fins = load("tfin")
            fk = f"{key}|{d}"
            if {k: v for k, v in fins.get(fk, {}).items() if k != "ts"} != keep:
                prior = fins.get(fk, {})
                fins[fk] = dict(keep, ts=int(now))
                save("tfin")
                if any(prior.get(k) != keep.get(k) for k in ("us", "them", "x")):
                    _t_next[key] = (0, None)


def refresh_final(key, fk, saved, now):
    """Досверяем неполный итог в течение срока показа. Состояние рассылок не трогаем."""
    if not saved.get("fin") or not saved.get("o"):
        return
    if saved.get("sync") == "agree" and saved.get("per") and not any(not g.get("t") for g in saved.get("goals", [])):
        return
    d = saved.get("d")
    if not saved.get("kickoff"):
        # Старые карточки СЭ с «00:00» могли затереть время начала в сохранённом итоге.
        fixture = season_team(key).get(d) or {}
        if not fixture.get("msk") or side_match(key, CLUBS[key], fixture["o"], saved["o"]) is None:
            return
        saved = dict(saved, kickoff=ko_at(d, fixture["msk"]))
    tag = "refresh|" + fk
    if fk != f"{key}|{d}" or now - _t_try.get(tag, 0) < 300 or now < saved["kickoff"] + 5 * 3600:
        return
    _t_try[tag] = now
    nat = saved if key == "nat" else None
    rec, se, on, info = team_sources(key, d, now, nat, pinned=saved)
    source = "ФХР" if nat else TEAMS[key]["league"]
    if not se or info.get("source") != source or rec["home"] != saved["home"]:
        return
    goals = (se if nat else on or {}).get("goals", [])
    if not complete_protocol(goals, se):
        return
    us, them = (se["h"], se["a"]) if rec["home"] else (se["a"], se["h"])
    changed = (us, them) != (saved["us"], saved["them"])
    votes = {r["name"] for r in info["sources"] if r["final"] and r["score"] == f"{us}:{them}"}
    if source not in votes or (changed and len(votes) < 2):
        return
    silent = {"fin": True, "goals": []}
    if nat:
        feed, pens, _, _ = nat_events(key, rec, se, silent, now, True, d)
    else:
        feed, pens, _, _ = farm_events(key, d, rec, se, on, silent, now, True, saved["kickoff"])
    if not changed and sum(bool(g.get("who")) for g in feed) < sum(bool(g.get("who")) for g in saved.get("goals", [])):
        return
    valid = {(g["us"], g["them"]) for g in feed}
    for score in goal_media.scores(_THIS, key, d):
        if score not in valid:
            _cancel_goal(key, d, *score)
    team_set(key, d, rec, nat, now, {**info, "fhr": se.get("fhr"), "events": se.get("events", []),
             "us": us, "them": them, "period": se["period"], "x": se["x"], "goals": feed,
             "pens": pens or saved.get("pens", []), "fin": True, "correction": changed}, saved["kickoff"])


def team_pinned(key, now):
    """Итог последнего матча команды — 36 часов после начала. Возвращает False (опрашивать редко)."""
    fins = load("tfin")
    ks = [k for k, f in fins.items() if k.startswith(key + "|") and 0 <= now - (f.get("kickoff") or f.get("ts", 0)) < 36 * 3600]
    TL[key].clear()
    if ks:
        fk = max(ks)
        TL[key].update(fins[fk], on=True, fin=True, kept=True)
        try:
            refresh_final(key, fk, fins[fk], now)
        except Exception as e:
            print("сверка итога", fk, type(e).__name__, file=sys.stderr)
        TL[key].update(fins[fk], on=True, fin=True, kept=True)
        TL[key]["o"] = se_name(TL[key].get("o", ""))  # итоги до v1.115.171 — «Динамо СПб СПб»
    else:
        TL[key]["on"] = False
    return False


# Время начала матча фарм-клуба, которого нет на «Спорт-Экспрессе» (у МХЛ там «00:00», пока время не объявлено).
# По порядку: 1) список текстовых трансляций МХЛ в день матча (сайт лиги, «МХК Молот | - | Толпар | - | 11:00 мск»);
# 2) утренний пост клуба в день матча («Сегодня … ⏰ 13:00 по Уфе»); 3) farm_ko.json в репозитории — время, найденное
# заранее в других местах (владелец или Claude через PR), до дня матча. Найденное в день матча сервер помнит (хранилище fko).
FARM_KO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "farm_ko.json")
KO_RANK = {"mhl": 2, "club": 1}
_ko_try = {}
CLUB_KO = re.compile(r"⏰\s*(\d{1,2})[:.](\d{2})\s*(по\s+Уф|по\s+Моск|мск|МСК)", re.I)


def ko_file():
    """farm_ko.json: {"tolpar|2026-12-13": {"msk": "11:00", "src": "где нашли"}}."""
    try:
        with open(FARM_KO, encoding="utf8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def ko_at(d, hm, tz=None):
    hh, mm = hm.split(":")
    return int(datetime(int(d[:4]), int(d[5:7]), int(d[8:10]), int(hh), int(mm), tzinfo=tz or MSK).timestamp())


# Календари сезона с официальных сайтов лиг — .github/server/season.json (сборщик .github/data/season_build.js, задача
# «Календарь сезона» каждый день, переносы приходят сами): весь регулярный чемпионат КХЛ, ВХЛ и МХЛ строками
# [дата, начало по Москве, хозяева, гости, город, номер матча] и часовой пояс каждого города ("tz": город → часов от UTC).
SEASON_F = os.environ.get("ZV_SEASON", os.path.join(os.path.dirname(os.path.abspath(__file__)), "season.json"))
SAL = "Салават Юлаев"
_season = {"key": None, "d": {}, "team": {}}


def season():
    """season.json, перечитывается, когда файл поменялся. Нет файла или он битый — {} (или прежний, если был)."""
    try:
        key = (SEASON_F, os.path.getmtime(SEASON_F))
    except OSError:
        return {}
    if key != _season["key"]:
        try:
            with open(SEASON_F, encoding="utf8") as f:
                d = json.load(f)
            _season.update(key=key, d=d if isinstance(d, dict) else {}, team={})
        except (OSError, ValueError) as e:
            print("календарь сезона не прочитан:", e, file=sys.stderr)
            return _season["d"] if _season["key"] and _season["key"][0] == SEASON_F else {}
    return _season["d"]


def season_team(key):
    """Матчи команды по календарю её лиги: дата → {"d", "msk" (ЧЧ:ММ или ""), "home", "o", "city", "tz" (часов от UTC или None)}.
    «sal» — «Салават» в КХЛ, «toros» — ВХЛ, «tolpar» — МХЛ; у сборной календаря лиги нет — {}."""
    s = season()
    if not s:
        return {}
    if key in _season["team"]:
        return _season["team"][key]
    lg = "khl" if key == "sal" else (TEAMS.get(key) or {}).get("cal")
    us = (lambda n: n == SAL) if key == "sal" else (lambda n: team_is(key, n))
    tz, out = s.get("tz") or {}, {}
    for r in (s.get(lg) or []) if lg else []:
        if not isinstance(r, list) or len(r) < 5 or not all(isinstance(x, str) for x in r[:5]):
            continue
        d, t, h, a, city = r[:5]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) or us(h) == us(a):
            continue
        z = tz.get(city)
        out[d] = {"d": d, "msk": t if re.fullmatch(r"\d{1,2}:\d{2}", t) else "", "home": us(h), "o": a if us(h) else h,
                  "city": city, "tz": z if isinstance(z, (int, float)) and not isinstance(z, bool) else None}
    _season["team"][key] = out
    return out


def ko_local(msk, tz):
    """Начало по Москве «ЧЧ:ММ» и пояс города (часов от UTC) → («по Уфе», «местное», разница с Уфой в часах)."""
    h, m = map(int, msk.split(":"))
    f = lambda dh: f"{(h + dh) % 24:02d}:{m:02d}"
    return f(2), (f(int(tz) - 3) if tz is not None else ""), (int(tz) - 5 if tz is not None else None)


def ko_line(msk, tz, city=""):
    """«19:00 по Уфе · местное 17:00 (Санкт-Петербург, −2 ч)»; город в поясе Уфы или пояс неизвестен — только «по Уфе»."""
    ufa, loc, dz = ko_local(msk, tz)
    if not dz:
        return f"{ufa} по Уфе"
    return f"{ufa} по Уфе · местное {loc} ({city + ', ' if city else ''}{'+' if dz > 0 else '−'}{abs(dz)} ч)"


def ics_team(key):
    """Все матчи «Тороса» или «Толпара» сезона (iCalendar) — из календаря лиги; сыгранные — со счётом (итоги сервера и «Спорт-Экспресса»)."""
    t = TEAMS[key]
    res = {r["d"]: r for r in (_t_games.get(key) or ([], []))[1]}
    for fk, f in list(load("tfin").items()):
        dd = fk.split("|")
        if len(dd) == 2 and dd[0] == key and isinstance(f, dict) and f.get("us") is not None and f.get("them") is not None:
            res[dd[1]] = {"us": f["us"], "them": f["them"], "x": f.get("x", "")}
    ev = []
    for d, g in sorted(season_team(key).items()):
        title = f"{t['name']} — {g['o']}" if g["home"] else f"{g['o']} — {t['name']}"
        r = res.get(d)
        if r and r.get("us") is not None:
            sc = (r["us"], r["them"]) if g["home"] else (r["them"], r["us"])
            title += f" {sc[0]}:{sc[1]}" + (f" {r['x']}" if r.get("x") else "")
        desc = t["league"] + (", дома" if g["home"] else ", в гостях") + (f". Начало {ko_line(g['msk'], g['tz'], g['city'])}" if g["msk"] else "")
        ev.append({"uid": f"{d}-{key}@zvenya", "title": title, "d": d, "t": g["msk"], "loc": g["city"], "desc": desc + ". Звенья Салавата."})
    return ics_doc(f"{t['name']} — матчи", ev)


def season_info():
    """Для /api/public/status: когда собраны календари и сколько в них матчей."""
    s = season()
    return {"at": s.get("at") or {}, **{lg: len(s.get(lg) or []) for lg in ("khl", "vhl", "mhl")}} if s else {}


def mhl_list_ko(key, d, page):
    """Список текстовых трансляций МХЛ (text.mhl.khl.ru) за день d: «Авто | - | Кузнецкие Медведи | - | 11:00 мск | Верхняя Пышма»
    → начало матча команды. Другой день в заголовке («… матчей Декабрь 12, 2026») или команды нет — None."""
    L = text_lines(page)
    m = re.search(r"(" + "|".join(VHL_MON) + r") (\d{1,2}), (\d{4})", " ".join(L[:3]))
    if not m or f"{m.group(3)}-{VHL_MON.index(m.group(1)) + 1:02d}-{int(m.group(2)):02d}" != d:
        return None
    for i in range(len(L) - 4):
        if L[i + 1] == "-" and L[i + 3] == "-" and (team_is(key, L[i]) or team_is(key, L[i + 2])):
            t = re.fullmatch(r"(\d{1,2}:\d{2}) мск", L[i + 4])
            if t:
                return ko_at(d, t.group(1))
    return None


def club_ko(d, posts):
    """Утренний пост клуба в день матча: «Сегодня нас ждёт встреча … ⏰ 13:00 по Уфе» → начало. Нет — None."""
    day0 = datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=UFA).timestamp()
    for p in sorted(posts, key=lambda p: -p["id"]):
        m = CLUB_KO.search(p["text"])
        if m and day0 <= p["ts"] < day0 + 86400 and re.search(r"(?i)сегодня", p["text"]):
            return ko_at(d, f"{m.group(1)}:{m.group(2)}", UFA if "уф" in m.group(3).lower() else MSK)
    return None


def farm_ko(key, d, now):
    """Начало матча «Тороса» или «Толпара» в день d, если «Спорт-Экспресс» его не знает: (время, откуда) или (0, "").
    В день матча раз в 30 минут смотрит список трансляций МХЛ и канал клуба; иначе — что нашли раньше, farm_ko.json
    или календарь лиги (season.json, "cal")."""
    k = f"{key}|{d}"
    st = load("fko")
    if d == datetime.fromtimestamp(now, UFA).strftime("%Y-%m-%d") and now - _ko_try.get(k, 0) > 1800:
        _ko_try[k] = now
        ko, src = None, ""
        if ONLINE.get(key, "").startswith("https://text.mhl.khl.ru/"):
            try:
                ko, src = mhl_list_ko(key, d, fetch(ONLINE[key])), "mhl"
            except Exception as e:
                print(f"{TEAMS[key]['title']} — время матча, список МХЛ:", e, file=sys.stderr)
        if not ko and TEAMS[key].get("tg"):
            try:
                ko, src = club_ko(d, tg_posts(fetch(f"https://t.me/s/{TEAMS[key]['tg']}"))), "club"
            except Exception as e:
                print(f"{TEAMS[key]['title']} — время матча, канал клуба:", e, file=sys.stderr)
        old = st.get(k) or {}
        if ko and (old.get("ko") != ko and KO_RANK[src] >= KO_RANK.get(old.get("src"), 0)):
            with LOCK:
                st[k] = {"ko": int(ko), "src": src, "ts": int(now)}
                save("fko")
    if (st.get(k) or {}).get("ko"):
        return st[k]["ko"], st[k]["src"]
    f = ko_file().get(k) or {}
    if re.fullmatch(r"\d{1,2}:\d{2}", f.get("msk", "")):
        return ko_at(d, f["msk"]), "file"
    g = season_team(key).get(d) or {}
    if g.get("msk"):
        return ko_at(d, g["msk"]), "cal"
    return 0, ""


def team_next(key, now):
    """Ближайший матч команды по расписанию (для приложения): {"d", "o", "home", "kickoff"} или None. Не чаще раза в 3 часа."""
    if key == "nat":
        for d, g in sorted(nat_calendar().items()):
            if g["kickoff"] > now - 4 * 3600:
                return {"d": d, "o": g["o"], "home": True, "kickoff": int(g["kickoff"]), "t": g.get("t", "")}
        return None
    try:
        page = page_cached(SE + TEAMS[key]["tag"], 3 * 3600)
    except Exception:
        return None
    L = text_lines(page)
    best = None
    for i in range(len(L) - 5):  # «11.12.2026 | пт | 19:00 | Динамо СПб СПб | Торос | Превью» (новые сверху — берём самый ранний)
        m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", L[i])
        if not m or not re.fullmatch(r"[а-я]{2}", L[i + 1]) or not re.fullmatch(r"\d{1,2}:\d{2}", L[i + 2]):
            continue
        h, a = L[i + 3], L[i + 4]
        if not (team_is(key, h) or team_is(key, a)):
            continue
        d = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
        hh, mm = L[i + 2].split(":")
        ko = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)), int(hh), int(mm), tzinfo=MSK).timestamp()
        known = L[i + 2] != "00:00"
        if not known:  # время не объявлено: ищем в других местах; не нашли — матч дня до его конца ещё «ближайший»
            f = farm_ko(key, d, now)[0]
            ko, known = (f, True) if f else (ko + 86400 - 60, False)
        if ko < now - 4 * 3600 or (best and best["_ko"] <= ko):
            continue
        best = {"d": d, "o": se_name(a if team_is(key, h) else h), "home": team_is(key, h), "kickoff": int(ko) if known else 0,
                "t": TEAMS[key].get("league", ""), "_ko": ko}
    if not best:  # на «Спорт-Экспрессе» ближайшего нет — по календарю лиги
        day = datetime.fromtimestamp(now - 4 * 3600, UFA).strftime("%Y-%m-%d")
        for d, g in sorted(season_team(key).items()):
            ko = farm_ko(key, d, now)[0] if d >= day else 0
            if d >= day and (ko or ko_at(d, "23:59")) > now - 4 * 3600:
                best = {"d": d, "o": g["o"], "home": g["home"], "kickoff": int(ko), "t": TEAMS[key].get("league", ""), "_ko": 0}
                break
    if best:
        best.pop("_ko")
        cal_place(key, best)
    return best


def cal_place(key, g):
    """Город матча и его часовой пояс из календаря лиги — приложение показывает местное время и разницу с Уфой."""
    c = season_team(key).get(g.get("d")) or {}
    if c.get("city"):
        g["city"] = c["city"]
        if c.get("tz") is not None:
            g["tz"] = c["tz"]
    return g


def se_name(n):
    """«Динамо СПб СПб», «Металлург Нк Нк» (так в таблице «Спорт-Экспресса») → «Динамо СПб», «Металлург Нк»."""
    return re.sub(r"(\S+) \1$", r"\1", (n or "").strip())


def team_games(key, now):
    """Расписание и результаты для приложения: (все матчи впереди, последние до 5).
    «Торос», «Толпар» — таблица «Расписание/результаты» на теге «Спорт-Экспресса» (время — из таблицы ближайших матчей),
    плюс итоги, сохранённые сервером (tfin), если «Спорт-Экспресс» ещё не обновил таблицу. Сборная — календарь и tfin с голами."""
    fins = {k.split("|", 1)[1]: f for k, f in load("tfin").items() if k.startswith(key + "|")}
    res = {}
    for d, f in fins.items():
        r = {"d": d, "o": se_name(f.get("o", "")), "home": bool(f.get("home", True)), "us": f.get("us", 0), "them": f.get("them", 0), "x": f.get("x", "")}
        if key == "nat":
            r.update(t=f.get("t", ""), goals=[{k: g.get(k) for k in ("t", "p", "min", "who", "a", "mine", "us", "them", "sy")} for g in f.get("goals", [])])
        res[d] = r
    if key == "nat":
        up = [{"d": d, "o": g["o"], "home": True, "kickoff": int(g["kickoff"]), "t": g.get("t", "")}
              for d, g in sorted(nat_calendar().items()) if g["kickoff"] > now - 4 * 3600 and d not in res]
        return up[:5], [res[d] for d in sorted(res, reverse=True)[:5]]
    L = text_lines(page_cached(SE + TEAMS[key]["tag"], 3 * 3600))
    times, up = {}, {}
    for i in range(len(L) - 5):
        m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", L[i])
        if not m:
            continue
        d = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
        if re.fullmatch(r"[а-я]{2}", L[i + 1]) and re.fullmatch(r"\d{1,2}:\d{2}", L[i + 2]):  # ближайшие: «11.12.2026 | пт | 19:00 | …»
            if L[i + 2] != "00:00" and (team_is(key, L[i + 3]) or team_is(key, L[i + 4])):
                hh, mm = L[i + 2].split(":")
                times[d] = int(datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)), int(hh), int(mm), tzinfo=MSK).timestamp())
            continue
        if i + 7 >= len(L) or L[i + 3] != "-":  # весь сезон: «03.09.2026 | Регулярный чемпионат | Торос | - | Молот | 1 | : | 2 | Б»
            continue
        h, a = L[i + 2], L[i + 4]
        if team_is(key, h) == team_is(key, a):
            continue
        home, o = team_is(key, h), se_name(a if team_is(key, h) else h)
        if L[i + 5] == "-:-":
            up.setdefault(d, {"d": d, "o": o, "home": home, "kickoff": 0, "t": TEAMS[key].get("league", "")})
        elif re.fullmatch(r"\d+", L[i + 5]) and L[i + 6] == ":" and re.fullmatch(r"\d+", L[i + 7]) and d not in res:
            hs, as_ = int(L[i + 5]), int(L[i + 7])
            x = L[i + 8] if i + 8 < len(L) and L[i + 8] in ("ОТ", "Б") else ""
            res[d] = {"d": d, "o": o, "home": home, "us": hs if home else as_, "them": as_ if home else hs, "x": x}
    day = datetime.fromtimestamp(now, UFA).strftime("%Y-%m-%d")
    if not any(d >= day and d not in res for d in up):  # на «Спорт-Экспрессе» впереди пусто — матчи из календаря лиги
        for d, g in season_team(key).items():
            if d not in res:
                up.setdefault(d, {"d": d, "o": g["o"], "home": g["home"], "kickoff": 0, "t": TEAMS[key].get("league", "")})
    for d, g in up.items():
        g["kickoff"] = times.get(d, 0) or farm_ko(key, d, now)[0]
        cal_place(key, g)
    # все матчи впереди: приложение показывает ближайшие и весь календарь сезона, чаты — окна матчей
    nxt = [up[d] for d in sorted(up) if d >= day and d not in res]
    return nxt, [res[d] for d in sorted(res, reverse=True)[:5]]


_t_next, _t_games = {}, {}


def team_sched(k, now):
    """Ближайший матч, расписание и результаты команды — не чаще раза в 30 минут (их читают и чаты матчей)."""
    if now - _t_next.get(k, (0, None))[0] > 1800:
        try:
            _t_next[k] = (now, team_next(k, now))
        except Exception as e:
            print("расписание", k, e, file=sys.stderr)
            _t_next[k] = (now, None)
        try:
            _t_games[k] = team_games(k, now)
        except Exception as e:
            print("расписание и результаты", k, e, file=sys.stderr)
            _t_games.setdefault(k, ([], []))
    return _t_games.get(k, ([], []))


def teams_public(now=None):
    """/api/public/teams: по каждой команде — трансляция (как /api/public/live) и ближайший матч."""
    now = now or time.time()
    out = {}
    for k in TEAMS:
        sched, res = team_sched(k, now)
        out[k] = dict(TL[k], next=_t_next[k][1], sched=sched, res=res)
        if k in ONLINE:
            out[k]["from_sal"] = farm_sal(k)
    return out


def nat_loop():
    """Отдельный поток для других команд: ошибка здесь не задевает трансляцию матчей «Салавата»."""
    while True:
        on = False
        for k in CHAT_FARM:  # старые данные сборной остаются только для чтения
            try:
                on = (bool(TOKEN) and team_tick(k, time.time())) or on
            except Exception as e:
                print(f"{TEAMS[k]['title']} онлайн:", e, file=sys.stderr)
        try:
            if TOKEN:
                moves_tick(time.time())
        except Exception as e:
            print("вызовы:", e, file=sys.stderr)
        try:  # расписание фарм-клубов для их чатов (раз в 30 минут) и «💬 Чат матча открыт» за час до начала
            for k in CHAT_FARM:
                team_sched(k, time.time())
            if TOKEN:
                chat_invite_tick(time.time())
        except Exception as e:
            print("чат открыт:", e, file=sys.stderr)
        owner_center.WAKE_FARM.wait(10 if on else 60)
        owner_center.WAKE_FARM.clear()


# ---------- вызовы между «Салаватом» и фарм-клубами
FARM_ROWS = {"toros": (("TOROS_F", 2, 5), ("TOROS_D", 2, 5), ("TOROS_G", 2, None)), "tolpar": (("TOLPAR", 3, 6), ("TOLPAR_G", 2, None))}
_mv = {"m": None, "d": None}


def page_const(txt, name):
    """JSON-константа index.html (const NAME=[...]) или None."""
    i = txt.find("const " + name + "=")
    if i < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(txt, i + len(name) + 7)[0]
    except ValueError:
        return None


def nk(name):
    return re.sub(r"\s+", " ", str(name or "").replace("ё", "е").replace("Ё", "Е")).strip().lower()


def farm_verified(row, gi, pi, proof):
    """Независимый пересчёт по протоколам должен совпасть с личной таблицей лиги."""
    if not isinstance(proof, list) or len(proof) != 8:
        return False
    gp, g, a, day, opponent, goals, assists, ice = proof
    if type(gp) is not int or gp <= 0 or gp != row[gi] or not opponent or not isinstance(opponent, str):
        return False
    try:
        datetime.strptime(day, "%Y-%m-%d")
    except (ValueError, TypeError):
        return False
    if ice != "-" and not re.fullmatch(r"\d{1,3}:[0-5]\d", str(ice)):
        return False
    if pi is None:
        return all(v is None for v in (g, a, goals, assists))
    return (all(type(v) is int and v >= 0 for v in (g, a, goals, assists))
            and goals <= g and assists <= a and row[gi+1:pi+1] == [g, a, g + a])


def moves_data():
    """Из index.html: кто играл в каждом матче «Салавата» (GAMES: dr — номера в RAW, gk — вратарь), матчи за «Салават»
    и матчи и очки у игроков «Тороса» и «Толпара». Кэш по времени изменения файла."""
    m = os.path.getmtime(PAGE)
    if _mv["m"] != m:
        with open(PAGE, encoding="utf8") as f:
            txt = f.read()
        raw, games = page_const(txt, "RAW") or [], page_const(txt, "GAMES") or []
        played, sal = [], {nk(r[1]): r[3] for r in raw}
        for g in games:
            ps = {raw[i][1] for i in g.get("dr") or [] if isinstance(i, int) and 0 <= i < len(raw)}
            if g.get("gk"):
                ps.add(g["gk"][0])
                if nk(g["gk"][0]) not in {nk(r[1]) for r in raw}:
                    sal[nk(g["gk"][0])] = sal.get(nk(g["gk"][0]), 0) + 1
            played.append({"d": g["d"], "o": g.get("o", ""), "ps": ps})
        farm = {}
        checked = page_const(txt, "FARM_CHECK") or {}
        for k, specs in FARM_ROWS.items():
            farm[k] = {}
            for c, gi, pi in specs:
                for r in page_const(txt, c) or []:
                    player = nk(r[0])
                    if player in farm[k]:
                        return None
                    record = {"name": r[0], "gp": r[gi], "pts": r[pi] if pi is not None else None}
                    proof = checked.get(k, {}).get(player)
                    if farm_verified(r, gi, pi, proof):
                        record["proof"] = proof
                    farm[k][player] = record
        if not raw or not games or not all(farm.values()):
            return None  # файл не дочитался или сломан — ничего не решаем
        # В GAMES.gk записан лишь один вратарь. Для сводки считаем все выходы по времени КХЛ.
        confirmed = checked.get("sal") or {}
        if (not isinstance(confirmed, dict) or any(type(v) is not int or v <= 0 for v in confirmed.values())
                or any(set(rows) != set(checked.get(k, {})) or not all(r.get("proof") for r in rows.values())
                       for k, rows in farm.items())):
            confirmed = {}
        sal.update(confirmed)
        names = {nk(r[1]): r[1] for r in raw}
        names.update({nk(g["gk"][0]): g["gk"][0] for g in games if g.get("gk")})
        inj = {nk(n): (v or [""])[0] for c in ("INJ", "GINJ") for n, v in (page_const(txt, c) or {}).items()}  # «травма», «в Торосе»…
        _mv.update(m=m, d={"played": played, "sal": sal, "confirmed": confirmed, "farm": farm, "names": names, "inj": inj})
    return _mv["d"]


FARM_LINEUP_POST = re.compile(r"состав\w* на (?:\S+ )?(?:матч|игру)|сочетани", re.I)  # «В таких сочетаниях выйдем…», «Изучаем состав на матч…»
FARM_IMG = os.path.join(DATA, "farm-img")  # архив разобранных картинок составов: из него берутся новые случаи для fixtures/farm-sostav.json
FARM_IMG_KEEP = 80
_ftg = {}  # "<команда>|<день>" → {"t": последний просмотр канала, "job": идёт разбор} — только в памяти
_ftg_lock = threading.Lock()


def ftg():
    """Что уже разобрано (хранилище ftg, переживает перезапуск): "<команда>|<день>" → {"posts": [номера], "post", "names", "err"}."""
    return load("ftg")


def ftg_run(fn):
    """Разбор картинки — в своём потоке: tesseract долгий (десятки запусков), трансляции других команд не ждут его."""
    threading.Thread(target=fn, daemon=True).start()


def farm_img_save(key, d, pid, i, b, res):
    """Картинку и итог разбора — в архив (последние FARM_IMG_KEEP картинок). Ошибка архива разбору не мешает."""
    try:
        os.makedirs(FARM_IMG, exist_ok=True)
        name = f"{key}-{d}-{pid}-{i}.jpg"
        with open(os.path.join(FARM_IMG, name), "wb") as f:
            f.write(b)
        log = os.path.join(FARM_IMG, "log.json")
        try:
            with open(log, encoding="utf8") as f:
                rows = json.load(f)
        except (OSError, ValueError):
            rows = []
        rows = [r for r in rows if r.get("f") != name] + [{"f": name, "key": key, "d": d, "post": pid, "names": res.get("names"), "err": res.get("error")}]
        for r in rows[:-FARM_IMG_KEEP]:
            try:
                os.remove(os.path.join(FARM_IMG, r["f"]))
            except OSError:
                pass
        with open(log + ".tmp", "w", encoding="utf8") as f:
            json.dump(rows[-FARM_IMG_KEEP:], f, ensure_ascii=False)
        os.replace(log + ".tmp", log)
    except Exception as e:
        print("архив картинок состава:", e, file=sys.stderr)


def farm_img_list():
    try:
        with open(os.path.join(FARM_IMG, "log.json"), encoding="utf8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


@RELEASE.work
def farm_tg_job(key, d, post, alert):
    """Разбор поста: каждую фотографию по очереди, пока одна не окажется составом. Итог — в хранилище ftg."""
    import farm_sostav
    others = list(((moves_data() or {}).get("names") or {}).values())
    res, errs = None, []
    for i, url in enumerate(post["photos"]):
        try:
            b = fetch_bytes(url)
        except Exception as e:
            errs.append(f"картинка не скачалась: {e}")
            continue
        r = farm_sostav.read(b, farm_names(key), others)
        farm_img_save(key, d, post["id"], i + 1, b, r)
        if not r.get("error"):
            res = r
            break
        errs.append(r["error"])
    res = res or {"error": (errs or ["в посте нет фотографий"])[0] + (f" (и ещё {len(errs) - 1} фото)" if len(errs) > 1 else "")}
    k = f"{key}|{d}"
    with LOCK:
        c = ftg().setdefault(k, {})
        # Если процесс остановился в очереди OCR, следующий опрос ещё увидит неразобранный пост.
        c.setdefault("posts", []).append(post["id"])
        c["post"], c["err"] = post["id"], res.get("error")
        if res.get("names"):
            c["names"] = res["names"]
        save("ftg")
    if res.get("error"):
        print(f"{TEAMS[key]['title']} — картинка состава (пост {post['id']}):", res["error"], file=sys.stderr)
        o = owner_id()
        if alert and TOKEN and o:  # как с составом «Салавата»: владелец узнаёт, что картинка не прочиталась (нет tesseract, другая вёрстка)
            tg("sendMessage", chat_id=int(o), text=f"⚠️ Заявка {TEAMS[key]['gen']} с картинки канала (пост {post['id']}) не распознана: {res['error']}.")


def farm_tg_lineup(key, d, now, ko=None):
    """Заявка фарм-клуба с картинки «Состав на матч» в канале клуба (farm_sostav.py) — пока онлайн-трансляция лиги её не
    выложила. Канал смотрим не чаще раза в 2 минуты, каждый пост разбираем один раз (все его фото) и в фоне (ftg_run).
    Сначала посты с подписью «состав на матч» / «сочетания»; если такого нет, а ko известно, — посты с фото за 2 часа до
    начала (подпись бывает другой; не состав — молча пропускаем, без сообщения владельцу). Полные имена или None."""
    k = f"{key}|{d}"
    st = ftg()
    with LOCK:
        for x in [x for x in st if x.split("|")[-1] < (datetime.strptime(d, "%Y-%m-%d") - timedelta(days=3)).strftime("%Y-%m-%d")]:
            st.pop(x)  # старые дни — не копим
    c = st.get(k) or {}
    if c.get("names"):
        return c["names"]
    with _ftg_lock:
        m = _ftg.setdefault(k, {"t": 0})
        if m.get("job") or now - m["t"] < 120:
            return None
        m["t"] = now
    day0 = datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=UFA).timestamp()
    posts = [p for p in tg_posts(page_cached(f"https://t.me/s/{TEAMS[key]['tg']}", 40))
             if day0 <= p["ts"] < day0 + 86400 and p["photos"] and p["id"] not in (c.get("posts") or [])]
    cap = [p for p in posts if FARM_LINEUP_POST.search(p["text"])]
    near = [p for p in posts if ko and ko - 7200 <= p["ts"] <= ko + 600] if not cap else []
    post = max(cap or near, key=lambda p: p["id"]) if cap or near else None
    if not post:
        return None
    with _ftg_lock:
        c = st.get(k) or {}
        if m.get("job") or c.get("names") or post["id"] in (c.get("posts") or []):
            return c.get("names")
        m["job"] = True

    def run():
        try:
            farm_tg_job(key, d, post, alert=bool(cap))
        finally:
            with _ftg_lock:
                m["job"] = False

    try:
        ftg_run(run)
    except RuntimeError:  # не удалось создать поток
        with _ftg_lock:
            m["job"] = False
        raise
    return (ftg().get(k) or {}).get("names")  # в фоне разбор ещё идёт — None


def farm_lineup(key, d, rec, names, now, src="on"):
    """Игроки «Салавата» в составе фарм-клуба на матч (состав — из онлайн-трансляции лиги, src="on", или с картинки канала
    клуба, src="tg"; появляется до начала): сразу
    сообщение «⬇️ …» (переключатель «вызовы» в /settings) и отметка для приложения — в составе «Салавата» он «в Торосе» / «в Толпаре».
    Кто и так числится в фарм-клубе (INJ/GINJ в приложении или последним играл там), о том не пишем."""
    if not names:
        return
    D = moves_data()
    if not D:
        return
    st = load("moves")
    last, fm = st.setdefault("last", {}), st.setdefault("farm", {})
    T, ch = TEAMS[key], False
    for n in names:
        k = nk(n)
        if D["sal"].get(k, 0) <= 0:
            continue
        new = last.get(k) != key  # уже знали, что он там (статистика ВХЛ, прошлый состав), — без сообщения
        if new:
            last[k], ch = key, True
        if T["name"] in D["inj"].get(k, ""):  # приложение и так пишет «в Торосе» / «в Толпаре»
            continue
        name = D["names"].get(k, n)
        if fm.get(k) != {"name": name, "k": key, "d": d, "o": rec["o"], "src": src}:
            fm[k], ch = {"name": name, "k": key, "d": d, "o": rec["o"], "src": src}, True
        if not new:
            continue
        hist_add(st, k, key, d, src)
        if sal_priority(now):
            continue
        push(f"⬇️ Игрок «Салавата» в составе {T['gen']}\n{name} — в составе на матч с «{rec['o']}» ({int(d[8:])} {list(MONTHS)[int(d[5:7]) - 1]}); "
             f"за «Салават» в КХЛ в этом сезоне — {pl_ru(D['sal'][k], GP_RU)}.\nВыключить такие сообщения — /settings.", groups=False, kind="move", about=[name])
    if ch:
        with LOCK:
            save("moves")


def hist_add(st, k, team, d, src):
    """Путь игрока за сезон (moves.hist): [[команда, день, откуда узнали]] — новая строка, только когда команда сменилась.
    src: on/tg — заявка фарм-клуба (трансляция лиги / картинка канала), stat — утренняя статистика ВХЛ/МХЛ,
    lineup — подтверждённая заявка «Салавата», protocol — протокол матча «Салавата»."""
    h = st.setdefault("hist", {}).setdefault(k, [])
    if not h or h[-1][0] != team:
        h.append([team, d, src])
        return True
    return False


def paths_public():
    """Для приложения: путь за сезон у тех, кто хоть раз уходил в фарм-клуб или приходил из него, — {полное имя: [[команда, день, src]]}."""
    st = load("moves")
    try:
        names = fav_names()
    except OSError:  # index.html не прочитался — имена как есть (ключи nk)
        names = {}
    return {names.get(k, k): h for k, h in (st.get("hist") or {}).items() if any(x[0] != "sal" for x in h)}


def farm_sal(key):
    """Для приложения: игроки «Салавата», которых последний раз видели в составе фарм-клуба (и с тех пор — не за «Салават»)."""
    st = load("moves")
    last = st.get("last", {})
    return [{"name": x["name"], "d": x["d"], "o": x["o"], "src": x.get("src", "on")} for k, x in sorted(st.get("farm", {}).items(), key=lambda i: i[1]["d"])
            if x["k"] == key and last.get(k) == key]


def farm_of(D, name):
    """В каком фарм-клубе игрок играл в этом сезоне (где больше матчей): ключ или None."""
    hits = [(D["farm"][k][nk(name)]["gp"], k) for k in D["farm"] if (D["farm"][k].get(nk(name)) or {}).get("gp")]
    return max(hits)[1] if hits else None


def pl_ru(n, forms):
    """«1 матч», «3 матча», «11 матчей»."""
    a, b = abs(n) % 100, abs(n) % 10
    return f"{n} {forms[2] if 10 < a < 20 else forms[0] if b == 1 else forms[1] if 2 <= b <= 4 else forms[2]}"


PLAYER_RU = ("игрок", "игрока", "игроков")
GP_RU, PTS_RU = ("матч", "матча", "матчей"), ("очко", "очка", "очков")


def farm_line(D, k, name):
    r = D["farm"][k][nk(name)]
    return f"в {TEAMS[k]['league']} в этом сезоне {pl_ru(r['gp'], GP_RU)}" + (f", {pl_ru(r['pts'], PTS_RU)}" if r["pts"] is not None else "")


@RELEASE.work
def moves_tick(now):
    """Вызовы: игрок «Тороса» или «Толпара» в составе «Салавата» (заявка на матч до матча или протокол после)
    и игрок «Салавата», сыгравший за фарм-клуб (утренняя статистика ВХЛ и МХЛ). Только по фактам из данных приложения.
    Где игрок играл последним, помним (moves.last), чтобы не писать о каждом матче того, кто и так там играет."""
    D = moves_data()
    if not D:
        return
    st = load("moves")
    last = st.setdefault("last", {})
    ch = False
    if "sal" not in st:  # первый запуск: запоминаем, как есть, ничего не рассылаем
        st["sal"] = D["played"][-1]["d"]
        for g in D["played"][-3:]:
            for n in g["ps"]:
                last[nk(n)] = "sal"
        st["snap"] = {k: {n: r["gp"] for n, r in D["farm"][k].items()} for k in D["farm"]}
        st["snapp"] = {k: {n: r["pts"] for n, r in D["farm"][k].items()} for k in D["farm"]}
        with LOCK:
            save("moves")
        return
    ann = st.setdefault("ann", {})

    def called(names, d):
        """Кто из names пришёл из фарм-клуба: не играл в прошлом матче «Салавата» и последним играл не за «Салават»."""
        prev = next((g["ps"] for g in reversed(D["played"]) if g["d"] < d), set())
        pn = {nk(x) for x in prev}
        out = []
        for n in names:
            k = farm_of(D, n)
            if k and nk(n) not in pn and last.get(nk(n)) != "sal" and nk(n) not in {nk(x) for x in ann.get(d, [])}:
                out.append((n, k))
        return out

    # 1) подтверждённая заявка на сегодня и новые вызовы при замене игрока
    d = datetime.fromtimestamp(now, UFA).strftime("%Y-%m-%d")
    ln = load("lineups").get(d) or {}
    active = st.get("lineup_active", {})
    if active.get("day") != d:
        active = {}
    if ln.get("ok") and (d not in ann or ln.get("revision", 1) > active.get("revision", 1)):
        names = lineup_match.players(ln)
        before = active.get("before", {})
        current = {nk(n) for n in names}
        for k in set(before) - current:
            # Отозванная заявка не доказывает переход в другой клуб. Восстанавливаем предыдущее
            # состояние, только если более свежая статистика или протокол его ещё не изменили.
            hist = st.get("hist", {}).get(k, [])
            if last.get(k) == "sal" and (not hist or hist[-1] == ["sal", d, "lineup"]):
                if hist:
                    hist.pop()
                previous = before[k] or (hist[-1][0] if hist else None)
                if previous:
                    last[k] = previous
                else:
                    last.pop(k, None)
        st["lineup_active"] = dict(day=d, revision=ln.get("revision", 1),
                                   before={k: before.get(k, last.get(k)) for k in current})
        new = called(names, d)
        ann.setdefault(d, []).extend(n for n, _ in new)
        for n in names:
            last[nk(n)] = "sal"
            if nk(n) in st.get("hist", {}):
                hist_add(st, nk(n), "sal", d, "lineup")
        ch = True
        for n, k in new:
            st.setdefault("hist", {}).setdefault(nk(n), []) or hist_add(st, nk(n), k, "", "stat")
            hist_add(st, nk(n), "sal", d, "lineup")
            push(f"🔁 Вызов из {TEAMS[k]['gen']}\nВ составе «Салавата» на матч с «{ln.get('opp', '')}» — {n}: {farm_line(D, k, n)}.\n"
                 "Выключить такие сообщения — /settings.", groups=False, kind="move", about=[n])
    # 2) сыгранные матчи «Салавата» (протокол в приложении)
    for g in [g for g in D["played"] if g["d"] > st["sal"]]:
        new = called(sorted(g["ps"]), g["d"])
        for n in g["ps"]:
            last[nk(n)] = "sal"
            if nk(n) in st.get("hist", {}):
                hist_add(st, nk(n), "sal", g["d"], "protocol")
        for n, k in new:
            st.setdefault("hist", {}).setdefault(nk(n), []) or hist_add(st, nk(n), k, "", "stat")
            hist_add(st, nk(n), "sal", g["d"], "protocol")
            push(f"🔁 Вызов из {TEAMS[k]['gen']}\n{n} сыграл за «Салават» с «{g['o']}» ({int(g['d'][8:])} {list(MONTHS)[int(g['d'][5:7]) - 1]}): "
                 f"{farm_line(D, k, n)}.\nВыключить такие сообщения — /settings.", groups=False, kind="move", about=[n])
        ann.setdefault(g["d"], []).extend(n for n, _ in new)
        st["sal"], ch = g["d"], True
    # 3) игроки «Салавата», сыгравшие за фарм-клуб: матчей в ВХЛ или МХЛ стало больше
    # Не открываем повторную рассылку при возврате старой страницы или временном исчезновении строки.
    cur = {k: dict((st.get("snap") or {}).get(k, {})) for k in D["farm"]}
    for k, roster in D["farm"].items():
        for n, r in roster.items():
            cur[k][n] = max(r["gp"], cur[k].get(n, 0))
    curp = {k: {n: r["pts"] for n, r in D["farm"][k].items()} for k in D["farm"]}
    if cur != st.get("snap") and D.get("confirmed"):
        quiet = sal_priority(now)
        day = []  # рост числа матчей только запускает проверку, очки берём из протокола
        for k in cur:
            for n, gp in cur[k].items():
                was = (st.get("snap") or {}).get(k, {}).get(n, 0)
                if gp > was and n in D["confirmed"]:
                    if last.get(n) == "sal" and not quiet:
                        r = D["farm"][k][n]
                        push(f"⬇️ Игрок «Салавата» сыграл за {TEAMS[k]['title']}\n{r['name']}: {farm_line(D, k, r['name'])}; "
                             f"за «Салават» в КХЛ — {pl_ru(D['sal'][n], GP_RU)}.\nВыключить такие сообщения — /settings.", groups=False, kind="move",
                             about=[r["name"]])
                    else:
                        day.append((k, n))
                    if last.get(n) != k:
                        hist_add(st, n, k, d, "stat")
                    last[n] = k
        if day and "snapp" in st and not quiet:
            farm_day(D, day)
        st["snap"], ch = cur, True
    if st.get("snapp") != curp:
        st["snapp"], ch = curp, True
    for k in [k for k in ann if k < d][:-10]:  # старое не храним
        ann.pop(k)
    if ch:
        with LOCK:
            save("moves")


def farm_message(D, entries, personal=False):
    """Одна группировка для PNG и резервного текста. Дата относится к игроку, не ко всему клубу."""
    lines = ["📋 Игроки «Салавата» в фарм-клубах", "Последняя игра каждого · голы + передачи"]
    clubs = []
    latest = ""
    for k in CHAT_FARM:
        groups = {}
        for club, n in entries:
            if club != k:
                continue
            r = D["farm"][k][n]
            gp, g, a, date, opponent, goals, assists, ice = r["proof"]
            latest = max(latest, date)
            groups.setdefault((date, opponent), []).append((r["name"], r["proof"], pl_ru(gp, GP_RU)))
        if not groups:
            continue
        games = []
        for (date, opponent), rows in sorted(groups.items(), reverse=True):
            stamp = f"{date[8:]}.{date[5:7]}"
            lines.append(f"\n{TEAMS[k]['title']} · {TEAMS[k]['league']} · {stamp} · соперник «{opponent}»")
            fixture = season_team(k).get(date)
            match = team_teams(k, fixture) if fixture and fixture["o"] == opponent else "Соперник · " + opponent
            rows.sort(key=lambda x: (x[1][1] is None, -(x[1][5] or 0) - (x[1][6] or 0), x[0]))
            games.append((stamp, match, rows))
            for name, proof, played in rows:
                _, g, a, _, _, goals, assists, ice = proof
                prefix = f"• {name}" + (f" · на льду {ice}" if ice != "-" else "")
                season = "Сезон — " + played
                if g is None:
                    prefix += " · вратарь"
                else:
                    prefix += f" · за матч {goals}+{assists}"
                    season += f", {pl_ru(g + a, PTS_RU)} ({g}+{a})"
                lines.append(f"{prefix}\n  {season}")
        clubs.append((k, pl_ru(sum(map(len, groups.values())), PLAYER_RU), games))
    tail = "⭐ Это ваши игроки — «Мои игроки» в приложении." if personal else "Выключить сводку — /settings."
    year = int(latest[:4]) - (int(latest[5:7]) < 7)
    caption = "\n".join(lines[:2]) + "\n\n" + tail
    card = farm_card.render(farm_card.digest, caption, clubs, f"{year}/{(year+1)%100:02d}")
    return "\n".join(lines) + "\n\n" + tail, {"_card": card}


def farm_day(D, day):
    """Новый личный матч запускает одну полную сводку. Избранное получает только свои изменения."""
    players = [(k, n) for k, rows in D["farm"].items() for n in rows if n in D.get("confirmed", {})]
    if not day or not set(day).issubset(players):
        return
    text, params = farm_message(D, players)
    variants, cache = {}, {}
    for uid, sb in list(load("subs").items()):
        if sb.get("on") and not sb.get("fd", True) and sb.get("fav"):
            subset = tuple((k, n) for k, n in day if D["farm"][k][n]["name"] in sb["fav"])
            if subset:
                if subset not in cache:
                    cache[subset] = farm_message(D, subset, personal=True)
                variants[uid] = cache[subset]
    events = sorted((k, n, D["farm"][k][n]["gp"]) for k, n in day)
    key = "farmday|" + hashlib.sha256(json.dumps(events).encode()).hexdigest()
    push(text, silent=True, groups=False, kind="farmday", delivery_key=key, variants=variants, **params)


NT_MODES = (("all", "все голы"), ("fin", "только итог"), ("off", "выкл"))


def team_mode(sb, key):
    """Режим уведомлений команды: all, fin или off. Пока не выбран в /settings — как раньше: выключен /toros (t_) или /goals → off."""
    m = sb.get("m_" + key)
    if m in ("all", "fin", "off"):
        return m
    return "off" if sb.get("t_" + key) is False or sb.get("goals", True) is False else "all"


def quick_events(sb, key, mode):
    """При временном выключении сохраняем выбор, включая ручную подписку на состав."""
    active, saved = "events_" + key, "saved_events_" + key
    if mode == "off":
        if sb.get(active):
            sb[saved] = sb[active]
        sb.pop(active, None)
    elif mode == "fin":
        sb.pop(active, None)
        sb.pop(saved, None)
    elif sb.get(saved):
        sb[active] = sb.pop(saved)
    elif not sb.get(active):
        sb.pop(active, None)


def set_team_mode(uid, key, mode):
    if key not in CHAT_FARM:
        return
    with LOCK:
        subs = load("subs")
        sb = subs.setdefault(uid, {"on": True, "ts": int(time.time())})
        for k in CHAT_FARM:  # режимы остальных команд фиксируем, чтобы /goals их больше не задевал
            sb.setdefault("m_" + k, team_mode(sb, k))
        quick_events(sb, key, mode)
        sb["m_" + key], sb["t_" + key] = mode, mode != "off"
        if mode != "off":
            sb["on"] = True
        save("subs")


def set_team(uid, key, on):
    set_team_mode(uid, key, "all" if on else "off")


def notify_menu(uid):
    """Текст и кнопки /settings: «Салават» — «Матч онлайн» вкл/выкл, у остальных — все голы, только итог, выкл."""
    sb = load("subs").get(uid, {})
    live = sb.get("goals", True)
    lines = [f"«Салават»: матч онлайн {'включён' if live else 'выключен'}"]
    rows = [[{"text": ("✅ " if live else "") + "Салават: матч онлайн", "callback_data": "nt|sal|on"},
             {"text": ("" if live else "✅ ") + "выкл", "callback_data": "nt|sal|off"}]]
    for k in CHAT_FARM:
        m = team_mode(sb, k)
        lines.append(f"{TEAMS[k]['title']}: {dict(NT_MODES)[m] if m != 'off' else 'выключено'}")
        rows.append([{"text": ("✅ " if m == v else "") + (f"{CLUBS[k]}: {lab}" if i == 0 else lab), "callback_data": f"nt|{k}|{v}"}
                     for i, (v, lab) in enumerate(NT_MODES)])
    for i, key in enumerate(CHAT_KEYS):
        if "events_" + key in sb:
            lines[i] = f"{CLUBS[key]} · выбрано {len(chosen_events(sb, key))} из {len(team_events(key))} событий"
            for button in rows[i]:
                button["text"] = button["text"].replace("✅ ", "")
    rows += [[{"text": "⚙ " + CLUBS[key], "callback_data": "nt|" + key + "|events"} for key in pair]
             for pair in (("sal",), CHAT_FARM)]
    lines.append("⚙ — события и чат каждой команды. Быстрый режим сбросит её выбор.")
    lines.append("Пока играет «Салават», от «Тороса» и «Толпара» приходит только выбранный вами состав, без звука. Матчи и чаты доступны в приложении.")
    mv = sb.get("mv", True)
    lines.append(f"Вызовы между «Салаватом», «Торосом» и «Толпаром»: {'присылаю' if mv else 'выключены'}")
    rows.append([{"text": ("✅ " if mv else "") + "🔁 Вызовы игроков", "callback_data": "nt|mv|on"},
                 {"text": ("" if mv else "✅ ") + "выкл", "callback_data": "nt|mv|off"}])
    fd = sb.get("fd", True)
    lines.append(f"Утренняя сводка «наши в фарм-клубах»: {'присылаю' if fd else 'выключена'}")
    rows.append([{"text": ("✅ " if fd else "") + "📋 Сводка фарм-клубов", "callback_data": "nt|fd|on"},
                 {"text": ("" if fd else "✅ ") + "выкл", "callback_data": "nt|fd|off"}])
    if sb.get("fav"):
        lines.append(f"⭐ Мои игроки: {', '.join(sb['fav'])} — о них пишу всегда; убрать — в карточке игрока в приложении")
    text = "🔔 Что присылать во время матчей\n\n" + "\n".join(lines) + "\n\n«Только итог» — одно сообщение после матча."
    if not sb.get("on", True) or uid not in load("subs"):
        text += "\nСейчас все сообщения бота выключены — включатся, как только выберешь что-нибудь здесь (или /remind)."
    return text, {"inline_keyboard": rows}


def notify_callback(q):
    """Кнопка в /settings: сохранить режим и обновить то же сообщение."""
    ans = {"method": "answerCallbackQuery", "callback_query_id": q.get("id")}
    try:
        _, k, v = (q.get("data") or "").split("|")
    except ValueError:
        return ans
    uid = str((q.get("from") or {}).get("id") or "")
    if not uid:
        return ans
    msg = q.get("message") or {}
    chat = msg.get("chat") or {}
    if str(chat.get("id")) != uid or chat.get("type", "private") != "private":
        return ans
    detail = False
    if k == "test" and v == "send":
        return dict(ans, text=self_test(uid))
    if k == "nat":
        # Кнопка из старого сообщения только обновляет меню, подписки остаются прежними.
        v = "back"
    elif k == "menu" and v == "back":
        pass
    elif k in CLUBS and (v == "events" or (v[:-2] in team_events(k) and v[-2:] in (".1", ".0"))):
        detail = True
        if v != "events":
            event_setting(uid, k, v[:-2], v.endswith("1"))
    elif k == "sal" and v in ("on", "off"):
        with LOCK:
            sb = load("subs").setdefault(uid, {"on": True, "ts": int(time.time())})
            for t in CHAT_FARM:  # «Матч онлайн» «Салавата» больше не задевает другие команды
                sb.setdefault("m_" + t, team_mode(sb, t))
            save("subs")
        set_goals(uid, v == "on")
    elif k in ("mv", "fd") and v in ("on", "off"):
        with LOCK:
            sb = load("subs").setdefault(uid, {"on": True, "ts": int(time.time())})
            sb[k] = v == "on"
            if v == "on":
                sb["on"] = True
            save("subs")
    elif k in CHAT_FARM and v in dict(NT_MODES):
        set_team_mode(uid, k, v)
    else:
        return ans
    msg = q.get("message") or {}
    if msg.get("message_id") and (msg.get("chat") or {}).get("id"):
        text, mk = event_menu(uid, k) if detail else notify_menu(uid)
        tg("editMessageText", chat_id=msg["chat"]["id"], message_id=msg["message_id"], text=text, reply_markup=mk)
    return ans if v in ("events", "back") else dict(ans, text="Сохранено ✅")


def set_goals(uid, on):
    with LOCK:
        subs = load("subs")
        sb = subs.setdefault(uid, {"on": True, "ts": int(time.time())})
        quick_events(sb, "sal", "all" if on else "off")
        sb["goals"] = on
        if on:
            sb["on"] = True
        save("subs")


# ---------- чат болельщиков (docs/fan-chat/README.md): у каждого матча «Салавата» свой чат в приложении
# Хранилище на матч — chat-ДАТА: {"n": последний номер, "msgs": [...], "ev": {событие: {эмодзи: [uid]}}, "poll": {...}};
# общее — chatmeta: {"pin": {дата: {tx, t}}, "closed": {uid: t}, "cnt": {uid: опубликовано}, "rnot": {uid: t}}.
# uid наружу не отдаём: в ответах подпись (nm) и короткий хэш (a) — для «скрыть этого человека».
CHAT_OPEN = 3600  # чат следующего матча открыт самое позднее за час до начала (если прошлый матч был меньше чем за сутки)
CHAT_LONG = 24 * 3600  # писать можно до суток после начала, потом только чтение; тогда же открывается чат следующего матча
CHAT_MAX = 500
CHAT_GAP = 5  # секунд между сообщениями одного человека
CHAT_EMO = ("🔥", "👏", "😱", "😂", "😢")
CHAT_REP = 3  # жалоб от разных людей — и сообщение скрыто
CHAT_NEW = 5  # меньше стольких опубликованных сообщений — «новичок», ссылки от него — на проверку владельцу
CHAT_SEEN = {}  # дата → {кто: когда опрашивал} — «в чате сейчас», только в памяти
CHAT_LAST = {}  # uid → время последнего сообщения (частота)
CHAT_OTHER = "Другой / соперник"

# ----- фильтр мата: каждое слово с матерным корнем → ***; ловим латиницу вместо кириллицы, цифры, ё, звёздочки, точки,
# буквы через пробел и повторы. Корни «еб», «ху(й)», «бля» — только в начале слова или после приставки:
# иначе пострадали бы «хлебать», «потребитель», «страхую», «плохую», «рубля», «корабля».
MAT_LAT = str.maketrans({"a": "а", "b": "в", "c": "с", "e": "е", "h": "н", "k": "к", "m": "м", "o": "о", "p": "р", "t": "т",
                         "x": "х", "y": "у", "u": "и", "3": "з", "0": "о", "6": "б", "4": "ч", "@": "а", "ё": "е", "$": "с", "1": "и"})
MAT_LAT2 = dict(MAT_LAT); MAT_LAT2.update({ord("b"): "б", ord("u"): "у"})  # вторая догадка: латиница как транслит (b — «б», u — «у»)
MAT_PRE = r"(?:по|на|за|вы|у|от|ото|раз|рас|до|при|пере|недо|из|ис|об|обо|про|вз|вс|под|подъ|въ|съ|сь|о|ни|не|наи|разъ|объ|изъ|отъ)?"
MAT_RE = re.compile(
    r"^" + MAT_PRE + r"еб(?:[аеиоуыюяклнтшцчщ]|$)"  # ебать, заебал, уебок, съебал, ёб
    r"|^" + MAT_PRE + r"ху[йяеию]"  # хуй, нахуй, похую, охуеть, нихуя
    r"|пизд|п[ие]зд[ея]ц"  # пизда, распиздяй
    r"|^бля(?!х)"  # бля, блядь, блять (но не «бляха»)
    r"|долбо[её]б|^муда[кч]|^мудил|^мудо[зх]|залуп|^манд(?:а|ы|е|у|ой)$|^пид[оа]р|^пидр")


def _mat_core(w):
    """Варианты слова для проверки: нижний регистр, латиница и цифры → кириллица (две догадки), ё → е."""
    w = w.lower()
    if re.search(r"[а-яё]", w) or re.search(r"[0-9@$*]", w):
        return {w.translate(MAT_LAT).replace("ё", "е"), w.translate(MAT_LAT2).replace("ё", "е")}
    return {w.replace("ё", "е")}


def _mat_hit(w):
    """Есть ли в слове (уже приведённом _mat_core) матерный корень: как есть, без повторов букв, каждая часть через дефис/точку."""
    if not w:
        return False
    parts = [w] + [x for x in re.split(r"[^\w*]+|_+", w) if x]
    out = set()
    for p in parts:
        p = re.sub(r"[^\w*]|_", "", p)
        out.add(p)
        out.add(re.sub(r"(.)\1+", r"\1", p))
    for p in out:
        if "*" in p:  # звёздочка вместо буквы: подставляем гласные (не больше двух звёздочек)
            if p.count("*") > 2 or not re.sub(r"\*", "", p):
                continue
            vs = "уиаеоыяю"
            cands = [p]
            for _ in range(p.count("*")):
                cands = [c.replace("*", v, 1) for c in cands for v in vs]
            if any(MAT_RE.search(c) for c in cands):
                return True
            continue
        if MAT_RE.search(p):
            return True
    return False


def mat_clean(text):
    """Текст для чата: каждое матерное слово заменено на ***. Обычные слова и знаки препинания не трогаются."""
    toks = re.split(r"(\s+)", text)
    words = []  # (номер токена, начало, конец, ядро)
    for i, t in enumerate(toks):
        if not t or t.isspace():
            continue
        m = re.match(r"^([^\w*@$]*)(.*?)([^\w*@$]*)$", t, re.S)
        if m and m.group(2):
            words.append([i, m.group(1), m.group(3), m.group(2)])
    bad = set()
    for k, (i, a, b, core) in enumerate(words):
        if any(_mat_hit(v) for v in _mat_core(core)):
            bad.add(k)
    # буквы через пробел: «х у й» — ряды однобуквенных слов, проверяем каждый отрезок от трёх букв
    k = 0
    while k < len(words):
        j = k
        while j < len(words) and len(words[j][3]) == 1 and (j == k or not words[j][1]):
            j += 1
            if words[j - 1][2]:
                break
        if j - k >= 3:
            for s in range(k, j):
                for e in range(s + 3, j + 1):
                    if any(_mat_hit(v) for v in _mat_core("".join(w[3] for w in words[s:e]))):
                        bad.update(range(s, e))
        k = max(j, k + 1)
    if not bad:
        return text
    drop = set()
    for k in sorted(bad):
        i, a, b, core = words[k]
        if k - 1 in bad and len(core) == 1 and len(words[k - 1][3]) == 1:  # «х у й» → одна ***
            toks[i] = b
            if i - 1 >= 0 and toks[i - 1].isspace():
                drop.add(i - 1)
            continue
        toks[i] = a + "***" + b
    return "".join(t for n, t in enumerate(toks) if n not in drop)


CHAT_LINK = re.compile(r"https?://|www\.|t\.me/|telegram\.me/|(?<![\w.])@[A-Za-z][\w]{3,}|\b[\w-]{2,}\.(?:ru|com|net|org|рф|su|io|me|info|biz|xyz|top|cc|tv|club|online|site|pro|bet|ua|by|kz)\b", re.I)


def chat_a(uid):
    return hmac.new((TOKEN or "zv").encode(), b"chat" + str(uid).encode(), hashlib.sha256).hexdigest()[:10]


def chat_sig(u):
    """Подпись: @ник; нет ника — имя из профиля и последние 4 цифры id («Ринат · #4821»)."""
    if u.get("u"):
        return "@" + u["u"]
    name = (u.get("name") or "Болельщик").strip()[:30] or "Болельщик"
    return f"{name} · #{str(u['id'])[-4:]}"


# Чаты «Тороса» и «Толпара» — отдельные (решение владельца 11.12): комната «toros-ДАТА», «tolpar-ДАТА»;
# у «Салавата» комната — просто «ДАТА», как раньше (старые кнопки и ссылки не ломаются).
CHAT_FARM = ("toros", "tolpar")
CHAT_KEYS = ("sal",) + CHAT_FARM
CHAT_ROOM = re.compile(r"(?:(toros|tolpar)-)?(\d{4}-\d{2}-\d{2})")
CHAT_EVE = 3 * 3600  # окно для приглашений, а также запасной срок при недоступном табло


def sal_finished(day):
    return bool((LIVE.get("d") == day and LIVE.get("fin")) or day in load("finals")
                or load("sent").get(day + "live", {}).get("fin"))


def sal_priority(now):
    """Факт игры важнее расписания. После сирены сразу возвращаем новые события фарм-клубов."""
    day = datetime.fromtimestamp(now, UFA).date()
    games = calendar()
    for d in (day.isoformat(), (day - timedelta(days=1)).isoformat()):
        if sal_finished(d):
            continue
        live = LIVE if LIVE.get("d") == d else {}
        ko = live.get("kickoff") or games.get(d, {}).get("kickoff")
        if live.get("period") or live.get("goals"):
            # Овертайм, перерыв и запоздалое окончание после полуночи. Не держим устаревший счёт сутки.
            if (ko and -300 <= now - ko <= 6 * 3600) or (not ko and d == day.isoformat()):
                return True
        if ko and 0 <= now - ko < CHAT_EVE:
            return True
    return False


def chat_split(room):
    """«2026-12-16» → ("sal", "2026-12-16"); «toros-2026-12-13» → ("toros", "2026-12-13"); иначе (None, None)."""
    m = CHAT_ROOM.fullmatch(room or "")
    return ((m.group(1) or "sal"), m.group(2)) if m else (None, None)


def chat_room(k, d):
    return d if k == "sal" else f"{k}-{d}"


def chat_cal(k):
    """Матчи для чатов команды: дата → {"o", "home", "kickoff"}. «Салават» — календарь CAL из index.html.
    «Торос», «Толпар» — расписание и результаты (как во вкладке «Матч»), итоги (tfin), матчи, найденные в день игры (tids),
    и трансляция. Время начала неизвестно — 19:00 по Уфе ("ko0"): окно чата нужно и такому матчу."""
    if k == "sal":
        return calendar()
    sched, res = _t_games.get(k, ([], []))
    cal = {}

    def put(d, o, home, ko):
        if not d or not o:
            return
        x = cal.setdefault(d, {"o": se_name(o), "home": bool(home), "kickoff": 0})
        if ko:
            x["kickoff"] = int(ko)

    for r in res:
        put(r.get("d"), r.get("o"), r.get("home", True), 0)
    for g in sched:
        put(g.get("d"), g.get("o"), g.get("home", True), g.get("kickoff"))
    # ключи «команда|ГГГГ-ММ-ДД»; в tids рядом лежат и номера онлайн-трансляций («команда|дата|on» → строка) — их пропускаем
    for fk, f in list(load("tfin").items()):
        dd = fk.split("|")
        if len(dd) == 2 and dd[0] == k and isinstance(f, dict):
            put(dd[1], f.get("o"), f.get("home", True), f.get("kickoff"))
    for ik, r in list(load("tids").items()):
        dd = ik.split("|")
        if len(dd) == 2 and dd[0] == k and isinstance(r, dict) and r:
            put(dd[1], r.get("o"), r.get("home", True), r.get("kickoff"))
    t = TL.get(k) or {}
    if t.get("on") and t.get("d"):
        put(t["d"], t.get("o"), t.get("home", True), t.get("kickoff"))
    for d, x in cal.items():
        if not x["kickoff"]:
            y, m, dd = map(int, d.split("-"))
            x["kickoff"], x["ko0"] = int(datetime(y, m, dd, 19, 0, tzinfo=UFA).timestamp()), True
    return cal


def chat_game(d=None, now=None, k="sal"):
    """Матч для чата: (комната, матч с полями k и d). По комнате; без неё — идущий или ближайший матч команды k
    (в окне «можно писать»), иначе последний сыгранный."""
    now = now or time.time()
    if d:
        k, day = chat_split(d)
        g = chat_cal(k).get(day) if k else None
        return (d, dict(g, k=k, d=day)) if g else (None, None)
    whole = chat_cal(k)
    cal = sorted(whole.items())
    pick = None
    open_ = [x for x in cal if chat_from(x[1], k, whole) <= now <= x[1]["kickoff"] + CHAT_LONG]
    if open_:
        pick = open_[-1]
    else:
        nxt = [x for x in cal if x[1]["kickoff"] > now]
        past = [x for x in cal if x[1]["kickoff"] <= now]
        if past and now - past[-1][1]["kickoff"] < 3 * 86400:
            pick = past[-1]
        else:
            pick = nxt[0] if nxt else (past[-1] if past else None)
    if not pick:
        return None, None
    return chat_room(k, pick[0]), dict(pick[1], k=k, d=pick[0])


def chat_from(g, k=None, cal=None):
    """С какого времени в чат матча можно писать: чат открыт всегда — чат следующего матча открывается,
    как только закрылся чат прошлого (через сутки после его начала), но не позже чем за час до начала.
    У каждой команды — по своему расписанию; у фарм-клуба без прошлого матча — за час до начала."""
    k = k or g.get("k") or "sal"
    prev = [x["kickoff"] for x in (cal or chat_cal(k)).values() if x["kickoff"] < g["kickoff"]]
    if prev:
        return min(max(prev) + CHAT_LONG, g["kickoff"] - CHAT_OPEN)
    return 0 if k == "sal" else g["kickoff"] - CHAT_OPEN


def chat_open(g, now=None):
    now = now or time.time()
    return (bool(g) and owner_center.chat_allowed(_THIS, g.get("k", "sal")) and
            chat_from(g) <= now <= g["kickoff"] + CHAT_LONG)


def chat_store(d):
    c = load("chat-" + d)
    c.setdefault("n", 0)
    c.setdefault("msgs", [])
    c.setdefault("ev", {})
    return c


def chat_count(d):
    """Сколько опубликованных (не скрытых) сообщений в чате матча — для кнопки «Обсудить в чате матча · N»."""
    if not CHAT_ROOM.fullmatch(d or ""):
        return 0
    return sum(1 for m in chat_store(d)["msgs"] if not m.get("hid") and not m.get("held"))


def chat_where(d):
    """«матча» — чат «Салавата», «Тороса»/«Толпара» — чат фарм-клуба: «Обсудить в чате …», «Вам ответили в чате …»."""
    k = chat_split(d)[0]
    return "матча" if k in (None, "sal") else TEAMS[k]["gen"]


def chat_kb(d, group=False):
    n = chat_count(d)
    text = f"💬 Обсудить в чате {chat_where(d)}" + (f" · {n}" if n else "")
    if group:
        return kb_url(text, "chat-" + d)
    return kb(text, "#chat-" + d, style="primary")


def chat_farm_mk(key, d):
    """Кнопка «💬 Обсудить в чате «Тороса» · N» под голами фарм-клуба (только в личные: в группы их матчи не уходят)."""
    try:
        return {"reply_markup": chat_kb(chat_room(key, d))}
    except Exception as e:
        print("кнопка чата:", e, file=sys.stderr)
        return {}


def farm_start_kb(key, d):
    """«Матч начался» у фарм-клуба: «Смотреть трансляцию» и рядом «💬 Чат «Тороса» · N»."""
    row = kb("Смотреть трансляцию", f"?team={key}#games")["inline_keyboard"][0]
    try:
        room = chat_room(key, d)
        n = chat_count(room)
        row = row + kb(f"💬 Чат {TEAMS[key]['gen']}" + (f" · {n}" if n else ""), "#chat-" + room, style="primary")["inline_keyboard"][0]
    except Exception as e:
        print("кнопка чата:", e, file=sys.stderr)
    return {"inline_keyboard": [row]}


def chat_mk(d):
    """Кнопка «Обсудить в чате матча · N» для push(): в личные — кнопка-приложение, в чаты болельщиков — ссылка."""
    out = {}
    try:  # кнопка не должна мешать «Матчу онлайн»
        out["reply_markup"] = chat_kb(d)
        gk = chat_kb(d, True)
        out["gextra"] = {"reply_markup": gk} if gk else {}
    except Exception as e:
        print("кнопка чата:", e, file=sys.stderr)
        out["gextra"] = {}
    return out


def sal_goal_mk(d, us, them):
    """В личном чате открываем нужный гол в Mini App. В группах WebApp недоступен."""
    mk = chat_mk(d)
    rows = mk.get("reply_markup", {}).get("inline_keyboard")
    if rows is not None:
        replay = kb("▶ Повтор гола", f"#replay-{d}-{us}-{them}")
        mk["reply_markup"] = {"inline_keyboard": rows + replay["inline_keyboard"]}
    return mk


def chat_lv(k, day):
    """Трансляция матча фарм-клуба для чата (счёт, голы с передачами, удаления обеих команд): из TL, пока матч идёт
    или закреплён его итог, иначе — сохранённый итог (tfin). Нет — None."""
    t = TL.get(k) or {}
    src = t if t.get("on") and t.get("d") == day else load("tfin").get(f"{k}|{day}")
    if not src:
        return None
    out = {x: src.get(x) for x in ("us", "them", "period", "x", "fin", "goals", "pens", "kickoff") if x in src}
    out["on"] = bool(src.get("period") or src.get("goals") or src.get("fin"))
    if src.get("wait"):
        out["wait"] = True
    return out


def chat_goals(d):
    """Голы матча (как в «Матч онлайн»): [{t, who, mine, us, them}] — из трансляции или закреплённого итога."""
    k, day = chat_split(d)
    if k and k != "sal":
        return list((chat_lv(k, day) or {}).get("goals") or [])
    if LIVE.get("d") == d:
        return list(LIVE.get("goals") or [])
    return list((load("finals").get(d) or {}).get("goals") or [])


def chat_fin(d, g, now):
    k, day = g.get("k") or "sal", g.get("d") or d
    if k != "sal":
        lv = chat_lv(k, day)
        return bool(lv and lv.get("fin")) or now > g["kickoff"] + 4 * 3600
    if LIVE.get("d") == day:
        return bool(LIVE.get("fin"))
    return day in load("finals") or now > g["kickoff"] + 4 * 3600


def chat_poll_opts(d):
    """Три нападающих «Салавата» из состава на матч — лучшие по очкам за сезон; без состава опроса нет."""
    ln = load("lineups").get(d) or {}
    if not ln.get("ok"):
        return []
    fw = [x for row in (ln.get("f") or []) for x in row if x]
    try:
        with open(PAGE, encoding="utf8") as f:
            raw = page_const(f.read(), "RAW") or []
    except OSError:
        raw = []
    pts = {nk(r[1]): (r[4] or 0) + (r[5] or 0) for r in raw if len(r) > 5 and isinstance(r[4], int) and isinstance(r[5], int)}
    fw.sort(key=lambda n: -pts.get(nk(n), -1))
    return fw[:3]


def chat_poll_win(opts, goal):
    """Какой вариант опроса угадал этот гол: автор среди вариантов (гол «Салавата») или «Другой / соперник»."""
    if goal.get("mine"):
        for o in opts:
            if same_sur(o, goal.get("who") or ""):
                return o
    return CHAT_OTHER


def chat_poll(d, c, g, now):
    """Опрос «Кто забьёт следующим?»: раунд = голов в матче сейчас; раунд закрывается следующим голом.
    Только у «Салавата»: в чатах «Тороса» и «Толпара» опроса нет (решение владельца 11.12)."""
    if (g.get("k") or "sal") != "sal":
        return None
    p = c.get("poll")
    if not p:
        if not chat_open(g, now) or chat_fin(d, g, now):
            return None
        opts = chat_poll_opts(d)
        if not opts:
            return None
        p = c["poll"] = {"opts": opts, "v": {}, "res": {}}
    goals = chat_goals(d)
    ch = False
    for r in range(len(goals)):
        if str(r) not in p["res"]:
            gl = goals[r]
            p["res"][str(r)] = {"who": gl.get("who") or "", "mine": gl.get("mine"), "win": chat_poll_win(p["opts"], gl), "t": gl.get("t")}
            ch = True
    if ch:
        with LOCK:
            save("chat-" + d)
    return p


def chat_poll_view(p, uid, d, g, now):
    if not p:
        return None
    rnd = len(chat_goals(d))
    fin = chat_fin(d, g, now)
    opts = p["opts"] + [CHAT_OTHER]

    def tally(r):
        v = p["v"].get(str(r)) or {}
        n = len(v)
        return {"n": n, "c": {o: sum(1 for x in v.values() if x == o) for o in opts}, "my": v.get(uid) if uid else None}

    res = []
    for r in sorted(p["res"], key=int):
        x = p["res"][r]
        t = tally(int(r))
        res.append({"r": int(r), "who": x["who"], "mine": x["mine"], "win": x["win"], "n": t["n"],
                    "ok": t["c"].get(x["win"], 0), "my": t["my"], "t": x.get("t")})
    out = {"opts": opts, "res": res, "open": not fin and chat_open(g, now)}
    if out["open"]:
        out.update(r=rnd, **tally(rnd))
    return out


def chat_seen(d, who, now):
    s = CHAT_SEEN.setdefault(d, {})
    s[who] = now
    if len(s) > 5000 or now - s.get("_gc", 0) > 60:
        for k in [k for k, t in s.items() if now - t > 60]:
            del s[k]
        s["_gc"] = now
    return sum(1 for k, t in s.items() if k != "_gc" and now - t <= 60)


def chat_msg_out(m, uid, own):
    o = {"id": m["id"], "t": m["t"], "nm": m["nm"], "a": m["a"]}
    if m.get("hid"):
        o["hid"] = m["hid"]
    else:
        o["tx"] = m["tx"]
        if m.get("re"):
            o["re"] = m["re"]
    if m.get("adm"):
        o["adm"] = True
    rx = {e: len(v) for e, v in (m.get("rx") or {}).items() if v}
    if rx:
        o["rx"] = rx
    if uid:
        my = [e for e, v in (m.get("rx") or {}).items() if uid in v]
        if my:
            o["myrx"] = my
        if m["uid"] == uid:
            o["me"] = True
        if uid in (m.get("rep") or []):
            o["myrep"] = True
    if own:
        o["rep"] = len(m.get("rep") or [])
    return o


def chat_top(c):
    """«Сообщение матча» — больше всего реакций (при равенстве — раньше написанное); без реакций — нет."""
    best = None
    for m in c["msgs"]:
        if m.get("hid") or m.get("held"):
            continue
        n = sum(len(v) for v in (m.get("rx") or {}).values())
        if n and (not best or n > best[0]):
            best = (n, m)
    if not best:
        return None
    m = best[1]
    rx = m.get("rx") or {}
    e = max(rx, key=lambda k: len(rx[k]))
    return {"id": m["id"], "nm": m["nm"], "tx": m["tx"], "n": best[0], "e": e, "en": len(rx[e])}


def chat_here(d, now):
    """Сколько человек открывали чат за последнюю минуту (не отмечая спрашивающего) — для переключателя и карточек."""
    s = CHAT_SEEN.get(d) or {}
    return sum(1 for k, t in list(s.items()) if k != "_gc" and now - t <= 60)


def chat_tabs(now):
    """Переключатель «Салават · Торос · Толпар» и карточки «Чаты матчей»: текущий чат каждой команды."""
    out = {}
    for k in CHAT_KEYS:
        room, g = chat_game(None, now, k)
        if not g:
            out[k] = None
            continue
        x = {"room": room, "d": g["d"], "o": g["o"], "home": bool(g.get("home")), "kickoff": int(g["kickoff"]),
             "open": chat_open(g, now), "fin": chat_fin(room, g, now), "total": chat_count(room), "now": chat_here(room, now)}
        if g.get("ko0"):
            x["ko0"] = True
        lv = (LIVE if LIVE.get("d") == g["d"] else None) if k == "sal" else chat_lv(k, g["d"])
        if lv and (lv.get("period") or lv.get("goals") or lv.get("fin")):
            x.update(us=int(lv.get("us") or 0), them=int(lv.get("them") or 0), live=not lv.get("fin") and not x["fin"])
        out[k] = x
    return out


def chat_def(now):
    """Общая ссылка #chat. Прямые ссылки остаются в комнате явно выбранного клуба."""
    if sal_priority(now):
        return "sal"
    day = datetime.fromtimestamp(now, UFA).strftime("%Y-%m-%d")
    games = []
    for k in CHAT_FARM:
        g = chat_cal(k).get(day)
        if g:
            lv = chat_lv(k, day) or {}
            playing = bool(lv.get("on") and not lv.get("fin"))
            games.append((not playing, bool(lv.get("fin")), abs(g["kickoff"] - now), k))
    if day in chat_cal("sal") and not sal_finished(day) and not any(not x[0] for x in games):
        return "sal"
    return min(games)[-1] if games else "sal"


def chat_state(d, uid=None, after=0, who=None, now=None, k="sal"):
    """Ответ /api/public/chat: сообщения после after (без отложенных), реакции, закреп, опрос, «в чате сейчас», открыт ли чат,
    переключатель команд (tabs, def); у чатов «Тороса» и «Толпара» — их трансляция (lv)."""
    with LOCK:
        return _chat_state(d, uid, after, who, now or time.time(), k)


def _chat_state(d, uid, after, who, now, k="sal"):
    d, g = chat_game(d, now, k)
    if not g:
        return {"d": None, "k": k, "tabs": chat_tabs(now), "def": chat_def(now)}
    c = chat_store(d)
    meta = load("chatmeta")
    own = bool(uid) and uid == owner_id()
    vis = [m for m in c["msgs"] if not m.get("held")]
    new = [m for m in vis if m["id"] > after][-300:]
    out = {"d": d, "o": g["o"], "home": bool(g.get("home")), "kickoff": int(g["kickoff"]),
           "from": int(chat_from(g)), "to": int(g["kickoff"] + CHAT_LONG), "open": chat_open(g, now),
           "fin": chat_fin(d, g, now), "now": chat_seen(d, who or uid or "?", now),
           "total": sum(1 for m in vis if not m.get("hid")), "last": c["n"],
           "msgs": [chat_msg_out(m, uid, own) for m in new]}
    if after:  # уже показанные: новые реакции и скрытые
        old = [m for m in vis if m["id"] <= after][-300:]
        out["upd"] = {str(m["id"]): {"rx": {e: len(v) for e, v in (m.get("rx") or {}).items() if v},
                                     "myrx": [e for e, v in (m.get("rx") or {}).items() if uid and uid in v]} for m in old if m.get("rx")}
        out["hid"] = [m["id"] for m in old if m.get("hid")]
    out["ev"] = {k: {e: len(v) for e, v in r.items() if v} for k, r in c["ev"].items()}
    if uid:
        out["evmy"] = {k: [e for e, v in r.items() if uid in v] for k, r in c["ev"].items() if any(uid in v for v in r.values())}
        out["closed"] = uid in (meta.get("closed") or {})
        out["own"] = own
    pin = (meta.get("pin") or {}).get(d)
    if pin:
        out["pin"] = pin
    p = chat_poll(d, c, g, now)
    if p:
        out["poll"] = chat_poll_view(p, uid, d, g, now)
    if out["fin"]:
        out["top"] = chat_top(c)
    out["k"] = g["k"]
    if g["k"] != "sal":
        out["t"] = TEAMS[g["k"]].get("league", "")
        lv = chat_lv(g["k"], g["d"])
        if lv:
            out["lv"] = lv
    if g.get("ko0"):
        out["ko0"] = True
    out["tabs"] = chat_tabs(now)
    out["def"] = chat_def(now)
    return out


def chat_owner_msg(text, buttons):
    o = owner_id()
    if TOKEN and o:
        tg("sendMessage", chat_id=int(o), text=text, reply_markup={"inline_keyboard": [buttons]})


def chat_short(tx, n=60):
    tx = re.sub(r"\s+", " ", tx).strip()
    return tx if len(tx) <= n else tx[:n - 1].rstrip() + "…"


def chat_find(c, mid):
    for m in c["msgs"]:
        if m["id"] == mid:
            return m
    return None


def chat_send(u, b, now=None):
    """POST /api/chat/send: (код, ответ)."""
    now = now or time.time()
    uid = u["id"]
    d, g = chat_game(str(b.get("d") or "") or None, now)
    if not g:
        return 404, {"error": "Матч не найден"}
    if not owner_center.chat_allowed(_THIS, g["k"]):
        return 409, {"error": "Запись в этот чат приостановлена владельцем"}
    if not chat_open(g, now):
        return 409, {"error": "Чат этого матча открыт для записи с часа до начала и сутки после"}
    meta = load("chatmeta")
    if uid in (meta.get("closed") or {}):
        return 403, {"error": "Писать в чат вам закрыто"}
    tx = str(b.get("tx") or "").replace("\r", "")
    tx = re.sub(r"\n{3,}", "\n\n", tx).strip()
    if not tx:
        return 400, {"error": "Пустое сообщение"}
    if len(tx) > CHAT_MAX:
        return 400, {"error": f"Не длиннее {CHAT_MAX} символов"}
    if now - CHAT_LAST.get(uid, 0) < CHAT_GAP:
        return 429, {"error": "Не так часто — одно сообщение в 5 секунд"}
    own = uid == owner_id()
    clean = mat_clean(tx)
    nm = chat_sig(u)
    with LOCK:
        if not owner_center.chat_allowed(_THIS, g["k"]):
            return 409, {"error": "Запись в этот чат приостановлена владельцем"}
        c = chat_store(d)
        re_ = None
        rid = b.get("re")
        if rid:
            try:
                rm = chat_find(c, int(rid))
            except (TypeError, ValueError):
                rm = None
            if rm and not rm.get("hid") and not rm.get("held"):
                re_ = {"id": rm["id"], "nm": rm["nm"], "tx": chat_short(rm["tx"], 80)}
        held = not own and bool(CHAT_LINK.search(tx)) and (meta.get("cnt") or {}).get(uid, 0) < CHAT_NEW
        c["n"] += 1
        m = {"id": c["n"], "t": int(now), "uid": uid, "nm": nm, "a": chat_a(uid), "tx": clean}
        if re_:
            m["re"] = re_
            m["reu"] = rm["uid"]
        if own:
            m["adm"] = True
        if held:
            m["held"] = True
        c["msgs"].append(m)
        if not held:
            meta.setdefault("cnt", {})[uid] = meta.get("cnt", {}).get(uid, 0) + 1
            save("chatmeta")
        save("chat-" + d)
        CHAT_LAST[uid] = now
    if held:
        chat_owner_msg(f"🔗 Не опубликовано, ссылка от новичка: {nm} — «{chat_short(clean, 120)}»",
                       [{"text": "Опубликовать", "callback_data": f"ch|pub|{d}|{m['id']}", "style": "primary"},
                        {"text": "Закрыть ему чат", "callback_data": f"ch|ban|{d}|{m['id']}", "style": "danger"}])
        return 200, {"ok": True, "held": True}
    if re_:
        chat_replied(d, m, rm["uid"], now)
    return 200, {"ok": True, "msg": chat_msg_out(m, uid, own)}


def chat_replied(d, m, to, now):
    """«💬 Вам ответили в чате матча» («… в чате «Тороса»») — только тому, кому ответили, не чаще раза в минуту, если бот у него включён."""
    if not TOKEN or to == m["uid"]:
        return False
    key, _ = chat_split(d)
    if not key or (key in CHAT_FARM and sal_priority(now)):
        return False
    if not wants(load("subs").get(to) or {}, key, "chatinv"):
        return False
    meta = load("chatmeta")
    with LOCK:
        rn = meta.setdefault("rnot", {})
        slot = f"{key}|{to}"
        if now - rn.get(slot, 0) < 60:
            return False
        rn[slot] = int(now)
        save("chatmeta")
    w = "«Салавата»" if key == "sal" else chat_where(d)
    tg("sendMessage", chat_id=int(to), text=f"💬 Вам ответили в чате {w}\n{m['nm']}: «{chat_short(m['tx'], 200)}»",
       reply_markup=kb(f"Открыть чат {w}", "#chat-" + d, style="primary"))
    return True


def chat_react(u, b, now=None):
    now = now or time.time()
    uid = u["id"]
    d, g = chat_game(str(b.get("d") or "") or None, now)
    if not g:
        return 404, {"error": "Матч не найден"}
    e = str(b.get("emoji") or "")
    if e not in CHAT_EMO:
        return 400, {"error": "Такой реакции нет"}
    if not chat_open(g, now):
        return 409, {"error": "Чат матча уже только для чтения"}
    with LOCK:
        if not owner_center.chat_allowed(_THIS, g["k"]):
            return 409, {"error": "Запись в этот чат приостановлена владельцем"}
        c = chat_store(d)
        if b.get("ev"):
            k = str(b["ev"])[:40]
            if not re.fullmatch(r"[\w:|.-]+", k) or (len(c["ev"]) > 400 and k not in c["ev"]):
                return 400, {"error": "Неверное событие"}
            rx = c["ev"].setdefault(k, {})
        else:
            try:
                m = chat_find(c, int(b.get("id")))
            except (TypeError, ValueError):
                m = None
            if not m or m.get("hid") or m.get("held"):
                return 404, {"error": "Сообщение не найдено"}
            rx = m.setdefault("rx", {})
        lst = rx.setdefault(e, [])
        if uid in lst:
            lst.remove(uid)  # повторное нажатие снимает реакцию
        else:
            lst.append(uid)
        save("chat-" + d)
        return 200, {"ok": True, "rx": {k: len(v) for k, v in rx.items() if v}, "myrx": [k for k, v in rx.items() if uid in v]}


def chat_report(u, b, now=None):
    now = now or time.time()
    uid = u["id"]
    d, g = chat_game(str(b.get("d") or "") or None, now)
    if not g:
        return 404, {"error": "Матч не найден"}
    with LOCK:
        c = chat_store(d)
        try:
            m = chat_find(c, int(b.get("id")))
        except (TypeError, ValueError):
            m = None
        if not m or m.get("held"):
            return 404, {"error": "Сообщение не найдено"}
        if m["uid"] == uid:
            return 400, {"error": "На своё сообщение жаловаться нельзя"}
        rep = m.setdefault("rep", [])
        if uid in rep:
            return 200, {"ok": True, "again": True}
        rep.append(uid)
        hide = len(rep) >= CHAT_REP and not m.get("hid") and not m.get("kept")
        if hide:
            m["hid"] = "rep"
        save("chat-" + d)
    if hide:
        chat_owner_msg(f"🛡 Скрыто после {CHAT_REP} жалоб: {m['nm']} — «{chat_short(m['tx'], 120)}»",
                       [{"text": "Вернуть", "callback_data": f"ch|back|{d}|{m['id']}", "style": "primary"},
                        {"text": "Закрыть ему чат", "callback_data": f"ch|ban|{d}|{m['id']}", "style": "danger"}])
    return 200, {"ok": True}


def chat_vote(u, b, now=None):
    now = now or time.time()
    uid = u["id"]
    d, g = chat_game(str(b.get("d") or "") or None, now)
    if not g:
        return 404, {"error": "Матч не найден"}
    with LOCK:
        if not owner_center.chat_allowed(_THIS, g["k"]):
            return 409, {"error": "Запись в этот чат приостановлена владельцем"}
        c = chat_store(d)
        p = chat_poll(d, c, g, now)
        if not p:
            return 404, {"error": "Опроса нет: состав на матч ещё не вышел"}
        if chat_fin(d, g, now) or not chat_open(g, now):
            return 409, {"error": "Опрос закрыт"}
        rnd = len(chat_goals(d))
        try:
            if int(b.get("round")) != rnd:
                return 409, {"error": "Уже забили — голосуйте в новом раунде"}
        except (TypeError, ValueError):
            return 400, {"error": "Неверный раунд"}
        pick = str(b.get("pick") or "")
        if pick not in p["opts"] + [CHAT_OTHER]:
            return 400, {"error": "Такого варианта нет"}
        p["v"].setdefault(str(rnd), {})[uid] = pick
        save("chat-" + d)
        return 200, {"ok": True, "poll": chat_poll_view(p, uid, d, g, now)}


def chat_ban(uid, on=True):
    with LOCK:
        meta = load("chatmeta")
        cl = meta.setdefault("closed", {})
        if on:
            cl[uid] = int(time.time())
        else:
            cl.pop(uid, None)
        save("chatmeta")


def chat_publish(d, m):
    """Отложенное сообщение (ссылка от новичка) — в ленту: новый номер, чтобы приложение его увидело."""
    c = chat_store(d)
    m.pop("held", None)
    c["n"] += 1
    m["id"] = c["n"]
    c["msgs"].remove(m)
    c["msgs"].append(m)
    meta = load("chatmeta")
    meta.setdefault("cnt", {})[m["uid"]] = meta.get("cnt", {}).get(m["uid"], 0) + 1
    save("chatmeta")


def chat_admin(u, b, now=None):
    """POST /api/chat/admin — только владелец: del (удалить), ban/unban (закрыть/вернуть чат автору), pin/unpin."""
    if u["id"] != owner_id():
        return 403, {"error": "Это может только админ"}
    d, g = chat_game(str(b.get("d") or "") or None, now)
    if not g:
        return 404, {"error": "Матч не найден"}
    act = str(b.get("act") or "")
    with LOCK:
        c = chat_store(d)
        meta = load("chatmeta")
        m = None
        if b.get("id") is not None:
            try:
                m = chat_find(c, int(b.get("id")))
            except (TypeError, ValueError):
                m = None
        if act == "unpin":
            (meta.get("pin") or {}).pop(d, None)
            save("chatmeta")
            return 200, {"ok": True}
        if act == "pin":
            tx = str(b.get("tx") or (m["tx"] if m and not m.get("hid") else "")).strip()[:CHAT_MAX]
            if not tx:
                return 400, {"error": "Нечего закрепить"}
            meta.setdefault("pin", {})[d] = {"tx": tx, "t": int(time.time())}
            save("chatmeta")
            return 200, {"ok": True, "pin": meta["pin"][d]}
        if not m:
            return 404, {"error": "Сообщение не найдено"}
        if act == "del":
            m["hid"] = "del"
            m.pop("held", None)
            save("chat-" + d)
            return 200, {"ok": True}
        if act in ("ban", "unban"):
            chat_ban(m["uid"], act == "ban")
            return 200, {"ok": True}
    return 400, {"error": "Неизвестное действие"}


def chat_callback(q):
    """Кнопки владельца под сообщениями модерации: ch|back|дата|номер, ch|pub|…, ch|ban|…, ch|unban|…"""
    ans = {"method": "answerCallbackQuery", "callback_query_id": q.get("id")}
    if str((q.get("from") or {}).get("id") or "") != owner_id():
        return dict(ans, text="Это может только админ")
    try:
        _, act, d, mid = (q.get("data") or "").split("|")
        mid = int(mid)
    except ValueError:
        return ans
    if not CHAT_ROOM.fullmatch(d):
        return ans
    with LOCK:
        c = chat_store(d)
        m = chat_find(c, mid)
        if not m:
            return dict(ans, text="Сообщение не найдено")
        if act == "back":
            m.pop("hid", None)
            m["kept"] = True  # вернул админ — новые жалобы его больше не скрывают
            done = "↩️ Возвращено"
        elif act == "pub":
            if m.get("held"):
                chat_publish(d, m)
            done = "✅ Опубликовано"
        elif act == "ban":
            chat_ban(m["uid"], True)
            if m.get("held"):
                m.pop("held", None)
                m["hid"] = "del"
            done = "🚫 Чат ему закрыт"
        elif act == "unban":
            chat_ban(m["uid"], False)
            done = "✅ Чат ему снова открыт"
        else:
            return ans
        save("chat-" + d)
    msg = q.get("message") or {}
    if msg.get("message_id"):
        rows = [[{"text": "Вернуть ему чат", "callback_data": f"ch|unban|{d}|{mid}"}]] if act == "ban" else []
        tg("editMessageText", chat_id=msg["chat"]["id"], message_id=msg["message_id"], text=(msg.get("text") or "") + f"\n{done}",
           reply_markup={"inline_keyboard": rows})
    return dict(ans, text=done)


def chat_razbor(d):
    """Строки для утреннего разбора: «Сообщение матча» и итог опроса. Чата не было — пусто."""
    try:
        c = load("chat-" + d)
    except Exception:
        return ""
    if not c or not c.get("msgs"):
        return ""
    out = []
    top = chat_top(chat_store(d))
    if top:
        out.append(f"💬 Сообщение матча ({top['e']} {top['en']}): {top['nm']} — «{chat_short(top['tx'], 160)}»")
    p = c.get("poll") or {}
    lines = []
    for r in sorted((p.get("res") or {}), key=int):
        x = p["res"][r]
        v = (p.get("v") or {}).get(r) or {}
        if not v:
            continue
        ok = sum(1 for pk in v.values() if pk == x["win"])
        who = chat_sur(x["who"]) if x.get("mine") and x.get("who") else "соперник" if x.get("mine") is False else (x.get("who") or "?")
        lines.append(f"{who} — угадали {round(100 * ok / len(v))}%")
    if lines:
        out.append("🎯 «Кто забьёт следующим»: " + "; ".join(lines))
    return "\n".join(out)


def chat_sur(n):
    return (n or "").split(" ")[-1]


@RELEASE.work
def chat_invite_tick(now):
    """Одно приглашение с одной ссылкой за час до игры. Во время пересечения приоритет у «Салавата»."""
    day = datetime.fromtimestamp(now, UFA).strftime("%Y-%m-%d")
    sal = calendar().get(day)
    farm = []
    for k in CHAT_FARM:
        g = chat_cal(k).get(day)
        if g:
            farm.append((k, dict(g, k=k, d=day)))
    sent = load("sent")

    def due(room, ko):
        return ko - CHAT_OPEN <= now < ko - 300 and room + "|chatinv" not in sent

    def mark(room):
        with LOCK:
            sent[room + "|chatinv"] = int(now)
            save("sent")

    if sal and not sal.get("unknown_time") and owner_center.chat_allowed(_THIS, "sal") and due(day, sal["kickoff"]):
        k5 = datetime.fromtimestamp(sal["kickoff"], UFA).strftime("%H:%M")
        text = (f"💬 Чат «Салавата» открыт\n{match_line(sal)}, сегодня в {k5} по Уфе.\n"
                "Обсуждайте состав, голы и судей вместе с болельщиками «Салавата».")
        push(text, groups=False, team="sal", kind="chatinv", delivery_key=day + "|chatinv",
             reply_markup=kb("Открыть чат «Салавата»", "#chat-" + day, style="primary"))
        mark(day)
    for k, g in farm:
        room = chat_room(k, day)
        if not owner_center.chat_allowed(_THIS, k) or g.get("ko0") or not due(room, g["kickoff"]):
            continue
        if sal_priority(now) or (sal and not sal_finished(day) and abs(g["kickoff"] - sal["kickoff"]) < CHAT_EVE):
            mark(room)
            continue
        T = TEAMS[k]
        k5 = datetime.fromtimestamp(g["kickoff"], UFA).strftime("%H:%M")
        push_team(k, f"💬 Чат {T['gen']} открыт\n{team_teams(k, g)}, сегодня в {k5} по Уфе.", kind="chatinv",
                  delivery_key=room + "|chatinv", reply_markup=kb(f"Открыть чат {T['gen']}", "#chat-" + room, style="primary"))
        mark(room)


def with_replays(team, state):
    """Повтор может прийти между двумя обновлениями счёта. Исходный протокол не меняем."""
    out = dict(state)
    day = out.get("d")
    if not day or not out.get("on"):
        return out
    clips = {score: goal_media.public(_THIS, team, day, *score)
             for score in goal_media.scores(_THIS, team, day)}
    if not clips:
        return out
    rows = []
    for goal in out.get("goals") or ():
        replay = clips.pop((goal.get("us"), goal.get("them")), None)
        rows.append(dict(goal, replay=replay) if replay else goal)
    # Протокол может отстать от счёта на несколько голов. Сами события не создаём.
    us, them = out.get("us"), out.get("them")
    if type(us) is int and type(them) is int and us + them:
        taken = {g["us"] + g["them"] for g in rows if g.get("us") is not None and g.get("them") is not None}
        pending = [dict(us=u, them=v, replay=clips[u, v]) for u, v in sorted(clips, key=sum, reverse=True)
                   if clips[u, v] and u <= us and v <= them and u + v not in taken]
        if pending:
            out["score_replays"] = pending
            if (pending[0]["us"], pending[0]["them"]) == (us, them):
                out["score_replay"] = pending[0]["replay"]
    if rows:
        out["goals"] = rows
    return out


def public_sal_replays(day):
    """Lite. Только доступные MP4 из подтверждённого итога, без метаданных Pro и Telegram."""
    try:
        if date.fromisoformat(day).isoformat() != day:
            return []
    except ValueError:
        return []
    game = calendar().get(day)
    if not game:
        return []
    with LOCK:
        final = load("finals").get(day)
        if (not final or final.get("d") != day or final.get("fin") is not True
                or final.get("cancelled") or final.get("sync") == "conflict"
                or final.get("home") is not game.get("home") or final.get("o") != game.get("o")):
            return []
        current = LIVE.copy()
        if current.get("d") == day and (current.get("cancelled") or current.get("on") and (
                not current.get("fin") or any(current.get(k) != final.get(k)
                                              for k in ("us", "them", "home", "o", "goals")))):
            return []
        goals = final.get("goals")
        if not isinstance(goals, list) or not 1 <= len(goals) <= 30:
            return []
        # От счёта 0:0 проверяем весь протокол, включая голы без видео.
        # При дубле или исправлении не привязываем файл к непроверенному событию.
        us = them = last = 0
        items = []
        for goal in goals:
            if not isinstance(goal, dict) or goal.get("cancelled") or type(goal.get("mine")) is not bool:
                return []
            t, mine = goal.get("t"), goal["mine"]
            if type(t) is not int or not last < t <= 3900:
                return []
            last = t
            us += int(mine)
            them += int(not mine)
            if (goal.get("us"), goal.get("them")) != (us, them):
                return []
            media = goal_media.public(_THIS, "sal", day, us, them)
            if media and goal_media.ID.fullmatch(media["id"]):
                items.append(dict(d=day, us=us, them=them, t=t, mine=mine, replay={"id": media["id"]}))
        score = final.get("us"), final.get("them")
        # Победный буллит может входить только в итог. Не добавляем его по разности счёта.
        shootout = final.get("x") == "Б" and us == them and score in ((us + 1, them), (us, them + 1))
        if not shootout and (us == them or score != (us, them)):
            return []
        return items


def recent_sal_replays():
    matches = calendar()
    items = []
    for row in goal_media.recent(_THIS, "sal"):
        d = row["d"]
        game = matches.get(d) or {}
        live = LIVE if LIVE.get("d") == d else load("finals").get(d) or {}
        goal = next((g for g in live.get("goals") or [] if
                     (g.get("us"), g.get("them")) == (row["us"], row["them"])), {})
        item = dict(row, o=game.get("o") or live.get("o", ""), home=game.get("home", live.get("home", True)),
                    who=goal.get("who", ""), t=goal.get("t", 0))
        if type(goal.get("mine")) is bool:
            item["mine"] = goal["mine"]
        if goal.get("a"):
            item["a"] = goal["a"]
        items.append(item)
    return items


class ThreadingHTTPServer(HTTPThreads):
    """Короткий наплыв ждёт в TCP, без отдельного потока на каждого ожидающего."""
    request_queue_size = 128
    max_workers = 32

    def __init__(self, *args, **kwargs):
        self.slots = threading.BoundedSemaphore(self.max_workers)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        self.slots.acquire()
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class H(BaseHTTPRequestHandler):
    timeout = 15
    server_version = "zvenya"

    def log_message(self, *a):
        pass

    def send(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def send_matchdays(self):
        started = time.monotonic()
        dates = [v for k, v in parse_qsl(self.path.partition("?")[2], keep_blank_values=True) if k == "date"]
        day = dates[0] if dates else None
        if day is not None:
            try:
                if len(dates) != 1 or date.fromisoformat(day).isoformat() != day:
                    raise ValueError
            except ValueError:
                return self.send(400, {"error": "date YYYY-MM-DD"})
        result = matchdays.encoded(_THIS, day)
        if result is None:
            return self.send(503, {"days": {}})
        body, tag = result
        # Слабое сравнение подходит и для gzip на прокси, и для исходного JSON.
        validators = self.headers.get("If-None-Match", "")
        unchanged = any(v.strip() in ("*", tag, tag[2:]) for v in validators.split(","))
        prepared = time.monotonic()
        try:
            self.send_response(304 if unchanged else 200)
            self.send_header("Cache-Control", "no-cache, must-revalidate")
            self.send_header("ETag", tag)
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("Server-Timing", "matchdays;dur=%.2f" % ((prepared - started) * 1000))
            if not unchanged:
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not unchanged:
                self.wfile.write(body)
        finally:
            runtime_history.matchdays_sample(started, prepared, unchanged)

    def user(self):
        u = check_init(self.headers.get("X-Tg-Init", ""))
        if u:
            touch_user(u)
            names = load("names")
            if names.get(u["id"]) != u["name"]:
                with LOCK:
                    names[u["id"]] = u["name"]
                    save("names")
        return u

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("слишком большой запрос")
        return json.loads(self.rfile.read(n) or b"{}")

    def parts(self):
        return [unquote(x) for x in self.path.split("?")[0].strip("/").split("/")]

    # ----- чтение
    def do_HEAD(self):
        p = self.parts()
        if len(p) == 4 and p[:3] == ["api", "public", "goal"] and re.fullmatch(r"[a-f0-9]{32}\.mp4", p[3]):
            return goal_media.handle(_THIS, self, p[3][:-4], head=True)
        self.send_response(404)
        self.end_headers()

    def do_GET(self):
        p = self.parts()
        if len(p) == 4 and p[:3] == ["api", "public", "goal-replays"]:
            return self.send(200, {"items": public_sal_replays(p[3])})
        if len(p) == 4 and p[:3] == ["api", "public", "khl-replays"]:
            rows = khl_replay.items(_THIS, p[3])
            if self.path.partition("?")[2] == "motion=1":
                rows = khl_replay.with_motion(_THIS, p[3], rows)
            return self.send(200, {"items": rows})
        if p[:3] == ["api", "public", "goal"]:
            if len(p) != 4 or not re.fullmatch(r"[a-f0-9]{32}\.mp4", p[3]):
                return self.send(404, {})
            return goal_media.handle(_THIS, self, p[3][:-4])
        if p[:2] == ["api", "owner"]:
            return owner_center.handle(_THIS, self, p)
        if p[:2] == ["api", "health"]:
            return self.send(200, {"ok": True, "games": len(calendar()), "owner_ready": bool(configured_owner() and APP and TOKEN)})
        if p[:3] == ["api", "public", "seal"]:
            return self.send(200, public_seal())
        if p[:3] == ["api", "public", "mvp"]:
            mv = load("mvp")
            return self.send(200, (mvp_tally(max(mv)) if mv else None) or {})
        if p[:3] == ["api", "public", "live"]:
            return self.send(200, with_replays("sal", LIVE))
        if p[:3] == ["api", "public", "nat"]:
            return self.send(200, with_replays("nat", NATL))
        if p[:3] == ["api", "public", "teams"]:
            return self.send(200, {k: with_replays(k, v) for k, v in teams_public().items()})
        if p[:3] == ["api", "public", "paths"]:
            return self.send(200, paths_public())
        if len(p) == 7 and p[:3] == ["api", "public", "matchdays"]:
            card = day_details.cards.public(_THIS, *p[3:])
            if (self.headers.get("X-Day-Delta") == "1" and card and card.get("game")
                    and not card.get("pending") and not card.get("stale")):
                tag, body = day_details.views.encode(tuple(p[3:]), card, self.headers.get("If-None-Match"))
                self.send_response(304 if body is None else 200)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Vary", "X-Day-Delta, If-None-Match, Accept-Encoding")
                self.send_header("ETag", tag)
                if body is not None:
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body is not None:
                    self.wfile.write(body)
                return
            return self.send(200 if card is not None else 404, card or {})
        if p == ["api", "public", "matchdays"]:
            return self.send_matchdays()
        if p == ["api", "public", "lineup-card.png"]:
            # Та же публичная заявка, без доступа к отправкам и журналу получателей.
            row = public_lineup()
            game = calendar().get(row.get("date")) if row else None
            if game and not game.get("unknown_time") and game["o"] == row["opp"]:
                image = lineup_card.build(dict(row, home=game["home"], kickoff=game["kickoff"], ok=True), PAGE)
                if image:
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(image)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(image)
                    return
            return self.send(404, {"error": "Карточка пока недоступна"})
        if p[:3] == ["api", "public", "lineup"]:
            return self.send(200, public_lineup())
        if p[:3] == ["api", "public", "status"]:
            return self.send(200, bot_status())
        if p[:3] == ["api", "public", "farmimg"] and len(p) == 4 and re.fullmatch(r"[a-z]+-\d{4}-\d\d-\d\d-\d+-\d+\.jpg", p[3]):
            try:  # картинка состава фарм-клуба из архива (их публикует сам клуб) — чтобы добавить новый случай в тесты
                with open(os.path.join(FARM_IMG, p[3]), "rb") as f:
                    b = f.read()
            except OSError:
                return self.send(404, {"error": "нет такой картинки"})
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if p[:3] == ["api", "public", "calendar.ics"]:
            # ?t=toros / ?t=tolpar — матчи фарм-клуба из календаря лиги; без t — «Салават»
            t = dict(parse_qsl(self.path.split("?", 1)[1] if "?" in self.path else "")).get("t")
            t = t if t in TEAMS and TEAMS[t].get("cal") else "salavat"
            b = (ics_text() if t == "salavat" else ics_team(t)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/calendar; charset=utf-8")
            self.send_header("Content-Disposition", f'inline; filename="{t}.ics"')
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if p[:3] == ["api", "public", "chat"]:
            q = dict(parse_qsl(self.path.split("?", 1)[1] if "?" in self.path else ""))
            d = q.get("d") if CHAT_ROOM.fullmatch(q.get("d") or "") else None
            # t — чей чат без комнаты: sal, toros, tolpar или auto (по правилу chat_def); старое приложение без t — «Салават»
            t = q.get("t") or "sal"
            if t == "auto":
                t = chat_def(time.time())
            if t not in CHAT_KEYS:
                t = "sal"
            try:
                after = max(0, int(q.get("after") or 0))
            except ValueError:
                after = 0
            u = self.user() if self.headers.get("X-Tg-Init") else None
            who = u["id"] if u else "ip:" + hashlib.sha256(((self.headers.get("X-Forwarded-For") or "").split(",")[0].strip() or self.client_address[0] or "").encode()).hexdigest()[:12]
            return self.send(200, chat_state(d, u["id"] if u else None, after, who, k=t))
        if p[:3] == ["api", "public", "chats"]:  # карточки «Чаты матчей» во вкладке «Матч»
            now = time.time()
            with LOCK:
                return self.send(200, {"tabs": chat_tabs(now), "def": chat_def(now)})
        u = self.user()
        if not u:
            return self.send(401, {"error": "нет подписи Телеграма"})
        if p[:2] == ["api", "goal"]:
            if pro_state(u["id"]) != "yes" or not owner_center.features(_THIS)["board"]:
                return self.send(403, {"error": "Разбор закрыт"})
            if p == ["api", "goal", "recent"]:
                return self.send(200, {"items": recent_sal_replays()})
            if len(p) == 3 and re.fullmatch(r"[a-f0-9]{32}", p[2]):
                analysis = goal_media.analysis(_THIS, p[2])
                if analysis is not None:
                    return self.send(200, analysis)
                if goal_media.playable(_THIS, p[2]):
                    return self.send(200, goal_media.manual_review(_THIS, p[2]))
            return self.send(404, {})
        if p[:2] == ["api", "me"]:
            return self.send(200, dict({"id": u["id"], "name": u["name"], "features": owner_center.features(_THIS), "sub": remind_enabled(load("subs").get(u["id"], {})), "goals": bool(load("subs").get(u["id"], {}).get("on") and load("subs")[u["id"]].get("goals", True)), "fav": load("subs").get(u["id"], {}).get("fav") or []}, **pro_info(u["id"])))
        if p[:2] == ["api", "leagues"]:
            return self.send(200, {"leagues": my_leagues(u["id"]), "bot": bot_name()})
        if len(p) == 3 and p[1] == "c":
            return self.send(200, {"docs": self.collection(p[2], u)})
        if len(p) == 4 and p[1] == "d":
            c, i = p[2], p[3]
            if c == "shared":
                v = load("shared").get(i)
                return self.send(200, {"exists": v is not None, "data": v})
            if c == "game" and i == u["id"]:
                v = load(c).get(i)
                return self.send(200, {"exists": v is not None, "data": v})
            return self.send(200, {"exists": False, "data": None})
        self.send(404, {"error": "нет такого адреса"})

    def collection(self, c, u):
        if c == "game":
            out = []
            for k, v in load("game").items():
                picks = v.get("picks", {})
                if k != u["id"]:  # чужие прогнозы видно только после закрытия приёма
                    picks = {d: x for d, x in picks.items() if deadline_passed(d)}
                out.append({"id": k, "data": {"picks": picks, "ts": v.get("ts")}})
            return out
        if c == "gameseal":  # закрытые прогнозы: по ним считаются очки
            seal = {}
            for k, v in load("game").items():
                for d, x in v.get("picks", {}).items():
                    if deadline_passed(d):
                        seal.setdefault(d, {})[k] = x
            # Та же зафиксированная разбивка, что и в /table. Не отдаём внутренние pid.
            docs, ledger, pids = [], results(), load("pids")
            # При равенстве очков /table сохраняет порядок первого появления в журнале.
            sequence = {}
            for match in ledger.values():
                for pid in match.get("s", {}):
                    sequence.setdefault(pid, len(sequence))
            for d, ps in seal.items():
                rows = ledger.get(d, {}).get("s", {})
                points = {}
                for uid in ps:
                    row = rows.get(pids.get(uid))
                    if row:
                        points[uid] = {k: row[k] for k in ("mgr", "coach", "agent", "tot")}
                docs.append({"id": d, "data": {"d": d, "o": calendar().get(d, {}).get("o"),
                             "n": len(ps), "picks": ps, "points": points,
                             "order": {uid: sequence[pids[uid]] for uid in points}}})
            return docs
        return []

    # ----- запись
    @RELEASE.work
    def do_PUT(self):
        p = self.parts()
        u = self.user()
        if not u:
            return self.send(401, {"error": "нет подписи Телеграма"})
        if len(p) != 4 or p[:2] != ["api", "d"]:
            return self.send(404, {"error": "нет такого адреса"})
        c, i = p[2], p[3]
        try:
            data = self.body()
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        if not isinstance(data, dict):
            return self.send(400, {"error": "неверные данные"})
        now = int(time.time() * 1000)
        if c == "shared":
            if not re.fullmatch(r"[a-z0-9]{6}", i):
                return self.send(400, {"error": "неверный код"})
            lu = data.get("lineup") or {}
            with LOCK:
                sh = load("shared")
                if i in sh:
                    return self.send(409, {"error": "код занят"})
                if len(sh) > 50000:
                    return self.send(507, {"error": "хранилище заполнено"})
                sh[i] = {"lineup": {"f": lineup(lu.get("f"), 4, 3), "d": lineup(lu.get("d"), 4, 2)}, "label": S(data.get("label"), 80), "ts": now}
                save("shared")
            return self.send(200, {"ok": True})
        if c == "game":
            if i != u["id"]:
                return self.send(403, {"error": "прогноз можно сделать только за себя"})
            picks = data.get("picks") if isinstance(data.get("picks"), dict) else {}
            cal = calendar()
            with LOCK:
                if not owner_center.features(_THIS)["vote"]:
                    return self.send(403, {"error": "Прогнозы временно отключены", "code": "vote_disabled"})
                g = load("game")
                old = g.get(i)
                mine = (old or {}).get("picks", {})
                added = {}
                for d, pk in picks.items():
                    if d in mine:
                        continue  # отправленный прогноз не меняется
                    m = cal.get(d)
                    if not m:
                        return self.send(400, {"error": "такого матча нет в календаре"})
                    t = time.time()
                    if t >= m["deadline"]:
                        return self.send(409, {"error": "приём прогнозов на этот матч закрыт"})
                    if datetime.fromtimestamp(t, UFA).strftime("%Y-%m-%d") != d:
                        return self.send(409, {"error": "прогноз принимается только в день матча"})
                    cp = clean_pick(pk, d)
                    if not cp:
                        return self.send(400, {"error": "прогноз заполнен неверно"})
                    added[d] = cp
                if added:
                    # Не меняем видимые боту прогнозы до проверки всех дат запроса.
                    pid_of(i)
                    g[i] = dict(old or {}, picks={**mine, **added}, ts=now)
                    try:
                        save("game")
                    except Exception:
                        if old is None:
                            del g[i]
                        else:
                            g[i] = old
                        raise
            return self.send(200, {"ok": True, "added": len(added)})
        self.send(403, {"error": "запись запрещена"})

    @RELEASE.work
    def do_POST(self):
        p = self.parts()
        if p[:2] == ["api", "owner"]:
            return owner_center.handle(_THIS, self, p, post=True)
        if p[:3] == ["api", "tg", "hook"]:
            if not HOOK_SECRET or not hmac.compare_digest(self.headers.get("X-Telegram-Bot-Api-Secret-Token", ""), HOOK_SECRET):
                return self.send(403, {"error": "нет"})
            try:
                ans = bot_update(self.body())
            except Exception as e:
                print("бот:", e, file=sys.stderr)
                ans = None
            return self.send(200, ans or {})
        u = self.user()
        if not u:
            return self.send(401, {"error": "нет подписи Телеграма"})
        if p[:2] == ["api", "pro"]:
            return self.send(200, pro_request(u))
        if p[:2] == ["api", "fav"]:
            try:
                b = self.body()
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            return self.send(*set_fav(u["id"], b if isinstance(b, dict) else {}))
        if p[:2] == ["api", "chat"] and len(p) == 3 and p[2] in ("send", "react", "report", "vote", "admin"):
            try:
                b = self.body()
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            if not isinstance(b, dict):
                return self.send(400, {"error": "неверные данные"})
            code, ans = {"send": chat_send, "react": chat_react, "report": chat_report, "vote": chat_vote, "admin": chat_admin}[p[2]](u, b)
            return self.send(code, ans)
        if p[:2] == ["api", "profiles"]:
            try:
                ids = self.body().get("ids") or []
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            names = ranking_names()
            return self.send(200, {str(x): {"name": names.get(str(x), "")} for x in ids[:2000]})
        if p[:2] == ["api", "league"] and len(p) == 3:
            try:
                b = self.body()
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            with LOCK:
                lg = load("leagues")
                if p[2] == "create":
                    name = re.sub(r"\s+", " ", str(b.get("name") or "")).strip()[:40]
                    if len(name) < 2:
                        return self.send(400, {"error": "Придумай название"})
                    if sum(1 for v in lg.values() if v["owner"] == u["id"]) >= 10:
                        return self.send(409, {"error": "Можно создать не больше 10 лиг"})
                    lid = secrets.token_hex(3)
                    while lid in lg:
                        lid = secrets.token_hex(3)
                    lg[lid] = {"name": name, "owner": u["id"], "members": [u["id"]], "ts": int(time.time())}
                    save("leagues")
                    return self.send(200, {"id": lid, "leagues": my_leagues(u["id"])})
                lid = str(b.get("id") or "")
                if lid not in lg:
                    return self.send(404, {"error": "Лига не найдена"})
                mem = lg[lid]["members"]
                if p[2] == "join":
                    if u["id"] not in mem:
                        if len(mem) >= 300:
                            return self.send(409, {"error": "В лиге уже 300 участников"})
                        mem.append(u["id"])
                        save("leagues")
                    return self.send(200, {"ok": True, "leagues": my_leagues(u["id"])})
                if p[2] == "leave":
                    if u["id"] in mem:
                        mem.remove(u["id"])
                        if not mem:
                            del lg[lid]
                        elif lg[lid]["owner"] == u["id"]:
                            lg[lid]["owner"] = mem[0]
                        save("leagues")
                    return self.send(200, {"ok": True, "leagues": my_leagues(u["id"])})
            return self.send(404, {"error": "нет такого адреса"})
        if p[:2] == ["api", "subscribe"]:
            try:
                b = self.body()
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            if "goals" in b:
                set_goals(u["id"], bool(b.get("goals")))
            if "on" in b:
                set_remind(u["id"], bool(b.get("on")))
            sb = load("subs").get(u["id"], {})
            return self.send(200, {"ok": True, "sub": remind_enabled(sb), "goals": bool(sb.get("on") and sb.get("goals", True))})
        self.send(404, {"error": "нет такого адреса"})


def watch_self(check=60):
    """Проверка сразу после старта и раз в минуту. В паузе перед выходом повторяем её чаще."""
    while True:
        state = RELEASE.poll(_THIS, time.time())
        time.sleep(min(check, 5) if state in ("checking", "busy") else check)


def page_version():
    try:
        with open(PAGE, encoding="utf8") as f:
            for line in f:
                if "APP_VERSION" in line:
                    m = re.search(r'const APP_VERSION="([0-9]+\.[0-9]+\.[0-9]+)"', line)
                    if m:
                        return m.group(1)
        return ""
    except (OSError, UnicodeError):
        return ""


RUN_VERSION = page_version()


def tell_updated():
    """После перезапуска с новой версией — одна строка владельцу, чтобы не проверять сервер вручную."""
    v = RUN_VERSION
    with LOCK:
        ow = load("owner")
        was = ow.get("ver")
        if v and was != v:
            ow["ver"] = v
            save("owner")
    o = owner_id()
    if v and was and was != v and o:
        # Однократный вход в готовый разбор из обычной служебной строки владельцу.
        # Права на Pro и доступность доски проверяются при открытии Mini App.
        options = {}
        if v == "1.115.192" and APP:
            options["reply_markup"] = kb("Разбор 11 голов · Ак Барс — Салават", "?review=derby-20261216-5")
        tg("sendMessage", chat_id=int(o), text=f"🔄 Бот обновился сам: версия {v}.", disable_notification=True, **options)


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--probe-se":
    # проверка разбора «Спорт-Экспресса»: python3 api.py --probe-se 129367
    pg = fetch(f"{SE}/hockey/L/matchcenter/{sys.argv[2]}/")
    r = parse_se(pg)
    print("страница:", page_match(pg)[:2], "| период:", PERIOD_NAME.get(r["period"], "не начался"))
    for t, w, h, a in r["goals"]:
        print(f"{t // 60}:{t % 60:02d}", w, f"{h}:{a}")
    sys.exit(0)

if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--probe":
    # проверка разбора трансляции: python3 api.py --probe 1874359
    pg = fetch(f"{SR}/hockey/match/{sys.argv[2]}/")
    print("страница:", page_match(pg)[:2])
    for t, w, a in parse_goals(pg):
        print(f"{t // 60}:{t % 60:02d}", w, a)
    sys.exit(0)

if __name__ == "__main__":
    if not TOKEN:
        print("нет BOT_TOKEN — запись и чтение работать не будут", file=sys.stderr)
    http = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    threading.Thread(target=runtime_history.watch, args=(DATA, UFA), daemon=True, name="runtime-history").start()
    threading.Thread(target=monitor_loop, daemon=True).start()
    threading.Thread(target=watch_self, daemon=True).start()
    threading.Thread(target=tell_updated, daemon=True).start()
    threading.Thread(target=bot_setup, daemon=True).start()
    threading.Thread(target=group_access_loop, daemon=True).start()
    threading.Thread(target=reminders, daemon=True).start()
    threading.Thread(target=live_loop, daemon=True).start()
    threading.Thread(target=nat_loop, daemon=True).start()
    threading.Thread(target=day_scores.watch, args=(season, DATA), daemon=True, name="matchdays").start()
    print(f"api на 127.0.0.1:{PORT}, матчей в календаре: {len(calendar())}", flush=True)
    http.serve_forever()
