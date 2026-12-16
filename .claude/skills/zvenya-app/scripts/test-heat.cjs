// node .claude/skills/zvenya-app/scripts/test-heat.cjs index.html [папка снимков]
// Проверка карты из опубликованных протоколов. Telegram и ответы сервера имитируются локально.
'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const [file='index.html',out]=process.argv.slice(2),origin='https://shot-map.test';
const source=fs.readFileSync(file,'utf8');
const html='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+source+'</body></html>';
const read=key=>{
 const m=source.match(new RegExp('^const '+key+'=(.*);','m'));
 assert(m,'Не найдена таблица '+key);
 return JSON.parse(m[1]);
};
const maps=read('SHOT_MAP'),league=read('LGM'),club='Салават Юлаев',reference='2026-12-06';
const games=league.g.map(row=>Object.fromEntries(league.c.map((k,i)=>[k,row[i]]))).filter(g=>g.h===club||g.a===club);
const dates=Object.keys(maps).sort(),all=dates.flatMap(d=>maps[d].shots);
const day=dates.includes(reference)?reference:dates.at(-1);
const totals=(rows,side,period=0)=>{
 const list=rows.filter(s=>s[0]===side&&(!period||s[1]===period));
 return [list.length,list.filter(s=>s[3]).length];
};
function verifyProtocols(){
 if(games.some(g=>g.d===reference))assert(maps[reference],'Пропала карта матча с «Северсталью»');
 for(const d of dates){
  const {shots}=maps[d],game=games.find(g=>g.d===d);
  assert(game&&shots.length,'Нет протокола или бросков '+d);
  for(const [side,period,,goal,x,y,,,playerId] of shots){
   assert(Number.isSafeInteger(playerId)&&playerId>0,'ID КХЛ '+d);
   assert([0,1].includes(side)&&[1,2,3,4].includes(period)&&[0,1].includes(goal),'Событие '+d);
   assert(Number.isFinite(x)&&Number.isFinite(y)&&x>=0&&x<=1000&&y>=0&&y<=500,'Координаты '+d);
  }
  for(const side of [0,1]){
   const key=(game.h===club)===(side===0)?'h':'a';
   // В счёте матча бывает решающий буллит. На карте сверяем только периоды и ОТ.
   assert.equal(totals(shots,side)[0],game[key+'sh'],d+' '+key+' в створ');
   for(const p of [1,2,3,4]){
    assert.equal(totals(shots,side,p)[1],game[key+(p===4?'ot':'p'+p)],d+' '+key+' период '+p);
   }
  }
 }
 if(maps[reference]){
  const {shots,id}=maps[reference];
  assert.equal(id,902348);
  assert.deepEqual([0,1,2,3,4].map(p=>[0,1].map(side=>totals(shots,side,p)[0])),[[27,37],[7,9],[6,16],[14,12],[0,0]]);
  assert.deepEqual(totals(shots.filter(s=>s[6]===72&&s[7].includes('Сучков')),0),[2,1]);
 }
 console.log('OK KHL shot maps',dates.length,'games',all.length,'shots on goal');
}

