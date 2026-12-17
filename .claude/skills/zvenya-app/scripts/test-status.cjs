// node .claude/skills/zvenya-app/scripts/test-status.cjs index.html [screenshots]
// Подменяем только данные открытой локальной страницы. Запросы к боту и сайту заблокированы.
'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require('playwright');
const [file='index.html',out]=process.argv.slice(2);
const html='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+fs.readFileSync(file,'utf8')+'</body></html>';
const origin='https://status.test';
if(out)fs.mkdirSync(out,{recursive:true});
async function check(browser,lang,theme){
 const page=await browser.newPage({viewport:{width:390,height:844},timezoneId:'Asia/Yekaterinburg',isMobile:true,hasTouch:true,serviceWorkers:'block'});
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(({lang,theme})=>{
  Object.assign(localStorage,{'zv-ui':'lite','zv-onb':'1','zv-lang':lang,'zv-theme':theme});
 },{lang,theme});
 await page.route('**/*',r=>r.request().url()===origin+'/'?r.fulfill({body:html,contentType:'text/html; charset=utf-8'}):r.abort());
 await page.goto(origin+'/#board');
 await page.waitForFunction(()=>typeof STATE!=='undefined'&&STATE.LU);
 const full=await page.evaluate(()=>{
  // Сверка всех записей выбора прогноза с основным справочником статусов.
  GSEL={lu:gEmpty(),locked:false};
  const rows=[];
  for(const t of ['f','d','g']){
   GSLOT={t,i:0,j:0};gamePickSheet();trFlush();
   for(const b of document.querySelectorAll('#sheet [data-gp]')){
    const n=b.dataset.gp,expected=(INJ[n]||GINJ[n])?.[0]||'';
    rows.push([n,expected,b.disabled,b.querySelector('.roster-badge')?.textContent||''])
   }
  }
  closeSheet();
  return {rows,total:P.length+gGoalies().length}
 });
 assert.equal(full.rows.length,full.total);
 const labels=lang==='ru'?{}:{'под вопросом':'questionable','травма':'injured','в Торосе':'with Toros','в Толпаре':'with Tolpar','не в команде':'off the roster'};
 for(const [n,state,disabled,text] of full.rows){
  assert.equal(disabled,!!state&&state!=="под вопросом",n);
  assert.equal(text.split(':')[0].toLowerCase(),(labels[state]||state).toLowerCase(),n+' '+text)
 }
 const en=lang==='en';
 const current=await page.evaluate(()=>{
  renderGM();trFlush();
  const total=+document.querySelector('#gmBody .tile:last-child b').textContent;
  const doubts=Object.keys(INJ).filter(n=>INJ[n][0]==='под вопросом');
  const model=toNames(STATE.LU.model);
  const names=[...model.f.flat(),...model.d.flat(),...model.g];
  return {total,doubts,inModel:doubts.filter(n=>names.includes(n))}
 });
 assert.equal(current.total,full.rows.filter(([,s])=>s==='травма').length);
 assert.deepEqual(current.inModel,[]);
 if(out&&current.doubts.length){
  const n=current.doubts[0];
  await page.evaluate(n=>{GSLOT={t:BYNAME[n].pos.toLowerCase(),i:0,j:0};gamePickSheet();trFlush()},n);
  const row=page.locator('[data-gp="'+n+'"]');
  await row.evaluate(el=>el.scrollIntoView({block:'center',behavior:'instant'}));
  await page.screenshot({path:path.join(out,'roster-'+lang+'.png'),animations:'disabled'});
  await page.evaluate(()=>closeSheet());
 }
 // Подставляем все типы отметок, даже если в текущей заявке нет травм.
 assert.equal(await page.evaluate(()=>{
  const back=RAW[0][1],keeper=G[0].name;
  return tmFromSal({toros:{from_sal:[back,keeper].map(name=>({name,d:'2000-01-01'}))}})
 }),false);
 const fixture=await page.evaluate(()=>{
  for(const obj of [INJ,GINJ])for(const n of Object.keys(obj))delete obj[n];
  const [starter,backup]=COACH[0].g,other=G.find(g=>g.name!==starter&&g.name!==backup).name;
  const [toros,tolpar,hurt]=FOREIGN.filter(n=>BYNAME[n]?.pos==='F'),maybe=COACH[0].d[0][0];
  GINJ[starter]=['в Торосе',''];GINJ[other]=['не в команде',''];
  INJ[maybe]=['под вопросом',''];INJ[toros]=['в Торосе',''];INJ[tolpar]=['в Толпаре',''];INJ[hurt]=['травма',''];
  RET[toros]=RET[hurt]=['2000-01-01',''];
  bsel=COACH[0].id;scen='next';render();trFlush();
  const starterFlag=document.querySelector('#gRow .st-bad')?.textContent;
  const statusRow=name=>{const node=document.createElement('div');node.innerHTML=slot(BYNAME[name],'','','');return [node.querySelector('.st-bad')?.textContent,!!node.querySelector('.sinj')]};
  GSEL={lu:gEmpty(),locked:false,_d:gameNext()?.d};const lu=GSEL.lu;
  gAuto('coach');
  const selected=[...lu.f.flat(),...lu.d.flat(),lu.g].filter(Boolean);
  GSLOT={t:'g',i:0,j:0};gamePickSheet();trFlush();
  return {starterFlag,starter,backup,other,selected,toros,tolpar,hurt,maybe,flags:[toros,tolpar,hurt].map(statusRow)}
 });
 assert.equal(fixture.starterFlag,en?'WITH TOROS':'В ТОРОСЕ');
 assert.deepEqual(fixture.flags,[[en?'WITH TOROS':'В ТОРОСЕ',false],[en?'WITH TOLPAR':'В ТОЛПАРЕ',false],[en?'INJURED':'ТРАВМА',true]]);
 for(const name of ['starter','other','toros','tolpar','hurt','maybe'])assert(!fixture.selected.includes(fixture[name]),name);
 assert(fixture.selected.includes(fixture.backup));
 assert.doesNotMatch(await page.locator('.gm-list').innerText(),/injur|травм/i);

 await page.evaluate(()=>{GSLOT={t:'d',i:0,j:0};gamePickSheet();trFlush()});
 const manual=page.locator('[data-gp="'+fixture.maybe+'"]');
 assert(await manual.isEnabled());
 assert.match(await manual.innerText(),en?/questionable/i:/под вопросом/i);
 await manual.click();
 assert.equal(await page.evaluate(()=>GSEL.lu.d[0][0]),fixture.maybe);
 const view=await page.evaluate(({toros,hurt})=>{
  closeSheet();renderGM();trFlush();
  const count=document.querySelector('#gmBody .tile:last-child b')?.textContent;
  const names=document.querySelector('#gm-age .note:last-child').textContent;
  const w=leagueDB().find(p=>p.sal&&p.name===toros).key,prev=wSnap([w]);
  delete INJ[toros];const changes=wAlerts([w],prev)[0].items.map(i=>i[1]);
  delete INJ[hurt];GSLOT={t:'f',i:0,j:0};gamePickSheet();trFlush();
  renderPlan();
  const plan=PLANX&&[PLANX.outs,PLANX.doubts];
  return {count,names,changes,plan,overflow:sheetIn.scrollWidth>sheetIn.clientWidth+1}
 },fixture);
 assert.equal(view.count,'1');
 if(view.plan)assert.deepEqual(view.plan,[[],[fixture.maybe]]);
 assert.match(view.names,en?/with Toros/:/в Торосе/);
 assert.match(view.names,en?/with Tolpar/:/в Толпаре/);
 assert.equal((view.names.match(/injured|травма/gi)||[]).length,1);
 assert.doesNotMatch(view.changes.join(' '),/injur|травм/i);
 assert.match(view.changes.join(' '),en?/Status removed/:/Снята отметка/);
 assert(!view.overflow);
 for(const name of ['toros','hurt']){
  const row=page.locator('[data-gp="'+fixture[name]+'"]');
  assert(await row.isEnabled());assert.equal(await row.locator('.roster-badge').count(),0)
 }

 assert.deepEqual(errors,[]);
 console.log(lang,theme,full.total,'rows checked, board, lineups, injury count, transfers, returns OK');
 await page.close();
}
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||undefined});
 try{await check(browser,'ru','light');await check(browser,'en','dark')}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
