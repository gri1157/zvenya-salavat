// node .claude/skills/zvenya-app/scripts/test-xg.cjs index.html [каталог снимков]
// Синтетическая сессия Telegram. Ни один запрос не выходит из браузера.
'use strict';
const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const [input='index.html',out]=process.argv.slice(2),raw=fs.readFileSync(input,'utf8'),origin='https://shot-quality.test';
const data=k=>JSON.parse(raw.match(new RegExp('^const '+k+'=(.*);','m'))[1]);
const maps=data('SHOT_MAP'),dates=Object.keys(maps).sort(),logs=new Map(data('AH').map(r=>[r[0],r[3].filter(a=>a[1]>0)]));
const app='<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><body>'+raw+'</body></html>';
// Независимая сверка. Каждый раз заново отбираем броски из остальных игр.
function reference(days,goalie,r){
 const band=a=>((a[4]-933)*60/1000)**2+((a[5]-250)*28/500)**2<r*r?0:(a[4]<665?2:1);
 let xg=0,against=0,goals=0,shots=0,games=0;
 for(const d of days){
  if(!maps[d])continue;
  let rows=maps[d].shots;
  if(goalie!==null){
   const k=logs.get(d)||[];rows=rows.filter(a=>a[0]===1);
   if(k.length!==1||goalie&&goalie!==k[0][0]||rows.length!==k[0][2]||rows.filter(a=>!a[3]).length!==k[0][3])continue
  }
  const rest=dates.filter(k=>k!==d).flatMap(k=>maps[k].shots);
  const rates=[0,1,2].map(i=>{const a=rest.filter(q=>band(q)===i);return a.filter(q=>q[3]).length/a.length});
  if(rows.some(a=>!Number.isFinite(rates[band(a)])))continue;
  games++;
  for(const a of rows){
   if(goalie===null&&a[0])against+=rates[band(a)];
   else {shots++;goals+=a[3];xg+=rates[band(a)]}
  }
 }
 return {xg:games?xg:null,delta:games?(xg-(goalie===null?against:goals)):null,goals,games,shots}
}
async function run(browser,width,lang,theme){
 const ctx=await browser.newContext({viewport:{width,height:844},locale:lang==='ru'?'ru-RU':'en-US',isMobile:true,hasTouch:true,serviceWorkers:'block',timezoneId:'Asia/Yekaterinburg'});
 const p=await ctx.newPage(),errors=[];p.setDefaultTimeout(6200);p.on('pageerror',e=>errors.push(e.message.slice(0,90)));
 await p.addInitScript(({lang,theme})=>{
  const none=()=>{};
  window.Telegram={WebApp:{initData:'local',initDataUnsafe:{user:{id:42}},ready:none,expand:none,setHeaderColor:none,setBackgroundColor:none,onEvent:none,disableVerticalSwipes:none,colorScheme:theme,BackButton:{onClick:none,hide:none,show:none},HapticFeedback:{impactOccurred:none,selectionChanged:none}}};
  Object.assign(localStorage,{'zv-ui':'pro','zv-pro':'yes','zv-onb':'1','zv-lang':lang,'zv-theme':theme});
 },{lang,theme});
 await p.route('**/*',r=>{
  let u=new URL(r.request().url());
  if(u.origin!==origin)return r.abort();
  if(u.pathname==='/')return r.fulfill({contentType:'text/html;charset=utf-8',body:app});
  return r.fulfill({json:u.pathname==='/api/me'?{id:'42',pro:'yes',fav:[],features:{board:true}}:u.pathname==='/api/leagues'?{leagues:[]}:{tabs:{},items:[]}})
 });
 const l=s=>p.locator(s).first(),go=async (hash,selector)=>{await p.evaluate(h=>location.hash=h,hash);await l(selector).waitFor();await p.waitForTimeout(250)};
 const move=async(s,n)=>l(s+' input[type=range]').evaluate((e,n)=>{e.value=n;e.dispatchEvent(new Event('input',{bubbles:true}))},n);
 const snap=async(name,s)=>{
  let box=l(s);await box.evaluate(e=>e.scrollIntoView({block:'center',behavior:'instant'}));await p.waitForTimeout(175);
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),name);
  assert(await box.evaluate(e=>[e,...e.querySelectorAll('.pro-results div,.xq-rows>div,.hm-metrics>span')].every(b=>b.scrollWidth<=b.clientWidth+1)),name+' overflow');
  const text=await box.innerText();assert(!/NaN|undefined|Infinity/.test(text));
  if(lang==='en')assert(!/[а-яё]/i.test(text),text);
  if(out){fs.mkdirSync(out,{recursive:true});await p.screenshot({path:path.join(out,name+'-'+width+'-'+lang+'.png'),animations:'disabled'})}
 };
 await p.goto(origin+'/#team');await l('#teamXq [data-xq]').waitFor();
 const days=await p.evaluate(()=>GAMES.map(g=>g.d));
 for(let r of [7,9,5,7]){
  const select=l('#teamXq details');if(!await select.evaluate(d=>d.open))await l('#teamXq summary').click();
  await l('#teamXq [data-xq-radius="'+r+'"]').click();
  const samples=await p.evaluate(days=>{
   const names=[...new Set(goalieGames().flatMap(v=>v.lines.map(r=>r[0])))];
   return [null,'',...names].map(name=>{
    const {xg,delta,goals,games,shots}=shotQuality.calculate(days,name===null?'team':'goalie',name);
    return {name,xg,delta,goals,games,shots}
   })
  },days);
  for(const {name,...sample} of samples){
   const ref=reference(days,name,r);
   for(const k of Object.keys(ref))assert(ref[k]==null?sample[k]===null:Math.abs(sample[k]-ref[k])<1e-7,[r,k,name,ref[k],sample[k]].join(' '));
  }
  if(r===7&&width===390)console.log('Verified totals',samples.map(s=>[s.name,s.games,s.shots,s.goals,s.xg?.toFixed(2),s.delta?.toFixed(2)]))
 }
 // Контрольная выборка включает №81, в заявке Маджо, в картах КХЛ Маджио.
 if(days.length===35&&days.at(-1)==='2026-12-16'&&dates.length===34){
  const check=await p.evaluate(days=>{
   const team=shotQuality.calculate(days,'team');
   const players=P.map(pl=>shotQuality.calculate(dynRows(pl.id,false).map(row=>row.x.d),'skater',pl.id));
   const sum=k=>players.reduce((n,x)=>n+(x[k]||0),0);
   return {team:[team.shots,team.goals],players:[sum('shots'),sum('goals')],diff:team.xg-sum('xg'),mismatch:sum('mismatch')};
  },days);
  assert.deepEqual(check.players,check.team);
  assert.equal(check.mismatch,0);assert(Math.abs(check.diff)<1e-7);
 }
 await snap('team','#teamXq .xq');
 const full=await l('#teamXq [data-xq-value=xg]').innerText();
 // Если у последних пяти игр нет карт, модель проверяем на ближайшей
 // выборке с картой. Для пустой выборки обязателен явный отказ от оценки.
 const covered=Math.max(5,days.length-days.findLastIndex(d=>maps[d]));
 await move('#teamRange',covered);
 assert(await l('#teamXq details').evaluate(e=>e.open));
 if(covered>5){
  await move('#teamRange',5);
  assert.equal(await l('#teamXq [data-xq-value],#teamXq details').count(),0);
  assert.match(await l('#teamXq .xq').innerText(),lang==='en'?/Estimate unavailable/:/оценка недоступна/);
 }
 await move('#teamRange',1);
 if(!maps[days.at(-1)])assert.equal(await l('#teamXq [data-xq-value=xg]').count(),0);
 await go('gk','#gkSelect');await p.selectOption('#gkSelect','goalie-35');
 const gk='#gkNumbers .xq';
 await snap('goalie',gk);
 await l(gk+' summary').click();await snap('goalie-open',gk);
 await l(gk+' [data-xq-radius="9"]').click();await move('#gkPeriod',1);
 if(!maps[days.at(-1)]&&logs.get(days.at(-1))?.[0][0].includes('Вязовой'))assert.equal(await l(gk+' [data-xq-value=gsax]').count(),0);
 await p.selectOption('#gkSelect','goalie-60');
 const real=await l(gk+' [data-xq-value=gsax]').innerText();
 if(days.length===35&&days.at(-1)==='2026-12-16'&&!maps[days.at(-1)]){
  await l(gk+' summary').click();await l(gk+' [data-xq-radius="7"]').click();
  assert.equal(await l(gk+' [data-xq-value=gsax]').innerText(),lang==='en'?'-0.28':'-0,28');
 }
 assert(real);
 await go('plr','#plrSelect');await p.selectOption('#plrSelect',await p.evaluate(()=>String(P.find(z=>z.n===97).id)));
 await move('#plrFocus',5);await snap('player','#plrFocus .xq');
 await go('match-dynamics','[data-a=heat]');await l('[data-a=heat]').click();
 const h='dialog.phone[open] .hm';await l(h+' .hm-xg').waitFor();
 await l(h+' .hm-xq summary').click();await l(h+' [data-a="xzone:1"]').click();
 assert.equal(await l(h+' .hm-xg').innerText(),full);
 await l(h+' [data-a="hm:2"]').click();assert.equal(await l(h+' .hm-xg').innerText(),full);
 await l(h+' [data-a="hm:0"]').click();await snap('map',h+' .hm-metrics');
 await l(h+' [data-hm=game]').selectOption('2026-12-06');await l(h+' [data-a="hp:2"]').click();
 await l(h+' [data-a="hs:1"]').click();
 const filtered=await p.evaluate(()=>shotQuality.fmt(shotQuality.sum(SHOT_MAP['2026-12-06'].shots.filter(a=>a[0]===1&&a[1]===2).map(a=>shotQuality.probability('2026-12-06',a[4],a[5])))));
 assert.equal(await l(h+' .hm-xg').innerText(),filtered);
 await p.evaluate(()=>setUIMode('lite',true));assert.equal(await p.locator('[data-xq]:visible').count(),0);
 assert.deepEqual(errors,[]);console.log('OK',width,lang,theme,full);await ctx.close();
}
(async()=>{const b=await chromium.launch();try{for(const args of [[390,'ru','light'],[320,'en','dark']])await run(b,...args)}finally{await b.close()}})().catch(e=>{console.error(e);process.exitCode=1});
