"""Подбор видео в разрешённых клубных каналах. Сетевые запросы только к страницам постов."""
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from http.client import HTTPException


_UFA = timezone(timedelta(hours=5))
_LIMIT = 2 * 1024 * 1024
_BLOCKED = re.compile(r"protected|no[_-]?(?:copy|save|forward)|restricted|deleted|"
                      r"message_forwarded|message_reply|message_paid|sponsored", re.I)
_SKIP = re.compile(r"\b(?:реклам\w*|erid|бонус\w*|гол[\s‐‑–—-]*(?:сонг|song)\w*|песн\w*|медиакуб\w*|на кубе|реакци\w*|промокод\w*|ставк\w*|winline|фонбет|"
                   r"отмен\w*|незасчит\w*|не засчит\w*|не заб\w*|чуть не|едва|"
                   r"пропуска\w*|в наши ворота|обзор|архив\w*|вспомина\w*)\b")
_GOAL = re.compile(r"\b(?:го+л+|забива\w*|забил\w*|забросил\w*|заброшенн\w+ шайб\w*|"
                   r"отыгрыва\w*|сравнива\w*|переправля\w*.{0,40}в ворота|"
                   r"на добивании|выводит.{0,30}вперед)\b")


def valid_url(url):
    """Проверять также перед загрузкой файла. Переадресации при загрузке не допускаются."""
    return isinstance(url, str) and bool(re.fullmatch(
        r"https://cdn[0-9]{1,3}\.telesco\.pe/file/[A-Za-z0-9_-]{1,128}\.mp4"
        r"\?token=[A-Za-z0-9_-]{16,2048}={0,2}", url))


class _Page(HTMLParser):
    """У одного ролика бывают два одинаковых video для размытого фона и воспроизведения."""
    def __init__(self, channel):
        super().__init__()
        self.channel = channel
        self.posts = []
        self.current = None
        self.caption = 0
        self.blocked_wrap = False

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        cls = (fields.get("class") or "").split()
        flagged = bool(_BLOCKED.search(" ".join(cls + list(fields)))) or len(attrs) != len(fields)
        if "tgme_widget_message_wrap" in cls:
            self.current = None
            self.blocked_wrap = flagged
        if "data-post" in fields:
            self.current, self.caption = None, 0
            m = re.fullmatch(self.channel + r"/([1-9][0-9]{0,11})", fields["data-post"] or "")
            if m:
                self.current = dict(post=int(m[1]), text=[], videos=set(), dates=[], duration=0, blocked=self.blocked_wrap)
                self.posts.append(self.current)
        row = self.current
        if row is None:
            return
        if flagged:
            row["blocked"] = True
        if tag == "div":
            if self.caption:
                self.caption += 1
            elif "tgme_widget_message_text" in cls:
                self.caption = 1
        if tag == "time" and "datetime" in fields:
            row["dates"].append(fields["datetime"])
        if tag == "time" and "message_video_duration" in cls:
            row["duration"] += 1
        if tag == "video":
            row["videos"].add(fields.get("src"))
            if any(attr in fields for attr in ("loop", "autoplay")):
                row["blocked"] = True

    def handle_endtag(self, tag):
        if tag == "div" and self.caption:
            self.caption -= 1

    def handle_data(self, data):
        if self.current and self.caption:
            self.current["text"].append(data)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _page(channel, before):
    url = "https://t.me/s/" + channel + ("?before=%d" % before if before else "")
    with urllib.request.build_opener(_NoRedirect).open(url, timeout=3) as r:
        raw = r.read(_LIMIT + 1)
        if len(raw) > _LIMIT or r.geturl() != url or r.headers.get_content_type() != "text/html":
            raise ValueError("Некорректная страница канала")
        return raw.decode("utf8")


def _posts(channel, kickoff):
    before = None
    for _ in range(3):
        page = _Page(channel)
        try:
            page.feed(_page(channel, before))
            page.close()
        except (ValueError, OSError, HTTPException, AssertionError):
            break
        if not page.posts:
            break
        oldest = min(p["post"] for p in page.posts)
        if before and oldest >= before:
            break
        more = True
        for row in page.posts:
            if len(row["dates"]) != 1 or (before and row["post"] >= before):
                continue
            try:
                dt = datetime.fromisoformat(row["dates"][0].replace("Z", "+00:00"))
                if not dt.tzinfo:
                    continue
                stamp = int(dt.timestamp())
            except (AttributeError, OverflowError, ValueError, OSError):
                continue
            if stamp < kickoff:
                more = False
                continue
            if (stamp > kickoff + 6 * 3600 or row["blocked"] or len(row["videos"]) != 1
                    or row["duration"] != 1):
                continue
            url = next(iter(row["videos"]))
            text = " ".join(" ".join(row["text"]).lower().replace("ё", "е").split())
            if valid_url(url) and len(text) <= 800 and _GOAL.search(text) and not _SKIP.search(text):
                yield row["post"], stamp, url, text
        if not more:
            break
        before = oldest


