// node .claude/skills/zvenya-app/scripts/test-midnight.cjs index.html
// Все HTTP-запросы перехвачены. Время начала и календарь в часовом поясе Москвы.
'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict'),fs=require('node:fs');
const src=fs.readFileSync(process.argv[2]||'index.html','utf8'),origin='https://midnight.test';
const day='2026-12-16',night='2026-12-17',kickoff=Date.parse(day+'T19:30:00+03:00')/1000;
const time=(d,t)=>new Date(d+'T'+t+':00+05:00');
const evening=time(day,'23:58'),midnight=time(night,'00:03'),late=time(night,'00:42');
const game={d:day,o:'Ак Барс',home:false,kickoff,on:true,fin:false,period:3,us:1,them:1,
 ts:evening/1000,goals:[{mine:true,t:310,who:'Егор Сучков',us:1,them:0},{mine:false,t:1490,who:'Нападающий',us:1,them:1}],
 per:{ps:[{p:1,sc:[1,0],v:{sog:[10,7]}}],now:{sog:[22,24]}}};
const final={...game,fin:true,period:4,us:2,x:'ОТ',ts:late/1000,
 goals:[...game.goals,{mine:true,t:3725,who:'Вадим Шипачев',us:2,them:1}],per:{...game.per,now:{sog:[26,25]}}};
