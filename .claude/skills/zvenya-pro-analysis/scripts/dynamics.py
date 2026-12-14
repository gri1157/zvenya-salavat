"""Извлечение протоколов КХЛ из приложения. Запуск python3 dynamics.py index.html data.json."""
import argparse
import collections
import datetime
import json
import re
from pathlib import Path

SU = 'Салават Юлаев'

def check(ok, *msg):
    if not ok:
        raise ValueError(msg)

def load(html, name):
    match = re.search(r'^const '+name+r'=(.*);', html, re.MULTILINE)
    check(match, 'Missing block', name)
    return json.loads(match[1])

def extract(html):
    lg, ts, games, kg = [load(html,k) for k in ('LGM','LTS','GAMES','KG')]
    check(lg['d']==ts['d'], 'Inconsistent snapshot dates')
    ts=ts['t']
    ah={g[0]:g for g in load(html,'AH')}
    own={a['d']:a for a in games}
    check(len(own)==len(games) and set(own)==set(lg['sg']), 'Incomplete game coverage')
    allteams=collections.defaultdict(list)
    result={'asof':lg['d'],'start':min(r[0] for r in lg['g']),'end':max(r[0] for r in lg['g']),'games':[],'league':[]}
    seen=set()
    for row in lg['g']:
        check(len(row)==len(lg['c']), 'Missing field', row[:3])
        r=dict(zip(lg['c'],row))
        date,x=r['d'],r['x']
        datetime.date.fromisoformat(date)
        check(date<=lg['d'] and x in ('','ОТ','Б') and r['h']!=r['a'],'Bad game',row[:6])
        check(all(type(r[k]) is int and r[k]>=0 for k in ('hs','as','hp1','ap1','hp2','ap2','hp3','ap3','hot','aot')), 'Bad score',row[:6])
        for home,t,o in ((True,'h','a'),(False,'a','h')):
            club,opp = r[t],r[o]
            check((date,club) not in seen,'Duplicate',date,club)
            seen.add((date,club))
            final=[r[t+'s'],r[o+'s']]
            p=[[r[t+k],r[o+k]] for k in ('p1','p2','p3','ot')]
            beforeOT=[sum(side) for side in zip(*p[:3])]
            check((beforeOT[0]==beforeOT[1])==bool(x) and sum(p[3])==int(x=='ОТ'), 'Bad extra time',date,club)
            check(final[0]!=final[1] and final==[beforeOT[i]+p[3][i]+int(x=='Б' and final[i]>final[1-i]) for i in [0,1]], 'Bad final',date,club)
            check(r['fg'] in (0,1,2) and bool(r['fg'])==bool(sum(map(sum,p))), 'Missing first goal',date,club)
            first=None if not r['fg'] else r['fg']==(1 if home else 2)
            if first is not None:
                check(next(pr for pr in p if sum(pr))[0 if first else 1]>0,'Bad first goal',date,club)
            shots=[r[t+'sh'],r[o+'sh']]
            check(all(type(q) is int and q>0 and q>=sum(m[j] for m in p) for j,q in enumerate(shots)), 'Bad shots',date,club)
            game=dict(id=date,opp=opp,home=home,final=final,x=x,p=p,first=first,shots=shots)
            allteams[club].append(game)
            if SU not in (club,opp):
                result['league'].append(dict(game,club=club))
            elif club==SU:
                g=own[date]
                check((opp,home,final,x)==(g['o'],bool(g['h']),[g['gf'],g['ga']],g['x']), 'GAMES mismatch',date)
                by_period=[[0,0] for _ in range(4)]
                score=[0,0]
                goals=[]
                for sec,side,name,assist,mode in lg['sg'][date]:
                    check(isinstance(sec,int) and 0<sec<=3900 and (not goals or sec>goals[-1]['s']), 'Time mismatch',date,sec)
                    check(side in (0,1) and name and isinstance(assist,list) and len(assist)<=2 and mode,'Incomplete goal',date,sec)
                    us=side==(0 if home else 1)
                    per=(sec-1)//1200+1
                    by_period[per-1][0 if us else 1]+=1
                    score[0 if us else 1]+=1
                    goals.append(dict(s=sec,per=per,us=us,name=name,assist=assist,type=mode,score=score.copy()))
                check(by_period==p,'Timeline mismatch',date,p,by_period)
                check((goals[0]['us'] if goals else None)==first,'First goal mismatch',date)
                # Full team counts include shots scored into an empty net. Goalie accounts do not.
                check(shots[0]==ah[date][1] and shots[1] in (ah[date][2],ah[date][2]+r[o+'en']),'Shots mismatch',date)
                if date in kg:
                    check([(g['s'],int(g['us'])) for g in goals]==[(e[0],e[1]) for e in kg[date]], 'KG mismatch',date)
                result['games'].append(dict(game,goals=goals))
    check(set(ts)==set(allteams) and len(result['games'])==len(own), 'Bad coverage')
    for team,matches in allteams.items():
        stats=ts[team]
        shot_sum=sum(g['shots'][0] for g in matches)
        if shot_sum!=stats['sf']:
            print('Shot totals differ. Using game protocols',team,shot_sum,'season total',stats['sf'])
        check(len(matches)==stats['gp'], 'Mismatch games',team)
        check([sum(g['final'][j] for g in matches) for j in (0,1)]==[stats['gf'],stats['ga']], 'Mismatch scores',team)
        check([[sum(g['p'][i][j] for g in matches) for j in (0,1)] for i in range(4)]==stats['p'], 'Mismatch periods',team)
    result['games'].sort(key=lambda g:g['id'], reverse=True)
    result['league'].sort(key=lambda g:g['id'], reverse=True)
    check(len(result['league'])==2*(len(lg['g'])-len(own)), 'Mismatch benchmark size')
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    data=extract(args.input.read_text(encoding='utf-8'))
    args.output.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
    goals=[g for m in data['games'] for g in m['goals']]
    print('Dates',data['start'],data['end'],'snapshot',data['asof'])
    print('Salavat games',len(data['games']),'other games',len(data['league'])//2,'goals',len(goals))
    print('Regulation goals for and against',[sum(g['per']<4 and g['us']==us for g in goals) for us in (True,False)])
    print('OT goals for and against',[sum(g['per']==4 and g['us']==us for g in goals) for us in (True,False)])
    print('Five-minute boundaries',[(m['id'],g['s']) for m in data['games'] for g in m['goals'] if g['s']%300==0])
    print('Goals 120s apart',[(m['id'],a['s'],b['s']) for m in data['games'] for a,b in zip(m['goals'],m['goals'][1:]) if b['s']-a['s']==120])

if __name__=='__main__':
    main()
