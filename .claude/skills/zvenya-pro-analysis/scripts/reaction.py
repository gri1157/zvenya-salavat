"""Reproduce the two-minute report from a local application snapshot, offline."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

TEAM = 'Салават Юлаев'
LIMIT = 3600
WINDOW = 120
KINDS = ('answer', 'again', 'empty', 'partial')


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def extract(html, var):
    m = re.search(r'^const ' + var + r'\s*=\s*(.+?);\s*$', html, re.M)
    check(m, 'Нет ' + var)
    return json.loads(m.group(1))


def clock(t):
    return f'{t//60:02d}:{t%60:02d}'


def score(a, b):
    return f'{a}:{b}'


def classify(sec, following):
    # Cross periods as the clock runs, never count overtime or shootout.
    available = min(WINDOW, LIMIT-sec)
    if following and sec < following['sec'] <= sec + available:
        return 'answer' if following['ours'] else 'again', following, following['sec']-sec, available
    return ('empty' if available == WINDOW else 'partial'), None, None, available


def counts(rows):
    c = Counter(x['kind'] for x in rows)
    return {'total': len(rows), **{k: c[k] for k in KINDS}}


def report(html):
    lg = extract(html, 'LGM')
    lts = extract(html, 'LTS')
    stats = lts['t'][TEAM]
    games = extract(html, 'GAMES')
    by_date = {g['d']: g for g in games}
    protocols = [dict(zip(lg['c'], row)) for row in lg['g'] if TEAM in row[1:3]]
    check(lg['d'] == lts['d'], 'Разные даты снимков')
    check(len(games) == len(by_date) == len(protocols) == stats['gp'], 'Число матчей не совпало')
    check({r['d'] for r in protocols} == set(by_date), 'Даты матчей не совпали')
    all_cases, events = [], []
    for r in protocols:
        date = r['d']
        g = by_date[date]
        home = r['h'] == TEAM
        opp = r['a'] if home else r['h']
        gf, ga = (r['hs'], r['as']) if home else (r['as'], r['hs'])
        check((opp, home, gf, ga, r['x']) == (g['o'], bool(g['h']), g['gf'], g['ga'], g['x']), date + ' — матч или итог')
        stream = lg['sg'].get(date)
        check(stream is not None, date + ' — нет времён голов')
        a = b = 0
        timed = []
        prev = -1
        for sec, side, scorer, assists, strength in stream:
            check(side in (0,1) and isinstance(sec,int) and prev < sec, date + ' — порядок событий')
            prev = sec
            ours = (side == 0) == home
            before = score(a,b)
            a += int(ours)
            b += int(not ours)
            timed.append(dict(sec=sec, time=clock(sec), period=max(1,(sec+1199)//1200),
                              ours=ours, player=scorer, assists=assists, type=strength,
                              before=before, score=score(a,b)))
        check([e['ours'] for e in timed] == [bool(x[0]) for x in g['g']], date + ' — порядок команд')
        for p in (1,2,3,4):
            suffix = 'p'+str(p) if p < 4 else 'ot'
            for prefix in ('h','a'):
                side_ours = home == (prefix == 'h')
                n = sum(e['period'] == p and e['ours'] == side_ours for e in timed)
                check(n == r[prefix+suffix], date + ' — расхождение в периоде ' + str(p))
        check((a+(r['x']=='Б' and gf>ga), b+(r['x']=='Б' and gf<ga)) == (gf,ga), date+' — итог с учётом буллитов')
        events.extend(timed)
        goals = [e for e in timed if e['sec'] <= LIMIT]
        game = dict(date=date, opp=opp, home=home, final=score(gf,ga), x=r['x'],
                    score60=goals[-1]['score'] if goals else '0:0', allGoals=goals)
        for i, goal in enumerate(goals):
            if goal['ours']:
                continue
            following = goals[i+1] if i+1 < len(goals) else None
            kind, nxt, delta, available = classify(goal['sec'], following)
            all_cases.append(dict(id=f'{date}-{i+1:02d}', **game, kind=kind, goal=goal,
                                  next=nxt, delta=delta, available=available))
    all_cases.sort(key=lambda e:(e['date'],e['goal']['sec']),reverse=True)
    by_period = [[sum(e['period'] == p and e['ours'] == side for e in events) for side in (True,False)] for p in (1,2,3,4)]
    check(by_period == stats['p'], 'Сверка с шайбами по периодам')
    check(len(all_cases) + by_period[3][1] + stats['sol'] == stats['ga'], 'Сверка с общей статистикой команды')
    check(len({x['id'] for x in all_cases}) == len(all_cases), 'Повторяющийся ID')
    summary = {**counts(all_cases), 'games':len(games), 'start':min(by_date), 'end':max(by_date),
               'gamesWithConceded':len({e['date'] for e in all_cases}),
               'concededOT':by_period[3][1], 'lostShootouts':stats['sol'], 'totalGA':stats['ga'],
               'home':counts([e for e in all_cases if e['home']]),'away':counts([e for e in all_cases if not e['home']]),
               'byPeriod':{str(p):counts([e for e in all_cases if e['goal']['period']==p]) for p in (1,2,3)}}
    return {'asOf':lg['d'], 'source':lg['src'], 'summary':summary, 'episodes':all_cases}


def tests():
    for start, offset, ours, expected in (
        (1085, 120, True, 'answer'), (1085, 121, True, 'empty'),
        (3480,120,False,'again'), (3481,120,False,'partial'),
        (3550,49,True,'answer'), (3500,100,False,'again'),
        (3500,101,True,'partial'), (3500,None,True,'partial'),
        (3480,None,True,'empty'), (3600,None,False,'partial')):
        event = {'sec':start+offset, 'ours':ours} if offset is not None else None
        check(classify(start,event)[0]==expected, 'Проверьте границы интервала')


if __name__ == '__main__':
    tests()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('index', nargs='?', type=Path, default=Path('index.html'))
    parser.add_argument('out', nargs='?', type=Path, default=Path('reaction.json'))
    args = parser.parse_args()
    data = report(args.index.read_text(encoding='utf-8'))
    args.out.write_text(json.dumps(data, ensure_ascii=False, separators=(',',':'))+'\n',encoding='utf-8')
    print(json.dumps(data['summary'], ensure_ascii=False,indent=2))