def _chain(live):
    """Принадлежность автора берём из протокола текущего матча, не из состава за сезон."""
    us = them = last = 0
    for g in live["goals"]:
        t, mine = g["t"], g["mine"]
        if (type(mine) is not bool or type(t) is not int or not last < t <= 3900
                or g.get("cancelled") or type(g["us"]) is not int or type(g["them"]) is not int):
            return False
        us, them, last = us + int(mine), them + int(not mine), t
        if (us, them) != (g["us"], g["them"]) or not isinstance(g["who"], str):
            return False
    return type(live["us"]) is int and type(live["them"]) is int and (us, them) == (live["us"], live["them"])


def _author(who, text):
    words = [w for w in who.lower().replace("ё", "е").split() if not w.endswith(".")]
    if not words or not re.fullmatch(r"[а-я-]{3,40}", words[-1]):
        return False
    name = words[-1]
    forms = {name}
    if name in ("маджио", "маджо"):
        forms.update(("маджо", "маджио"))
    elif name.endswith(("ий", "ый")):
        forms.add(name[:-2] + "ого")
    elif name[-1] not in "аеёиоуыэюя":
        forms.add(name + "а")
    return bool(forms.intersection(re.findall("[а-я-]+", text)))


def _match(live, channel, stamp, text):
    # Счёт в подписи всегда сравниваем в порядке хозяева — гости.
    scores = re.findall(r"\b([0-9]{1,2})\s*:\s*([0-9]{1,2})\b", text)
    minutes = re.findall(r"\b([0-9]{1,2})\s*[’'′]", text)
    if len(scores) > 1 or len(minutes) > 1:
        return None
    candidates = []
    for g in live["goals"]:
        if g["mine"] != (channel == "hcsu61") or g["t"] >= 3900 or not _author(g["who"], text):
            continue
        h, a = (g["us"], g["them"]) if live["home"] else (g["them"], g["us"])
        if scores and (h, a) != tuple(map(int, scores[0])):
            continue
        if minutes and int(minutes[0]) != (g["t"] + 59) // 60:
            continue
        if stamp < live["kickoff"] + g["t"]:
            continue
        at = g.get("at")
        if type(at) in (float, int) and at >= live["kickoff"]:
            if not at - 420 <= stamp <= at + 1200:
                continue
        elif not scores and not minutes:
            continue
        candidates.append(g)
    if len(candidates) == 1:
        return int(bool(scores)) * 2 + int(bool(minutes)), candidates[0]


def find(live, channels):
    """Только включённые владельцем источники. URL живёт в памяти до загрузки, не для журналов."""
    if not isinstance(channels, (list, tuple, set, frozenset)):
        return []
    try:
        kickoff = live["kickoff"]
        if (live.get("cancelled") or live.get("kept") or not live.get("on", True) or type(live["home"]) is not bool
                or type(kickoff) not in (int, float) or datetime.fromtimestamp(kickoff, _UFA).date().isoformat() != live["d"]
                or not live["o"] or not live["goals"] or not _chain(live)):
            return []
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError, OSError):
        return []
    results = {}
    for name in ("hcsu61", "hc_akbars"):
        if name not in channels or (name == "hc_akbars" and live["o"] != "Ак Барс"):
            continue
        for post, stamp, url, text in _posts(name, kickoff):
            match = _match(live, name, stamp, text)
            if not match:
                continue
            rank, g = match
            # Встретив второй ракурс, выбираем более точную подпись, при равных — раннюю публикацию.
            key = g["us"] + g["them"]
            priority = (-rank, post)
            if key not in results or priority < results[key][0]:
                clip = dict(us=g["us"], them=g["them"], t=g["t"], who=g["who"], channel=name, post=post, url=url)
                results[key] = priority, clip
    return [results[k][1] for k in sorted(results)]
