"""Повтор гола от владельца. Telegram file_id и путь с токеном не попадают в приложение."""
import json
import os
import re
import secrets
import tempfile
import threading
import urllib.request
from pathlib import Path

import goal_analysis


STORE = "goal_media"
VIDEO_MAX, JSON_MAX = 20 * 1024 ** 2, 2 * 1024 ** 2
CACHE_MAX, PER_TEAM = 512 * 1024 ** 2, 20
ID = re.compile("[0-9a-f]{32}")
SCORE = re.compile(r"/goal(?:@\w+)?\s+(sal|toros|tolpar)\s+(\d{4}-\d\d-\d\d)\s+(\d{1,2}):(\d{1,2})", re.ASCII)
HELP = ("Ответьте на уведомление о любом голе, включая гол соперника, одним MP4 (H.264, до 20 МБ) как видео или файлом. "
        "Оно появится в трансляции и в самом уведомлении. Присылайте только разрешённые для показа ролики.\n\n"
        "Можно отправить видео с подписью, например\n/goal sal 2026-12-06 2:1\n"
        "Коды команд — sal, toros, tolpar. Сначала голы выбранной команды, даже в гостях.\n\n"
        "После подтверждения отправьте разметку Pro файлом JSON до 2 МБ в ответ на то же уведомление "
        "или с той же подписью. Замена видео снимает старую разметку. Повторная отправка того же файла "
        "обновляет только пропущенные уведомления.")
_pending = {}  # Под api.LOCK. Отмена гола отзывает и ещё загружающийся файл.
_parse_lock = threading.Lock()  # Одновременно разбираем только один загруженный JSON.


def _key(team, d, us, them):
    return f"{team}|{d}|{us}:{them}"


def _dir(api):
    return Path(api.DATA) / "goal-media"


# Съёмка трибун и гол-сонга на кубе 19.12. Отзываем только конкретный файл.
_REJECTED = frozenset({"fccea711638d2bad63bac68b37b3d81e"})


def lookup(api, team, d, us, them):
    """Только для отправки через Bot API."""
    with api.LOCK:
        item = api.load(STORE).get(_key(team, d, us, them), {})
        return {} if item.get("id") in _REJECTED else dict(item)


def _by_id(api, clip):
    if ID.fullmatch(clip or "") and clip not in _REJECTED:
        with api.LOCK:
            return next((r for r in api.load(STORE).values() if r["id"] == clip), None)


def _available(api, item):
    if not item:
        return False
    try:
        path = _dir(api) / (item["id"] + ".mp4")
        return not path.is_symlink() and path.stat().st_size == item["size"]
    except OSError:
        return False


def playable(api, clip):
    return _available(api, _by_id(api, clip))


def public(api, team, d, us, them):
    item = lookup(api, team, d, us, them)
    if _available(api, item):
        tracks = bool(item.get("aid") and (_dir(api) / (item["aid"] + ".json")).is_file())
        return {"id": item["id"], "analysis": tracks}


def scores(api, team, day):
    """Счёт со стороны выбранной команды, в том числе для игр без рассылки."""
    prefix = f"{team}|{day}|"
    with api.LOCK:
        return [tuple(map(int, k[len(prefix):].split(":"))) for k in api.load(STORE) if k.startswith(prefix)]


def recent(api, team):
    with api.LOCK:
        keys = list(api.load(STORE))
    out = []
    for key in keys:
        k, d, score = key.split("|")
        if k == team:
            us, them = map(int, score.split(":"))
            media = public(api, team, d, us, them)
            if media:
                out.append(dict(d=d, us=us, them=them, replay=media))
    return sorted(out, key=lambda g: (g["d"], g["us"] + g["them"]), reverse=True)[:PER_TEAM]


def analysis(api, clip):
    """Вызывается после проверки прав Pro."""
    record = _by_id(api, clip)
    if _available(api, record) and record.get("aid"):
        try:
            with (_dir(api) / (record["aid"] + ".json")).open("rb") as src:
                return json.load(src)
        except (OSError, ValueError):
            return None


