"""Закрытый центр. Команда /admin создаёт временный вход. Для каждого запроса нужна
также свежая подпись Telegram именно назначенного владельца, включая повторные чтения.
"""
import copy
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl

import owner_stats

TTL = 30 * 60
FEATURES = {"board": "Доска Pro", "vote": "Приём прогнозов", "recap": "Рассылка разбора"}
CHATS = ("sal", "toros", "tolpar")
ROLLBACK = {"version": "1.115.199", "base": "1.115.198",
            "url": "https://github.com/gri1157/zvenya-salavat/compare/main...rollback/1.115.199-to-198?expand=1"}
ENTRY = {}
MUTATE = threading.Lock()
WAKE_SAL = threading.Event()
WAKE_FARM = threading.Event()
ROOT = Path(__file__).with_name("owner")


def page(h):
    # В документ не встраиваются ни данные клиента, ни ключи. Без /admin это лишь оболочка.
    nonce = secrets.token_urlsafe(18)
    body = (ROOT / "shell.html").read_text(encoding="utf-8").replace("%%NONCE%%", nonce)
    for slot, filename in (("STYLE", "skin.css"), ("CLIENT", "center.js")):
        body = body.replace("%%" + slot + "%%", (ROOT / filename).read_text(encoding="utf-8"))
    data = body.encode()
    h.send_response(200)
    h.send_header("Content-Type", "text/html; charset=utf-8")
    h.send_header("Cache-Control", "no-store")
    h.send_header("Referrer-Policy", "no-referrer")
    h.send_header("X-Content-Type-Options", "nosniff")
    h.send_header("X-Robots-Tag", "noindex, nofollow")
    h.send_header("Content-Security-Policy", "default-src 'none'; script-src 'nonce-" + nonce +
                  "' https://telegram.org/js/telegram-web-app.js; connect-src 'self'; style-src 'unsafe-inline'; "
                  "img-src data:; base-uri 'none'; form-action 'none'; "
                  "frame-ancestors https://web.telegram.org https://*.web.telegram.org")
    h.send_header("Content-Length", str(len(data)))
    h.end_headers()
    h.wfile.write(data)


def button(api, uid):
    if not uid or uid != api.configured_owner() or not api.APP:
        return None
    with api.LOCK:
        now = time.time()
        for key in list(ENTRY):
            if ENTRY[key]["until"] <= now or len(ENTRY) >= 8:
                del ENTRY[key]
        key = secrets.token_urlsafe(24)
        ENTRY[key] = {"uid": uid, "until": now + TTL, "nonce": secrets.token_urlsafe(24)}
    return {"inline_keyboard": [[{"text": "Открыть центр управления",
                                  "web_app": {"url": api.APP + "/api/owner?open=" + key}}],
                                [{"text": "Мой игровой псевдоним",
                                  "web_app": {"url": api.APP + "/api/owner?open=" + key + "&panel=alias"}}]]}


def authorized(api, h):
    # На этом маршруте нельзя вызывать H.user() до проверки прав. Чужой запрос
    # не должен менять даже список имён, используемый в остальном приложении.
    raw = h.headers.get("X-Tg-Init", "")
    token = h.headers.get("X-Owner-Open", "")
    if not raw or len(raw) > 16384 or not re.fullmatch(r"[a-zA-Z0-9_-]{32}", token):
        return None
    try:
        pairs = parse_qsl(raw, keep_blank_values=True, max_num_fields=40)
        values = dict(pairs)
        if len(pairs) != len(values) or not re.fullmatch(r"[a-f0-9]{64}", values.get("hash", "")):
            return None
        now = time.time()
        if not -30 <= now - int(values.get("auth_date", "0")) <= TTL:
            return None
        user = api.check_init(raw)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return None
    with api.LOCK:
        owner = api.configured_owner()
        entry = ENTRY.get(token)
        if (owner and user and user["id"] == owner and entry and entry["uid"] == owner and
                entry["until"] > now and int(values["auth_date"]) >= entry["until"] - TTL - 31):
            return entry
    return None


def features(api):
    with api.LOCK:
        flags = api.load("control").get("features", {})
        return {key: flags.get(key, True) is not False for key in FEATURES}


def chat_allowed(api, key):
    return api.load("control").get("chats", {}).get(key, True) is not False


