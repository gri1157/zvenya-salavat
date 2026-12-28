"""Личная рассылка заявки «Салавата». Квитанции Telegram не попадают в публичный состав."""
import lineup_card
import telegram_columns as col

import hashlib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone


_UFA = timezone(timedelta(hours=5))
_SOURCES = {"hcsu61": "ХК «Салават Юлаев» (@hcsu61)", "khl": "КХЛ", "se": "Спорт-Экспресс",
            "sports": "Спортс", "hockeyufa": "Хоккей Уфы", "akbars": "ХК «Ак Барс»", "khl_tg": "КХЛ в Telegram",
            "kazanskiysport": "БО Хоккей", "greenmachine": "@greenmachine_blog"}
_LOCK = threading.Lock()
_STORE = "lineup_notices"
_UNKNOWN = "Нет подтверждения Telegram"
_MATCHES = 8
_ALOHA = ("Перед матчем заходите в кофейню „Алоха“ на Ленина, 66. "
          "Там работают два Эрика, которые классно делают кофе.\n\n"
          "Берите кофе, который вам по душе. Мне по душе раф Сникерс.")


def _invite(original, limit):
    """Не сокращаем состав или его правки ради приглашения."""
    body = original + "\n\n" + _ALOHA
    if col._units(body) > limit:
        return original
    start = col._units(original) + 2
    entities = [dict(type="bold", offset=0, length=col._units(original.split("\n", 1)[0])),
                dict(type="blockquote", offset=start, length=col._units(_ALOHA))]
    for phrase in ("„Алоха“", "раф Сникерс."):
        offset = start + col._units(_ALOHA[:_ALOHA.index(phrase)])
        entities.append(dict(type="bold", offset=offset, length=col._units(phrase)))
    return col.Notice(original, body, entities)


def _message(rec, short=False):
    kickoff = datetime.fromtimestamp(rec["kickoff"], _UFA)
    title = "🔄 Изменения в составе «Салавата»" if short else "📋 Состав «Салавата»"
    pair = ["«Салават Юлаев»", "«" + rec["opp"] + "»"]
    if not rec["home"]:
        pair.reverse()
    lines = [title + kickoff.strftime(" · %d.%m.%Y"), " — ".join(pair) + kickoff.strftime(" · %H:%M по Уфе")]
    changes = ["• " + c.strip() for c in rec.get("changes") or [] if c.strip()]
    if short and not changes:
        lines += ["", "Обновили заявку. Полный состав — в сообщении выше и в приложении."]
    if not short:
        caps = rec.get("cap") or {}

        def players(names):
            return " · ".join(n + (" (" + caps[n] + ")" if caps.get(n) in ("К", "А") else "") for n in names)

        groups = rec if rec.get("f") else rec.get("units") or {}
        listed = set(groups.get("g") or [])
        if listed:
            lines += ["", "Вратари", players(groups["g"])]
        if rec.get("starters"):
            lines += ["", "Стартовый состав", players(rec["starters"])]
        for key, label in (("f", "Нападающие"), ("d", "Защитники")):
            if groups.get(key):
                lines += ["", label]
                for i, row in enumerate(groups[key], 1):
                    if row:
                        lines.append(f"{i}. {players(row)}")
                        listed.update(row)
        others = [n for n in rec.get("roster") or [] if n not in listed]
        if others:
            lines += ["", "Также в заявке" if listed else "Заявка без разбивки по звеньям", *others]
    sources = [rec.get("src"), *(rec.get("sources") or [])]
    labels = list(dict.fromkeys(_SOURCES[s] for s in sources if s in _SOURCES))
    if labels:
        lines += ["", ("Источник" if len(labels) == 1 else "Источники") + " · " + ", ".join(labels)]
    if changes:
        # Не обрезаем саму заявку, даже если изменились все сочетания. У Telegram лимит 4096.
        shown = changes[:5] if short else changes[:]
        while True:
            note = [] if len(shown) == len(changes) else ["Все изменения — в приложении."]
            block = ["", *shown, *note]
            msg = "\n".join(lines[:2] + block + lines[2:])
            if not shown or len(msg.encode("utf-16-le")) <= 2 * (800 if short else 4096):
                return msg
            shown.pop()
    return "\n".join(lines)


