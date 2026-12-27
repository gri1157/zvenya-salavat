// node .claude/skills/zvenya-goal-replay/scripts/test-lite-post.cjs index.html [каталог снимков]
// Встроенные повторы после финала. Все запросы перехватываются, Telegram и КХЛ недоступны.
'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require('playwright');
const [file='index.html',out]=process.argv.slice(2);
const html='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>'+
 fs.readFileSync(file,'utf8')+'</body></html>';
const origin='https://lite-post.test',day='2026-12-16';
const clip='a'.repeat(32);
const make=(us,them,t,who,mine,quote)=>({us,them,t,who,mine,quote,
 src:'https://api-video.khl.ru/iframe/feed/start/free_'+'a'.repeat(32)+'/q'+quote+'/'+'b'.repeat(32)+'/1797456186?lang=ru'});
const first=make(0,1,210,'Галимов',false,120),second=make(1,1,379,'Алалыкин',true,122);
const last=make(5,6,3457,'Маджо',true,123);
const source=[first,second,last,{...last,quote:456,src:'https://example.org/'},make(1,2,442,'Другой',false,124)];
const attached=valid=>[{d:day,...first,replay:{id:clip}},{d:day,...second,mine:valid,replay:{id:'b'.repeat(32)}},
 {d:day,...last,t:3456,replay:{id:clip}}];
