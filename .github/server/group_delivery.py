"""Права бота в группах. Сверка читает только данные самого бота, не отправляет сообщений."""
from collections import Counter
import time
import threading
from datetime import datetime

WAKE = threading.Event()


WRITABLE = {"administrator", "member", "restricted_write"}
REMOVED = {"left", "kicked"}


def rights(member):
    status = member.get("status")
    if status == "restricted":
        if member.get("is_member") and member.get("can_send_messages"):
            return "restricted_write"
        return "restricted"
    return status if status in ("member", "administrator", "left", "kicked") else None


def _apply(group, state, now):
    active = state in WRITABLE
    if active and not group.get("on"):
        group["enabled_at"] = now
        group["generation"] = group.get("generation", 0) + 1
    if group.get("on") and not active:
        group["disabled_reason"] = state
        group["disabled_at"] = now
    group.update(on=active, state=state)


def membership(api, event, seq):
    """Только первое добавление или возврат после выхода требует приветствия."""
    chat = event["chat"]
    cid = str(chat["id"])
    state = rights(event.get("new_chat_member") or {})
    if not state:
        return False
    now = int(time.time())
    stamp = [event.get("date") or now, seq or 0]
    with api.LOCK:
        groups = api.load("groups")
        old = groups.get(cid, {})
        if old.get("state") == "migrated" or old.get("event") and stamp <= old["event"]:
            return False
        if not old.get("event") and not old.get("from_migration") and old.get("ts", 0) > stamp[0]:
            return False
        greet = not old or old.get("state") in REMOVED
        group = dict(old, title=(chat.get("title") or old.get("title") or "")[:80], ts=stamp[0], event=stamp)
        # Статус Telegram храним отдельно от результатов фоновых проверок.
        group["membership"] = state
        if state == "member" and not old.get("on") and (old.get("from_migration") or old.get("state") in
                                                         ("forbidden", "unavailable", "restricted")):
            # Самого членства недостаточно, если всем участникам запретили писать.
            _apply(group, "pending", now)
            WAKE.set()
        else:
            _apply(group, state, now)
        group.pop("probe", None)
        group.pop("checked", None)
        groups[cid] = group
        api.save("groups")
        return greet and group["on"]


def snapshot(api, job):
    # Под LOCK запоминаем текущий допуск только до закрытия задания.
    groups = api.load("groups")
    epochs = {cid: groups[cid]["generation"] for cid in job["targets"]
              if cid in groups and groups[cid].get("generation")}
    if epochs:
        job["group_access"] = epochs


def eligible(cid, group, job):
    # Восстановление прав не возобновляет старую рассылку, даже в ту же секунду.
    return group.get("on") and (job is None or job.get("group_access", {}).get(cid, 0)
                                == group.get("generation", 0))


def _last_success(cid, rows):
    return max((r.get("t", 0) for r in rows if r.get("team") == "groups" and cid in r.get("ok", [])),
               default=0)


def _legacy_target(cid, group, receipts):
    # До этой версии on=False могло означать как потерю прав, так и выход.
    # Проверяем только прежних адресатов с квитанцией до смены статуса.
    ts = group.get("ts")
    return (not group.get("state") and not group.get("on") and isinstance(ts, int)
            and any(r.get("team") == "groups" and 0 < r.get("t", 0) < ts
                    and cid in (r.get("ok") or []) for r in receipts))


def _failure(response):
    msg = str(response.get("description", "")).lower()
    if "kicked" in msg:
        return "kicked"
    if "not a member" in msg or "bot left" in msg:
        return "left"
    if "chat not found" in msg:
        return "unavailable"
    if response.get("error_code") == 403:
        return "forbidden"
    return None


def _target(response):
    params = response.get("parameters")
    if not response.get("ok") and isinstance(params, dict):
        return params.get("migrate_to_chat_id")