def text(rec):
    """Полный состав для нового сообщения или правки уже отправленного."""
    return _message(rec)


def _signature(rec):
    # Дополнительные подтверждения и порядок фамилий в плоской заявке не меняют сочетаний.
    data = {k: rec.get(k) or [] for k in ("g", "f", "d")}
    if not (data["f"] or data["d"]):
        data["roster"] = sorted(rec.get("roster") or [])
        units = rec.get("units") or {}
        data["units"] = {k: [sorted(row) for row in units.get(k) or []] for k in ("f", "d")}
        data["units"]["g"] = sorted(units.get("g") or [])
    data.update(starters=sorted(rec.get("starters") or []), cap=rec.get("cap") or {})
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _summary(state):
    receipts = state["receipts"]
    failed = sum(bool(v) for v in receipts.values())
    return dict(revision=state["revision"], total=len(receipts), ok=len(receipts) - failed,
                fail=failed, edited=state["edited"])


def _caption(rec, deadline, can_predict):
    count = len(rec.get("roster") or []) or len(rec.get("g", [])) + sum(
        len(row) for role in ("f", "d") for row in rec.get(role, []))
    result = [f"В заявке «Салавата» {count} " + ("игрок" if count == 21 else "игрока" if count == 22 else "игроков")]
    if can_predict:
        result.append(datetime.fromtimestamp(deadline, _UFA).strftime("Прогнозы принимаем до %H:%M по Уфе."))
    if rec.get("starters"):
        result.append("В старте · " + ", ".join(rec["starters"]))
    if rec.get("changes"):
        result.append("Изменения в составе · " + "; ".join(rec["changes"]))
    caption = "\n".join(result)
    return caption if len(caption.encode("utf-16-le")) <= 2048 else result[0] + "\nПодробности в приложении."


def _deliver(api, uid, owner, mid, full, brief, button, card, caption):
    """Одна новая отправка за версию. При удалённом оригинале заменяем уточнение полным составом."""
    params = dict(chat_id=int(uid), reply_markup=button)
    edited = False
    try:
        photo = card.get("photo")
        if mid:
            if photo:
                media = dict(type="photo", media=photo if isinstance(photo, str) else "attach://photo", caption=caption)
                upload = {"photo": photo} if isinstance(photo, bytes) else {}
                r = api.tg("editMessageMedia", message_id=mid, media=col.payload(media), **upload, **params) or {}
            else:
                r = api.tg("editMessageText", message_id=mid, text=full, **params) or {}
            if r.get("error_code") == 403:
                api.set_sub(uid, False)
                return mid, "Telegram 403", False
            edited = bool(r.get("ok") or "message is not modified" in str(r.get("description", "")).lower())
            if photo and not edited and r.get("error_code") != 400:
                return mid, _UNKNOWN, False
        params["disable_notification"] = uid != owner
        if photo and not edited:
            r = api.tg("sendPhoto", photo=photo, caption=caption, **params) or {}
            if r.get("ok"):
                # Telegram разрешает переиспользовать file_id для той же карточки в этой рассылке.
                result = r.get("result") or {}
                sizes = result.get("photo") or []
                if sizes and sizes[-1].get("file_id"):
                    card["photo"] = sizes[-1]["file_id"]
            elif r.get("error_code") == 400:
                # Только явный отказ принять фото. Потеря ответа не разрешает вторую отправку.
                r = api.tg("sendMessage", text=full, **params) or {}
        else:
            r = api.tg("sendMessage", text=brief if edited else full, **params) or {}
        new_id = (r.get("result") or {}).get("message_id")
        if r.get("ok") and new_id:
            return mid if edited else new_id, "", edited
        code = r.get("error_code")
        if code == 403:
            api.set_sub(uid, False)
        return mid, f"Telegram {code}" if isinstance(code, int) else _UNKNOWN, edited
    except Exception:
        # У обрыва после отправки тела нет безопасного повтора. Не сохраняем текст исключения.
        return mid, _UNKNOWN, edited