const lineup={date:day,opp:game.o,src:'khl',at:kickoff-2400,roster:['Семен Вязовой','Егор Сучков','Вадим Шипачев']};
function documentFor(next){
 // Фиксируем срез до внесения матча в архив. Второй сценарий моделирует игру на следующий день.
 const code=src.replace(/^const GAMES=(.*);/m,(_,json)=>'const GAMES='+JSON.stringify(JSON.parse(json).filter(g=>g.d<day))+';')
  .replace(/^const CAL=(.*);/m,'const CAL='+JSON.stringify([[day,'19:30',game.o,0],[next,'17:00','Адмирал',1]])+';');
 return '<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>'+code+'</body></html>';
}
async function run(browser,{pro=false,tomorrow=false}={}){
 const next=tomorrow?night:'2026-12-19',html=documentFor(next);
 const p=await browser.newPage({viewport:{width:pro?320:390,height:844},timezoneId:'Asia/Yekaterinburg',serviceWorkers:'block',offline:true});
 const errors=[],posts=[];
 p.on('pageerror',e=>errors.push(e.message));
 p.setDefaultTimeout(7000);
 await p.clock.setFixedTime(pro?midnight:evening);
 await p.addInitScript(mode=>{
  const nop=()=>{};
  window.Telegram={WebApp:{initData:'mock',initDataUnsafe:{user:{id:1234}},colorScheme:'light',
   ready:nop,expand:nop,onEvent:nop,setHeaderColor:nop,setBackgroundColor:nop,requestWriteAccess:f=>f(true),
   BackButton:{show:nop,hide:nop,onClick:nop}}};
  Object.assign(localStorage,{'zv-ui':mode,'zv-pro':'yes','zv-team':'sal','zv-onb':'1','zv-lang':'ru'});
 },pro?'pro':'lite');
 // Вторые ответы приходят при возврате в приложение. Проверяем их между
 // нажатием и отпусканием кнопки и во время ввода прогноза без задержек по таймеру.
 const stagger=tomorrow&&!pro;
 let live=game,release,gameCount=0,sealCount=0,releaseGame,releaseSeal;
 const gameGate=new Promise(resolve=>releaseGame=resolve);
 const sealGate=new Promise(resolve=>releaseSeal=resolve);
 const wait=pro?new Promise(r=>release=r):null;
 await p.route('**/*',async route=>{
  const req=route.request(),url=new URL(req.url()),k=url.pathname;
  if(url.origin!==origin)return route.abort();
  if(k==='/')return route.fulfill({contentType:'text/html; charset=utf-8',body:html});
  if(k==='/api/public/live'&&wait)await wait;
  if(stagger&&k==='/api/c/game'&&++gameCount===2)await gameGate;
  if(stagger&&k==='/api/c/gameseal'&&++sealCount===2)await sealGate;
  if(req.method()!=='GET'&&k!=='/api/profiles')posts.push([k,req.postDataJSON()]);
  const json=k==='/api/me'?{id:'1234',goals:false,sub:false,pro:'yes',fav:[]}:
   k==='/api/subscribe'?{goals:true,sub:false}:k==='/api/public/live'?live:k==='/api/public/lineup'?lineup:
   k==='/api/public/chat'?{k:'sal',d:day,home:false,o:game.o,kickoff,from:kickoff-3600,to:kickoff+86400,fin:live.fin,open:true,last:0,msgs:[]}:
   k==='/api/public/chats'?{tabs:{}}:k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:{};
  return route.fulfill({json});
 });
 const go=async hash=>{await p.evaluate(v=>location.hash=v,hash);await p.waitForFunction(v=>location.hash===v,hash)};
 const refresh=()=>p.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));
 const check=async(date,active)=>{
  const selected=active?day:next;
  assert.deepEqual(await p.evaluate(()=>[todayISO,nextDate(),nextRival().when,NEXT_D(),lineupNow(),gameNext()?.d]),
    [date,selected,selected,selected,active,next]);
 };
 await p.goto(origin+'/'+(pro?'':'#games'));
 await p.waitForFunction(()=>!!LINEUP);
 if(pro)release(); // На холодном старте заявка успела прийти до первого ответа табло.
 await p.waitForFunction(()=>LIVE?.on&&lineupNow());
 if(pro){
  await check(night,true);
  await p.locator('#v-plan').waitFor();
  assert.match(await p.locator('#planSeg button').first().innerText(),/Ак Барс/);
  assert.equal(await p.locator('#lineupInfo .bpill.ok').count(),1);
  await p.locator('#zvLive').waitFor();
 }else{
  await check(day,true);
  const feed=p.locator('#zvFeedGames'),stats=feed.locator('[data-part="1"]');
  await feed.locator('button[data-stream="1"]').click();
  assert.match(await stats.innerText(),/22:24/);
  live={...game,ts:midnight/1000,period:4,per:{...game.per,now:{sog:[25,25]}}};
  await p.clock.setFixedTime(midnight);await refresh();
  await p.waitForFunction(()=>LIVE.period===4);
  await check(night,true);
  assert(await stats.isVisible());assert.match(await stats.innerText(),/25:25/);
  assert.match(await p.locator('#gamesBody .hero-t').first().innerText(),/Ак Барс/);
  await go('#game');await p.locator('#zvFeedGame').waitFor();
  const button=p.locator('#tgGoals');
  if(stagger){
   await button.hover();
   await p.mouse.down();
   await p.evaluate(()=>{window.heldButton=document.getElementById('tgGoals');window.prevDocs=GDOCS});
   releaseGame();
   await p.waitForFunction(()=>GDOCS!==window.prevDocs);
   assert(await p.evaluate(()=>window.heldButton.isConnected),'Кнопка исчезла до завершения нажатия');
   await p.mouse.up();
  }else await button.click();
  await p.waitForFunction(()=>TGGOALS===true&&TGSUB===false);
  assert(await p.locator('#tgRemind').isVisible());
  assert.deepEqual(posts,[['/api/subscribe',{goals:true}]]);
  assert.equal(await p.locator('#gSave').isEnabled(),tomorrow);
  const gf=p.locator('#gGf');
  if(stagger){
   await gf.focus();
   await p.evaluate(()=>{window.prevSeal=GSEAL});
   releaseSeal();
   await p.waitForFunction(()=>GSEAL!==window.prevSeal);
   assert(await gf.evaluate(el=>el===document.activeElement),'После обновления рейтинга потерян фокус');
   await p.keyboard.insertText('4');
   await p.evaluate(()=>{window.prevDocs=GDOCS;dispatchEvent(new Event('zv-db-game'))});
   await p.waitForFunction(()=>GDOCS!==window.prevDocs);
   assert(await gf.evaluate(el=>el===document.activeElement&&el.value==='4'),'Ввод прерван новым ответом');
  }else await gf.fill('4');
  await p.locator('#gGa').fill('2');
  assert.deepEqual(await p.evaluate(()=>[GSEL.gf,GSEL.ga,gDraftLoad(GSEL._d).gf,gDraftLoad(GSEL._d).ga]),['4','2','4','2']);
  await go('#chat-'+day);await p.locator('#zcTa').waitFor();
  assert.match(await p.locator('#zcTitle').innerText(),/Ак Барс.*1:1/);
 }
 live=final;await p.clock.setFixedTime(late);
 if(pro)await refresh();else await p.evaluate(()=>zcTick()); // Первым финал видит чат.
 await p.waitForFunction(()=>LIVE?.fin);
 await check(night,false);
 await p.evaluate(snapshot=>applyLive(snapshot),game);
 assert.equal(await p.evaluate(()=>LIVE.fin),true,'Запоздавшее табло отменило финал');
 if(!pro){
  await p.locator('#zcFeed .zc-card.fin').waitFor();
  assert.match(await p.locator('#zcFeed .zc-card.fin h4').innerText(),/1:2/);
  await go('#games');await p.locator('#zvFeedGames.fin').waitFor();
  assert.match(await p.locator('#zvFeedGames [data-part="1"]').innerText(),/26:25/);
  assert.match(await p.locator('#gamesBody .hero-t').first().innerText(),/Адмирал/);
  await go('#game');await p.locator('#gGf').waitFor();
  assert.equal(await p.locator('#gSave').isEnabled(),tomorrow);
  assert.deepEqual(await p.evaluate(()=>[GSEL._d,GSEL.gf,GSEL.ga]),[next,'4','2']);
 }
 assert.deepEqual(errors,[]);
 await p.context().close();
 console.log('OK midnight',pro?'Pro':'Lite',next);
}
(async()=>{
 const b=await chromium.launch();
 try{for(const opts of [{},{tomorrow:true},{pro:true}])await run(b,opts)}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