def _persist(api, key, record):
    """Под api.LOCK. Сначала заменяем индекс, затем удаляем вытесненные файлы."""
    db = api.load(STORE)
    previous = db.copy()
    db.pop(key, None)
    if record:
        db[key] = record
        club = key.split("|")[0] + "|"
        for old in [k for k in db if k.startswith(club)][:-PER_TEAM]:
            del db[old]
        while sum(v["size"] + v.get("json_size", 0) for v in db.values()) > CACHE_MAX:
            del db[next(iter(db))]
    try:
        api.save(STORE)
    except OSError:
        db.clear()
        db.update(previous)
        raise
    keep = {v["id"] + ".mp4" for v in db.values()} | {v["aid"] + ".json" for v in db.values() if v.get("aid")}
    for v in previous.values():
        for name in (v["id"] + ".mp4", v.get("aid", "") + ".json"):
            if name not in keep and ID.fullmatch(name.split(".")[0]):
                try:
                    (_dir(api) / name).unlink()
                except OSError:
                    pass


def cancel(api, team, d, us, them):
    key = _key(team, d, us, them)
    with api.LOCK:
        _pending.pop(key, None)
        if key in api.load(STORE):
            _persist(api, key, None)


def _confirmed(api, team, d, us, them):
    if us + them == 0:
        return False
    if api.replay_known(team, d, us, them):
        return True
    src = api.LIVE if team == "sal" else api.TL.get(team, {})
    if src.get("d") != d:
        src = api.load("finals").get(d, {}) if team == "sal" else api.load("tfin").get(f"{team}|{d}", {})
    if any(g.get("us") == us and g.get("them") == them for g in src.get("goals") or []):
        return True
    # При параллельной игре уведомление фарм-клуба могло не уйти, а протокол ещё не догнал табло.
    if src.get("correction") or src.get("sync") != "agree":
        return False
    if (src.get("us"), src.get("them")) == (us, them):
        return True
    if (not src.get("score_only") or us > src.get("us", 0) or them > src.get("them", 0)
            or any(g["us"] + g["them"] == us + them for g in src.get("goals") or [])):
        return False
    return [us, them] in api.load("sent").get(d + "t-" + team, {}).get("agreed_scores", [])


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


_telegram = urllib.request.build_opener(_NoRedirect)


def _download(api, media, is_video, dest, document=False):
    # Только getFile. URL из подписи и имя файла от отправителя никогда не используются.
    folder = "videos" if is_video and not document else "documents"
    limit = VIDEO_MAX if is_video else JSON_MAX
    if not media.get("file_id") or not api.TOKEN or (media.get("file_size") or 0) > limit:
        raise ValueError()
    reply = api.tg("getFile", file_id=media["file_id"]) or {}
    info = reply.get("result") or {}
    path = info.get("file_path", "")
    if not reply.get("ok") or not re.fullmatch(folder + r"/[\w-]+(?:\.\w{1,16})?", path, re.ASCII):
        raise OSError()
    expected = info.get("file_size") or media.get("file_size")
    if expected and expected > limit:
        raise ValueError()
    url = f"https://api.telegram.org/file/bot{api.TOKEN}/{path}"
    with _telegram.open(url, timeout=20) as response:
        length = int(response.headers.get("Content-Length") or 0)
        if response.status != 200 or length > limit:
            raise ValueError()
        while True:
            chunk = response.read(65536)
            if not chunk:
                break
            if dest.tell() + len(chunk) > limit:
                raise ValueError()
            dest.write(chunk)
    size = dest.tell()
    if not size or (length and length != size) or (expected and expected != size):
        raise ValueError()
    dest.seek(0)
    return size


def _boxes(f, pos, end):
    """Заголовки ISO BMFF. Содержимое mdat целиком в память не читаем."""
    while pos < end:
        f.seek(pos)
        raw = f.read(8)
        size = int.from_bytes(raw[:4], "big") or (end - pos)
        if size == 1:
            size = int.from_bytes(f.read(8), "big")
        if len(raw) != 8 or pos + size < f.tell() or pos + size > end:
            raise ValueError()
        yield raw[4:], f.tell(), pos + size
        pos += size


