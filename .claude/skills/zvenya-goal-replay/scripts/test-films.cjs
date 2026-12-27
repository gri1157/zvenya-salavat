// Изолированная проверка всех новых разобранных матчей из архива. Только искусственные часы.
'use strict';
const fs=require('node:fs'),assert=require('node:assert/strict'),{createHash}=require('node:crypto');
const {chromium}=require('playwright');
const {origin,khl,player,checkLabels,mockTelegram}=require('./test-admiral.cjs');
const {constOf}=require('../../../../.github/data/match_fetch.js');
const {checkFilm,targets,pending}=require('../../../../.github/qa/replay-audit.cjs');
const league=require('../../../../.github/data/league-games.json');
const html=fs.readFileSync(process.argv[2]||'index.html','utf8'),films=constOf(html,'reviewedGames');
const day='2026-12-21',game=league.g[902379],minsk=films[day];
assert.deepEqual(minsk.goals.map(p=>[p.quote,p.clock,p.number]),[
  [2974736,52,80],[2974776,327,22],[2974960,945,14],[2975256,1640,27],[2975392,2227,12],[2975552,2691,13]
]);
assert(targets(html,league,Date.parse('2026-12-22T01:00:00+05:00')).includes(day));
const before='2026-12-23',season={khl:[[before,'','Нефтехимик','Салават Юлаев','Нижнекамск',902384]]};
assert(targets(html,{g:{}},Date.parse('2026-12-24T00:05:00+05:00')).includes(before));
assert.equal(pending(before,season).id,902384);
assert.equal(pending(before,{khl:season.khl.concat(season.khl)}),undefined);
assert.equal(pending(before,{khl:[[before,'','А','Б','',902384]]}),undefined);
// Публичный финальный протокол до утреннего сбора. Номера идут от хозяев.
const nh={id:902384,d:before,h:'Нефтехимик',a:'Салават Юлаев',gl:[
  [245,0,'Точилкин',['Митякин','Петунин']],[2978,1,'Стюарт',['Родуолд','Броссо']],
  [3643,0,'Точилкин',['Пастухов','Митякин']]
]};
const nhRows=[
  ['','1','04:05','1:0','','№33','№52 №23','31 23 27 29 33 52','35 4 18 21 56 57'],
  ['','3','49:38','1:1','','№18','№21 №57','31 19 22 23 29 52','35 4 18 21 56 57'],
  ['','4','60:43','2:1','','№33','№55 №52','31 33 55 71','35 4 56 61']
];
const nhFilm=films[before];
assert.equal(checkFilm(nh,nhFilm,nhRows),3);
assert.deepEqual(nhFilm.goals.map(p=>p.quote),[2982407,2983711,2983839]);
assert.equal(nhFilm.goals[1].attachment,undefined);
assert.equal(nhFilm.goals[2].onIce[1][52],undefined);
for(const change of [p=>p.onIce[1][52]='Митякин',p=>p.offIceAssists[52]='Петунин',p=>p.camera[0].pos.k52=[1,1,1,1]]){
  const bad=structuredClone(nhFilm);change(bad.goals[2]);assert.throws(()=>checkFilm(nh,bad,nhRows));
}
// КХЛ, 26.12.2026. Видеозаголовок 1:2 остался старым, автор исправлен в протоколе.
const auto=films['2026-12-26'];
const autoRows=[
  ['','1','12:46','0:1','','№92','№78 №21','35 43 61 72 73 87','1 9 21 78 79 92'],
  ['','2','36:55','1:1','','№11','№71 №65','35 8 11 13 65 71','1 10 11 15 86 89'],
  ['','3','45:09','1:2','','№17','№76 №88','35 4 18 21 56 57','1 7 17 24 76 88'],
  ['','3','53:15','2:2','','№72','№73 №87','35 43 61 72 73 87','1 10 25 77 89 99'],
  ['','4','65:00','3:2','','№72','','','1']
];
assert.equal(checkFilm(league.g[902397],auto,autoRows),4);
assert.deepEqual(auto.goals.map(p=>p.quote),[2992015,2992475,2992603,2992667]);
assert.throws(()=>checkFilm(league.g[902397],auto,autoRows.slice(0,3)));
const rosters=[
  ['60 24 61 72 80 96','35 21 43 56 57 73'],['60 14 22 33 40 62','35 11 32 61 72 87'],
  ['60 7 12 14 24 71','35 11 37 52 72'],['60 27 72 80 93 96','60 21 32 52 56 57'],
  ['60 12 22 61 93','60 21 56 57 73 87'],['60 9 26 61 96 97','60 4 11 13 61 73']
];
const protocol=rosters.map((r,i)=>['',String(1+Math.floor(game.gl[i][0]/1200)),
  ['00:52','05:27','15:45','27:20','37:07','44:51'][i],minsk.goals[i].score,'','',...r]);