if(out)fs.mkdirSync(out,{recursive:true});
async function check(browser,width,lang){
 const ctx=await browser.newContext({viewport:{width,height:800},hasTouch:true,isMobile:true,serviceWorkers:'block',timezoneId:'Asia/Yekaterinburg'});
 const p=await ctx.newPage(),errors=[];
 p.setDefaultTimeout(7500);
 p.on('pageerror',err=>errors.push(err.message));
 await p.addInitScript(lang=>{
  if(window!==top)return;
  const noop=()=>{};
  window.Telegram={WebApp:{initData:'test-only',initDataUnsafe:{user:{id:12345}},
   ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,colorScheme:'light',
   disableVerticalSwipes:noop,HapticFeedback:{impactOccurred:noop,selectionChanged:noop},
   BackButton:{show:noop,hide:noop,onClick:f=>window.qaBack=f}}};
  Object.assign(localStorage,{'zv-ui':'lite','zv-team':'sal','zv-onb':'1','zv-lang':lang,'zv-theme':'light'});
 },lang);
 let noFiles=false,noPlayer=false,noGoals=false,release;
 const slowKhl=new Promise(done=>{release=done});
 await ctx.route('**/*',async route=>{
  const req=route.request(),u=new URL(req.url()),k=u.pathname;
  if(u.origin!==origin)return route.abort();
  if(k==='/')return route.fulfill({contentType:'text/html; charset=utf-8',body:html});
  if(k.startsWith('/api/goal/'))errors.push('Запрос разбора в Lite');
  if(k==='/api/public/goal-replays/'+day)
   return noFiles?route.abort():route.fulfill({json:{items:noGoals?[]:attached(lang==='en')}});
  if(k==='/api/public/khl-replays/'+day){
   await slowKhl;
   return noPlayer?route.abort():route.fulfill({json:{items:noGoals?[]:source}});
  }
  return route.fulfill({json:k==='/api/me'?{pro:'yes',id:'12345',fav:[],features:{board:true}}:
   k==='/api/public/live'?{on:false}:k==='/api/public/chats'?{tabs:{}}:k==='/api/leagues'?{leagues:[]}:
   k.startsWith('/api/c/')?{docs:[]}:{items:[]}});
 });
 const box=p.locator('#liteReplays'),head=box.locator('summary'),buttons=box.locator('[data-clip],[data-khl]');
 const settle=()=>p.waitForFunction(()=>{const b=document.getElementById('liteReplays');return b?.open&&!b.loading&&b.lastChild.firstChild!==null});
 const assertLite=async()=>{
  assert.equal(await p.locator('#zvDerby,#zvGoalPro,.zv-sketch:visible,.zv-prepared:visible').count(),0);
  assert.equal(await p.evaluate(()=>UI),'lite');
 };
 const toggle=async()=>{await head.click();await settle()};
 const back=async()=>{await p.evaluate(()=>qaBack());await p.locator('#zvPlayer').waitFor({state:'detached'})};
 try{
  await p.goto(origin+'/#games');
  await p.locator('#v-games #razSel').selectOption(day);
  await p.locator('#v-games #liteReplays[data-day="'+day+'"]').waitFor();
  await head.click();
  assert.equal(await box.locator('[data-clip]').count(),0);
  release();await settle();
  assert.equal(await buttons.count(),3);
  assert.equal(await box.locator('[data-clip]').count(),0);
  assert.equal(await box.locator('[data-khl="120"]').count(),1,'У одного гола два повтора');
  assert.equal(await box.locator('[data-khl="122"]').count(),1,'Гол Салавата открывается в КХЛ');
  assert.match(await buttons.first().textContent(),/1:0/);
  assert.match(await buttons.last().textContent(),/6:5/);
  assert(await box.evaluate(b=>b.scrollWidth<=b.clientWidth+1));
  if(out)await p.screenshot({path:path.join(out,'lite-post-'+lang+'-'+width+'.png')});
  await buttons.first().click();
  assert.equal(await p.locator('#zvPlayer iframe').getAttribute('src'),first.src);
  await assertLite();await back();
  await box.locator('[data-khl="123"]').click();
  const iframe=p.locator('#zvPlayer iframe');
  await iframe.waitFor({state:'attached'});
  assert.equal(await iframe.getAttribute('src'),last.src);
  await assertLite();await back();
  await head.click();noGoals=true;await toggle();
  await box.locator('.note').waitFor();assert.equal(await buttons.count(),0);
  await head.click();noGoals=false;noFiles=true;await toggle();
  await box.locator('[data-khl="120"]').waitFor();assert.equal(await buttons.count(),3);
  await head.click();noFiles=false;noGoals=true;await toggle();
  await box.locator('.note').waitFor();
  await head.click();noGoals=false;noPlayer=true;await toggle();
  await box.locator('[data-clip]').first().waitFor();
  assert.equal(await buttons.count(),lang==='en'?2:1,'Только совпадающие вложения');
  await buttons.first().click();
  assert.equal(await p.locator('#zvPlayer video').getAttribute('src'),'/api/public/goal/'+clip+'.mp4');
  await assertLite();await back();
  await p.locator('#v-games #razSel').selectOption('2026-12-01');
  await p.locator('#liteReplays[data-day="2026-12-01"]').waitFor();
  assert.equal(await buttons.count(),0);
  await p.locator('#v-games .teampick [data-team="toros"]').click();
  await box.waitFor({state:'detached'});
  await p.evaluate(()=>location.hash='game');
  await p.locator('#v-game #liteReplays').waitFor();
  assert.equal(await box.getAttribute('data-day'),await p.evaluate(()=>razDates()[0]));
  const fin={on:true,fin:true,d:'2099-01-02',home:false,period:3,o:'Ак Барс',us:0,them:1,
   goals:[{...first,replay:{id:clip}}],pens:[],ts:100};
  await p.evaluate(l=>applyLive(l),fin);
  await p.locator('#liteReplays[data-day="'+fin.d+'"]').waitFor();
  await toggle();await box.locator('[data-clip]').waitFor();await assertLite();
  await p.evaluate(l=>applyLive({...l,ts:101,fin:false}),fin);
  await box.waitFor({state:'detached'});
  await p.locator('#zvFeedGame [data-clip]').waitFor();
  assert.deepEqual(errors,[]);
 }finally{release();await ctx.close()}
}
(async()=>{
 const b=await chromium.launch({executablePath:process.env.CHROME_PATH||undefined});
 try{
  await check(b,390,'ru');await check(b,320,'en');
  console.log('OK Lite · обе команды, MP4 и КХЛ, задержки, смена протокола, вкладок и клуба, новый матч. Сеть отключена.');
 }finally{await b.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