def _duration(f, size):
    # Файлы Telegram иногда имеют MIME video/mp4 даже при неподходящем для WebView кодеке.
    def avc(start, end, path):
        for tag, a, b in _boxes(f, start, end):
            if tag == path[0]:
                if len(path) > 1:
                    if avc(a, b, path[1:]):
                        return True
                elif b - a >= 16 and f.read(16)[12:16] in (b"avc1", b"avc3"):
                    return True
        return False

    duration = 0
    video = payload = kind = False
    for tag, a, b in _boxes(f, 0, size):
        if tag == b"ftyp" and a <= 16 and b - a >= 8:
            kind = True
        elif tag == b"mdat" and b > a:
            payload = True
        elif tag == b"moov":
            video = avc(a, b, (b"trak", b"mdia", b"minf", b"stbl", b"stsd"))
            for part, i, j in _boxes(f, a, b):
                if part == b"mvhd":
                    raw = f.read(min(32, j - i))
                    offset, end = (20, 32) if raw[:1] == b"\x01" else (12, 20)
                    if len(raw) < end or raw[0] > 1:
                        raise ValueError()
                    scale = int.from_bytes(raw[offset:offset + 4], "big")
                    if scale:
                        duration = int.from_bytes(raw[offset + 4:end], "big") / scale
    if not (kind and payload and video and duration > 0):
        raise ValueError()
    return duration


def _frame_grid(f, size):
    """Только равномерные кадры MP4 с первой видимой картинкой на 0 с."""
    def children(parent, tag):
        for i, (kind, a, b) in enumerate(_boxes(f, *parent)):
            if i > 256:
                raise ValueError()
            if kind == tag:
                yield a, b

    def single(parent, tag, optional=False):
        boxes = list(children(parent, tag))
        if optional and not boxes:
            return None
        if len(boxes) != 1:
            raise ValueError()
        return boxes[0]

    def number(box, offset, length=4, signed=False):
        pos = box[0] + offset
        if pos + length > box[1]:
            raise ValueError()
        f.seek(pos)
        data = f.read(length)
        if len(data) != length:
            raise ValueError()
        return int.from_bytes(data, "big", signed=signed)

    moov = single((0, size), b"moov")
    if single(moov, b"mvex", True):
        return None  # У фрагментированного MP4 время может задаваться в moof.
    tracks = []
    for track in children(moov, b"trak"):
        media = single(track, b"mdia")
        if number(single(media, b"hdlr"), 8) == int.from_bytes(b"vide", "big"):
            tracks.append((track, media))
    if len(tracks) != 1:
        return None
    track, media = tracks[0]
    header = single(media, b"mdhd")
    scale = number(header, {0: 12, 1: 20}[number(header, 0, 1)])
    table = single(single(media, b"minf"), b"stbl")
    timing = single(table, b"stts")
    if number(timing, 0) or number(timing, 4) != 1:
        return None
    n, delta = number(timing, 8), number(timing, 12)
    if not (2 <= n <= 100000 and delta and 1 <= scale/delta <= 240):
        return None
    if n != number(single(table, b"stsz"), 8):
        return None
    # Порядок декодирования и показа B-кадров различается. Проверяем
    # равномерность после правок времени дорожки и смещений композиции.
    shift = 0
    edits = single(track, b"edts", True)
    if edits:
        edit = single(edits, b"elst")
        length = {0: 4, 1: 8}[number(edit, 0, 1)]
        if number(edit, 4) != 1 or number(edit, 8 + 2*length) != 65536:
            return None
        shift = number(edit, 8 + length, length, signed=True)
        if shift < 0:
            return None
    ctts = single(table, b"ctts", True)
    if ctts:
        version, runs = number(ctts, 0, 1), number(ctts, 4)
        if version > 1 or runs > n:
            return None
        seen, total = bytearray(n), 0
        for i in range(runs):
            count = number(ctts, 8 + i*8)
            offset = number(ctts, 12 + i*8, signed=version == 1) - shift
            at = total + offset//delta
            if not count or offset % delta or at < 0 or at + count > n or total + count > n:
                return None
            if any(seen[at:at+count]):
                return None
            seen[at:at+count] = bytes([1]) * count
            total += count
        if total != n:
            return None
    elif shift:
        return None
    return scale/delta, n


