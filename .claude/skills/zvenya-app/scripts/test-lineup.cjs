// node .claude/skills/zvenya-app/scripts/test-lineup.cjs index.html [папка для снимков]
// Сценарии с локальным Telegram, тестовой заявкой и ответами без внешних запросов.
'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const [file='index.html',out]=process.argv.slice(2),origin='https://lineup.test';
const source=fs.readFileSync(file,'utf8');
// В тестовой странице воспроизводим утро до игры. В рабочем архиве матч уже может быть сыгран.
const day='2026-12-16',opp='Ак Барс';
const fixture=source.replace(/^const GAMES=(.*);/m,(_,json)=>'const GAMES='+JSON.stringify(JSON.parse(json).filter(g=>g.d<day))+';')
 .replace(/^const CAL=(.*);/m,'const CAL='+JSON.stringify([[day,'19:30',opp,0]])+';');
const html='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+fixture+'</body></html>';
const time=new Date(day+'T10:00:00+05:00'),at=time.getTime()/1000;
const dateText=d=>d.split('-').reverse().join('.');
const earlier=new Date(time.getTime()-86400000).toISOString().slice(0,10);
const common={date:day,opp,at,src:'khl',sources:['khl','sports'],revision:1,changes:[]};
const units={
 g:['Семен Вязовой','Иван Бочаров'],
 f:[['Егор Сучков','Вадим Шипачев','Данил Алалыкин'],['Мэттью Маджо','Джек Родуолд','Девин Броссо'],
    ['Александр Жаровский','Максим Загребин','Алан Шайхлисламов'],['Артём Горшков','Владислав Ефремов','Максим Кузнецов']],
 d:[['Александр Алексеев','Никита Зоркин'],['Ярослав Цулыгин','Евгений Кулик'],['Дин Стюарт','Сергей Варлов'],['Руслан Педан']]
};
const roster=[...units.g,...units.f.flat(),...units.d.flat()];
const compact={...common,roster,starters:[units.g[0],...units.f[0],...units.d[0]]};
const grouped={...compact,revision:2,units,changes:['Опубликованы звенья']};
const full={...common,...units,revision:3,src:'hcsu61',sources:['hcsu61','khl'],cap:{'Вадим Шипачев':'К'},changes:['Вратари — Семен Вязовой, Иван Бочаров','1-е звено — Егор Сучков, Вадим Шипачев, Данил Алалыкин']};
const errors=[];
async function run(b,{width,lang,theme,mode}){
 const p=await b.newPage({viewport:{width,height:844},isMobile:true,hasTouch:true,timezoneId:'Asia/Yekaterinburg',serviceWorkers:'block'});
 p.setDefaultTimeout(6000);
 p.on('pageerror',e=>errors.push(e.message));
 await p.clock.setFixedTime(time);
 const en=lang==='en',pro=mode==='pro',hash='#lineup-'+day;
 await p.addInitScript(({mode,lang,theme,start})=>{
  const noop=()=>{};
  window.Telegram={WebApp:{initData:'local-test',initDataUnsafe:{user:{id:1234,first_name:'QA'},start_param:start},colorScheme:theme,
   ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,
   HapticFeedback:{impactOccurred:noop,notificationOccurred:noop,selectionChanged:noop},
   BackButton:{show:noop,hide:noop,onClick:fn=>window.qaBack=fn}}};
  Object.assign(localStorage,{'zv-ui':mode,'zv-pro':'yes','zv-onb':'1','zv-lang':lang,'zv-theme':theme});
 },{mode,lang,theme,start:pro?hash.slice(1):''});
 let payload=compact,status=200,requests=0;
 await p.route('**/*',async r=>{
  const req=r.request(),url=new URL(req.url()),k=url.pathname;
  if(url.origin!==origin)return r.abort();
  if(k==='/')return r.fulfill({contentType:'text/html; charset=utf-8',body:html});
  if(k==='/api/public/lineup'){requests++;return r.fulfill({json:payload,status})}
  if(req.method()!=='GET'&&k!=='/api/profiles')errors.push(k);
  const json=k==='/api/me'?{id:'1234',pro:'yes',fav:[]}:k==='/api/public/chat'?
   {k:'sal',d:day,home:false,o:opp,kickoff:at+3600,from:at-600,to:at+7200,open:true,msgs:[],last:0}:
   k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:k==='/api/public/chats'?{tabs:{}}:{};
  return r.fulfill({json});
 });
 const go=async h=>{await p.evaluate(v=>location.hash=v,h);await p.waitForFunction(v=>location.hash===v,h)};
 const change=async(v,code=200)=>{payload=v;status=code;await p.evaluate(()=>lineupTick())};
 const box=p.locator('#lineupInfo'),details=box.locator('details'),sel=p.locator('#boardSel');
 const snap=async tag=>{
  assert(await box.evaluate(el=>el.scrollWidth<=el.clientWidth+1),'Переполнение блока '+tag);
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Переполнение страницы '+tag);
  if(out){await box.scrollIntoViewIfNeeded();await p.screenshot({path:path.join(out,'lineup-'+mode+'-'+lang+'-'+tag+'.png'),animations:'disabled'})}
 };
 await p.goto(origin+'/'+(pro?'#match':hash+'?tgWebAppData=demo'));
 await p.waitForFunction(d=>location.hash==='#lineup-'+d&&LINEUP?.date===d,day);
 await box.waitFor();
 assert.equal(await p.evaluate(()=>nextDate()),day,'Заявка должна относиться к предстоящей игре');
 assert.equal(await p.locator('html').getAttribute('data-ui'),mode);
 assert.match(await box.innerText(),en?/Lines not announced/:/Без распределения по звеньям/);
 assert.match(await box.innerText(),en?/Starters/:/В старте/);
 assert.match(await box.innerText(),/Sports\.ru/);
 assert(await details.evaluate(el=>el.open));
 assert.equal(await box.locator('.lu-roster li').count(),roster.length);
 assert(!await p.evaluate(()=>!!STATE.LU.match));
 await snap('roster');
 await change(grouped);
 assert.match(await box.innerText(),en?/Positions within lines not specified/:/Без указания позиций в звене/);
 assert.match(await box.innerText(),en?/Pair 1/:/Пара 1/);
 assert(!await p.evaluate(()=>!!STATE.LU.match));
 await snap('units');
 await change(full);
 assert.equal(await sel.inputValue(),'match');
 assert.match(await box.innerText(),/@hcsu61/);
 assert.match(await box.innerText(),en?/Update 3/:/Обновление 3/);
 if(en){
  assert.doesNotMatch(await box.innerText(),/[а-яё]/i);
  assert.doesNotMatch(await p.locator('#bChgP').innerText(),/[а-яё]/i);
 }
 assert.equal(await p.locator('#fives [data-id]').count(),roster.length-2);
 assert.equal(await p.locator('#fives .slot.out').count(),0);
 assert.equal(await p.locator('#gRow [data-gk]').count(),2);
 assert.equal(await box.locator('details .lu-person').count(),roster.length);
 assert.match(await box.locator('details .lu-person').first().innerText(),/^35 /);
 assert.match(await box.locator('details .lu-person[data-id]').first().innerText(),/^72 /);
 await snap('lines');
 await change(grouped); // Запоздавшее исправление не отменяет более новую версию.
 assert.equal(await sel.inputValue(),'match');
 await change({},503);
 assert.match(await box.innerText(),en?/last known/:/последняя известная/);
 assert.equal(await sel.inputValue(),'match');
 await change({...full,g:['Иван Новичков',units.g[1]]});
 assert.equal(await p.locator('#gRow .slot').count(),2);
 assert.equal(await p.locator('#gRow .slot').first().getAttribute('data-gk'),null);
 await change(full);
 await p.locator('#toMineBtn').tap();
 const saved=()=>p.evaluate(()=>JSON.parse(localStorage.zv4).mine),mine=await saved();
 assert(mine?.f?.length);
 const revised={...full,revision:4,src:'se',f:[['Глеб Кузьмин','Вадим Шипачев','Данил Алалыкин'],...units.f.slice(1)],changes:['В заявке — Глеб Кузьмин','Вне заявки — Егор Сучков']};
 await change(revised);
 assert.deepEqual(await saved(),mine);
 assert.equal(await sel.inputValue(),'mine');
 assert.match(await box.innerText(),en?/Sport-Express/:/Спорт-Экспресс/);
 assert.match(await box.innerText(),en?/Added/:/В заявке/);
 assert(await details.evaluate(el=>el.open));
 await snap('mine');
 if(!pro){
  await go('#game');await p.locator('#gGf').fill('4');await p.locator('#gGa').fill('2');
  const read=()=>p.evaluate(()=>[JSON.stringify(GSEL),localStorage.getItem(gDraftKey(GSEL._d))]);
  const before=await read();assert(before[1]);
  await change({...compact,revision:5});
  assert.deepEqual(await read(),before);
  assert.equal(await p.locator('#gGa').inputValue(),'2');
  assert(await p.locator('#gGa').evaluate(el=>document.activeElement===el),'Обновление прервало ввод счёта');
  await go('#chat-'+day);
  const link=p.locator('#zcFeed a.zc-btn[href="'+hash+'"]');
  await link.tap();await box.waitFor();
  assert.equal(await sel.inputValue(),'mine');
  assert.deepEqual(await saved(),mine);
  await go('#board');await p.waitForFunction(()=>!document.querySelector('#lineupInfo details').open);
  await p.locator('button[data-bs="match"]').tap();
  assert(await details.evaluate(el=>el.open));
  await p.locator('button[data-bs="model"]').tap();
  await change({...full,revision:6});assert.equal(await sel.inputValue(),'model');
 }
 await go('#lineup-'+earlier);
 await p.waitForFunction(d=>document.getElementById('lineupInfo').dataset.target===d,earlier);
 assert((await box.innerText()).includes(dateText(earlier)));
 assert.match(await box.innerText(),en?/Unavailable/:/Недоступна/);
 assert.equal(await box.locator('.bpill.ok').count(),0);
 assert.equal(await box.locator('a').getAttribute('href'),hash);
 await change({});
 assert.equal(await box.locator('.bpill.ok').count(),0);
 await change({...compact,date:earlier});
 assert.equal(await box.locator('.bpill.ok').count(),0);
 assert.equal(await p.locator('button[data-bs="match"]').getAttribute('aria-disabled'),'true');
 await go(hash);
 await change({...compact,roster:['<img src=x onerror=alert(1)>']});
 assert.equal(await box.locator('.lu-roster li').count(),1);
 assert.equal(await box.locator('img').count(),0);
 assert.deepEqual(await saved(),mine);
 assert(requests>5);await p.context().close();
 console.log('OK lineup',mode,width,lang,theme);
}
(async()=>{
 if(out)fs.mkdirSync(out,{recursive:true});
 const b=await chromium.launch();
 try{
  for(const opts of [{mode:'lite',width:390,lang:'ru',theme:'light'},{mode:'pro',width:320,lang:'en',theme:'dark'}])await run(b,opts);
  assert.deepEqual(errors,[]);
 }finally{await b.close()}
})().catch(e=>{console.error(e,errors);process.exitCode=1});
