"""Импорт разрешённых повторов для новой игры. Только правка существующего уведомления."""
import os
import re
import secrets
import sys
import tempfile
import threading
import time

import goal_channels
import goal_media as store


NAMES = {"hcsu61": "Салават Юлаев", "hc_akbars": "Ак Барс"}
_guard = threading.Lock()
_due = {}
_next = 0


def collecting():
    return _guard.locked()


def _enabled(api):
    owner = api.configured_owner()
    cfg = api.load("goal_sources")
    if not owner or cfg.get("owner") != owner:
        return {}
    return {k: cfg[k] for k in NAMES if cfg.get(k)}


def menu(api, m):
    if not re.fullmatch(r"/goal(?:@\w+)?", (m.get("text") or "").strip(), re.I):
        return
    sender, chat = m.get("from", {}), m.get("chat", {})
    owner = api.configured_owner()
    if (not owner or str(chat.get("id")) != owner or str(sender.get("id")) != owner
            or sender.get("is_bot") or chat.get("type") != "private"):
        return
    with api.LOCK:
        enabled = _enabled(api)
    text = (store.HELP + "\n\nАвтозагрузка новых голов из клубных каналов\n"
            "Включайте источник только при наличии разрешения на копирование и распространение "
            "видео в приложении и Telegram. Старые игры бот не рассылает. "
            "Отключение прекращает новые загрузки из канала.")
    rows = []
    for code, label in NAMES.items():
        active = code in enabled
        verb = "off" if active else "on"
        button = ("Отключить" if active else "Есть права, включить") + " · " + label
        rows.append([dict(text=button, callback_data="clips|" + verb + "|" + code)])
    return dict(method="sendMessage", chat_id=chat["id"], text=text, reply_markup=dict(inline_keyboard=rows),
                protect_content=True, disable_notification=True)


def callback(api, q):
    answer = dict(method="answerCallbackQuery", callback_query_id=q.get("id"), show_alert=True)
    owner = api.configured_owner()
    sender, chat = q.get("from", {}), (q.get("message") or {}).get("chat", {})
    m = re.fullmatch(r"clips\|(on|off)\|([a-z0-9_]+)", q.get("data") or "")
    if (not owner or str(chat.get("id")) != owner or str(sender.get("id")) != owner
            or chat.get("type") != "private" or sender.get("is_bot") or not m or m[2] not in NAMES):
        return dict(answer, text="Доступно только владельцу в личном чате.")
    with api.LOCK:
        cfg = api.load("goal_sources")
        if cfg.get("owner") != owner:
            cfg.clear()
            cfg["owner"] = owner
        if m[1] == "on":
            cfg.setdefault(m[2], int(time.time()))
            text = "Автозагрузка включена для новых голов."
        else:
            cfg.pop(m[2], None)
            text = "Автозагрузка отключена."
        api.save("goal_sources")
    return dict(answer, text=NAMES[m[2]] + ". " + text + " Настройки — /goal.")


def _download(url, dest):
    if not goal_channels.valid_url(url):
        raise ValueError()
    with store._telegram.open(url, timeout=15) as r:
        mime = r.headers.get("Content-Type", "").partition(";")[0].strip().lower()
        size = int(r.headers.get("Content-Length") or 0)
        if r.status != 200 or mime != "video/mp4" or not 0 < size <= store.VIDEO_MAX:
            raise ValueError()
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            if dest.write(chunk) != len(chunk) or dest.tell() > size:
                raise ValueError()
        if dest.tell() != size:
            raise ValueError()
    dest.flush()
    duration = store._duration(dest, size)
    if not 2 <= duration <= 180:
        raise ValueError()
    return size, duration


def block_cancelled(api, day, us, them):
    # При повторном голе с тем же счётом старый пост всё ещё виден. Разрешаем только ручное видео.
    rows = api.load("goal_blocked")
    rows[store._key("sal", day, us, them)] = day
    for prev in sorted(set(rows.values()))[:-8]:
        for key in [k for k, v in rows.items() if v == prev]:
            del rows[key]
    api.save("goal_blocked")


def _eligible(api, day, clip, now):
    """Не доверяем старой задаче, если была отмена, замена, смена матча или запрет."""
    live = api.LIVE
    if not live.get("on") or live.get("kept") or live.get("cancelled") or live.get("d") != day:
        return False
    if (not live.get("kickoff") or not 0 <= now - live["kickoff"] <= 12 * 3600
            or api.datetime.fromtimestamp(live["kickoff"], api.UFA).date().isoformat() != day
            or clip.get("kickoff", live["kickoff"]) != live["kickoff"]):
        return False
    channel = clip["channel"]
    since = _enabled(api).get(channel)
    if not since:
        return False
    if channel == "hc_akbars" and live.get("o") != "Ак Барс":
        return False
    expected = (clip["us"], clip["them"], clip["t"], clip["who"])
    valid = [g for g in live.get("goals", []) if (g.get("us"), g.get("them"), g.get("t"), g.get("who")) == expected]
    if len(valid) != 1 or valid[0].get("mine") is not (channel == "hcsu61"):
        return False
    at = valid[0].get("at", 0)
    return (at and at >= since and 0 <= now - at < 1800 and at == clip.get("at", at)
            and not api.load("goal_blocked").get(store._key("sal", day, clip["us"], clip["them"])))


