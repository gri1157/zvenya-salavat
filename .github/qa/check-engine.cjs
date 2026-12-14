// node .github/qa/check-engine.cjs index.html
// Независимый пересчёт из протоколов, без доступа к сети, Telegram и DOM.
'use strict';
const fs=require('node:fs'),assert=require('node:assert/strict');
const html=fs.readFileSync(process.argv[2]||'index.html','utf8');
const read=k=>JSON.parse(html.match(new RegExp('^const '+k+'=(.*);','m'))[1]);
const [lg,fixtures,table]=['LGM','GAMES','LTS'].map(read);
const code=(process.argv[3]?fs.readFileSync(process.argv[3],'utf8'):html)
 .match(/\/\* dynamics-engine:start \*\/([\s\S]*?)\/\* dynamics-engine:end \*\//);
assert(code,'Не найден расчёт динамики матча');
const load=new Function('LGM','GAMES','LTS',code[1]+'\nreturn {DB,pool,total,bins,episodes,situation,unbroken,slot};');
const {DB,pool,total,bins,episodes,situation,unbroken,slot}=load(lg,fixtures,table);
const su='Салават Юлаев',rows=lg.g.map(row=>Object.fromEntries(lg.c.map((k,i)=>[k,row[i]])));
const own=rows.filter(r=>r.a===su||r.h===su);
const other=rows.filter(r=>r.a!==su&&r.h!==su);
assert(DB.games.length&&DB.league.length,'Пустая выборка');
assert.equal(new Set(DB.games.map(g=>g.id)).size,DB.games.length);
assert.equal(DB.league.length,2*(other.length-DB.skippedLeague));
assert.equal(DB.start,DB.games[DB.games.length-1].id);
assert.equal(DB.end,DB.games[0].id);
const accepted=new Set(DB.games.map(g=>g.id));
for(const g of DB.games){
 const m=fixtures.find(x=>x.d===g.id);
 assert.deepEqual([g.home,g.opp,g.x,...g.final],[!!m.h,m.o,m.x,m.gf,m.ga]);
 const tally=[0,0];
 const trace=lg.sg[g.id].map(([s,side,name,assist,type],i)=>{
  const us=side===1-m.h;assert.equal(Number(us),m.g[i][0]);
  tally[us?0:1]++;
  return {s,us,name,assist,type,score:[...tally],per:m.g[i][5]};
 });
 assert.deepEqual(g.goals,trace);
}
if(!DB.missing&&DB.games.length===table.t[su].gp){
 for(let p=1;p<=4;p++)assert.deepEqual(total(DB.games,p).a,table.t[su].p[p-1]);
}
const selected=(where,home)=>where==='all'||where===(home?'home':'away');
let windows=0;
for(const h of ['all','home','away']){
 const matches=own.filter(r=>selected(h,r.h===su)&&accepted.has(r.d));
 for(let p=0;p<=4;p++){
  const group=pool(p,h);
  assert.equal(group.length,matches.filter(r=>p!==4||r.x).length);
  const t=total(group,p),b=bins(group,p);
  assert.deepEqual(t.a,['a','b'].map(k=>b.reduce((n,x)=>n+x[k],0)));
  assert.equal(t.w+t.l+t.d,t.n);
  for(const league of [false,true])for(const c of (p===2||p===3?[0,1,2]:[0,1])){
   const s=situation(pool(p,h,league),p,c);
   assert.equal(s.n,s.wins.length+s.loss.length+s.ties.length);
   if(league&&DB.skippedLeague)continue;
   let size=0,good=0;
   for(const r of league?other:matches){
    for(const side of ['h','a']){
     if((!league&&r[side]!==su)||!selected(h,side==='h'))continue;
     const sign=side==='h'?1:-1;
     const after=i=>sign*((r.hp1-r.ap1)+(i>1?r.hp2-r.ap2:0)+(i>2?r.hp3-r.ap3:0));
     if(p===4){if(r.x!==(c?'Б':'ОТ'))continue}
     else if(p>=2){if(after(p-1)!==[1,-1,0][c])continue}
     else {
      const firstForSide=r.fg===(side==='h'?1:2);
      if(!r.fg||firstForSide!==(c===0)||(p===1&&!r.hp1&&!r.ap1))continue;
     }
     const margin=p===0||p===4?sign*(r.hs-r.as):after(p);
     size++;if(margin>0||(!margin&&c===1))good++;
    }
   }
   assert.deepEqual([s.n,s.good.length],[size,good],JSON.stringify({p,h,c,league}));
   if(!league&&c<2&&p!==4)for(const g of s.list){
    const trace=lg.sg[g.id],from=p>=2?(p-1)*1200:0,until=p?p*1200:3900;
    let margin=0,tied=false;
    for(const [sec,team] of trace){
     margin+=team===Number(!g.home)?1:-1;
     if(sec>from&&sec<=until&&margin===0)tied=true;
    }
    assert.equal(unbroken(g,p,c),c?tied:!tied);
   }
  }
  if(p===4){assert.equal(episodes(group,p,false,120).length,0);continue}
  for(const us of [false,true])for(const w of [30,60,120,180,300]){
   const expected=[];
   for(const r of matches){
    const seq=lg.sg[r.d],ours=Number(r.a===su);
    for(const [sec,team] of seq){
     if(sec>3600||(p&&(sec<=(p-1)*1200||sec>p*1200))||(team===ours)!==us)continue;
     const next=seq.find(([s])=>s>sec&&s<=3600&&s-sec<=w);
     const kind=next?Number(next[1]!==ours):sec+w<=3600?2:3;
     expected.push([r.d,sec,kind,next?next[0]-sec:null]);
    }
   }
   const actual=episodes(group,p,us,w).map(e=>[e.g.id,e.q.s,e.kind,e.delta]);
   assert.deepEqual(actual.sort(),expected.sort(),JSON.stringify({p,h,us,w}));windows++;
  }
 }
}
assert.equal(windows,120);
for(const [sec,bin] of [[1,0],[300,0],[301,1],[1200,3],[1201,4],[3600,11],[3601,12],[3900,12]])assert.equal(slot({s:sec}),bin);
for(const w of [30,60,120,180,300]){
 const reaction=(s,next)=>episodes([{goals:[{s,us:true,per:Math.ceil(s/1200)},{s:next,us:false,per:Math.ceil(next/1200)}]}],0,true,w)[0].kind;
 assert.equal(reaction(1199,1199+w),1);
 assert.equal(reaction(2399,2400+w),2);
 assert.equal(reaction(3600-w,3600),1);
 assert.equal(reaction(3601-w,3601),3);
}
// Вся игра исключается при отсутствии автора, пропуске гола или противоречии записей.
const id=DB.games.find(g=>g.goals.length).id;
for(const corrupt of [
 (l)=>{delete l.sg[id]},
 (l)=>l.sg[id].pop(),
 (l)=>{l.sg[id][0][2]='<span>'},
 (l)=>{l.sg[id][0][1]=2},
 (l)=>{l.sg[id][0][0]=0},
 (l)=>l.g.push(l.g.find(r=>r[0]===id&&r.includes(su))),
 (_,m)=>m.splice(m.findIndex(x=>x.d===id),1),
 (_,m)=>m.find(x=>x.d===id).ga++,
]){
 const [l,m]=structuredClone([lg,fixtures]);corrupt(l,m);
 const filtered=load(l,m,table).DB;
 assert.equal(filtered.games.length,DB.games.length-1);assert(!filtered.games.some(g=>g.id===id));
 assert.equal(filtered.league.length,DB.league.length);
 assert.equal(filtered.missing,DB.missing+1);
}
assert.equal(load(undefined,undefined,undefined).DB.games.length,0);
console.log('Динамика матча',JSON.stringify({games:DB.games.length,league:DB.league.length/2,goals:DB.games.reduce((a,g)=>a+g.goals.length,0),missing:DB.missing,skippedLeague:DB.skippedLeague,windows}));