def manual_review(api, clip):
    """После проверки Pro. При неизвестной частоте оставляем переходы по времени."""
    out = {"manual": True}
    item = _by_id(api, clip)
    if not _available(api, item):
        return out
    try:
        with (_dir(api) / (clip + ".mp4")).open("rb") as source:
            grid = _frame_grid(source, item["size"])
        if grid:
            fps, count = grid
            if abs(count/fps - item["duration"]) <= 0.5/fps:
                out.update(fps=fps, frame_count=count)
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return out


def _tell(api, owner, text):
    if api.configured_owner() == owner:
        api.tg("sendMessage", chat_id=int(owner), text=text, protect_content=True, disable_notification=True)


def _publish(api, owner, target, text):
    try:
        text += f" Обновлено уведомлений — {api.replay_attached(*target)}."
    except Exception:
        text += " Не удалось подтвердить обновление уведомлений."
    _tell(api, owner, text)


def _tracks(tmp, duration):
    with _parse_lock:
        data = goal_analysis.validate(json.load(tmp), duration)
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
        if len(encoded) > JSON_MAX:
            raise ValueError()
        tmp.seek(0)
        tmp.write(encoded)
        tmp.truncate()
        return len(encoded)


def _video_key(message):
    if message.get("video"):
        return "file_id"
    doc = message.get("document") or {}
    if doc.get("mime_type") == "video/mp4" and (doc.get("file_name") or "").lower().endswith(".mp4"):
        # Telegram не разрешает менять тип файла при повторном использовании file_id.
        return "doc_id"


def _upload(api, owner, target, message, ticket, prior):
    key, video = _key(*target), _video_key(message)
    media = message.get("video") or message["document"]
    result = ("Видео не добавлено. Пришлите один MP4 с H.264 до 20 МБ как видео или файлом." if video else
              "Разметка не добавлена. Проверьте формат JSON, размер до 2 МБ и время эпизода.")
    saved = False
    try:
        root = _dir(api)
        root.mkdir(mode=0o700, exist_ok=True)
        ident = secrets.token_hex(16)
        dest = root / (ident + (".mp4" if video else ".json"))
        with tempfile.NamedTemporaryFile(dir=root) as tmp:
            size = _download(api, media, bool(video), tmp, document=bool(message.get("document")))
            if video:
                item = dict(id=ident, duration=_duration(tmp, size), size=size)
                item[video] = media["file_id"]
            else:
                item = dict(prior, aid=ident, json_size=_tracks(tmp, prior["duration"]))
            item.update(owner=owner, message=message["message_id"])
            tmp.flush()
            with api.LOCK:
                if (_pending.get(key) is not ticket or api.configured_owner() != owner or
                        lookup(api, *target) != prior or not _confirmed(api, *target)):
                    result = "Гол или видео изменились. Файл не опубликован."
                    return
                os.link(tmp.name, dest)
                try:
                    _persist(api, key, item)
                except OSError:
                    dest.unlink()
                    raise
                saved = True
                result = "Видео добавлено в трансляцию." if video else "Разметка добавлена в Pro."
    except (ValueError, RecursionError):
        pass
    except Exception:
        # Текст исключений urllib может содержать адрес с токеном.
        result = "Не удалось загрузить или сохранить файл. Попробуйте отправить его ещё раз."
    finally:
        with api.LOCK:
            if _pending.get(key) is ticket:
                del _pending[key]
        if saved and video:
            _publish(api, owner, target, result)
        else:
            _tell(api, owner, result)


def _start(fn, *args):
    threading.Thread(target=fn, args=args, daemon=True).start()