assert.equal(checkFilm(game,minsk,protocol),6);
for(const breakIt of [f=>f.goals.pop(),f=>f.goals[0].number=12,f=>f.goals[2].quote=f.goals[0].quote,
    f=>f.goals[0].camera.forEach(r=>{r.dot=null}),f=>f.goals[1].track[0][0]++,
    f=>f.goals[2].camera.forEach(r=>{r.pos={}}),f=>f.goals[5].attachment.frames.forEach(r=>delete r.pos.k60)]){
  const bad=structuredClone(minsk);breakIt(bad);assert.throws(()=>checkFilm(game,bad,protocol));
}
const id='c'.repeat(32),digest=createHash('sha256').update(id).digest('hex');
async function checkPlayerStart(el,f,plan){
  const start=plan.phases[0].t,end=plan.phases.at(-1).t;
  // WebView требует жест внутри iframe. Отвечающий плеер нельзя заменить при отказе запуска.
  await f.evaluate(()=>{state.omitFalse=state.blocked=true});
  await el('play').click();
  await el('play[aria-label="Воспроизвести"]').waitFor();
  assert.match(await el('help').innerText(),/в плеере КХЛ/);
  assert(await f.evaluate(()=>state.paused&&state.blocked));
  // Настоящий плеер при запуске на видео опускает value у paused=false.
  await f.evaluate(()=>{state.blocked=state.paused=false;send({event:'cmd_cb',cmd:'paused'})});
  await el('play[aria-label="Воспроизвести"]').waitFor();
  await f.evaluate(t=>{state.currentTime=t},start+.15);
  await el('sync').filter({hasText:'Синхронно с КХЛ'}).waitFor();
  await el('play[aria-label="Пауза"]').waitFor();
  await f.evaluate(t=>{state.currentTime=t},end+.05);
  await f.waitForFunction(t=>state.paused&&Math.abs(state.currentTime-t)<.02,end);
  await f.waitForFunction(t=>!state.paused&&Math.abs(state.currentTime-t)<.02,start);
  await el('phases button').first().click();
  await f.waitForFunction(()=>state.paused);
  await f.evaluate(()=>{state.omitFalse=false});
}
async function run(browser,d,film,attachment=false){
  const c=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true,timezoneId:'Asia/Yekaterinburg',serviceWorkers:'block'});
  const errors=[];
  try{
    const p=await c.newPage();p.on('pageerror',e=>errors.push(e.message));p.setDefaultTimeout(6000);
    const goals=film.goals,rows=goals.map(g=>{
      const [h,a]=g.score.split(':').map(Number);
      return {us:film.home?h:a,them:film.home?a:h,mine:g.mine,t:g.clock,who:g.author,quote:g.quote,
        src:khl+'/iframe/feed/start/free_'+'a'.repeat(32)+'/q'+g.quote+'/'+'b'.repeat(32)+'/1797456186?lang=ru'};
    });
    const live=d===before?{on:true,fin:true,d,home:false,o:nh.h,us:1,them:2,x:'ОТ',
      goals:nh.gl.map(([t,away,who,a],i)=>({t,mine:!!away,who,a,us:i?1:0,them:i===2?2:1}))}:{};
    const source=attachment?html.replace(goals[5].attachment.digest,digest):html;
    await mockTelegram(c,'');
    if(attachment)await c.addInitScript(wrong=>{
      const proto=HTMLVideoElement.prototype;
      for(const [name,value] of Object.entries({duration:wrong?21:14.2,videoWidth:1072,videoHeight:1920}))
        Object.defineProperty(proto,name,{get:()=>value});
      Object.defineProperty(proto,'currentTime',{get(){return this.pos||0},set(t){this.pos=t}});
      Object.defineProperty(proto,'paused',{get(){return !this.running}});
      proto.pause=function(){this.running=false};
      proto.play=async function(){this.running=true};
      proto.requestVideoFrameCallback=function(cb){this.nextFrame=cb;return 1};
      Object.defineProperty(proto,'src',{set(){setTimeout(()=>this.onloadedmetadata?.(),20)}});
    },attachment==='other');
    await c.route('**/*',r=>{
      const req=r.request(),url=new URL(req.url()),k=url.pathname;
      if(url.origin===khl&&rows.some(row=>row.src===url.href))return r.fulfill({contentType:'text/html',body:player});
      if(url.origin!==origin)return r.abort();
      if(k==='/')return r.fulfill({contentType:'text/html; charset=utf-8',body:source});
      const json=k==='/api/me'?{id:'12345',pro:'yes',features:{board:true},fav:[]}:
        k==='/api/public/live'?live:
        k==='/api/public/khl-replays/'+d?{items:attachment==='vertical'?[]:[...rows].reverse()}:
        k==='/api/goal/recent'?{items:rows.filter(r=>r.mine).map(r=>({d,...r,replay:{id}}))}:
        k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:k==='/api/public/chats'?{tabs:{}}:{};
      return r.fulfill({json});
    });
    await p.goto(origin+'/#match-post');
    await p.waitForFunction(()=>typeof replayAllowed==='function'&&replayAllowed());
    const dates=await p.locator('#razSel option').evaluateAll(a=>a.map(o=>o.value));
    if(!dates.includes(d))await p.waitForFunction(d=>LIVE?.fin&&LIVE.d===d,d);
    await p.locator('#razSel').selectOption(dates.includes(d)?d:dates[0]);
    const noMix=await p.evaluate(d=>{
      const game=goalReviewGame(d),g=goalSequence(game)[0];
      return !!recordedGoal(game,g)&&!recordedGoal(game,{...g,assists:g.assists.map(()=>({who:'Чужой'}))})&&!recordedGoal({...game,home:!game.home},g)&&!recordedGoal(game,{...g,t:g.t+1})&&
        !recordedGoal(game,{...g,score:'9:9'})&&!recordedGoal(game,g,123)&&!recordedGoal({...game,d:'2020-01-01'},g)
    },d);
    assert(noMix);
    if(!dates.includes(d))await p.evaluate(()=>syncPostReview());
    await p.locator('#postReplays [data-game-review="'+d+'"]').click();
    const host=p.locator('#zvDerby'),el=id=>host.locator('#'+id);
    for(const [i,g] of goals.entries()){
      if(attachment&&i!==5)continue;
      if(i)await el('chips button[data-id="'+(i+1)+'"]').click();
      const native=attachment==='vertical', plan=native?g.attachment:g;
      const note=d+' · '+g.score,teams=g.onIce.map(t=>Object.keys(t).map(Number));
      await el('sync.ok').waitFor();
      assert((await el('scorer h2').innerText()).includes('№'+g.number),note);
      if(d===before&&i===2){
        assert.match(await el('scorer').innerText(),/Митякин №52/);
        assert.doesNotMatch(await el('lineup').innerText(),/Митякин/);
      }
      assert.equal(await el('stage').getAttribute('data-view'),'dual');
      const media=el(native?'frame video':'frame iframe');
      await media.waitFor();
      const f=native?null:await (await media.elementHandle()).contentFrame();
      if(native){
        // При задержке кадрового события часы просмотренного MP4 продолжают идти.
        await el('play').click();
        await media.evaluate(v=>v.nextFrame(0,{mediaTime:v.currentTime}));
        await media.evaluate(v=>{v.pos=1.38});
        await el('skaters [data-track="k60"]').waitFor();
        await media.evaluate(v=>v.nextFrame(0,{mediaTime:.62}));
        assert(Math.abs(Number(await el('scrub').inputValue())-1.38)<.03,note+' · поздний кадр');
        await media.evaluate(v=>{v.pos=1.89});
        await p.waitForFunction(()=>document.querySelector('#zvDerby').shadowRoot.querySelector('video').paused);
        assert(Math.abs(Number(await el('scrub').inputValue())-1.86)<.03,note+' · стоп-кадр гола');
      }
      if(f){
        assert.equal(await media.getAttribute('src'),rows[i].src);
        if(d===day&&i===0)await checkPlayerStart(el,f,plan);
        await el('play').click();
        await f.waitForFunction(()=>!state.paused);
        const t=plan.phases[0].t+.24;
        await f.evaluate(t=>{state.currentTime=t;send({event:'cmd_cb',cmd:'currentTime',value:t})},t);
        await p.waitForFunction(t=>Math.abs(+document.querySelector('#zvDerby').shadowRoot.querySelector('#scrub').value-t)<.03,t);
      }
      let both=false,puck=false;
      for(const [j,phase] of plan.phases.entries()){
        await el('phases button').nth(j).click();
        if(f)await f.waitForFunction(t=>state.paused&&Math.abs(state.currentTime-t)<.02,phase.t);
        else assert(Math.abs(await media.evaluate(v=>v.currentTime)-phase.t)<.01,note);
        const seen=await checkLabels(host,{teams},note);
        both||=seen.every(t=>t.size);
        assert.deepEqual([...await el('skaters [data-track]').evaluateAll(a=>a.map(n=>n.dataset.track))].sort(),Object.keys(phase.pos).sort());
        const visible=await el('puck').evaluate(n=>!!n.childElementCount);
        assert.equal(visible,!!phase.puck,note+' · шайба в фазе '+j);
        puck||=visible;
      }
      assert(both&&puck,note);
      if(g.fullSegmentShift&&d==='2026-12-26'){
        // После подтверждения укороченного начала запоздалый ответ не должен сдвинуть уже идущий повтор.
        for(const end of [14.827,16.03])await f.evaluate(value=>send({event:'cmd_cb',cmd:'bufferedEnd',value}),end);
        await el('phases button').first().click();
        await f.waitForFunction(t=>Math.abs(state.currentTime-t)<.02,plan.phases[0].t);
      }else if(g.fullSegmentShift){
        for(const end of [12.03,16.03])await f.evaluate(value=>send({event:'cmd_cb',cmd:'bufferedEnd',value}),end);
        await f.waitForFunction(t=>Math.abs(state.currentTime-t)<.02,plan.phases.at(-1).t+g.fullSegmentShift);
        assert(Math.abs(Number(await el('scrub').inputValue())-await f.evaluate(()=>state.currentTime))<.02);
      }
      console.log('OK',note,attachment||'КХЛ',plan.phases.length,'фаз');
    }
    assert.deepEqual(errors,[]);
  }finally{await c.close()}
}
(async()=>{
  const executablePath=process.env.CHROME_PATH||(!fs.existsSync(chromium.executablePath())&&fs.existsSync('/usr/bin/chromium')?'/usr/bin/chromium':undefined);
  const browser=await chromium.launch({executablePath});
  try{
    for(const [d,film] of Object.entries(films)){
      const g=Object.values(league.g).find(g=>g.d===d&&(g.h==='Салават Юлаев'||g.a==='Салават Юлаев'));
      checkFilm(g||d===before&&nh,film);
      await run(browser,d,film);
    }
    await automatic(browser);
    await run(browser,day,minsk,'both');
    await run(browser,day,minsk,'vertical');
    await run(browser,day,minsk,'other');
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

// Публичный протокол с ОТ без ручных меток. Проверяем монтаж, обе стороны,
// игровое время и управление настоящим интерфейсом на независимых часах iframe.
async function automatic(browser){
  const d='2026-11-26',raw=require('../../../../.github/data/fixtures/khl-2026-11-26.json');
  const {compact}=require('../../../../.github/data/league_games.js');
  const g=compact(902308,{...raw,tables:raw.tables.map(t=>({...t,cap:t.ctx[0]}))});
  const items=g.ice.map((r,i)=>({...r,clip:{quote:i+1,start:1010,end:62000,at:9+i,basis:'clock'}}));
  const {pack}=require('../../../../.github/data/replay_motion.cjs');
  const r=items[2],numbers=r.onIce.map(s=>Number(Object.keys(s)[0]));
  const motion=pack({people:[[0,numbers[0]],[1,numbers[1]],[1,0]],frames:Array.from({length:25},(_,i)=>[
    10300+40*i,[[1,100+i,142],[2,500-i,211],[3,681,155],...(i===1?[]:[[0,215+i,260]])]])},r);
  assert.equal(motion.dots,24);
  for(const n of [1,2,3])items[n].clip.frames=motion.count;
  const rows=items.map(({score,mine,clock,author,number,clip},i)=>{
    const [us,them]=score.split(':').map(Number);
    const measurements=i===3?{motion:{...motion,data:'AA'},at:clip.at}:{motion,at:clip.at};
    return {...measurements,us,them,mine,number,who:author,t:clock,quote:clip.quote,edit:[i===1?1020:1010,62000],
      src:khl+'/iframe/feed/start/free_test/q'+clip.quote+'/abc/123?lang=ru'};
  });
  const c=await browser.newContext({viewport:{width:390,height:844},serviceWorkers:'block'});
  try{
    const p=await c.newPage(),errors=[];
    p.on('pageerror',e=>errors.push(e.message));p.setDefaultTimeout(6000);
    await mockTelegram(c,'');
    await c.route('**/*',r=>{
      const u=new URL(r.request().url()),k=u.pathname;
      if(u.origin===khl)return r.fulfill({contentType:'text/html',body:player});
      if(u.origin!==origin)return r.abort();
      if(k==='/')return r.fulfill({contentType:'text/html; charset=utf-8',body:html});
      const json=k==='/api/me'?{id:'12345',pro:'yes',features:{board:true},fav:[]}:
        k==='/api/public/khl-replays/'+d?{items:rows}:k==='/api/goal/recent'?{items:[]}:
        k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:k==='/api/public/chats'?{tabs:{}}:{};
      return r.fulfill({json});
    });
    await p.goto(origin+'/#match-post');
    await p.waitForFunction(()=>typeof replayAllowed==='function'&&replayAllowed());
    await p.evaluate(({d,items,g,rows})=>{
      LGM.replays={[d]:{h:g.h,a:g.a,id:g.id,items}};
      if(filmedIndex(d,rows[0])!==1||filmedIndex(d,{...rows[0],t:1}))throw Error('неверный вход в разбор');
      openGameReview(d,null,1)
    },{d,items,g,rows});
    const el=id=>p.locator('#zvDerby #'+id);
    for(const [i,row] of rows.entries()){
      if(i)await el('chips button[data-id="'+(i+1)+'"]').click();
      const media=el('frame iframe[src*="/q'+row.quote+'/"]');
      await media.waitFor();await el('sync.ok').waitFor();
      const f=await (await media.elementHandle()).contentFrame();
      if(i===2){
        assert.match(await el('modelHint').innerText(),/ракурс камеры/);
        await el('phases button').first().click();
        await f.waitForFunction(()=>state.paused&&state.currentTime===10.3);
        assert.equal(await el('tagsFrame [data-video-track]').count(),3);
        assert.equal(await el('skaters [data-track]').count(),3);
        for(const [j,n] of numbers.entries()){
          assert.equal(await el('skaters [data-track=m'+(j+1)+'] text').textContent(),n+'*');
          assert.equal(await el('tagsFrame [data-video-track=m'+(j+1)+'] text').textContent(),n+'*');
        }
        assert.equal(await el('tagsFrame [data-video-track=m3] text').textContent(),'Т3');
        assert.equal(await el('puck g').count(),1);
        await el('nextPhase').click();
        await f.waitForFunction(()=>state.paused&&state.currentTime===10.34);
        assert.equal(await el('puck g').count(),0);
        await el('prevPhase').click();
        await f.waitForFunction(()=>state.paused&&state.currentTime===10.3);
        assert.equal(await el('puck g').count(),1);
        await el('play').click();
        await f.waitForFunction(()=>!state.paused);
        await f.evaluate(()=>{state.currentTime=10.7});
        await p.waitForFunction(()=>document.querySelector('#zvDerby').shadowRoot.querySelector('#mark').textContent==='Кадр 11 / 25');
        await f.evaluate(()=>{state.currentTime=11.32});
        await f.waitForFunction(()=>!state.paused&&state.currentTime===10.3,null,{polling:50});
        continue
      }
      assert.match(await el('modelHint').innerText(),i===1?/не подтверждён/:/по табло КХЛ/);
      assert(await el('alignRow').isHidden());
      await el('phases button').last().click();
      if(i!==1)await f.waitForFunction(t=>state.paused&&Math.abs(state.currentTime-t)<.02,items[i].clip.at);
      for(const [j,on] of items[i].onIce.entries()){
        const color=j?'#142b3e':'#00843d';
        const seen=await el('skaters g[data-track]:has([fill="'+color+'"]) text').allTextContents();
        assert.deepEqual(seen.map(Number).sort((a,b)=>a-b),Object.keys(on).map(Number),row.t+' · номера');
      }
      if(i!==0)continue;
      await el('phases button').first().click();
      await el('play').click();
      await f.waitForFunction(()=>!state.paused);
      await f.evaluate(()=>{state.currentTime=4.5});
      await p.waitForFunction(()=>+document.querySelector('#zvDerby').shadowRoot.querySelector('#scrub').value===4.5);
      await f.evaluate(()=>{state.currentTime=10.5});
      await f.waitForFunction(()=>!state.paused&&state.currentTime===3,null,{polling:50});
    }
    assert.deepEqual(errors,[]);
  }finally{await c.close()}
}