const errors=[];
async function open(browser,{width,lang,theme,access='yes',guest=false,lite=false}){
 const p=await browser.newPage({viewport:{width,height:width===320?640:844},isMobile:true,hasTouch:true,timezoneId:'Asia/Yekaterinburg',serviceWorkers:'block'});
 p.setDefaultTimeout(6000);p.on('pageerror',e=>errors.push(e.message));
 await p.addInitScript(({lang,theme,guest,lite})=>{
  const noop=()=>{};
  window.Telegram={WebApp:{initData:'test-only',initDataUnsafe:{user:{id:12345,first_name:'QA'}},colorScheme:theme,
   ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,
   HapticFeedback:{impactOccurred:noop,notificationOccurred:noop,selectionChanged:noop},
   BackButton:{show:noop,hide:noop,onClick:fn=>window.qaBack=fn}}};
  Object.assign(localStorage,{'zv-lang':lang,'zv-theme':theme,'zv-onb':'1','zv-ui':lite?'lite':'pro','zv-pro':'yes','zv-guest':guest?'1':'0'});
 },{lang,theme,guest,lite});
 let release;
 const gate=new Promise(done=>{release=done});
 await p.route('**/*',async route=>{
  const req=route.request(),url=new URL(req.url()),k=url.pathname;
  if(url.origin!==origin)return route.abort();
  if(k==='/')return route.fulfill({contentType:'text/html; charset=utf-8',body:html});
  if(k==='/api/me'){assert.equal(req.headers()['x-tg-init'],'test-only');await gate}
  if(req.method()!=='GET'&&k!=='/api/profiles')errors.push(req.method()+' '+k);
  return route.fulfill({json:k==='/api/me'?{pro:access,id:'12345',fav:[]}:k==='/api/leagues'?{leagues:[]}:
   k.startsWith('/api/c/')?{docs:[]}:k==='/api/public/chats'?{tabs:{}}:{}});
 });
 const me=p.waitForResponse(origin+'/api/me');
 await p.goto(origin+'/#match-dynamics');
 const early=await p.locator('#v-dynamics [data-a^="heat"],.hm-ice').count();
 release();await (await me).finished();
 assert.equal(early,0,'Карта доступна до ответа /me');
 return p;
}
async function check(browser,opts){
 const p=await open(browser,opts),q=sel=>p.locator('#v-dynamics').locator(sel);
 const button=a=>q('button[data-a="'+a+'"]').first(),tap=a=>button(a).tap();
 const ice=q('.hm-ice'),game=q('select[data-hm="game"]'),player=q('select[data-hm="player"]');
 const back=()=>p.evaluate(()=>window.qaBack());
 const kpi=async(expected,label)=>{
  const number=async sel=>{
   const raw=(await q(sel).innerText()).replace(/\s/g,'');assert.match(raw,/^\d+$/,label);
   return Number(raw);
  };
  assert.deepEqual([await number('.hm-total'),await number('.hm-goals')],expected,label);
 };
 const checkView=async label=>{
  const text=await q('.phone').innerText();
  assert.doesNotMatch(text,/\b(?:NaN|Infinity|undefined)\b|\[object Object\]/);
  if(opts.lang==='en')assert.doesNotMatch(text,/[а-яё]/i,label);
  for(const selector of ['.phone','.scroll','.page'])assert(await q(selector).evaluate(el=>el.scrollWidth<=el.clientWidth+1),label+' overflow '+selector);
  const rect=await ice.boundingBox();
  assert(rect&&rect.width>160&&rect.height>75&&rect.x>=-1&&rect.x+rect.width<=opts.width+1,label+' ice');
  if(out){await ice.scrollIntoViewIfNeeded();await p.screenshot({path:path.join(out,'heat-'+opts.width+'-'+opts.lang+'-'+label+'.png'),animations:'disabled'})}
 };
 await q('dialog.phone[open] .page').waitFor();
 await tap('heat');await game.waitFor();
 await game.selectOption('');await tap('hs:0');await tap('hp:0');
 await kpi(totals(all,0),'Все матчи');
 await checkView('season');
 await tap('hs:1');await kpi(totals(all,1),'Соперники');
 if(all.some(s=>s[1]===4)){await tap('hp:4');await kpi(totals(all,1,4),'Овертайм');await tap('hp:0')}
 await game.selectOption(day);
 const shots=maps[day].shots;
 if(day===reference){
  await tap('hs:0');await tap('hm:2');await tap('ha:0');
  const point=shots.find(s=>s[2]===2675&&s[3]===1);
  assert.deepEqual(point.slice(4,7),[900,208,72]);
  const rect=await ice.boundingBox();
  await ice.tap({position:{x:(1-point[5]/500)*rect.width,y:(point[4]/500-1)*rect.height}});
  await q('.hm-detail').waitFor();
  assert.match(await q('.hm-detail').innerText(),/44:35/);
  if(opts.lang==='ru')assert.match(await q('.hm-detail').innerText(),/Сучков/);
  await checkView('goal-focus');
  await tap('ep:'+day+':2');await q('.ephero').waitFor();await back();
  assert.match(await q('.hm-detail').innerText(),/44:35/);
  await tap('hd');await tap('hm:0');
  await ice.focus();await p.keyboard.press('ArrowRight');await q('.hm-detail').waitFor();
  await tap('hd');await tap('hs:1');
 }
 for(const side of [1,0]){
  await tap('hs:'+side);
  for(const period of [1,2,3,4,0]){
   await tap('hp:'+period);
   await kpi(totals(shots,side,period),day+' side '+side+' period '+period);
  }
 }
 await tap('ha:0');await tap('hm:0');await checkView('density');
 const surface=()=>ice.screenshot({animations:'disabled'});
 const density=await surface();
 await tap('hm:1');await checkView('points');
 const points=await surface();
 assert(!density.equals(points),'Карта не изменилась при переключении на точки');
 await tap('hm:2');await checkView('goals');
 assert(!points.equals(await surface()),'Фильтр голов не изменил карту');
 await tap('ha:1');await tap('hm:0');await checkView('full');
 await kpi(totals(shots,0),'Вся площадка');
 if(opts.lang==='ru'){
  const name=day===reference?'Сучков':shots.find(s=>!s[0]&&s[7])?.[7]?.split(' ')[0];
  assert(name,'Нет данных об игроках');
  const option=player.locator('option').filter({hasText:name});
  assert.equal(await option.count(),1,name);
  await player.selectOption({label:await option.innerText()});
  const selected=shots.filter(s=>s[7].includes(name));
  await kpi(totals(selected,0),name);await checkView('player');
  await tap('hp:3');await kpi(totals(selected,0,3),name+' · третий период');
 }
 await back();await button('heat').waitFor();
 await tap('tab:matches');await tap('match:'+day);
 await tap('heat:'+day);
 assert.equal(await game.inputValue(),day);
 await kpi(totals(shots,0),'Из карточки матча');
 await tap('back');await q('.gamehero').waitFor();
 await tap('heat:'+day);await ice.waitFor();
 await p.evaluate(()=>proSet({pro:'no'}));await p.locator('html[data-ui=lite]').waitFor({state:'attached'});
 assert.equal(await q('dialog[open],.hm-ice:visible').count(),0,'Отзыв Pro не закрыл карту');
 await p.context().close();
}
(async()=>{
 verifyProtocols();
 if(!dates.length)return;
 if(out)fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch();
 try{
  for(const settings of [{access:'no'},{access:'wait'},{guest:true},{lite:true}]){
   const p=await open(browser,{width:390,lang:'ru',theme:'light',...settings});
   await p.locator('html[data-ui=lite]').waitFor({state:'attached'});
   assert.equal(await p.locator('#v-dynamics:visible,[data-a^="heat"]:visible,.hm-ice:visible').count(),0);
   await p.context().close();
  }
  for(const opts of [{width:390,lang:'ru',theme:'light'},{width:320,lang:'en',theme:'dark'}]){
   await check(browser,opts);
   console.log('OK Pro shot map',opts.width,opts.lang,opts.theme);
  }
  assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e,errors);process.exitCode=1});
