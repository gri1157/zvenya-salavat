"""Проверка разметки одного непрерывного плана. Время от начала MP4, координаты в метрах."""
import math
import re


def _check(ok, message="Проверьте формат разметки"):
    if not ok:
        raise ValueError(message)


def _num(x, lo, hi):
    _check(type(x) in (int, float) and math.isfinite(x) and lo <= x <= hi,
           "Число за пределами допустимого диапазона")
    return x


def _point(p):
    _check(isinstance(p, list) and len(p) == 2)
    # На доске одна зона атаки. Ворота внизу, y отсчитывается поперёк льда.
    return [_num(p[0], 0, 30), _num(p[1], 0, 28)]


def validate(data, duration):
    """Пропускаем только известные поля, без URL, HTML и произвольных метаданных."""
    _check(isinstance(data, dict))
    duration = _num(duration, 1, 3600)
    start = _num(data.get("start"), 0, duration)
    fps = _num(data.get("fps"), 1, 120)
    frames, puck = data.get("frames"), data.get("puck")
    _check(isinstance(frames, list) and 2 <= len(frames) <= 7200
           and isinstance(puck, list) and len(puck) == len(frames),
           "Число кадров и отметок шайбы должно совпадать")
    end = start + len(frames) / fps
    _check(end <= duration + .03, "Разметка выходит за границы видео")
    teams, tracks = {}, []
    for frame in frames:
        _check(isinstance(frame, list) and len(frame) <= 16)
        seen, players = set(), []
        for player in frame:
            _check(isinstance(player, list) and len(player) == 4)
            i, side = player[:2]
            _check(type(i) is int and 0 < i <= 9999 and i not in seen,
                   "Повторяющийся или неверный ID игрока")
            _check(side in ("g", "y") and teams.setdefault(i, side) == side,
                   "Игрок сменил команду в пределах одного плана")
            seen.add(i)
            players.append([i, side] + _point(player[2:]))
        tracks.append(players)
    _check(teams, "В разметке нет игроков")
    numbers, phases = data.get("numbers", {}), data.get("phases", [])
    _check(isinstance(numbers, dict) and isinstance(phases, list) and len(phases) <= 12)
    for key, number in numbers.items():
        _check(isinstance(key, str) and re.fullmatch(r"[1-9][0-9]{0,3}", key)
               and int(key) in teams and isinstance(number, str)
               and re.fullmatch(r"[0-9]{1,2}\??", number), "Неизвестный трек или неверный номер")
    marks = []
    for phase in phases:
        _check(isinstance(phase, dict))
        t = _num(phase.get("t"), start, end)
        label = phase.get("label")
        _check(t < end and (not marks or t > marks[-1]["t"]) and isinstance(label, str)
               and 1 <= len(label.strip()) <= 48 and label.isprintable()
               and not re.search(r"[<>&]", label), "Проверьте время и подписи фаз")
        marks.append(dict(t=t, label=label.strip()))
    return dict(start=start, fps=fps, frames=tracks, numbers=numbers, phases=marks,
                puck=[_point(p) if p is not None else None for p in puck])
