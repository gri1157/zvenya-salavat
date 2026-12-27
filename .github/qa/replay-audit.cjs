// Только общедоступный протокол. Не запрашиваем Telegram, не запускаем сборщики и отправки.
'use strict';
const {readFileSync,appendFileSync}=require('node:fs');
const {dates}=require('./postgame-audit.cjs');
const club='Салават Юлаев';
function report(s){
  console.log(s);
  if(process.env.GITHUB_STEP_SUMMARY)appendFileSync(process.env.GITHUB_STEP_SUMMARY,s+'\n\n');
}
async function protocol(page,game){
  if(!Number.isSafeInteger(game.id)||game.id<1)throw Error('game');
  const {pageTables}=require('../data/league_games.js');
  const r=await page.goto('https://www.khl.ru/game/1436/'+game.id+'/protocol/',{waitUntil:'networkidle',timeout:50000});
  if(!r.ok())throw Error('HTTP '+r.status());
  await page.waitForSelector('table',{state:'attached',timeout:20000});
  const table=(await page.evaluate(pageTables)).tables.find(t=>t.cap==='Заброшенные шайбы');
  if(!table)throw Error('table');
  return table.rows;
}
function gameRows(rows){
  // КХЛ может отнести победный буллит на 65:00 к четвёртому периоду.
  return rows.filter(r=>/^[1-4]$/.test(r[1])&&/^\d{1,2}:[0-5]\d$/.test(r[2])&&parseInt(r[2],10)<65&&/^\d+:\d+$/.test(r[3]));
}
function recap(game,rows){
  const goals=gameRows(rows);
  if(!goals.length||goals.length!==game.gl?.filter(r=>r[0]<3900).length)throw Error('count');
  let h=0,a=0;
  return goals.map((r,i)=>{
    const [sec,away]=game.gl[i], [m,s]=r[2].split(':').map(Number);
    if(away)a++;else h++;
    if(m*60+s!==sec||r[3]!==h+':'+a)throw Error('time');
    const numbers=[...r.slice(5,-2).map(c=>Array.from(c.matchAll(/№\s*(\d+)/g),m=>+m[1])),
      ...r.slice(-2).map(c=>(c.match(/\d+/g)||[]).map(Number))].map(v=>v.join(',')).filter(Boolean);
    return game.d+' · '+r[3]+' · '+r[2]+' · номера по протоколу '+numbers.join(' / ');
  });
}
const assert=require('node:assert/strict');
const {constOf}=require('../data/match_fetch.js');
const ufa=ms=>new Date(ms+5*3600000).toISOString().slice(0,10);
// До утреннего архива берём только однозначную пару из календаря сезона.
function pending(day,season){
  const rows=season.khl.filter(([d,,h,a])=>d===day&&(h===club||a===club));
  if(rows.length!==1)return;
  const [d,,h,a,,id]=rows[0];
  if(Number.isSafeInteger(id)&&id>0&&h&&a&&h!==a)return {id,d,h,a};
}
function targets(html,league,now){
  const result=new Set(dates(html,league,now));
  // Включаем также уже сыгранную игру сегодня и не теряем вчерашнюю после полуночи.
  for(const g of Object.values(league.g)){
    if((g.h===club||g.a===club)&&g.d>=ufa(now-2*86400000)&&g.d<=ufa(now)&&g.s)result.add(g.d);
  }
  const yesterday=ufa(now-86400000);
  if(constOf(html,'CAL').some(([d])=>d===yesterday))result.add(yesterday);
  return [...result];
}
function checkTrack(plan,track=plan){
  const frames=track.frames||track.camera, sides=new Set(), coords=new Set(), moves=new Set();
  const point=p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite);
  assert(frames?.length>1&&track.phases?.length>=2,'нет фаз или кадров');
  assert.equal(track.phases[0].t,frames[0].t);
  assert.equal(track.phases.at(-1).t,frames.at(-1).t);
  const times=new Set(frames.map(f=>f.t));
  assert(track.phases.every((p,i)=>times.has(p.t)&&(!i||p.t>track.phases[i-1].t)),'порядок фаз');
  for(const [i,f] of frames.entries()){
    assert(Number.isFinite(f.t)&&f.t>=0&&(!i||f.t>frames[i-1].t),'время кадра');
    const active=new Set();
    for(const [k,xy] of Object.entries(f.pos)){
      const [side]=plan.players[k],n=plan.roles[k]?.n;
      assert(['k','s'].includes(side)&&Number.isInteger(n)&&plan.onIce[side==='s'?0:1][n],'номер вне протокола');
      assert(!active.has(side+n),'дубль номера');
      active.add(side+n);sides.add(side);
      if(n===plan.number&&side===(plan.mine?'s':'k'))moves.add(xy.slice(-2).join());
      assert(xy.length===(track.frames?2:4)&&xy.every(Number.isFinite),'координаты');
      if(track.frames)assert(f.boxes[k]?.length===6,'нет метки на MP4');
    }
    assert(active.size,'пустая доска');
    if(!track.frames)assert.equal(track.track[i]?.[0],f.t,'расхождение времени');
    const xy=track.frames?f.puck:track.track[i].slice(1);
    if(f.dot){assert(point(f.dot)&&point(xy),'точка шайбы');coords.add(xy.join())}
    else assert.equal(xy?.[0]??null,null,'шайба перекрыта');
  }
  assert(sides.size===2&&moves.size>1&&coords.size>1,'нет движения автора, шайбы или второй команды');
}
function checkNumbers(home,plan,cols){
  const shirt=c=>(c.match(/\d+/g)||[]).map(Number).sort((x,y)=>x-y);
  const [m,s]=cols[2].split(':').map(Number);
  assert(m*60+s===plan.clock&&cols[3]===plan.score,'время в протоколе');
  const credited=cols.slice(5,-2).flatMap(c=>[...c.matchAll(/№\s*(\d+)/g)].map(m=>Number(m[1])));
  if(credited.length)assert.deepEqual(credited,[plan.number,...plan.assists],'номера автора и ассистентов');
  const teams=cols.slice(-2).map(shirt);
  assert.deepEqual(home?teams:teams.reverse(),plan.onIce.map(t=>Object.keys(t).map(Number)),'номера на льду');
}
function checkFilm(game,film,rows){
  const home=game.h===club;
  assert(film&&film.home===home&&film.o===(home?game.a:game.h),'матч без привязки');
  const gl=game.gl.filter(r=>r[0]<3900),goals=rows&&gameRows(rows);
  assert.equal(film.goals.length,gl.length,'число голов');
  if(goals)assert.equal(goals.length,gl.length,'число голов по протоколу');
  const quotes=new Set();
  let h=0,a=0;
  for(const [i,[sec,away,author,passes]] of gl.entries()){
    const plan=film.goals[i],mine=home===!away;
    if(away)a++;else h++;
    assert(plan.tracked&&plan.clock===sec&&plan.score===h+':'+a&&plan.mine===mine&&plan.id===i+1,'эпизод или счёт');
    assert(Number.isInteger(plan.quote)&&!quotes.has(plan.quote),'повтор ролика');quotes.add(plan.quote);
    const canon=s=>s.toLowerCase().replace(/ё/g,'е');
    const players=plan.onIce[mine?0:1];
    assert.equal(canon(plan.author),canon(author),'автор');
    assert.equal(canon(players[plan.number]),canon(author),'номер автора');
    // Ассистент может смениться до гола. Его нельзя добавлять на лёд ради сверки передачи.
    const extras=plan.offIceAssists||{};
    for(const n of Object.keys(extras))assert(!players[n]&&plan.assists.includes(Number(n)),'ассистент вне льда');
    assert.deepEqual(plan.assists.map(n=>canon(players[n]||extras[n]||'')),passes.map(canon),'передачи');
    if(goals)checkNumbers(home,plan,goals[i]);
    checkTrack(plan);
    if(plan.attachment)checkTrack(plan,plan.attachment);
  }
  return quotes.size;
}
// Автоматический режим проверяется отдельно. Наличие оценки времени
// не является доказательством покадровой разметки или воспроизведения.
function checkAuto(game,data,rows){
  const home=game.h===club,gl=game.gl.filter(r=>r[0]<3900);
  assert(data&&game.id===data.id&&game.h===data.h&&game.a===data.a,'архив другого матча');
  const inline=structuredClone(game.ice);
  for(const row of inline){
    const m=row?.clip?.motion;
    if(!m)continue;
    assert(m.v===1&&m.count>=15&&m.count<=640&&m.dots>=0&&m.dots<=m.count&&
      m.people.length<=80&&m.people.every(([s,n])=>(s===0||s===1)&&(!n||Object.hasOwn(row.onIce[s],n)))&&
      /^[A-Za-z0-9+/]+=*$/.test(m.data)&&m.data.length<=42668,'пакет наблюдений');
    row.clip.frames=m.count;
    delete row.clip.motion;
  }
  assert.deepEqual(data.items,inline,'составы страницы и архива');
  assert.equal(data.items.length,gl.length,'число голов в автопривязке');
  const goals=rows&&gameRows(rows),quotes=new Set(),score=[0,0];
  let measured=0;
  for(const [i,[clock,side,name,passes]] of gl.entries()){
    score[side]++;
    const r=data.items[i];
    assert(r&&r.score===score.join(':')&&r.clock===clock&&r.author===name&&r.mine===(home===!side),'счёт, время или автор');
    assert.deepEqual(r.passes,passes,'ассистенты');
    assert(r.onIce.length===2&&r.onIce.every(team=>Object.keys(team).length>0),'нет номеров обеих команд');
    if(goals)checkNumbers(home,r,goals[i]);
    const c=r.clip;
    if(!c)continue;
    assert(Number.isSafeInteger(c.quote)&&c.quote>0&&!quotes.has(c.quote)&&c.end>c.start,'повтор или границы монтажа');
    quotes.add(c.quote);
    if(c.at===undefined)continue;
    assert(c.at>=4&&c.at<=16&&c.at*1000<c.end-c.start&&['clock','cut'].includes(c.basis),'время повтора');
    measured++;
  }
  return {measured,clips:quotes.size,total:gl.length};
}
async function main(){
  const html=readFileSync('index.html','utf8'), league=JSON.parse(readFileSync('.github/data/league-games.json'));
  const days=targets(html,league,Date.now()), films=constOf(html,'reviewedGames');
  if(!days.length)return report('В этом окне нет игр для проверки повторов.');
  const b=await require('playwright').chromium.launch();
  try{
    const page=await b.newPage({locale:'ru-RU',userAgent:'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36',serviceWorkers:'block',viewport:{width:1400,height:900}});
    // Та же последовательность, что при сборе календаря и протоколов КХЛ.
    await page.goto('https://www.khl.ru/calendar/1436/00/',{waitUntil:'networkidle',timeout:60000}).catch(()=>{});
    for(const day of days){
      const games=Object.values(league.g).filter(g=>g.d===day&&(g.h===club||g.a===club));
      if(!games.length||games.length===1&&!games[0].gl){
        const match=pending(day,require('../server/season.json'));
        if(match&&(!games.length||games[0].id===match.id)){
          let goals;
          try{goals=gameRows(await protocol(page,match))}catch{}
          if(goals?.length){
            for(const r of goals)report(day+' · '+r[3]+' · '+r[2]+' · номера хозяев / гостей '+r.slice(-2).map(c=>(c.match(/\d+/g)||[]).join(',')).join(' / '));
            const film=films[day],home=match.h===club;
            if(film){
              assert(film.home===home&&film.o===(home?match.a:match.h),'другая пара');
              assert.equal(goals.length,film.goals.length,'число голов по протоколу');
              for(const [i,g] of film.goals.entries())checkNumbers(home,g,goals[i]);
              report(day+' · время, счёт и номера совпали с КХЛ. Полную сверку повторим после сбора.');
              continue;
            }
          }
        }
        report('::warning::'+day+' · ждём архив для полной сверки голов.');continue;
      }
      if(games.length!==1){report('::warning::'+day+' · неоднозначный матч.');continue}
      const game=games[0],film=films[day];
      if(!game.gl.some(g=>g[0]<3900)){report(day+' · нет голов до серии буллитов.');continue}
      let rows;
      try{
        rows=await protocol(page,game);
        for(const line of recap(game,rows))report(line);
      }catch(e){
        rows=undefined;
        const cause=/^(HTTP \d{3}|table|count|time|game)$/.test(e.message)?e.message:e.name;
        report('::warning::'+day+' · сверка номеров на льду с таблицей КХЛ не подтверждена ('+cause+').');
      }
      try{
        if(!film&&game.ice){
          const {measured,clips,total}=checkAuto(game,constOf(html,'LGM').replays?.[day],rows);
          report((measured===total?'':'::warning::')+day+' · номера для '+total+' голов '+(rows?'сверены с КХЛ':'только по архиву')+
            ', повторы '+clips+', оценка по видео '+measured+'. Остальные ждут очередного сбора.');
          continue;
        }
        const n=checkFilm(game,film,rows);
        report(day+' · проверено разметок '+n+' из '+n+(rows?' · номера по протоколу совпали.':' · только по архиву.'));
      }catch(e){
        const delayed=!film&&Date.now()<Date.parse(day+'T15:40:00+05:00')+86400000;
        report((delayed?'::warning::':'::error::')+day+' · '+(film||game.ice?String(e.message).split('\n')[0]:'нет подготовленной привязки к видео'));
        if(!delayed)process.exitCode=1;
      }
    }
  }finally{await b.close()}
}
module.exports={targets,checkFilm,checkTrack,pending,checkAuto};
if(require.main===module)main().catch(()=>{console.error('::error::Проверка повторов не завершена');process.exitCode=1});
