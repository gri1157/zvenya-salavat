"""Independent direct enumeration. Usage: python3 -B verify-dynamics.py index.html ref.json."""
import collections
import itertools
import json
from pathlib import Path
import re
import sys

INDEX = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('index.html')
DEST = Path(sys.argv[2]) if len(sys.argv)>2 else Path('ref.json')
SOURCE = INDEX.read_text(encoding='utf-8')
CLUB = 'Салават Юлаев'
LIMIT = 60 * 60
LENS = (30,60,120,180,300)


def parse(key):
    position = re.search(r'^const ' + key + r'\s*=\s*', SOURCE, re.M).end()
    return json.JSONDecoder().raw_decode(SOURCE,position)[0]


def validate(test, msg):
    if not test:
        raise ValueError(msg)


def outcome(seconds, own_side, until, trace):
    # Re-scan all events for each window instead of relying on the next array element.
    candidates = [(s,team) for s,team,*_ in trace
                  if seconds < s <= min(until,LIMIT)]
    if not candidates:
        return 2 if until <= LIMIT else 3
    return int(min(candidates)[1] != own_side)


def check_bounds():
    for w in LENS:
        t = LIMIT - w
        validate(outcome(t,0,LIMIT,[(LIMIT,0)])==0, 'Inclusive 60:00')
        validate(outcome(t,1,LIMIT,[(LIMIT,0)])==1, 'Away game')
        validate(outcome(t,1,LIMIT,[(LIMIT+1,0)])==2, 'Full scoreless')
        validate(outcome(t+1,1,LIMIT+1,[(LIMIT+1,0)])==3, 'Short scoreless')
        validate(outcome(t+1,0,LIMIT+1,[(LIMIT,0)])==0, 'Late goal before regulation ends')
        validate(outcome(1190,1,1190+w,[(1190,1),(1202,0),(1204,1)])==1,'First goal only')
        validate(outcome(2380,1,2380+w,[(2380+w+1,1)])==2,'One second too late')


def game_rows():
    league = parse('LGM')
    games = parse('GAMES')
    totals = parse('LTS')
    table = totals['t'][CLUB]
    mapping = {g['d']:g for g in games}
    matches = [dict(zip(league['c'],r)) for r in league['g'] if CLUB in r[1:3]]
    validate(len(games)==len(mapping)==len(matches)==table['gp'], 'Number of games')
    validate(set(mapping)=={r['d'] for r in matches}==set(league['sg']), 'Game dates')
    validate(league['d']==totals['d'], 'Snapshot mismatch')
    print(league['d'], len(games), 'games', min(mapping), 'to', max(mapping))
    period_goals = [[0,0] for _ in range(4)]
    index = []
    for row in matches:
        date=row['d']
        is_home=row['h']==CLUB
        site='home' if is_home else 'away'
        own_side=0 if is_home else 1
        g=mapping[date]
        trace=league['sg'][date]
        timestamps=[s for s,*_ in trace]
        validate(all(0<s<=3900 for s in timestamps), 'Invalid clock '+date)
        validate(timestamps==sorted(set(timestamps)), 'Order or collision '+date)
        validate(all(t[1] in (0,1) and t[2] for t in trace), 'Wrong team or missing name '+date)
        validate(all(s not in (1200,2400) for s in timestamps), 'Ambiguous boundary '+date)
        validate(g['o']==row['a' if is_home else 'h'] and g['h']==is_home and row['x']==g['x'], date)
        validate(len(trace)==len(g['g']), 'Missing event '+date)
        for side in (0,1):
            team='a' if side else 'h'
            theirs=side!=own_side
            count=sum(x[1]==side for x in trace)
            so=int(row['x']=='Б' and row[team+'s']>row['hs' if side else 'as'])
            validate(count+so==row[team+'s']==g['ga' if theirs else 'gf'],date+' score')
            for n in range(4):
                num=sum(x[1]==side and n*1200<x[0]<=(n+1)*1200 for x in trace)
                validate(num==row[team+('p'+str(n+1) if n<3 else 'ot')],date+' period')
                period_goals[n][int(theirs)]+=num
        for seq,event in zip(g['g'],trace):
            sec,side,scorer=event[:3]
            period=(sec-1)//1200+1
            ours=side==own_side
            validate(ours==bool(seq[0]) and period==seq[-1],date+' chronological sequence')
            if sec<=LIMIT:
                index.append((date,period,site,ours,sec,own_side,trace,scorer))
    validate(period_goals==table['p'], 'LTS period totals')
    validate(sum(x[0] for x in period_goals)+table['sow']==table['gf'],'LTS season GF')
    validate(sum(x[1] for x in period_goals)+table['sol']==table['ga'],'LTS season GA')
    print('periods',period_goals,'shootouts',table['sow'],table['sol'])
    return index


def main():
    check_bounds()
    index=game_rows()
    ref=[]
    for p,h,us,w in itertools.product(range(4),('all','home','away'),(False,True),LENS):
        counts=[0,0,0,0]
        for date,period,site,ours,sec,own_side,trace,scorer in index:
            if (p and p!=period) or h not in ('all',site) or ours!=us:
                continue
            counts[outcome(sec,own_side,sec+w,trace)] += 1
        ref.append(dict(p=p,h=h,us=us,w=w,counts=counts))
        if (p==0 and h=='all') or (w==120 and (p==0 or h=='all')):
            print(p,h,us,w,counts)
    validate(len(ref)==120,'Combinations')
    DEST.write_text(json.dumps(ref,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for date,period,site,ours,sec,own_side,trace,scorer in index:
        if sec in (1200,2400,3600):
            print('Period boundary',date,sec)
        future=[t for t in trace if sec<t[0]<=LIMIT]
        if future and future[0][0]-sec in LENS:
            print('Exact boundary',date,scorer,sec,future[0][0]-sec)
        if future and future[0][0]<=sec+300 and (future[0][0]-1)//1200+1!=period:
            print('Period crossing',date,scorer,sec,future[0][0]-sec)
        if ours and outcome(sec,own_side,sec+120,trace)<2:
            print('After SU',date,scorer,sec, 'SU' if future[0][1]==own_side else 'rival', future[0][2],future[0][0]-sec)


if __name__=='__main__':
    main()