def migrate(api, old_id, new_id):
    """Только служебное обновление Telegram либо ResponseParameters. Не искать по названию."""
    if not all(type(x) is int and -(2**52) < x < 0 for x in (old_id, new_id)) or old_id == new_id:
        return False
    with api.LOCK:
        groups = api.load("groups")
        source = groups.get(str(old_id))
        if not source or source.get("state") in REMOVED | {"migrated"}:
            return False
        if not (source.get("on") or source.get("state") in ("forbidden", "restricted", "unavailable")
                or _legacy_target(str(old_id), source, api.load("delivery").get("rows", []))):
            return False
        now = int(time.time())
        _apply(source, "migrated", now)
        source["moved_at"] = now
        source["last_ok"] = max(source.get("last_ok", 0), _last_success(str(old_id), api.load("delivery").get("rows", [])))
        # Не переносим on, старые задания, подписки или идентификаторы сообщений.
        # Если новая группа уже известна, сохраняем её собственный статус.
        groups.setdefault(str(new_id), dict(title=source.get("title", ""), on=False,
                                             state="pending", ts=now, from_migration=True))
        api.save("groups")
    WAKE.set()
    return True


def service_message(api, message):
    chat = message["chat"]
    if chat.get("type") == "group" and "migrate_to_chat_id" in message:
        migrate(api, chat["id"], message["migrate_to_chat_id"])
        return True
    if chat.get("type") == "supergroup" and "migrate_from_chat_id" in message:
        migrate(api, message["migrate_from_chat_id"], chat["id"])
        return True
    return False


def send_result(api, cid, event, result):
    if not result or result.get("ok"):
        return
    with api.LOCK:
        group = api.load("groups").get(cid)
        if not group or not group.get("on") or (group.get("event"), group.get("generation")) != event:
            return
        if migrate(api, int(cid), _target(result)):
            return
        state = _failure(result)
        if state:
            _apply(group, state, int(time.time()))
            api.save("groups")


def _probe(api, cid, bot, migrated):
    res = api.tg("getChatMember", chat_id=int(cid), user_id=bot) or {}
    if not res.get("ok"):
        state = _failure(res)
        target = _target(res)
        if not target and state == "unavailable":
            # getChat может вернуть явную причину либо ссылку на новую супергруппу.
            chat = api.tg("getChat", chat_id=int(cid)) or {}
            if not chat.get("ok"):
                target = _target(chat)
                state = _failure(chat) or state
        return state, target, ""
    member = res.get("result") or {}
    if (member.get("user") or {}).get("id") != bot:
        return None, None, ""
    state = rights(member)
    title = ""
    if state == "member" or (migrated and state in WRITABLE):
        reply = api.tg("getChat", chat_id=int(cid)) or {}
        chat = reply.get("result") or {}
        if not reply.get("ok"):
            return _failure(reply), _target(reply), ""
        if chat.get("id") != int(cid) or chat.get("type") not in ("group", "supergroup"):
            return None, None, ""
        if migrated and chat.get("type") != "supergroup":
            return None, None, ""
        title = (chat.get("title") or "")[:80]
        if state == "member":
            permissions = chat.get("permissions")
            if not isinstance(permissions, dict):
                return None, None, title
            if permissions.get("can_send_messages") is not True:
                state = "restricted"
    return state, None, title


def refresh(api):
    """Фоновая проверка. Не держим LOCK при обращениях к Telegram."""
    with api.LOCK:
        receipts = api.load("delivery").get("rows", [])
        candidates = [(cid, dict(g)) for cid, g in api.load("groups").items()
                      if cid.startswith("-") and cid[1:].isdigit()
                      and g.get("state") not in REMOVED
                      and (g.get("on") or g.get("state") in ("restricted", "forbidden", "pending", "unavailable")
                           or _legacy_target(cid, g, receipts))]
    if not candidates:
        return
    me = api.tg("getMe") or {}
    bot = (me.get("result") or {}).get("id") if me.get("ok") else None
    for cid, old in candidates:
        state, target, title = _probe(api, cid, bot, old.get("from_migration")) if bot else (None, None, "")
        now = int(time.time())
        with api.LOCK:
            group = api.load("groups").get(cid)
            if group != old:
                continue
            if not old.get("state") and not old.get("on"):
                group.setdefault("disabled_at", old["ts"])
                group.setdefault("disabled_reason", "legacy")
            last = _last_success(cid, receipts)
            if last:
                group["last_ok"] = max(last, group.get("last_ok", 0))
            if target and migrate(api, int(cid), target):
                continue
            if title:
                group["title"] = title
            group.update(checked=now, probe=state or "unknown")
            if state:
                _apply(group, state, now)
            api.save("groups")


