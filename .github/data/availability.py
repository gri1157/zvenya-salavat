"""Разовая сверка по проверенному срезу. По умолчанию только отчёт.

python3 .github/data/availability.py index.html [--apply]
Для следующей сверки соберите новый срез целиком. Сверьте контрольную сумму
старых INJ, GINJ и RET из отчёта до заполнения before_sha256. Не запускать
по расписанию, поездка и отсутствие в заявке не говорят о состоянии здоровья.
"""
import argparse
import hashlib
import json
from datetime import date
from pathlib import Path

from farm_moves import const, goalies, jdump

FIELDS = ('INJ', 'GINJ', 'RET')


def snapshot():
    return json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))


def fingerprint(values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def reconcile(html, data):
    raw = const(html, 'RAW')[0]
    keepers = goalies(html)
    trip, farm, left = data['trip']['players'], data['toros']['players'], data['left']
    names = trip + farm + list(left)
    if len(names) != len(set(names)) or set(names) != {p[1] for p in raw} | keepers:
        raise ValueError('Список не покрывает RAW и G ровно один раз')
    game = data['game']
    day = game['date']
    games = const(html, 'GAMES')[0]
    if max(g['d'] for g in games) != day or not any(
            g['d'] == day and g['o'] == game['opponent'] for g in games):
        raise ValueError('Срез не соответствует последнему матчу')
    seconds = game['seconds']
    if not set(seconds) <= set(trip) or any(type(t) is not int or t < 0 for t in seconds.values()):
        raise ValueError('Проверьте выезд и время на льду')
    row, = [r for r in const(html, 'AH')[0] if r[0] == day]
    if any(t is None for _, t, *_ in row[4]):
        raise ValueError('Нет подтверждённого времени всех полевых для сверки состава')
    played = {raw[i][1]: t for i, t, *_ in row[4] if t > 0}
    played.update({n: t for n, t, *_ in row[3] if t > 0})
    if played != {n: t for n, t in seconds.items() if t > 0}:
        raise ValueError('Игровое время КХЛ и AH расходится')

    inj, ginj, ret = [const(html, key)[0] for key in FIELDS]
    before = fingerprint([inj, ginj, ret])
    # Заявка с нулём минут и выезд сами по себе не отменяют травму.
    returned = set(played) | set(data['removed_from_injuries']['players'])
    uncertain = data['questionable']
    if not returned <= set(trip) or not set(uncertain) <= returned - set(played):
        raise ValueError('Проверьте сведения о возвращении и пропусках')
    for name in names:
        status = ginj if name in keepers else inj
        if name in uncertain:
            status[name] = ['под вопросом', uncertain[name]['note']]
        elif name in returned:
            status.pop(name, None)
        elif name in farm:
            when = date.fromisoformat(data['toros']['date']).strftime('%d.%m.%Y')
            status[name] = ['в Торосе', f'в составе «Тороса» по данным ВХЛ на {when}']
        elif name in left:
            when = date.fromisoformat(left[name]['date']).strftime('%d.%m.%Y')
            status[name] = ['не в команде', f'контракт расторгнут по соглашению сторон (ХК «Салават Юлаев», {when})']
        else:
            continue
        ret.pop(name, None)

    reviewed = date.fromisoformat(data['as_of']).isoformat()
    if 'const ROSTER_AS_OF=' in html:
        stamp, start, end = const(html, 'ROSTER_AS_OF')
        if stamp > reviewed:
            raise ValueError('Есть более свежая сверка')
        html = html[:start] + jdump(reviewed) + html[end:]
    else:
        html = html.replace('const INJ=', 'const ROSTER_AS_OF=' + jdump(reviewed) + ';\nconst INJ=', 1)
    if before == fingerprint([inj, ginj, ret]):
        return html
    if before != data['before_sha256']:
        raise ValueError('Статусы изменились после сверки. Требуются свежие источники')
    for key, value in zip(FIELDS, [inj, ginj, ret]):
        _, start, end = const(html, key)
        html = html[:start] + jdump(value) + html[end:]
    return html


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('page', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    page = args.page.read_text(encoding='utf-8')
    print('До сверки', fingerprint([const(page, key)[0] for key in FIELDS]))
    result = reconcile(page, snapshot())
    for field in FIELDS:
        old, new = [const(h, field)[0] for h in (page, result)]
        for n in sorted(old.keys() | new.keys()):
            if old.get(n) != new.get(n):
                print(field, n, '→', new.get(n, ['отметка снята'])[0])
    if args.apply and result != page:
        args.page.write_text(result, encoding='utf-8')