def _import(api, day, clip, now):
    target = ("sal", day, clip["us"], clip["them"])
    key = store._key(*target)
    with api.LOCK:
        if not _eligible(api, day, clip, now) or key in store._pending or store.lookup(api, *target):
            return False
        source = str(clip["channel"]) + "/" + str(clip["post"])
        if any(item.get("post") == source for item in api.load(store.STORE).values()):
            return False
        ticket = store._pending[key] = object()
    try:
        root = store._dir(api)
        root.mkdir(mode=0o700, exist_ok=True)
        ident = secrets.token_hex(16)
        dest = root / (ident + ".mp4")
        with tempfile.NamedTemporaryFile(dir=root) as tmp:
            size, duration = _download(clip["url"], tmp)
            with api.LOCK:
                if (store._pending.get(key) is not ticket or store.lookup(api, *target)
                        or not _eligible(api, day, clip, time.time())):
                    return False
                os.link(tmp.name, dest)
                try:
                    store._persist(api, key, dict(id=ident, size=size, duration=duration,
                                                 post=source, imported=int(now)))
                except OSError:
                    dest.unlink()
                    raise
        return True
    finally:
        with api.LOCK:
            if store._pending.get(key) is ticket:
                del store._pending[key]


def _attach(api, target, now):
    # Telegram может перезапуститься или временно отклонить правку. Новые сообщения исключены.
    with api.LOCK:
        r = api.load("goal_notices").get(api._notice_key(*target))
        item = store.lookup(api, *target)
        if (not item.get("post") or not r or r.get("at", 0) < now - 1800
                or item["post"].split("/")[0] not in _enabled(api)):
            return
        tag = api._video_tag(api._goal_file(*target))
        if all(msg[1] == tag or not api.goal_edit_allowed(uid, "sal", r) for uid, msg in r["sent"].items()):
            return
        count, due = _due.get(item["id"], (0, 0))
        if count >= 3 or due > now:
            return
        _due[item["id"]] = (count+1, now + (60, 180, 1800)[count])
    api.replay_attached(*target)


def collect(api, now):
    with api.LOCK:
        enabled = _enabled(api)
        live = dict(api.LIVE)
        if (not enabled or not live.get("on") or live.get("kept") or not live.get("d")
                or live.get("cancelled") or not live.get("goals")):
            return
        day = live["d"]
        pending, existing = {}, []
        for g in live["goals"]:
            channel = "hcsu61" if g.get("mine") else "hc_akbars"
            if not _eligible(api, day, dict(g, channel=channel), now):
                continue
            target = ("sal", day, g["us"], g["them"])
            prior = store.lookup(api, *target)
            if prior.get("post"):
                existing.append(target)
            elif not prior:
                pending[(g["us"], g["them"])] = (channel, g["at"])
    for target in existing:
        _attach(api, target, now)
    if not pending:
        return
    for clip in goal_channels.find(live, {channel for channel, _ in pending.values()}):
        expected = pending.get((clip["us"], clip["them"]))
        if not expected or expected[0] != clip["channel"]:
            continue
        clip = dict(clip, kickoff=live["kickoff"], at=expected[1])
        try:
            if _import(api, day, clip, now):
                _attach(api, ("sal", day, clip["us"], clip["them"]), time.time())
        except Exception as exc:
            print("Повтор гола:", type(exc).__name__, file=sys.stderr)


def schedule(api, now):
    """Один фоновый поиск. Не задерживает счёт и не вызывается при автономной прокрутке матча."""
    global _next
    if now < _next or not _guard.acquire(blocking=False):
        return
    def run():
        try:
            collect(api, now)
        except Exception as exc:
            print("Поиск повторов:", type(exc).__name__, file=sys.stderr)
        finally:
            _guard.release()
    try:
        _next = now + 30
        with api.LOCK:
            if not _enabled(api):
                _guard.release()
                return
            for uid, (_, stamp) in list(_due.items()):
                if stamp < now - 3600:
                    _due.pop(uid, None)
        threading.Thread(target=run, daemon=True).start()
    except Exception:
        _guard.release()
        raise