def state(api, entry):
    now = int(time.time())
    info = owner_stats.snapshot(api, now)
    with api.LOCK:
        ctl = api.load("control")
        alias = ctl.get("ranking_alias", {})
        info["alias"] = alias.get("value", "") if alias.get("uid") == entry["uid"] else ""
        info.update(nonce=entry["nonce"], expires=int(entry["until"]), revision=ctl.get("revision", 0),
                    features=features(api), chats={k: chat_allowed(api, k) for k in CHATS},
                    alerts=ctl.get("alerts", True), ack=ctl.get("ack", []), audit=ctl.get("audit", [])[:40],
                    manual=ctl.get("manual"), rollback=ROLLBACK if info.get("version") == ROLLBACK["version"] else None)
    return info


def commit(api, title, change=None):
    """Одно атомарное сохранение настроек и записи журнала, без имён и текста чатов."""
    with api.LOCK:
        old = api.load("control")
        d = copy.deepcopy(old)
        if change:
            change(d)
        d["revision"] = old.get("revision", 0) + 1
        d["audit"] = [{"t": int(time.time()), "title": title}] + old.get("audit", [])[:59]
        api._cache["control"] = d
        try:
            api.save("control")
        except Exception:
            api._cache["control"] = old
            raise


def snapshot_data(api, now):
    # Ручная копия не вытесняет ежедневные. Максимум три последних ручных ZIP.
    import zipfile
    dest = Path(api.DATA) / "manual"
    dest.mkdir(mode=0o700, exist_ok=True)
    file = dest / ("%d.zip" % now)
    tmp = dest / ("." + secrets.token_hex(8) + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "x", zipfile.ZIP_DEFLATED) as z:
            os.chmod(tmp, 0o600)
            with api.LOCK:
                inputs = [(p.name, p.read_bytes()) for p in Path(api.DATA).glob("*.json")
                          if not p.is_symlink() and p.is_file()]
            if not inputs:
                raise ValueError("Нет данных")
            for name, data in inputs:
                json.loads(data)
                z.writestr(name, data)
        with zipfile.ZipFile(tmp) as z:
            if z.testzip() is not None:
                raise ValueError("Ошибка проверки ZIP")
        os.replace(tmp, file)
        for old in sorted(p for p in dest.glob("*.zip") if re.fullmatch(r"[0-9]+\.zip", p.name))[:-3]:
            old.unlink()
        return dict(t=now, size=file.stat().st_size, files=len(inputs))
    finally:
        if tmp.exists():
            tmp.unlink()


