// node .claude/skills/zvenya-app/scripts/test-periods.cjs index.html [output-folder]
// Локальная копия Mini App. Все обращения к Telegram и к серверу перехвачены.
'use strict';
const {chromium}=require('playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const [file='index.html',out]=process.argv.slice(2),origin='https://period.test';
const html='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+fs.readFileSync(file,'utf8')+'</body></html>';
if(out)fs.mkdirSync(out,{recursive:true});
const errors=[];
async function run(b,width,lang,theme){
 const p=await b.newPage({viewport:{width,height:852},isMobile:true,hasTouch:true,timezoneId:'Asia/Yekaterinburg',serviceWorkers:'block'});
 p.on('pageerror',e=>{errors.push(e.message);console.log(e.message.slice(0,150))});
 p.setDefaultTimeout(5600);
 await p.addInitScript(({lang,theme})=>{
  const noop=()=>{};
  window.Telegram={WebApp:{initData:'local-test',initDataUnsafe:{user:{id:1234,first_name:'QA'}},colorScheme:theme,
    ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,
    HapticFeedback:{impactOccurred:noop,notificationOccurred:noop,selectionChanged:noop},BackButton:{show:noop,hide:noop,onClick:noop}}};
  Object.assign(localStorage,{'zv-ui':'pro','zv-pro':'yes','zv-onb':'1','zv-lang':lang,'zv-theme':theme});
 },{lang,theme});
 await p.route('**/*',r=>{
  const u=new URL(r.request().url()),k=u.pathname;
  if(u.origin!==origin)return r.abort();
  if(k==='/')return r.fulfill({body:html,contentType:'text/html; charset=utf-8'});
  const json=k==='/api/me'?{id:'1234',pro:'yes',fav:[]}:k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:k==='/api/public/chats'?{tabs:{}}:{};
  return r.fulfill({json})
 });
 const go=async(view,sel)=>{
  await p.evaluate(h=>location.hash=h,view);
  await p.locator(sel).first().waitFor({state:'visible'});
  await p.waitForTimeout(180)
 };
 const move=async(sel,n)=>{
  const range=p.locator(sel+' input[type=range]').first();
  const value=await range.evaluate((el,n)=>{
   el.value=n;el.dispatchEvent(new Event('input',{bubbles:true}));
   if(!el.isConnected)throw Error('Range input replaced');
   return +el.value;
  },n);
  assert.equal(value,n);
 };
 const snap=async(label,sel)=>{
  const box=p.locator(sel).first();
  await box.scrollIntoViewIfNeeded();
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),label+' page overflow');
  assert(await box.evaluate(el=>el.scrollWidth<=el.clientWidth+1),label+' overflow');
  if(!out)return;
  await box.evaluate(el=>el.scrollIntoView({block:'center',behavior:'instant'}));await p.waitForTimeout(250);
  await p.screenshot({path:path.join(out,`${label}-${lang}-${width}-${theme}.png`),animations:'disabled'})
 };
 await p.goto(origin+'/#plr');
 await p.locator('#plrSelect').waitFor();
 await p.waitForTimeout(250);
 const counts=await p.evaluate(()=>P.map(p=>[p.id,GAMES.filter(g=>g.dr.includes(p.id)&&AHBY[g.d]?.[4]?.find(r=>r[0]===p.id)?.[1]!==0).length]));
 const played=counts.filter(x=>x[1]).sort((a,b)=>b[1]-a[1]);
 assert(played.length);
 for(const [i,n] of played){
  await p.selectOption('#plrSelect',String(i));
  const range=p.locator('#plrFocus input');
  assert.equal(await range.getAttribute('max'),String(n));
  assert.equal(await range.inputValue(),String(n));
  const [shown,expected]=await p.evaluate(i=>{
   const games=GAMES.filter(g=>g.dr.includes(i)&&AHBY[g.d]?.[4]?.find(r=>r[0]===i)?.[1]!==0);
   const goals=games.flatMap(g=>g.g).filter(g=>g[0]===1);
   const g=goals.filter(e=>e[2]===i).length,a=goals.filter(e=>e[3]===i||e[4]===i).length;
   const text=[...document.querySelectorAll('#plrFocus .pro-results b')].slice(0,3).map(x=>+x.textContent);
   return [text,[g+a,g,a]];
  },i);
  assert.deepEqual(shown,expected);
 }
 const [pid,n]=played.find(x=>x[1]===played[0][1]-1)||played[0];
 await p.selectOption('#plrSelect',String(pid));
 for(let x=1;x<=n;x++){
  await move('#plrFocus',x);
  const view=await p.evaluate(()=>{
   const id=+document.querySelector('#plrSelect').value;
   return {log:[...document.querySelectorAll('#plrFocus [data-date]')].map(r=>r.dataset.date),
    personal:GAMES.filter(g=>g.dr.includes(id)&&AHBY[g.d]?.[4]?.find(r=>r[0]===id)?.[1]!==0).reverse().map(g=>g.d)};
  });
  assert.deepEqual(view.log,view.personal.slice(0,x));
 }
 const take=Math.min(n,10);
 await move('#plrFocus',take);
 await snap('player','#plrFocus');
 await p.locator('#plrFocus .period-profile').evaluate(el=>el.click());
 await p.locator('#sheet .pro-period').waitFor();
 assert.equal(await p.locator('#sheet .dyn-hit').count(),take);
 await move('#sheet .pro-period',1);
 assert.equal(await p.locator('#sheet .dyn-hit').count(),1);
 assert.equal(await p.locator('#plrFocus input').inputValue(),'1');
 await p.locator('#sheet [data-close]').first().evaluate(el=>el.click());
 await p.locator('#plrFocus [data-step="all"]').evaluate(el=>el.click());
 assert.equal(await p.locator('#plrFocus input').inputValue(),String(n));
 await go('team','#teamRange input');
 const total=await p.evaluate(()=>GAMES.length);
 assert.equal(await p.locator('#teamRange input').getAttribute('max'),String(total));
 for(let x=1;x<=total;x++){
  await move('#teamRange',x);
  const record=await p.evaluate(x=>{
   const g=GAMES.slice(-x);
   return {shown:[...document.querySelectorAll('#teamTiles b')].slice(0,3).map(t=>parseInt(t.innerText,10)),
     strip:document.querySelectorAll('#strip .res').length,expected:[g.reduce((s,r)=>s+(r.r==='W'?2:r.x?1:0),0),...['gf','ga'].map(k=>g.reduce((s,r)=>s+r[k],0))]};
  },x);
  assert.deepEqual(record.shown,record.expected);assert.equal(record.strip,x);
 }
 await move('#teamRange',Math.min(17,total));
 await snap('team','#teamRange');
 await go('gk','#gkSelect');
 const gs=await p.locator('#gkSelect option').evaluateAll(els=>els.map(o=>o.value));
 for(const key of gs){
  await p.selectOption('#gkSelect',key);
  const max=await p.evaluate(key=>GAMES.filter(x=>(AHBY[x.d]?.[3]||[]).some(r=>r[1]>0&&(key==='goalie-all'||'goalie-'+G.find(g=>g.name===r[0])?.n===key))).length,key);
  assert.equal(+(await p.locator('#gkPeriod input').getAttribute('max')),max);
  await move('#gkPeriod',1);assert.equal(await p.locator('[data-gk-date]').count(),1);
  await p.locator('#gkPeriod [data-step="all"]').evaluate(el=>el.click());
  if(key!=='goalie-all'){
   const times=await p.evaluate(key=>{
    const g=G.find(x=>'goalie-'+x.n===key);
    const times=AH.flatMap(day=>day[3]).filter(r=>r[0]===g.name&&r[1]>0).map(r=>r[1]);
    const avg=Math.floor(times.reduce((a,b)=>a+b,0)/times.length);
    const expected=Math.floor(avg/60)+':'+String(avg%60).padStart(2,'0');
    return [expected,document.querySelector('#gkNumbers [data-gk-stat="toi"] b').textContent,
      g.s['26'].find(x=>x[0]==='Салават Юлаев')[7].replace(/^0(?=\d:)/,'')];
   },key);
   assert.equal(times[0],times[1],key+' TOI filter');assert.equal(times[0],times[2],key+' TOI season');
  }
 }
 await p.selectOption('#gkSelect',gs[0]);await snap('goalie','#gkFocus');
 await p.locator('#gkNumbers [data-gk]').evaluate(el=>el.click());
 await p.locator('#sheet .pro-period').waitFor();
 const valid=await p.evaluate(()=>{
  const sv=DYN_G.find(m=>m.k==='sv'),fo=DYN_S.find(m=>m.k==='fo');
  const samples=[{r:['A',300,2,1],kp:[0,0,0,0,0,2,1]},{r:['A',3350,28,26],kp:[0,0,0,0,0,28,26]}];
  return [dynMean(sv,samples),dynMean(fo,samples),dynMean(sv,[]),proScore({h:false,gf:5,ga:6})];
 });
 assert.deepEqual(valid,[90,90,null,'6:5']);
 const games=+(await p.locator('#gkPeriod input').getAttribute('max'));
 for(let x=games;x>0;x--){
  await move('#sheet .pro-period',x);
  assert.equal(await p.locator('#gkPeriod input').inputValue(),String(x));
  const [a,b,c]=await p.evaluate(x=>{
   const shots=DYN.rows.slice(-x).reduce((n,o)=>n+o.r[2],0);
   const saves=DYN.rows.slice(-x).reduce((n,o)=>n+o.r[3],0);
   const pct=sel=>parseFloat(document.querySelector(sel).innerText.replace(',','.'))||0;
   return [pct('#sheet .period-stats b'),pct('#gkNumbers b'),shots?+(100*saves/shots).toFixed(1):0];
  },x);
  assert.equal(a,b);assert.equal(b,c);
 }
 await p.locator('#sheet [data-close]').first().evaluate(el=>el.click());
 await go('opp','#vsSec input');await move('#vsSec',1);await snap('opponent','#vsSec .pro-period');
 await go('league','#leadBody [data-ldp]');
 for(const pos of ['F','D','G']){
  await p.locator('#leadBody [data-ldp="'+pos+'"]').click();
  await snap('leaders-'+pos,'#leadBody .panel');
  const cats=await p.evaluate(pos=>LD_CATS[pos].map(c=>c[0]),pos);
  for(const k of cats){
   await p.locator('#leadBody .seg [data-ldc="'+k+'"]').first().evaluate(el=>el.click());
   const good=await p.evaluate(([pos,k])=>{
    const top=ldTop(pos,k),val=ldVal[k];
    return top.length===20&&top.every(({x},i)=>Number.isFinite(val(x))&&(!i||val(top[i-1].x)>=val(x)));
   },[pos,k]);assert(good,'leaders '+pos+' '+k);
  }
 }
 await go('team','#teamRange input');const saved=+(await p.locator('#teamRange input').inputValue());
 await p.reload();await p.locator('#teamRange input').waitFor();assert.equal(+(await p.locator('#teamRange input').inputValue()),saved);
 await p.locator('#teamRange [data-step="all"]').evaluate(el=>el.click());
 const growth=await p.evaluate(()=>{
  const prev=GAMES.at(-1);const count=GAMES.length;
  const next=new Date(Date.parse(prev.d)+86400000).toISOString().slice(0,10);
  const [i,j]=prev.dr;
  const goalie=AHBY[prev.d][3].find(r=>r[1]>0);
  const prior=goalieWindow(goalieGames(),goalie[0]).length;
  const before=[i,j].map(id=>dynRows(id,false).length);
  GAMES.push({...prev,d:next,dr:[i]});
  AHBY[next]=[next,0,0,[goalie,['Backup',0,0,0]],[]];
  const active=goalieWindow(goalieGames(),goalie[0]).length,backup=goalieWindow(goalieGames(),'Backup').length;
  const after=[i,j].map(id=>proCount('skater-'+id,dynRows(id,false).length));
  renderForm();
  return [+document.querySelector('#teamRange input').value===count+1,after[0]===before[0]+1,after[1]===before[1],active===prior+1,backup===0];
 });
 assert(growth.every(Boolean),'window did not grow');
 assert.deepEqual(errors,[]);
 console.log('OK',lang,theme,width,played.length,'skaters',gs.length-1,'goalies',total,'games');
 await p.context().close();
}
(async()=>{
 const browser=await chromium.launch();
 try{for(const [w,l,t] of [[390,'ru','light'],[320,'en','dark'],[390,'ru','dark'],[768,'en','light']])await run(browser,w,l,t)}
 finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
