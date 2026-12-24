"""Сверка сезона «Салавата» с КХЛ. Только чтение, без персональных данных Telegram."""
import json
import re
from pathlib import Path
import sys
from collections import Counter
import league_leaders as league


def key(name):
    return league.norm(name).replace('маджио', 'маджо')


def audit(html, club, roster):
    read = lambda k: league.read_const(html, k)
    raw, extra, games, log = (read(k) for k in ('RAW', 'SE', 'GAMES', 'AH'))
    errors = []
    count = 0

    def check(name, values, expected):
        nonlocal count
        for k, value in values.items():
            count += 1
            if expected.get(k) != value:
                errors.append(f"{name} · {k} · приложение {value}, КХЛ {expected.get(k)}")

    if club['khl_id'] != 38 or club['name'] != league.SALAVAT:
        raise ValueError('Другой клуб')
    outcomes = Counter((g['r'], g['x']) for g in games)
    totals = dict(gp=len(games), gf=sum(g['gf'] for g in games), ga=sum(g['ga'] for g in games))
    for k, result, stage in [('w','W',''), ('otw','W','ОТ'), ('sow','W','Б'),
                             ('l','L',''), ('otl','L','ОТ'), ('sol','L','Б')]:
        totals[k] = outcomes[result, stage]
    totals['pts'] = 2 * (totals['w'] + totals['otw'] + totals['sow']) + totals['otl'] + totals['sol']
    check(club['name'], totals, {k: int(club[k]) for k in totals})
    current = {key(league.full_name(p)): p for p in roster if p['gp']}
    if len(current) != len([p for p in roster if p['gp']]):
        raise ValueError('Неоднозначные имена КХЛ')
    for i, (number, name, pos, gp, goals, assists, pm, pim, avg) in enumerate(raw):
        if not gp:
            continue
        t = current.pop(key(name), None)
        if not t:
            errors.append(name + ' · нет данных КХЛ')
            continue
        shots = extra[name]
        minutes, secs = map(int, avg.split(':'))
        check(name, dict(gp=gp, g=goals, a=assists, pts=goals+assists, pm=pm, pim=pim,
                         sog=shots[1], fow=shots[5], toi_avg=minutes*60+secs), t)
        rows = [r for day in log for r in day[4] or [] if r[0] == i]
        check(name + ' · матчи', dict(gp=len(rows), sog=sum(r[3] for r in rows),
              pm=sum(r[2] for r in rows), toi_avg=(sum(r[1] for r in rows)//gp
                  if all(r[1] is not None for r in rows) else 'время опубликовано не полностью'),
              g=sum(1 for g in games for e in g['g'] if e[0] and i == e[2]),
              a=sum(1 for g in games for e in g['g'] if e[0] and i in e[3:5])), t)
    # В сводке КХЛ статистика после перехода суммируется по клубам.
    keepers = html.split('const G=[', 1)[1].split('\n];', 1)[0]
    decode = json.JSONDecoder().raw_decode
    for name, body in re.findall(r'name:"([^"]+)",s:\{"26":(\[.*?\]\])', keepers):
        lines = decode(body)[0]
        t = current.pop(key(name), None)
        if not t:
            errors.append(name + ' · нет данных КХЛ')
            continue
        values = {k: sum(r[j] for r in lines) for j, k in enumerate(('gp','w','ga','sog','sv','so'), 1)}
        check(name, values, t)
        home = next(r for r in lines if r[0] == league.SALAVAT)
        rows = [r for day in log for r in day[3] if r[0] == name and r[1] > 0]
        check(name + ' · за клуб', dict(gp=len(rows), sog=sum(r[2] for r in rows), sv=sum(r[3] for r in rows)),
              dict(gp=home[1], sog=home[4], sv=home[5]))
        if len(lines) == 1:
            check(name, {'toi': sum(r[1] for r in rows)}, t)
    errors.extend(q['name'] + ' · игрок отсутствует в приложении' for q in current.values())
    return count, errors


def live(html):
    club = next(r['team'] for r in league.mobile('teams.json') if r['team']['khl_id'] == 38)
    count, errors = audit(html, club, league.club_leaders(club))
    print(f'КХЛ · {count} проверок, расхождения · {len(errors)}')
    for error in errors:
        print(error)
    return errors


if __name__ == '__main__':
    sys.exit(bool(live(Path(sys.argv[1]).read_text())))
