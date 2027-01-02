// Динамика открытой карточки в Telegram Mini App. Все ответы подменены, внешняя сеть закрыта.
'use strict';
const {chromium}=require('playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const [file='index.html',out]=process.argv.slice(2);
const html='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+fs.readFileSync(file,'utf8')+'</body></html>';
const origin='https://day-card.test',base='/api/public/matchdays',date='2026-12-23';
const clubs=[['khl','КХЛ','Динамо Мн','Трактор'],['vhl','ВХЛ','Магнитка','Звезда'],['mhl','МХЛ','Толпар','Красноярские Рыси']];
const errors=[];
if(out)fs.mkdirSync(out,{recursive:true});

// Синтетический протокол. Ассистент и штраф появляются без изменения счёта.
function snapshot(i,step){
  const [,league,home,away]=clubs[i],late=step>=3;
  const periods=[[step?1:0,0]],goals=[],pens=[];
  const first={sog:[3+i+(step?1:0),2],pim:[0,0]},periodStats=[first];
  if(step)goals.push({id:0,time:'09:40',seconds:580,period:1,side:0,who:'Игрок '+home,num:17,
    assists:step>=2?['Ассистент '+home]:[],assistNums:step>=2?[21]:[],strength:'РАВ',score:[1,0]});
  if(late){
    periods.push([0,0]);
    periodStats.push({sog:[1,2],pim:[0,2]});
    pens.push({time:'23:10',seconds:1390,period:2,side:1,who:'Игрок '+away,num:5,min:2,reason:'Подножка'});
  }
  if(step>=4){
    periods[1]=[0,1];periodStats[1].sog=[1,3];
    goals.push({id:1,time:'25:25',seconds:1525,period:2,side:1,who:'Игрок '+away,num:42,assists:['Передача один','Передача два'],
      assistNums:[97,10],strength:'РАВ',score:[1,1]});
  }
  const score=[step?1:0,step>=4?1:0];
  const stats={sog:[first.sog[0]+(late?1:0),first.sog[1]+(periodStats[1]?.sog[1]||0)],pim:[0,late?2:0]};
  return {date,league,home,away,city:'Город',time:'17:30',live:true,stage:late?'2':'1',extra:'',score,periods,goals,pens,stats,periodStats};
}

async function run(browser,width,theme){
  const p=await browser.newPage({viewport:{width,height:844},isMobile:true,hasTouch:true,timezoneId:'UTC',serviceWorkers:'block'});
  p.setDefaultTimeout(6500);
  p.on('pageerror',e=>errors.push(e.message));
  await p.clock.install({time:new Date('2026-12-23T13:00:00Z')});
  await p.addInitScript(theme=>{
    const noop=()=>{};
    window.Telegram={WebApp:{initData:'local-test',initDataUnsafe:{user:{id:1234,first_name:'QA'}},colorScheme:theme,
      ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,
      HapticFeedback:{impactOccurred:noop,notificationOccurred:noop,selectionChanged:noop},
      BackButton:{show:noop,hide:noop,onClick:noop},sendData:()=>{throw Error('Unexpected Telegram sendData')}}};
    Object.assign(localStorage,{'zv-ui':'lite','zv-team':'sal','zv-onb':'1','zv-lang':'ru','zv-theme':theme});
  },theme);
  const games=clubs.map((_,i)=>snapshot(i,0));
  let documents=0,hold=null,replied,stale=false,wire=null,tag=null;
  const lateReply=new Promise(resolve=>{replied=resolve});
  const hits=[0,0,0];
  await p.route('**/*',async r=>{
    const req=r.request(),url=new URL(req.url()),k=decodeURIComponent(url.pathname);
    if(req.method()!=='GET'&&(url.origin!==origin||k!=='/api/profiles'))errors.push('Unexpected '+req.method()+' '+k);
    if(url.origin!==origin)return r.abort();
    if(k==='/'){documents++;return r.fulfill({body:html,contentType:'text/html; charset=utf-8'})}
    if(k===base){
      const rows=games.map(g=>[[g.time,g.home,g.away,g.city,[g.score,g.stage,g.periods,[],[],true]]]);
      return r.fulfill({json:{days:{[date]:rows}}});
    }
    if(k.startsWith(base+'/')){
      const i=clubs.findIndex(([lg,,home,away])=>k===[base,lg,date,home,away].join('/'));
      if(i<0){errors.push('Unknown game '+k);return r.fulfill({status:404,json:{}})}
      hits[i]++;
      const validator=req.headers()['if-none-match'];
      if(req.headers()['x-day-delta']!=='1'||(validator||null)!==tag)errors.push('Wrong card base '+i);
      const json={game:games[i],pending:false,stale,updated:await p.evaluate(()=>Math.floor(Date.now()/1000))};
      if(hold&&i===0){
        await hold;
        // При смене матча клиент может сам отменить старый запрос.
        try{await r.fulfill({json})}
        finally{replied()}
        return;
      }
      const change=wire;wire=null;
      if(change===304)return r.fulfill({status:304,headers:{ETag:tag}});
      const previous=tag;
      tag=stale?null:'W/"'+i+'-'+hits[i]+'"';
      const headers=tag?{ETag:tag}:{};
      if(change){
        const patch={base:previous,updated:json.updated,pending:false,stale:false,...change};
        if(patch.base!==previous)tag=null;
        return r.fulfill({headers,json:patch});
      }
      return r.fulfill({json,headers});
    }
    const json=k==='/api/me'?{id:'1234',fav:[]}:k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:k==='/api/public/chats'?{tabs:{}}:{};
    return r.fulfill({json});
  });
  const card=p.locator('#dayDetail'),shots=card.locator('[data-key="sog"] b'),rows=card.locator('.dc-entry');
  const choose=async i=>{
    tag=null;
    await p.locator('[data-dleague="'+i+'"]').click();
    await p.locator('.d-game summary').first().click();
    await card.waitFor();
  };
  const tab=n=>card.locator('[data-dt="'+n+'"]').click(),period=n=>card.locator('[data-dp="'+n+'"]').click();
  const back=()=>p.locator('[data-dayback]').click();
  const score=async()=>String(await card.locator('.dc-main-score').textContent()).replace(/\s+/g,'');
  const snap=async name=>{
    assert(await card.evaluate(e=>e.scrollWidth<=e.clientWidth+1),'Card overflow '+name);
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Page overflow '+name);
    if(out)await p.screenshot({path:path.join(out,name+'-'+width+'.png'),animations:'disabled'});
  };
  await p.goto(origin+'/#games?tgWebAppData=test');
  await p.locator('#v-games [data-team=days]').click();
  await p.locator('#dateTitle').waitFor();
  // Стартовые таймеры уже отработали. Между шагами часы не зависят от нагрузки CI.
  await p.clock.pauseAt(new Date(await p.evaluate(()=>Date.now())+1000));
  for(const i of [0,1,2]){
    const [lg,,home,away]=clubs[i];
    const update=async (step,patch={},change=null)=>{
      games[i]={...snapshot(i,step),...patch};
      wire=change;
      const before=hits[i],label=lg+' '+width+' шаг '+step;
      const response=p.waitForResponse(r=>r.url().startsWith(origin+base+'/'+lg+'/'));
      // Один настоящий интервал открытой карточки. Не пропускаем циклы и не вызываем обновление сами.
      await p.clock.fastForward(15000);
      const reply=await response;
      assert.equal(hits[i],before+1,label+' — число запросов протокола');
      if(change===304){
        assert.equal(reply.status(),304);
        await p.clock.runFor(100);
        return;
      }
      const body=await reply.json();
      if(change)assert(body.base&&!body.game,label+' — ожидалось изменение');
      else assert.deepEqual(body.game,games[i],label+' — получена другая редакция протокола');
    };
    await choose(i);
    await shots.first().filter({hasText:String(3+i)}).waitFor();
    assert.equal(await score(),'0:0');
    await update(0,{},304);
    assert.equal(await score(),'0:0');
    assert.equal(await card.locator('[data-dayretry]').isVisible(),false);
    await update(1);
    await shots.first().filter({hasText:String(4+i)}).waitFor();
    assert.equal(await score(),'1:0');
    assert.deepEqual((await shots.allTextContents()).map(Number),games[i].stats.sog);
    // Выдержки из мобильных протоколов. «Сибирь» — «Адмирал» 23.12.2026:
    // оба штрафа у хозяев. В МХЛ 21.12 два малых могли попасть в одну запись.
    const penalties=card.locator('[data-key="ppc"]');
    const sample={khl:{pim:[4,0],ppc:[2,0]},mhl:{pim:[8,8],ppc:[4,3]}}[lg];
    if(sample){
      await update(1,{stats:{...games[i].stats,...sample,pp:[0,0]}});
      await penalties.waitFor();
      assert.match(await penalties.innerText(),/Записи о штрафах/);
      assert.deepEqual((await penalties.locator('b').allTextContents()).map(Number),sample.ppc);
      assert.deepEqual((await card.locator('[data-key="pim"] b').allTextContents()).map(Number),sample.pim);
      assert.match(await card.locator('[data-key="pp"]').innerText(),/Голы в большинстве/);
      assert.doesNotMatch(await card.innerText(),/Попытки большинства/);
    }else assert.equal(await penalties.count(),0,'ВХЛ не передала число записей');
    await snap(lg+'-stats');
    await tab(1);
    assert.equal(await rows.count(),1);
    assert((await rows.first().innerText()).includes('Игрок '+home));
    assert(!(await rows.first().innerText()).includes('Ассистент'));
    // Лига уточняет тип уже показанного гола. Та же карточка, счёт и один запрос.
    const penaltyShot={...games[i].goals[0],strength:lg==='vhl'?'ШБ':'',penaltyShot:lg!=='vhl'};
    await update(1,{goals:[penaltyShot]});
    await rows.locator('.dc-situation').filter({hasText:'Штрафной бросок'}).waitFor({timeout:4000});
    assert.equal(await rows.count(),1);
    assert.equal(await score(),'1:0');
    assert.match(await card.locator('.dc-goalpoint').innerText(),/Штрафной бросок/);
    assert.match(await card.locator('.dc-chart input').getAttribute('aria-valuetext'),/Штрафной бросок/);
    assert.doesNotMatch(await rows.innerText(),/Без передач|Буллиты/);
    await snap(lg+'-penalty-shot');
    await update(2,{},{lists:{goals:[1,{0:snapshot(i,2).goals[0]}]}});
    await rows.filter({hasText:'Ассистент '+home}).waitFor();
    assert.doesNotMatch(await card.innerText(),/Штрафной бросок/);
    assert.equal(await rows.count(),1,'Позднее уточнение передачи удвоило гол');
    await tab(2);
    assert.equal(await rows.count(),0);
    const second=snapshot(i,3);
    await update(3,{},{fields:{stage:'2'},stats:second.stats,lists:{pens:[1,{0:second.pens[0]}],
      periods:[2,{1:[0,0]}],periodStats:[2,{1:second.periodStats[1]}]}});
    await rows.filter({hasText:'Игрок '+away}).waitFor();
    assert.match(await card.locator('.dc-board-state').innerText(),/2/);
    assert.match(await rows.innerText(),/Подножка/);
    assert.match(await rows.locator('.dc-result').innerText(),/2/);
    assert.match(await rows.locator('time').innerText(),/23:10/);
    await snap(lg+'-penalty');
    await period(2);
    await tab(1);
    assert.equal(await rows.count(),0);
    await card.locator('[data-dp="2"][aria-pressed="true"]').waitFor();
    await card.locator('[data-dt="1"][aria-pressed="true"]').waitFor();
    await update(4);
    await card.locator('.dc-main-score').filter({hasText:/1\s*:\s*1/}).waitFor();
    await rows.filter({hasText:'Передача два'}).waitFor();
    assert.match(await rows.innerText(),/Передача один/);
    assert.equal(await rows.count(),1,'Потерялся фильтр периода');
    assert.equal(await score(),'1:1');
    assert.match(await card.locator('[data-dp="2"]').textContent(),/0\s*:\s*1/);
    await tab(0);
    assert.deepEqual((await shots.allTextContents()).map(Number),[1,3]);
    // «Магнитка» — «Звезда», 23.12.2026. После второй шайбы пропала разбивка,
    // затем при прежнем счёте вернулись броски в створ за второй период.
    const gap={score:[0,2],partial:true,periods:[],periodStats:[],goals:[],pens:[],stats:{sog:[10,12]}};
    const restored={...gap,partial:false,periods:[[0,0],[0,2]],stats:{sog:[11,12]},
      periodStats:[{sog:[10,7]},{sog:[1,5]}]};
    await update(5,{...gap,score:[0,1],periods:[[0,0],[0,1]]});
    await card.locator('.dc-main-score').filter({hasText:/0\s*:\s*1/}).waitFor();
    await update(6,gap,{fields:{score:gap.score},lists:{periods:[0,{}]}});
    await card.locator('.dc-main-score').filter({hasText:/0\s*:\s*2/}).waitFor();
    const selected=card.locator('[data-dp][aria-pressed="true"]');
    assert.equal(await selected.count(),1,'Выбор периода пропал');
    assert.equal(await selected.getAttribute('data-dp'),'2');
    assert.equal(await selected.locator('b').innerText(),'—');
    assert.equal(await shots.count(),0,'За период показаны старые или общие броски');
    await snap(lg+'-period-gap');
    await update(7,restored);
    await shots.last().filter({hasText:'5'}).waitFor();
    assert.equal(await selected.getAttribute('data-dp'),'2');
    assert.equal(await card.locator('[data-dt="0"]').getAttribute('aria-pressed'),'true');
    assert.deepEqual((await shots.allTextContents()).map(Number),[1,5]);
    const corrected={...restored,stats:{sog:[11,13]},periodStats:[restored.periodStats[0],{sog:[1,6]}]};
    await update(7,corrected,{stats:corrected.stats,lists:{periodStats:[2,{1:corrected.periodStats[1]}]}});
    await shots.last().filter({hasText:'6'}).waitFor();
    await update(7,corrected,304);
    assert.equal(await selected.getAttribute('data-dp'),'2');
    assert.deepEqual((await shots.allTextContents()).map(Number),[1,6]);
    // Неверная база отклоняется. Следующий штатный запрос получает полный ответ.
    await update(7,corrected,{base:'W/"other-game"',fields:{score:[9,9]}});
    await card.locator('[data-dayretry]').waitFor();
    assert.notEqual(await score(),'9:9');
    await update(8,{...gap,periods:[[0,0]]});
    await selected.locator('b').filter({hasText:'—'}).waitFor();
    await period(0);
    await update(4);
    await card.locator('.dc-main-score').filter({hasText:/1\s*:\s*1/}).waitFor();
    assert.equal(await selected.getAttribute('data-dp'),'0','Явный выбор всего матча потерян');
    await tab(1);
    assert.equal(await rows.count(),2);
    const slider=card.locator('.dc-chart input');
    await slider.press('Home');await card.locator('.dc-goalpoint').click();
    assert.equal(await card.locator('.dc-selected time').textContent(),'09:40');
    await snap(lg+'-goals');
    await tab(2);assert.equal(await rows.count(),1);
    await period(2);
    if(lg==='khl'){
      const one=snapshot(i,4).pens[0];
      const final={live:false,partial:true,stage:'',score:[1,0],periods:[[1,0],[0,0]],goals:games[i].goals.slice(0,1),periodStats:[{pim:[0,0]},{pim:[0,4]}],stats:{pim:[0,4]},
        penaltyBalance:[{side:1,num:5,who:one.who,min:2,period:2}]};
      await update(9,final);
      const note=card.locator('.dc-pim-note');
      await note.filter({hasText:'ещё 2 мин'}).waitFor();
      assert.equal(await rows.count(),1);
      await period(1);assert.equal(await note.count(),0);
      await period(0);assert.match(await note.innerText(),/Время и причина не уточнены/);
      await snap('khl-pim');
      await period(2);
      await update(10,{...final,penaltyBalance:[],pens:[{...one,min:4,reason:'Атака вратаря (2 мин) + Грубость (2 мин)'}]});
      await rows.filter({hasText:'Атака вратаря'}).waitFor();
      assert.match(await rows.innerText(),/4 мин/);
      assert.equal(await note.count(),0);
      assert.equal(await selected.getAttribute('data-dp'),'2');
    }
    if(lg==='vhl'){
      const series=card.locator('.dc-shootout');
      const overtime={periods:[[1,0],[0,1],[0,0],[0,0]],stage:'Б'};
      await update(9,{...overtime,shootout:[2,2]});
      await series.filter({hasText:/Буллиты\s*·\s*2\s*:\s*2/}).waitFor();
      assert.equal(await score(),'1:1');
      await update(10,{...overtime,shootout:[3,2]});
      await series.filter({hasText:/3\s*:\s*2/}).waitFor();
      assert.equal(await score(),'1:1');
      assert.equal(await selected.getAttribute('data-dp'),'2');
      assert.equal(await card.locator('[data-dt="2"]').getAttribute('aria-pressed'),'true');
      await update(11,{...overtime,live:false,stage:'',extra:'Б',score:[2,1],shootout:[3,2]});
      await card.locator('.dc-main-score').filter({hasText:/2\s*:\s*1/}).waitFor();
      assert.match(await series.innerText(),/3\s*:\s*2/);
      await period(0);await tab(1);
      assert.equal(await rows.count(),2,'Серия не добавляет игровых шайб');
      await snap('vhl-shootout');
    }
    if(i===2){
      // Сокращённый итоговый протокол сбрасывает период только после подтверждения.
      const final={...snapshot(i,2),live:false,stage:''};
      stale=true;
      await update(9,final);
      await card.locator('[data-dayretry]').waitFor();
      assert.equal(await selected.getAttribute('data-dp'),'2');
      stale=false;
      await update(10,final);
      await card.locator('[data-dayretry]').waitFor({state:'hidden'});
      await card.locator('.dc-board-state').filter({hasText:'Завершён'}).waitFor();
      assert.equal(await selected.getAttribute('data-dp'),'0');
      assert.equal(await card.locator('[data-dp="2"]').count(),0);
    }
    await back();
    assert(hits[i]>=10,lg+' updates missing');
    assert.deepEqual(errors,[]);
  }
  const afterClose=hits.slice();
  await p.clock.fastForward(30000);
  assert.deepEqual(hits,afterClose,'Фоновый запрос к закрытому протоколу');
  // Запрос первой игры задержался. В это время открыли другую лигу.
  let release;
  hold=new Promise(resolve=>{release=resolve});
  const sent=p.waitForRequest(r=>r.url().startsWith(origin+base+'/khl/'));
  await choose(0);await sent;
  await back();await choose(1);
  await shots.first().filter({hasText:String(games[1].stats.sog[0])}).waitFor();
  release();await lateReply;
  await p.clock.runFor(200);
  assert((await card.innerText()).includes(games[1].home),'Старая игра заменила открытую');
  assert(!(await card.innerText()).includes(games[0].home));
  assert.equal(documents,1,'Mini App перезагрузилось');
  assert.deepEqual(errors,[]);
  await p.close();
  console.log('OK',width,theme,'KHL/VHL/MHL timer, score, shots, goals, late assists, penalties, period, request race, delta, 304, fallback');
}

(async()=>{
  const b=await chromium.launch();
  try{await run(b,390,'light');await run(b,320,'dark')}
  finally{await b.close()}
})().catch(e=>{console.error(e,errors);process.exitCode=1});
