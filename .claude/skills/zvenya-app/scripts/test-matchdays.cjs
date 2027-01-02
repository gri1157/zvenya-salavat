// Telegram Mini App без внешних запросов. Календарь, переключение экранов и обе кнопки заявки.
'use strict';
const {chromium}=require('playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const [file='index.html',out]=process.argv.slice(2),origin='https://matchdays.test';
const html='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+fs.readFileSync(file,'utf8')+'</body></html>';
const first='2026-12-19',sal='Салават Юлаев';
const archive=['16:30',sal,'Адмирал','Уфа',[[2,1],'ОТ',[[1,0],[0,0],[0,1],[1,0]],[34,22],
  [[755,0,'Шипачёв',['Жаровский','Алалыкин'],'БОЛ'],[3448,1,'Шулак',['Муранов'],'БОЛ'],[3780,0,'Цулыгин',['Алалыкин'],'РАВ']],false]];
const days={
 [first]:[[archive,['19:30','Авангард','Трактор','Омск',null]],[['','Торос','Молот','',null]],[['17:30','Толпар','Реактор','Уфа',null]]],
 '2026-12-21':[[['21:10','Динамо Мн',sal,'Минск',null]],[],[]],
 '2027-01-02':[[['20:00','Ак Барс','Трактор','Казань',null]],[],[]]
};
if(out)fs.mkdirSync(out,{recursive:true});
const errors=[];
async function run(b,width,lang,theme){
 const p=await b.newPage({viewport:{width,height:852},isMobile:true,hasTouch:true,timezoneId:'America/New_York',serviceWorkers:'block'});
 p.setDefaultTimeout(5700);
 p.on('pageerror',e=>errors.push(e.message));
 await p.clock.setFixedTime(new Date('2026-12-18T20:15:00Z')); // В Уфе уже 19-е.
 const en=lang==='en';
 await p.addInitScript(({lang,theme})=>{
  const noop=()=>{};
  window.Telegram={WebApp:{initData:'local-test',initDataUnsafe:{user:{id:1234,first_name:'QA'}},colorScheme:theme,
   ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,
   HapticFeedback:{impactOccurred:noop,notificationOccurred:noop,selectionChanged:noop},BackButton:{show:noop,hide:noop,onClick:noop}}};
  if(!localStorage.getItem('zv-onb'))Object.assign(localStorage,{'zv-ui':'lite','zv-team':'nat','zv-pro':'yes','zv-onb':'1','zv-lang':lang,'zv-theme':theme});
 },{lang,theme});
 let calls=0,offline=false;
 const plan=structuredClone(days);
 await p.route('**/*',r=>{
  const req=r.request(),u=new URL(req.url()),k=u.pathname;
  if(u.origin!==origin)return r.abort();
  if(k==='/')return r.fulfill({body:html,contentType:'text/html; charset=utf-8'});
  if(k==='/api/public/matchdays'){
   calls++;assert.equal(req.method(),'GET');
   return offline?r.fulfill({status:503,json:{}}):r.fulfill({json:{days:plan}})
  }
  if(k.startsWith('/api/public/matchdays/'))return offline?r.fulfill({status:503,json:{}}):r.fulfill({json:{game:null,pending:false,stale:false}});
  if(req.method()!=='GET'&&k!=='/api/profiles')errors.push(k);
  const json=k==='/api/me'?{id:'1234',pro:'yes',fav:[]}:k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:k==='/api/public/chats'?{tabs:{}}:{};
  return r.fulfill({json})
 });
 const L=s=>p.locator(s).first(),click=s=>L(s).click();
 const pick='#v-games [data-team=days]',day='#dayView';
 const snap=async name=>{
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Переполнение страницы '+name);
  assert(await L(day).evaluate(d=>d.scrollWidth<=d.clientWidth+1),'Переполнение календаря '+name);
  if(out)await p.screenshot({path:path.join(out,name+'-'+lang+'-'+width+'.png'),animations:'disabled'})
 };
 await p.goto(origin+'/?team=nat#games?tgWebAppData=test');
 await L('#v-games [data-team=sal][aria-pressed=true]').waitFor();
 assert.equal(calls,0);assert.equal(await p.locator('[data-team=nat]').count(),0);
 await click(pick);await L('#dateTitle').waitFor();
 assert.equal(await L('.d-week [aria-pressed=true]').getAttribute('data-dpick'),first);
 assert.equal(await p.locator('.d-game').count(),2);
 await snap('calendar');
 const back=()=>click('[data-dayback]');
 await click('.d-our summary');await L('#dayDetail').waitFor();
 assert.deepEqual(await p.locator('[data-key=sog] b').allTextContents(),['34','22']);
 await click('[data-dt="1"]');
 assert.equal(await p.locator('.dc-entry').count(),3);
 await snap('details');await back();
 await click('[data-dleague="1"]');await click('.d-game summary');
 // Переход открывает экран сразу. Дождаться ответа, а не проверять промежуточный индикатор.
 const unknown=en?/Time TBD/i:/Время уточняется/;
 await p.locator('#dayDetail .d-status').filter({hasText:unknown}).waitFor();
 assert.match(await L('#dayDetail').innerText(),unknown);await back();
 await click('[data-dleague="2"]');assert.equal(await p.locator('.d-game').count(),1);
 await click('[data-dleague="0"]');await click('[data-dstep="1"]');await L('.d-blank').waitFor();
 await click('.d-blank button');assert.match(await L(day).innerText(),/21:10/);
 await click('#dateTitle');await click('[data-dm="1"]');await snap('month');
 await click('[data-dpick="2027-01-02"]');assert.match(await L(day).innerText(),/20:00/);
 await click('#dateTitle');await click('.d-foot [data-dpick]');assert.equal(await p.locator('.d-game').count(),2);
 assert.equal(calls,1);
 const game=plan[first][0][1],match='.d-game:not(.d-our)';
 game[0]='00:45';
 game[4]=[[0,0],'1',[],[],[],true];
 const refresh=async()=>p.evaluate(()=>window.dispatchEvent(new Event('online')));
 await refresh();await L(match+' .d-live').waitFor();await click(match+' summary');
 assert.match(await L(match+' .d-location').textContent(),en?/Period 1/:/Идёт 1-й период/);
 const getScore=()=>p.locator(match+' .d-club b').allTextContents();
 assert.deepEqual(await getScore(),['0','0']);
 game[4]=[[1,0],'2',[[0,0],[1,0]],[],[],true];
 // Запрос должен сработать сам на открытой странице. Другие вкладки не трогаем.
 await p.clock.setFixedTime(new Date('2026-12-18T20:15:24Z'));
 await p.waitForFunction(s=>document.querySelector(s)?.textContent==='1',match+' .d-club b',{timeout:12000});
 assert.deepEqual(await getScore(),['1','0']);
 assert(await L(match).evaluate(d=>d.open),'Обновление закрыло игру');
 await snap('live');
 offline=true;await refresh();await L('[data-dayretry]').waitFor();
 assert.deepEqual(await getScore(),[]);assert.equal(await p.locator('.d-live').count(),0);
 assert.match(await L(match+' .d-location').textContent(),en?/Score unavailable/:/Нет свежего счёта/);
 assert.equal(await p.locator('.d-our .d-club b').count(),2);
 game[4]=[[1,2],'ОТ',[[0,0],[1,0],[0,1],[0,1]],[],[],false];
 offline=false;await click('[data-dayretry]');await p.waitForFunction(()=>!document.querySelector('[data-dretry]'));
 assert.deepEqual(await getScore(),['1','2']);
 assert.equal(await p.locator('.d-live').count(),0);
 assert.match(await L(match+' .d-location').textContent(),en?/Overtime/:/Овертайм/);
 await click('#v-games [data-team=toros]');await L(day).waitFor({state:'hidden'});
 await click(pick);assert.equal(await p.evaluate(()=>localStorage.getItem('zv-team')),'toros');
 offline=true;await p.reload();await click(pick);await L('[data-dretry]').waitFor();
 assert.equal(await p.locator('.d-game').count(),2);await p.waitForFunction(()=>document.querySelector('#dayView [data-dretry]'));
 offline=false;await click('[data-dretry]');await L('[data-dretry]').waitFor({state:'hidden'});
 await click('#v-games [data-team=sal]');
 await p.goto(origin+'/#players');await click('#liteTable [data-id]');await L('#sheet').waitFor();
 assert.equal(await p.locator('[data-cmpwith],#cmpA,#cmpB,#duel').count(),0);
 assert.equal(await p.locator('#v-players [data-team]').count(),3);
 await p.evaluate(()=>{localStorage.setItem('zv-ui','pro')});await p.goto(origin+'/?pro=1#plr');
 await L('#plrFocus input[type=range]').waitFor();await click('#plrFocus .period-profile');await L('#sheet').waitFor();
 assert.equal(await p.locator('[data-cmpwith],#cmpA,#cmpB,#duel').count(),0);
 await p.goto(origin+'/#game?tgWebAppData=test');await L('#v-game').waitFor();
 assert.equal(await p.evaluate(()=>localStorage.getItem('zv-ui')),'pro');
 await p.close();
 console.log('OK',width,lang,theme,'calendar, live, offline, final, cache, legacy team, players Lite/Pro, Telegram game');
}
async function compact(b){
 const p=await b.newPage({viewport:{width:390,height:844},isMobile:true,timezoneId:'America/New_York',serviceWorkers:'block'});
 p.setDefaultTimeout(5500);
 p.on('pageerror',e=>errors.push(e.message));
 await p.clock.install({time:new Date('2026-12-18T20:15:00Z')});
 await p.addInitScript(()=>{
  const noop=()=>{};
  window.Telegram={WebApp:{initData:'',initDataUnsafe:{},ready:noop,expand:noop,onEvent:noop,
   setHeaderColor:noop,setBackgroundColor:noop,BackButton:{show:noop,hide:noop,onClick:noop}}};
  Object.assign(localStorage,{'zv-ui':'lite','zv-onb':'1','zv-lang':'ru'});
 });
 const plan=structuredClone(days),base='/api/public/matchdays',pick='#v-games [data-team=days]';
 plan[first][0][1][0]='01:16';
 const requests=[];let loads=0,mode='ok',release,held;
 function hold(){mode='hold';held=new Promise(resolve=>{release=resolve})}
 await p.route('**/*',async r=>{
  const req=r.request(),u=new URL(req.url());
  if(u.origin!==origin)return r.abort();
  if(u.pathname==='/'){loads++;return r.fulfill({body:html,contentType:'text/html; charset=utf-8'})}
  if(u.pathname!==base)return r.fulfill({json:{}});
  const d=u.searchParams.get('date'),tag=req.headers()['if-none-match'];
  requests.push({d,tag});
  if(req.method()!=='GET'||!d)errors.push('Expected calendar GET with date');
  const counts=Object.fromEntries(Object.entries(plan).map(([day,lg])=>[day,lg.map(a=>a.length)]));
  const body={days:{[d]:plan[d]||[[],[],[]]},counts};
  const headers={ETag:'W/"'+d+'"'};
  if(mode==='hold')await held;
  else if(mode==='same')return r.fulfill({status:304,headers});
  else if(mode==='bad')return r.fulfill({json:{days:{[first]:plan[first]},counts},headers});
  return r.fulfill({json:body,headers})
 });
 const click=s=>p.locator(s).first().click(),ready=s=>p.locator(s).first().waitFor();
 const refresh=()=>p.evaluate(()=>window.dispatchEvent(new Event('online')));
 const requested=()=>p.waitForRequest(r=>r.url().startsWith(origin+base+'?'));
 await p.goto(origin+'/#games');
 await click(pick);await ready('.d-game');
 await p.clock.pauseAt(new Date(await p.evaluate(()=>Date.now())+500));
 assert.deepEqual(requests,[{d:first,tag:undefined}]);
 assert.deepEqual(await p.locator('[data-dleague] span').allTextContents(),['2','1','1']);
 await click('[data-dleague="2"]');await click('[data-dleague="0"]');assert.equal(requests.length,1);
 // Тайм-аут и восстановление из подтверждённого снимка. Не ждём обычного интервала опроса.
 hold();
 const slow=requested();await refresh();await slow;
 await p.clock.fastForward(9100);await ready('[data-dretry]');
 release();mode='same';
 const n=requests.length;
 await p.clock.fastForward(2900);assert.equal(requests.length,n);
 await p.clock.fastForward(2200);
 await p.locator('[data-dretry]').waitFor({state:'hidden'});
 assert.equal(requests.length,n+1);assert.equal(requests.at(-1).tag,'W/"'+first+'"');
 assert.equal(await p.locator('.d-game').count(),2);
 await p.clock.fastForward(65000);
 await p.locator('.d-location').filter({hasText:'Счёт уточняется'}).waitFor({state:'attached'});
 // Счётчики, стрелки и календарь остаются доступны при медленном ответе за другую дату.
 hold();const old=requested();await click('[data-dpick="2026-12-21"]');await old;
 await ready('.d-blank');assert.match(await p.locator('.d-blank').innerText(),/Загружаем/);
 assert.match(await p.locator('#dayView .d-count').innerText(),/1 матч/);
 mode='ok';await click('#dateTitle');await click('[data-dm="1"]');await click('[data-dpick="2027-01-02"]');
 await ready('[data-fixture="Ак Барс|Трактор"]');release();
 assert.equal(requests.at(-1).tag,undefined);
 await click('#dateTitle');await click('.d-foot [data-dpick]');
 await p.locator('[data-dretry]').waitFor({state:'hidden'});await ready('.d-our');
 assert.equal(requests.at(-1).d,first);
 // Чужая дата не заменяет выбранную и не выдаётся за пустой игровой день.
 mode='bad';await click('[data-dpick="2026-12-21"]');await ready('[data-dretry]');
 assert.equal(await p.locator('.d-game').count(),0);
 assert.match(await p.locator('.d-blank').innerText(),/Не удалось загрузить/);
 mode='ok';await click('[data-dretry]');await ready('[data-fixture="Динамо Мн|Салават Юлаев"]');
 hold();const empty=requested();await click('[data-dstep="-1"]');await empty;
 assert.match(await p.locator('.d-blank').innerText(),/Загружаем/);
 await p.evaluate(()=>dispatchEvent(new Event('offline')));release();
 await ready('[data-dretry]');assert.equal(await p.locator('.d-blank [data-dpick]').count(),0);
 mode='ok';await refresh();await ready('.d-blank [data-dpick]');
 assert.equal(loads,1);
 await p.close();
 console.log('OK compact, date, ETag, timeout, recovery, stale response, single load');
}
// Подмена часов Playwright отключает Performance API. Этот замер использует часы браузера.
async function timing(b){
 const p=await b.newPage({serviceWorkers:'block'});
 p.setDefaultTimeout(5500);
 p.on('pageerror',e=>errors.push(e.message));
 await p.addInitScript(()=>Object.assign(localStorage,{'zv-ui':'lite','zv-onb':'1'}));
 await p.route('**/*',r=>{
  const req=r.request(),u=new URL(req.url());
  if(u.origin!==origin)return r.abort();
  if(u.pathname==='/')return r.fulfill({body:html,contentType:'text/html; charset=utf-8'});
  if(u.pathname!=='/api/public/matchdays')return r.fulfill({json:{}});
  const d=u.searchParams.get('date'),headers={ETag:'W/"timing"'};
  if(req.headers()['if-none-match']===headers.ETag)return r.fulfill({status:304,headers});
  return r.fulfill({json:{days:{[d]:days[first]},counts:{[d]:[2,1,1]}},headers});
 });
 await p.goto(origin+'/#games');
 await p.locator('#v-games [data-team=days]').click();await p.locator('.d-our').waitFor();
 const check=status=>p.waitForFunction(s=>{
  const entries=performance.getEntriesByName('lite-matchdays'),m=entries[0];
  return entries.length===1&&m.detail.status===s&&!m.detail.failed&&m.duration>=m.detail.headersMs;
 },status,{timeout:5000});
 await check(200);
 await p.evaluate(()=>dispatchEvent(new Event('online')));
 await check(304);
 await p.close();
}
(async()=>{
 const b=await chromium.launch();
 try{await compact(b);await timing(b);await run(b,390,'ru','light');await run(b,320,'en','dark');assert.deepEqual(errors,[])}
 finally{await b.close()}
})().catch(e=>{console.error(e,errors);process.exitCode=1});
