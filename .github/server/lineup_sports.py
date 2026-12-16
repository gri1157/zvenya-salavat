"""Заявка «Салавата» на Sports.ru. Список по амплуа не подтверждает сочетания звеньев."""
import html
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from http.client import HTTPException

SAL = "Салават Юлаев"
MSK = timezone(timedelta(hours=3))
ALIASES = {"Динамо Москва": "Динамо М", "Динамо Минск": "Динамо Мн",
           "Торпедо": "Торпедо НН", "ХК Сочи": "Сочи", "Драконы": "Шанхай Дрэгонс"}
PERSON = re.compile(r"[А-ЯЁ][А-ЯЁа-яё'’\-]+(?: [А-ЯЁ][А-ЯЁа-яё'’\-]+){1,3}")
ROW = re.compile(r'<div\s+class="player"[^>]*>')
WRAPPER = re.compile(r'<div\s+class="[^"]*\bwrapper"[^>]*>')


def _club(name):
    name = " ".join(html.unescape(name).split())
    return ALIASES.get(name, name)


def _match_id(calendar, day):
    # Слаг пары может указывать на другую игру. Дату и обе стороны проверяем на самой странице.
    marker = "/hockey/match/" + day + "/"
    for row in calendar.split("</tr>"):
        if marker not in row:
            continue
        links = set(re.findall(r'href=["\'](?:https://www\.sports\.ru)?/hockey/match/([a-z0-9-]+)/["\']', row))
        links.discard(day)
        if len(links) == 1:
            return links.pop()


def _check_event(page, day, game):
    events = []
    for raw in re.findall(r'<script\b[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
        event = json.loads(raw)
        if isinstance(event, dict) and event.get("@type") == "SportsEvent":
            events.append(event)
    if len(events) != 1 or type(game["home"]) is not bool:
        return False
    event = events[0]
    start = datetime.fromisoformat(event["startDate"].replace("Z", "+00:00"))
    if (start.tzinfo is None or start.astimezone(MSK).date().isoformat() != day
            or start.timestamp() != game["kickoff"]):
        return False
    opponent = _club(game["o"])
    expected = [SAL, opponent] if game["home"] else [opponent, SAL]
    if not opponent or opponent == SAL or [_club(event[s]["name"]) for s in ("homeTeam", "awayTeam")] != expected:
        return False
    return expected


def _roster(page, teams, index):
    # В HTML сначала хозяева, затем гости. Вторая колонка скрыта до переключения команды.
    if page.count('analytic-id="lineup"') != 1:
        return None
    widget, end, _ = page.split('analytic-id="lineup"', 1)[1].partition("</section>")
    if not end or "Составы еще не объявлены" in widget:
        return None
    parts = WRAPPER.split(widget)
    wrappers = WRAPPER.findall(widget)
    if len(parts) != 3 or 'data-testid="team-switcher-selected-home"' not in parts[0]:
        return None
    if [_club(s) for s in re.findall(r'alt="Логотип команды — ([^"]+)"', parts[0])] != teams:
        return None
    if "display:none" in wrappers[0] or "display:none" not in wrappers[1]:
        return None
    rows = ROW.split(parts[1 + index])[1:]
    if not 20 <= len(rows) <= 22:
        return None
    # Дублирующий список в данных страницы позволяет отличить неполный HTML от короткой заявки.
    # Скрипт сайта не исполняем.
    state = page.partition('"hockey-online-lineups":')[2]
    block = state.partition(("home", "away")[index] + ":{players:[")[2].partition("]")[0]
    declared = re.findall(r'jerseyNumber:("[0-9]+"|[a-zA-Z_$][a-zA-Z0-9_$]*),fieldPosition:', block)
    if len(declared) != len(rows):
        return None
    names, numbers, profiles, roles = [], set(), set(), Counter()
    for row, expected in zip(rows, declared):
        profile = re.search(r'class="player__avatar" href="(/(?:hockey/person/[a-z0-9-]+|tags/[0-9]+)/)"', row)
        name = re.search(r'alt="Хоккеист ([^"]+)"', row)
        number = re.search(r'class="player__number"[^>]*>\s*<span[^>]*>([1-9]\d?)</span>', row)
        position = re.search(r'class="player__position"[^>]*>(ВР|ЗЩ|НАП)</div>', row)
        if not profile or profile[1] in profiles or not name or not number or not position:
            return None
        if expected.startswith('"') and number[1] != expected.strip('"'):
            return None
        full = " ".join(html.unescape(name[1]).split())
        # В карточке сокращено имя. Полное подтверждено указанным профилем Sports.ru.
        if full == "М. Кузнецов" and profile[1] == "/hockey/person/maxim-kuznetsov/":
            full = "Максим Кузнецов"
        if not PERSON.fullmatch(full) or number[1] in numbers:
            return None
        names.append(full)
        numbers.add(number[1])
        profiles.add(profile[1])
        roles[position[1]] += 1
    if len({n.lower().replace("ё", "е") for n in names}) != len(names):
        return None
    if roles["ВР"] != 2 or roles["ЗЩ"] < 6 or roles["НАП"] < 12:
        return None
    return {"src": "sports", "roster": names}


def read(api, day, game):
    """Получить заявку или None. Не обходить весь сезон, если матч пока не опубликован."""
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            return None
        mid = _match_id(api.fetch(api.SR + "/hockey/club/salavat/calendar/"), day)
        if not mid:
            return None
        page = api.fetch(api.SR + "/hockey/match/" + mid + "/lineups/")
        teams = _check_event(page, day, game)
        return _roster(page, teams, int(not game["home"])) if teams else None
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
