"""Два периода и исход после 60 минут. Запуск python3 period.py path/to/index.html [period.json]."""
import collections
import json
import re
import sys
from pathlib import Path

club = 'Салават Юлаев'
source = Path(sys.argv[1]) if len(sys.argv)>1 else Path('index.html')
out = Path(sys.argv[2]) if len(sys.argv)>2 else Path('period.json')
html = source.read_text(encoding="utf-8")
def embedded(name):
    return json.loads(re.search('^const '+name+'=(.*);',html,re.MULTILINE)[1])

lg = embedded('LGM')
own = {g['d']:g for g in embedded('GAMES')}
rows = [dict(zip(lg['c'],row)) for row in lg['g']]
assert len(rows)==len({(r['d'],r['h'],r['a']) for r in rows})
watch = set()
all_views = []
club_games = []
for r in rows:
    d, x = r['d'],r['x']
    assert x in ('','ОТ','Б')
    assert all(type(r[k]) is int and r[k]>=0 for k in ('hs','as','hp1','ap1','hp2','ap2','hp3','ap3','hot','aot'))
    forty = [r[t+'p1']+r[t+'p2'] for t in 'ha']
    sixty = [v+r[t+'p3'] for t,v in zip('ha',forty)]
    final = [r['hs'],r['as']]
    assert (sixty[0]==sixty[1]) == bool(x)
    assert final[0]!=final[1]
    assert r['hot']+r['aot']==int(x=='ОТ')
    assert final==[v+r[t+'ot']+int(x=='Б' and final[j]>final[1-j]) for j,(t,v) in enumerate(zip('ha',sixty))]
    su = club in (r['h'],r['a'])
    if su:
        assert d not in watch
        watch.add(d)
        goals = lg['sg'][d]
        assert [g[0] for g in goals]==sorted(g[0] for g in goals)
        assert all(g[1] in (0,1) for g in goals)
        # 0 = home, 1 = away. Shootout winner is recorded in final score only.
        for threshold,score in [(2400,forty),(3600,sixty),(3901,[sixty[0]+r['hot'],sixty[1]+r['aot']])]:
            assert [sum(g[0]<threshold and g[1]==p for g in goals) for p in (0,1)]==score,(d,threshold,score)
        game=own[d]
        side = 0 if r['h']==club else 1
        assert (game['o'],game['h'],game['gf'],game['ga'],game['x'])==(r['ha'[1-side]],1-side,final[side],final[1-side],x)
    if abs(forty[0]-forty[1])!=1:continue
    for i, t in enumerate('ha'):
        if su and r[t]!=club:continue # exclude every game involving the club from benchmark
        def pov(a):
            return [a[i],a[1-i]]
        def delta(a):
            return a[i]-a[1-i]
        a = dict(date=d,team=r[t],opp=r['ha'[1-i]],home=i==0,venue='home' if i==0 else 'away',gap=delta(forty),
                 s40=pov(forty),s60=pov(sixty),final=pov(final),x=x,
                 res='W' if delta(sixty)>0 else 'L' if delta(sixty)<0 else 'OT',
                 winner=delta(final)>0)
        all_views.append(a)
        if su:
            a['goals']=[]
            score=[0,0]
            for sec,side,name,assist,mode in goals:
                score[side]+=1
                a['goals'].append(dict(sec=sec,time=f'{sec//60:02}:{sec%60:02}',ours=side==i,name=name,assist=assist,mode=mode,score=pov(score)))
            club_games.append(a)
assert watch == set(own)==set(lg['sg'])
def rollup(xs):
    n=len(xs)
    count=collections.Counter(a['res'] for a in xs)
    win60,ot,loss60 = count['W'],count['OT'],count['L']
    return dict(n=n,w=win60,ot=ot,l=loss60,wonFinal=sum(a['winner'] for a in xs),
                win60pct=round(win60*100/n,1) if n else None,
                noLoss60pct=round((win60+ot)*100/n,1) if n else None)
summary={}
for gap,key in [(1,'plus'),(-1,'minus')]:
    summary[key]={}
    for venue in ['all','home','away']:
        xs=[a for a in all_views if a['gap']==gap and venue in ('all',a['venue'])]
        summary[key][venue]={name:rollup([a for a in xs if (a['team']==club)==isSU]) for isSU,name in [(True,'su'),(False,'league')]}
result=dict(source=lg['src'],updated=lg['d'],start=min(r['d'] for r in rows),end=max(r['d'] for r in rows),
            leagueGames=len(rows),clubGames=len(own),summary=summary,games=sorted(club_games,key=lambda a:a['date'],reverse=True))
out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False))