def bot_message(api, m):
    """Только личный чат назначенного владельца. Вебхук не ждёт скачивания и рассылки."""
    chat, sender = m.get("chat") or {}, m.get("from") or {}
    owner = api.configured_owner()
    if (not owner or chat.get("type") != "private" or sender.get("is_bot") or
            str(chat.get("id")) != owner or str(sender.get("id")) != owner):
        return False
    caption = (m.get("caption") or m.get("text") or "").strip().lower()
    command = bool(re.match(r"/goal(?:@\w+)?(?:\s|$)", caption))
    video, doc = m.get("video"), m.get("document") or {}
    reply = (m.get("reply_to_message") or {}).get("message_id")
    if not command and not video and not (reply and doc):
        return False

    def reject(text):
        _start(_tell, api, owner, text)
        return True

    if not (video or doc) or m.get("media_group_id") or m.get("has_protected_content"):
        return reject(HELP)
    if video and video.get("mime_type", "video/mp4") != "video/mp4":
        return reject(HELP)
    video_key = _video_key(m)
    if doc and (video or (not video_key and not (doc.get("file_name") or "").lower().endswith(".json"))):
        return reject(HELP)
    target = api.replay_target(chat["id"], reply) if reply else None
    if command:
        parsed = SCORE.fullmatch(caption)
        if not parsed:
            return reject(HELP)
        team, d, us, them = parsed.groups()
        explicit = (team, d, int(us), int(them))
        if target and target != explicit:
            return reject("Гол в подписи отличается от гола в уведомлении. Файл не опубликован.")
        target = explicit
    if not target or target[0] == "nat" or not _confirmed(api, *target):
        return reject("Не нашёл такой гол. Проверьте уведомление или подпись.\n\n" + HELP)
    key, ticket, mid = _key(*target), object(), m.get("message_id")
    with api.LOCK:
        prior = lookup(api, *target)
        if not mid or (prior.get("owner") == owner and mid <= prior.get("message", 0)):
            return True
        if key in _pending or len(_pending) >= 3:
            return reject("Загрузка ещё идёт. Дождитесь подтверждения и пришлите файл снова.")
        if not video_key and not public(api, *target):
            return reject("Сначала прикрепите видео гола и дождитесь подтверждения.")
        if video_key and _available(api, prior) and prior.get(video_key) and prior[video_key] == (video or doc).get("file_id"):
            _persist(api, key, dict(prior, owner=owner, message=mid))
            _start(_publish, api, owner, target, "Это видео уже прикреплено к голу.")
            return True
        _pending[key] = ticket
    _start(_upload, api, owner, target, m, ticket, prior)
    return True


def _range(value, size):
    match = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", value.strip(), re.ASCII | re.I)
    if match and (match[1] or match[2]):
        left = int(match[1]) if match[1] else max(0, size - int(match[2]))
        right = min(size - 1, int(match[2])) if match[1] and match[2] else size - 1
        if left <= right:
            return left, right
    raise ValueError()


def handle(api, handler, clip, head=False):
    """Отдаём локальный MP4, включая байтовые диапазоны для перемотки в Telegram iOS."""
    record = _by_id(api, clip)

    def response(code, length, span=None):
        handler.send_response(code)
        handler.send_header("Cache-Control", "private, no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header("Content-Length", str(length))
        if code != 404:
            handler.send_header("Accept-Ranges", "bytes")
            handler.send_header("Content-Type", "video/mp4")
        if span:
            handler.send_header("Content-Range", "bytes " + span)
        handler.end_headers()

    if not _available(api, record):
        return response(404, 0)
    try:
        stream = (_dir(api) / (clip + ".mp4")).open("rb")
    except OSError:
        return response(404, 0)
    with stream:
        size = os.fstat(stream.fileno()).st_size
        if size != record["size"]:
            return response(404, 0)
        wanted = handler.headers.get("Range")
        try:
            start, end = _range(wanted, size) if wanted else (0, size - 1)
        except ValueError:
            return response(416, 0, f"*/{size}")
        count = end - start + 1
        response(206 if wanted else 200, count, f"{start}-{end}/{size}" if wanted else None)
        if not head:
            stream.seek(start)
            while count:
                chunk = stream.read(min(count, 65536))
                if not chunk:
                    break
                try:
                    handler.wfile.write(chunk)
                except ConnectionError:
                    break  # При перемотке WebView закрыл предыдущий запрос.
                count -= len(chunk)