def send(api, rec, now=None):
    """Можно вызывать на каждом тике. На дату и версию фиксируем аудиторию один раз.

    Для каждой новой заявки возвращает сводку Telegram, для повторной — прежнюю сводку.
    Прерванную рассылку продолжаем только для ещё не начатых адресатов.
    """
    if not api.TOKEN or not rec.get("ok") or not (rec.get("roster") or rec.get("f")):
        return {}
    day, rev = rec["date"], int(rec.get("revision") or 1)
    signature = _signature(rec)
    owner = str(api.configured_owner() or "")
    with _LOCK:
        with api.LOCK:
            rows = api.load(_STORE)
            state = rows.get(day)
            if not state and len(rows) >= _MATCHES and day < min(rows):
                return {}
            if state and rev < state["revision"]:
                return _summary(state)
            if state and rev > state["revision"] and signature == state["signature"]:
                state["revision"] = rev
                api.save(_STORE)
            if not state or rev > state["revision"]:
                audience = [uid for uid, sb in api.load("subs").items() if api.wants(sb, "sal", "lineup")]
                targets = list(dict.fromkeys(uid for uid in [owner, *audience] if re.fullmatch(r"[1-9]\d{0,15}", uid)))
                sent = (state or {}).get("sent", {})
                state = rows[day] = dict(revision=rev, signature=signature, at=int(time.time()), targets=targets,
                                         sent={u: sent[u] for u in targets if u in sent}, receipts={}, edited=0)
                for old in sorted(rows)[:-_MATCHES]:
                    del rows[old]
                api.save(_STORE)
            if state.get("done"):
                return _summary(state)

        full, brief = text(rec), _message(rec, short=True)
        button = api.kb("Открыть состав", "#lineup-" + day)
        deadline = rec["kickoff"] - api.GDEAD
        now = time.time() if now is None else now
        can_predict = now < deadline
        if can_predict:
            button["inline_keyboard"][0].append(api.kb("Мой прогноз", "#game")["inline_keyboard"][0][0])
        receipts, sent = state["receipts"], state["sent"]
        pending = [u for u in state["targets"] if u not in receipts]
        aloha = rec.get("home") is True and rec.get("club", "sal") == "sal" and now < rec["kickoff"]
        card = {"photo": lineup_card.build(rec, api.PAGE, aloha=aloha) if pending else None}
        caption = _caption(rec, deadline, can_predict) if card["photo"] else ""
        if aloha:
            full = _invite(full, 4096)
            if caption:
                caption = _invite(caption, 1024)
        with ThreadPoolExecutor(max_workers=4) as pool:
            for i in range(0, len(pending), 4):
                with api.LOCK:
                    batch = [u for u in pending[i:i + 4] if u == owner or api.wants(api.load("subs").get(u, {}), "sal", "lineup")]
                    # Запись до вызова Telegram исключает дубли при перезапуске посреди запроса.
                    receipts.update(dict.fromkeys(batch, _UNKNOWN))
                    api.save(_STORE)
                jobs = {u: pool.submit(_deliver, api, u, owner, sent.get(u), full, brief, button, card, caption) for u in batch}
                results = {u: job.result() for u, job in jobs.items()}
                with api.LOCK:
                    for uid, (mid, error, edited) in results.items():
                        if mid:
                            sent[uid] = mid
                        receipts[uid] = error
                        state["edited"] += int(edited)
                    api.save(_STORE)
        with api.LOCK:
            state["done"] = True
            del state["targets"]
            api.save(_STORE)
        summary = _summary(state)
        if receipts:
            title = (brief if summary["edited"] else full).split("\n", 1)[0]
            api.record_delivery(title, "sal", "lineup", receipts)
            errors = sorted(set(v for v in receipts.values() if v))
            api.botlog_add(title, summary["ok"], summary["fail"], errors[:3] or None)
        return summary