class Deny(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def apply(api, entry, body):
    # MUTATE сериализует только операции владельца. Сеть и упаковка вне основного LOCK.
    if not isinstance(body, dict) or not isinstance(body.get("op"), str):
        raise Deny(400, "Нет действия")
    op = body["op"]
    key, enabled = body.get("key"), body.get("enabled")
    args = {"alias": ("key",), "test": (), "backup": (), "prepare": (), "feature": ("key", "enabled"),
            "chat": ("key", "enabled"), "alerts": ("enabled",), "ack": ("key",), "retry": ("key",)}
    if (op not in args or set(body) != {"nonce", "revision", "op", *args[op]} or
            ("enabled" in body and type(enabled) is not bool) or ("key" in body and not isinstance(key, str))):
        raise Deny(400, "Неизвестное действие или параметр")
    now = int(time.time())
    with api.LOCK:
        ctl = api.load("control")
        nonce = body.get("nonce")
        if (not isinstance(nonce, str) or not nonce.isascii() or not hmac.compare_digest(entry["nonce"], nonce) or
                type(body.get("revision")) is not int or body["revision"] != ctl.get("revision", 0)):
            raise Deny(409, "Показатели изменились. Обновите центр и проверьте действие ещё раз.")
        entry["nonce"] = secrets.token_urlsafe(24)
    if op == "alias":
        value = key.strip()
        if key and not re.fullmatch(r"[А-Яа-яЁёA-Za-z0-9][А-Яа-яЁёA-Za-z0-9 _-]{0,23}", value):
            raise Deny(400, "Введите от 1 до 24 букв или цифр. Допустимы пробел, дефис и подчёркивание.")
        title = "Псевдоним сохранён" if value else "Восстановлено имя Telegram"
        commit(api, title, lambda d: d.update(ranking_alias={"uid": entry["uid"], "value": value}))
    elif op in ("feature", "chat"):
        choices = FEATURES if op == "feature" else {k: "Запись в чат · " + api.CLUBS[k] for k in CHATS}
        if key not in choices:
            raise Deny(400, "Неизвестная настройка")
        title = choices[key] + (" · включено" if enabled else " · отключено")
        commit(api, title, lambda d: d.setdefault(op + "s", {}).update({key: enabled}))
    elif op == "alerts":
        title = "Оповещения владельцу " + ("включены" if enabled else "выключены")
        commit(api, title, lambda d: d.update(alerts=enabled))
    elif op == "ack":
        if not any(r["id"] == key and r["fail"] for r in owner_stats.deliveries(api)):
            raise Deny(409, "Рассылки уже нет в списке")
        title = "Отчёт просмотрен без повторной рассылки"
        commit(api, title, lambda d: d.update(ack=([key] + [x for x in d.get("ack", []) if x != key])[:20]))
    elif op == "retry":
        if key not in (*CHATS, "nat"):
            raise Deny(400, "Неизвестная команда")
        if now - ctl.get("request", 0) < 15:
            raise Deny(429, "Запрос уже отправлен. Подождите 15 секунд.")
        title = "Запрошена сверка · " + api.CLUBS[key]
        commit(api, title, lambda d: d.update(request=now))
        # Не запускаем второй обработчик и не повторяем уже сделанные рассылки.
        (WAKE_SAL if key == "sal" else WAKE_FARM).set()
    elif op == "test":
        title = api.self_test(entry["uid"])
        if title.startswith("Проверка уже"):
            raise Deny(429, title)
        commit(api, "Личная проверка · " + title)
        return {"message": title, "accepted": title == "Telegram принял тест"}
    elif op in ("backup", "prepare"):
        if op == "prepare" and api.page_version() != ROLLBACK["version"]:
            raise Deny(409, "Версия изменилась. Сначала проверьте историю выпусков.")
        if now - (ctl.get("manual") or {}).get("t", 0) < 60:
            if op != "prepare":
                raise Deny(429, "Копия уже создана. Повторить можно через минуту.")
            if not (Path(api.DATA) / "manual" / ("%d.zip" % ctl["manual"]["t"])).is_file():
                raise Deny(409, "Проверьте наличие копии данных")
            title = "Для отката использована только что созданная копия"
            commit(api, title)
        else:
            try:
                backup = snapshot_data(api, now)
            except (OSError, ValueError, RuntimeError):
                commit(api, "Не удалось создать ручную копию")
                raise Deny(503, "Создать и проверить резервную копию не удалось")
            title = "Копия перед откатом проверена" if op == "prepare" else "Создана и проверена ручная копия"
            commit(api, title, lambda d: d.update(manual=backup))
    return {"message": title}


def handle(api, h, parts, post=False):
    if not post and parts == ["api", "owner"]:
        return page(h)
    entry = authorized(api, h)
    if entry is None:
        return h.send(403, {"error": "Откройте /admin в личном чате владельца."})
    try:
        if not post and parts == ["api", "owner", "state"]:
            result = state(api, entry)
        elif post and parts == ["api", "owner", "action"]:
            if h.headers.get_content_type() != "application/json":
                raise Deny(415, "Ожидается JSON")
            try:
                n = int(h.headers.get("Content-Length", "0"))
                if not 0 < n <= 2048:
                    raise ValueError()
                body = h.body()
            except (ValueError, RecursionError):
                raise Deny(400, "Проверьте параметры")
            if not MUTATE.acquire(blocking=False):
                raise Deny(409, "Дождитесь завершения предыдущей операции.")
            try:
                if authorized(api, h) is not entry:
                    raise Deny(403, "Вход истёк. Запросите /admin заново.")
                result = apply(api, entry, body)
            finally:
                MUTATE.release()
        else:
            raise Deny(404, "Нет такого действия")
    except Deny as e:
        return h.send(e.code, {"error": str(e)})
    except Exception as e:
        print("центр владельца:", type(e).__name__, file=api.sys.stderr)
        return h.send(503, {"error": "Данные недоступны. Проверьте состояние перед повтором."})
    return h.send(200, result)
