"""Права бота в группах. Сверка читает только данные самого бота, не отправляет сообщений."""
from collections import Counter
import time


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
        if old.get("state") == "migrated" or (old.get("event") and stamp <= old["event"]):
            return False
        greet = not old or old.get("state") in REMOVED
        group = dict(old, title=(chat.get("title") or "")[:80], ts=stamp[0], event=stamp)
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


def forbidden(api, cid, before):
    """Не затирать более свежий my_chat_member ответом на старый запрос."""
    with api.LOCK:
        group = api.load("groups").get(cid)
        if group and group.get("on") and group.get("event") == before:
            _apply(group, "forbidden", int(time.time()))
            api.save("groups")


def _legacy_target(cid, group, receipts):
    # До этой версии on=False могло означать как потерю прав, так и выход.
    # Проверяем только прежних адресатов с квитанцией до смены статуса.
    ts = group.get("ts")
    if group.get("state") or group.get("on") or type(ts) is not int or ts <= 0:
        return False
    # С версии 191 эти три поля ставились вместе только после проверки квитанции.
    # После ротации 100 строк сохраняем право опроса, но не право отправки.
    if (group.get("disabled_at") == ts and type(group.get("checked")) is int
            and group["checked"] >= ts and group.get("probe") in ("unavailable", "unknown")):
        return True
    return any(r.get("team") == "groups" and 0 < r.get("t", 0) < ts
               and cid in (r.get("ok") or []) for r in receipts)


def _access(api, cid, bot, res, chat=None):
    if not res.get("ok"):
        msg = str(res.get("description", "")).lower()
        if "kicked" in msg:
            return "kicked"
        if "not a member" in msg or "bot left" in msg:
            return "left"
        if res.get("error_code") == 403:
            return "forbidden"
        if "chat not found" in msg:
            return "unavailable"
        return None
    member = res.get("result") or {}
    if (member.get("user") or {}).get("id") != bot:
        return None
    state = rights(member)
    if state == "member":
        # Даже обычному участнику могут запретить писать общими правами чата.
        if chat is None:
            reply = api.tg("getChat", chat_id=int(cid)) or {}
            chat = reply.get("result") or {}
            if not reply.get("ok") or chat.get("id") != int(cid) or chat.get("type") not in ("group", "supergroup"):
                return None
        permissions = chat.get("permissions")
        if not isinstance(permissions, dict):
            return None
        if not permissions.get("can_send_messages"):
            return "restricted"
    return state


def _probe(api, cid, bot):
    """Допускается только явный новый адрес из ответа Bot API для прежней группы."""
    res = api.tg("getChatMember", chat_id=int(cid), user_id=bot) or {}
    state = _access(api, cid, bot, res)
    if res.get("ok") or res.get("error_code") != 400 or state in REMOVED:
        return state, None
    target = (res.get("parameters") or {}).get("migrate_to_chat_id")
    if target is None and state == "unavailable":
        info = api.tg("getChat", chat_id=int(cid)) or {}
        if not info.get("ok") and info.get("error_code") == 400:
            target = (info.get("parameters") or {}).get("migrate_to_chat_id")
    if type(target) is not int or target >= -1000000000000 or target == int(cid):
        return state, None
    info = api.tg("getChat", chat_id=target) or {}
    chat = info.get("result") or {}
    if not info.get("ok") or chat.get("id") != target or chat.get("type") != "supergroup":
        return "unavailable", None
    member = api.tg("getChatMember", chat_id=target, user_id=bot) or {}
    access = _access(api, str(target), bot, member, chat)
    if access not in WRITABLE:
        return "unavailable", None
    return access, str(target)


def refresh(api):
    """Фоновая проверка. Не держим LOCK при обращениях к Telegram."""
    with api.LOCK:
        receipts = api.load("delivery").get("rows", [])
        candidates = [(cid, dict(g)) for cid, g in api.load("groups").items()
                      if cid.startswith("-") and cid[1:].isdigit()
                      and g.get("state") not in REMOVED
                      and (g.get("on") or g.get("state") in ("restricted", "forbidden")
                           or _legacy_target(cid, g, receipts))]
    if not candidates:
        return
    me = api.tg("getMe") or {}
    bot = (me.get("result") or {}).get("id") if me.get("ok") else None
    for cid, old in candidates:
        state, target = _probe(api, cid, bot) if bot else (None, None)
        now = int(time.time())
        with api.LOCK:
            groups = api.load("groups")
            group = groups.get(cid)
            if group != old:
                continue
            if not old.get("state") and not old.get("on"):
                group.setdefault("disabled_at", old["ts"])
            if target:
                # Существующую запись, включая запрет или свежий webhook, не заменяем.
                # Перед переносом не продолжаем старые задания и не рассылаем приветствие.
                if target not in groups:
                    groups[target] = dict(title=old.get("title", ""), ts=now, checked=now, probe=state)
                    _apply(groups[target], state, now)
                _apply(group, "migrated", now)
                group.update(checked=now, probe="migrated")
            else:
                group.update(checked=now, probe=state or "unknown")
            if not target and state and state != "unavailable":
                _apply(group, state, now)
            api.save("groups")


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
