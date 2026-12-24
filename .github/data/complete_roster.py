"""Восстановить пропуски последнего состава MyScore только при точном совпадении прежней записи."""
import json
import subprocess
import sys
from pathlib import Path

import add_game as game
import myscore_to_khl as reserve


def field(html, name):
    return game.const(html, name)[0]


def complete(current, before, ms, official, day):
    # Дважды собираем одну игру в памяти от одной исходной версии. Если после
    # резерва статистику уже правили, сохраняем её и оставляем на сверку.
    previous = game.build(before, reserve.convert(before, ms, day), day, day)[0]
    names = ('GAMES', 'AH', 'RAW', 'SE', 'TOI_BAD')
    if any(field(current, k) != field(previous, k) for k in names):
        return current
    full = game.build(before, official, day, day)[0]
    old, new = [field(page, 'GAMES')[-1] for page in (current, full)]
    roster = set(new['dr'])
    if (len(roster) != len(new['dr']) or not set(old['dr']) < roster
            or dict(old, dr=new['dr']) != new or new['d'] != day):
        return current
    a, b = [field(page, 'AH')[-1] for page in (current, full)]
    if a[:4] != b[:4] or sum(row[3] for row in b[4]) != b[1]:
        return current
    # Не меняем результат, голы, вратарей, очки или данные других матчей.
    for k in names:
        _, start, end = game.const(current, k)
        _, left, right = game.const(full, k)
        current = current[:start] + full[left:right] + current[end:]
    return current


def main(page, data):
    current = page.read_text(encoding='utf-8')
    last = field(current, 'GAMES')[-1]
    day = last['d']
    if len(last['dr']) >= 20 or not reserve.due(current, day):
        return
    load = lambda name: json.loads(Path(__file__).with_name(name).read_text(encoding='utf-8'))
    ms = load('myscore.json').get(day)
    archive = [m for m in load('league-games.json')['g'].values() if m['d'] == day and
               [m['h'], m['a']] == ([game.US, last['o']] if last['h'] else [last['o'], game.US])]
    if not ms or len(archive) != 1:
        return
    found = [r for r in json.loads(data.read_text(encoding='utf-8'))['C']
             if r.get('id') == archive[0]['id'] and len(r.get('P', [])) == 20]
    if len(found) != 1 or found[0].get('official', {}).get('id') != archive[0]['id']:
        return
    try:
        def git(*args):
            return subprocess.check_output(['git', *args], encoding='utf-8', stderr=subprocess.DEVNULL)
        revision = git('log', '-1', '--format=%H', '-G', '^const GAMES=', '--', 'index.html').strip()
        if not revision:
            return
        before = git('show', revision + '^:index.html')
        result = complete(current, before, ms, found[0]['official'], day)
    except (game.Bad, ValueError, KeyError, TypeError, IndexError, subprocess.CalledProcessError):
        print('::warning::Восстановление состава не подтверждено, сохранена текущая запись', day)
        return
    if result != current:
        page.write_text(result, encoding='utf-8')
        print('КХЛ подтвердила дополнение состава', day, len(last['dr']), '→', len(field(result, 'GAMES')[-1]['dr']))


if __name__ == '__main__':
    main(Path(sys.argv[1]), Path(sys.argv[2]))