def owner_report(api):
    """Ответ только в личном чате назначенного владельца. Не включать в public/status."""
    labels = {
        "unavailable": "Telegram не находит чат. Проверьте, есть ли бот в участниках.",
        "restricted": "Telegram ограничил отправку. Разрешите боту писать в группе.",
        "left": "Бот не состоит в группе. Добавьте его снова.",
        "kicked": "Бот исключён. Снимите запрет и добавьте его снова.",
        "forbidden": "Telegram отказал в доступе. Проверьте членство и права бота.",
        "pending": "Проверяю право отправлять сообщения.",
        "migrated": "Telegram подтвердил переход в супергруппу. Прежний адрес отключён.",
    }
    def when(t):
        return datetime.fromtimestamp(t, api.UFA).strftime("%d.%m %H:%M:%S")

    with api.LOCK:
        groups = [(cid, dict(g)) for cid, g in api.load("groups").items()]
        rows = list(api.load("delivery").get("rows", []))
    if not groups:
        return "У бота нет сохранённых групп."
    lines = ["Группы Telegram · время Уфы"]
    for cid, g in sorted(groups, key=lambda item: item[1].get("ts", 0), reverse=True)[:6]:
        title = " ".join((g.get("title") or "").split())[:80] or "Название не сохранилось"
        state = g.get("state")
        lines.extend(["", "«" + title + "»", "Уведомления включены" if g.get("on") else "Уведомления выключены"])
        if state in labels:
            lines.append(labels[state])
        elif not g.get("on"):
            lines.append("Точная причина отключения не сохранилась.")
        if g.get("from_migration"):
            lines.append("Новая супергруппа по данным Telegram.")
        last = max(g.get("last_ok", 0), _last_success(cid, rows))
        if last:
            lines.append("Последняя отправка в журнале · " + when(last))
        if g.get("disabled_at") and not g.get("on"):
            lines.append("Отключение · " + when(g["disabled_at"]))
            reason = g.get("disabled_reason")
            if reason == "legacy" and state in labels:
                lines.append("Старая версия не записала причину отключения.")
            elif reason in labels and reason != state:
                lines.append("При отключении · " + labels[reason].split(".")[0])
        if g.get("checked"):
            lines.append("Проверка · " + when(g["checked"]) +
                         (" · нет ответа о правах" if g.get("probe") == "unknown" else ""))
    if len(groups) > 6:
        lines.append("Показаны шесть последних групп.")
    lines.append("\nПосле восстановления пойдут только новые события. Повторная проверка · /groups")
    return "\n".join(lines)[:3800]



def summary(api):
    # Публичный статус содержит только агрегаты. Нет названий, ID, текстов и ответов Telegram.
    with api.LOCK:
        groups = list(api.load("groups").values())
        return dict(active=sum(bool(g.get("on")) for g in groups),
                    states=dict(Counter(g.get("state", "legacy") for g in groups)),
                    probes=dict(Counter(g["probe"] for g in groups if g.get("probe"))),
                    checked=max((g.get("checked", 0) for g in groups), default=0),
                    last_disabled=max((g.get("disabled_at", 0) for g in groups), default=0),
                    last_enabled=max((g.get("enabled_at", 0) for g in groups), default=0))
