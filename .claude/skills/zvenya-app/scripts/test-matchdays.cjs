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
 await p.route('**/*',r=>{
  const req=r.request(),u=new URL(req.url()),k=u.pathname;
  if(u.origin!==origin)return r.abort();
  if(k==='/')return r.fulfill({body:html,contentType:'text/html; charset=utf-8'});
  if(k==='/api/public/matchdays'){
   calls++;assert.equal(req.method(),'GET');
   return offline?r.fulfill({status:503,json:{}}):r.fulfill({json:{days}})
  }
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
 await click('.d-our summary');await L('.d-goals').waitFor();
 assert.match(await L('.d-mini').innerText(),/34:22/);
 assert.equal(await p.locator('.d-goals>div').count(),3);
 await snap('details');
 await click('[data-dleague="1"]');await click('.d-game summary');
 assert.match(await L(day).innerText(),en?/Time TBD/i:/Время уточняется/);
 await click('[data-dleague="2"]');assert.equal(await p.locator('.d-game').count(),1);
 await click('[data-dleague="0"]');await click('[data-dstep="1"]');await L('.d-blank').waitFor();
 await click('.d-blank button');assert.match(await L(day).innerText(),/21:10/);
 await click('#dateTitle');await click('[data-dm="1"]');await snap('month');
 await click('[data-dpick="2027-01-02"]');assert.match(await L(day).innerText(),/20:00/);
 await click('#dateTitle');await click('.d-foot [data-dpick]');assert.equal(await p.locator('.d-game').count(),2);
 assert.equal(calls,1);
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
 console.log('OK',width,lang,theme,'calendar, cache, legacy team, players Lite/Pro, Telegram game');
}
(async()=>{
 const b=await chromium.launch();
 try{await run(b,390,'ru','light');await run(b,320,'en','dark');assert.deepEqual(errors,[])}
 finally{await b.close()}
})().catch(e=>{console.error(e,errors);process.exitCode=1});
