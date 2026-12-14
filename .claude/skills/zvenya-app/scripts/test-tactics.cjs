// node test-tactics.cjs index.html /tmp/tactics
// Реальный index.html, изолированные контексты Playwright и локальные ответы вместо Telegram и сервера.
const {chromium}=require('playwright');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const [file='index.html',out]=process.argv.slice(2),origin='https://tactics.test';
const html='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+
 fs.readFileSync(file,'utf8')+'</body></html>';
const errors=[];
if(out)fs.mkdirSync(out,{recursive:true});
async function open(b,pro,{cached=false,guest=false}={}){
 const p=await b.newPage({viewport:{width:390,height:844},hasTouch:true,isMobile:true,locale:'ru-RU',timezoneId:'Asia/Yekaterinburg',serviceWorkers:'block'});
 p.setDefaultTimeout(5000);
 p.on('pageerror',e=>errors.push(e.message));
 await p.clock.setFixedTime(new Date('2026-12-14T08:00:00Z'));
 await p.addInitScript(({cached,guest})=>{
  const noop=()=>{};
  Object.defineProperty(navigator,'share',{value:undefined});
  window.Telegram={WebApp:{initData:'test-only',initDataUnsafe:{user:{id:12345,first_name:'QA'}},colorScheme:'light',
   ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,disableVerticalSwipes:noop,
   HapticFeedback:{impactOccurred:noop,notificationOccurred:noop,selectionChanged:noop},
   BackButton:{show:noop,hide:noop,onClick:f=>window.qaBack=f}}};
  if(sessionStorage.seeded)return;
  sessionStorage.seeded='1';
  localStorage['zv-lang']='ru';localStorage['zv-onb']='1';localStorage['zv-theme']='light';
  localStorage['zv-ui']=cached?'pro':'lite';
  if(cached)localStorage['zv-pro']='yes';
  if(guest)localStorage['zv-guest']='1';
 },{cached,guest});
 await p.route('**/*',r=>{
  const req=r.request(),url=new URL(req.url()),k=url.pathname;
  if(url.origin!==origin)return r.abort();
  if(k==='/')return r.fulfill({contentType:'text/html; charset=utf-8',body:html});
  if(k==='/api/me'&&req.headers()['x-tg-init']!=='test-only')errors.push('Missing Telegram header');
  if(/^\/api\/(?:c|d)\/votes\b/.test(k)||(!['GET','HEAD'].includes(req.method())&&k!=='/api/profiles'))errors.push(req.method()+' '+k);
  const json=k==='/api/me'?{pro,again:0,id:'12345',fav:[]}:k==='/api/leagues'?{leagues:[]}:
   k.startsWith('/api/c/')?{docs:[]}:k==='/api/public/chats'?{tabs:{}}:{};
  return r.fulfill({json})
 });
 const me=p.waitForResponse(origin+'/api/me');
 await p.goto(origin+(pro==='yes'&&!guest&&!cached?'/#board':'/#match-tactics'));
 await (await me).finished();await p.locator('html.tg').waitFor({state:'attached'});
 // Let the response handler update the mode and draw before inspecting the direct link.
 await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r()))));
 return p
}
async function check(p){
 assert.equal(await p.locator('#peoplePanel,[data-showpeople],[data-act=vote],#boardSel option[value=people]').count(),0);
 assert.doesNotMatch(await p.locator('body').innerText(),/народн[а-я]* состав|\bNaN\b|\bundefined\b/i);
 assert(await p.evaluate(()=>document.body.scrollWidth<=innerWidth),'Горизонтальная прокрутка')
}
async function denied(b,pro,opts){
 const p=await open(b,pro,opts);
 await p.locator('html[data-ui=lite] [data-uiset=pro].locked').waitFor();
 assert.equal(await p.locator('#v-tactics:visible,#subtabs a[href="#match-tactics"]:visible,html.tb-lock').count(),0);
 await p.click('[data-uiset=pro]');
 await p.locator('#shName').filter({hasText:'Доступ по заявке'}).waitFor();
 assert.equal(await p.locator('.tb-ice:visible').count(),0);
 await p.context().close()
}
async function approved(b){
 const p=await open(b,'yes'),q=sel=>p.locator('#v-tactics '+sel);
 const click=a=>p.locator('.tb-sheet [data-tb="'+a+'"], #v-tactics:not(:has(.tb-sheet)) .tb-scene [data-tb="'+a+'"]').first().click();
 const ice=q('.tb-ice');
 const enter=async()=>{
  await p.click('#subtabs a[href="#match-tactics"]');await ice.waitFor();
  assert.equal(new URL(p.url()).hash,'#match-tactics');await check(p)
 };
 const shot=async label=>{
  await p.locator('#subtabs').evaluate(el=>scrollBy(0,el.getBoundingClientRect().top-10));
  await p.waitForTimeout(300);await check(p);
  if(out){
   await p.locator('#toast').waitFor({state:'hidden'});
   await p.screenshot({path:path.join(out,'tactics-'+label+'.png'),animations:'disabled'})
  }
 };
 await check(p);
 assert(await p.locator('#boardSel option').count()>2);
 await p.click('[data-uiset=pro]:not(.locked)');await p.click('nav a[href="#match"]');await enter();
 await shot('light');
 await p.click('[data-zt-set=dark]');await p.locator('html[data-zt=dark]').waitFor();await shot('dark');
 await p.click('[data-lang=en]');
 await q('h2').filter({hasText:'Tactics board'}).waitFor();
 await click('library');assert.doesNotMatch(await q('.tb-sheet').innerText(),/[а-яё]/i);
 await p.evaluate(()=>window.qaBack());assert(!await q('.tb-sheet').isVisible());
 await p.click('[data-lang=ru]');await q('h2').filter({hasText:'Тактическая доска'}).waitFor();
 await click('export');await click('out:share');
 await q('.tb-image').waitFor();
 assert((await q('#tb-download').getAttribute('href')).startsWith('data:image/png;base64,'));
 await p.evaluate(()=>window.qaBack());
 await click('full');await check(p);
 await p.evaluate(()=>window.qaBack());assert(!await p.locator('html.tb-lock').count());
 await ice.waitFor();
 await click('lineup');assert(await q('.tb-sheet [data-tb^="unit:"]').count()===8);await click('unit:1');
 await click('lineup');await click('away');await click('rivalLoad');
 assert.doesNotMatch(await ice.locator('[data-chip="6"]').getAttribute('aria-label'),/^Соперник /);
 await click('library');assert(await q('.tb-template').count()===18);await click('blank');
 const tap=async(x,y)=>{
  const pt=await ice.locator('.tb-plane').evaluate((el,[x,y])=>{const v=new DOMPoint(x,y).matrixTransform(el.getScreenCTM());return [v.x,v.y]},[x,y]);
  await p.touchscreen.tap(...pt)
 };
 const lines=()=>ice.locator('.tb-draw polyline:first-child').count();
 await click('tool:pass');await tap(100,70);await tap(280,140);assert.equal(await lines(),1);
 await click('undo');assert.equal(await lines(),0);await click('redo');assert.equal(await lines(),1);
 await click('tool:move');await tap(182,236);await tap(273,242);assert.equal(await lines(),2);
 await click('append');assert.equal(await lines(),0);
 const moved=await ice.locator('[data-chip="4"]').evaluate(el=>el.transform.baseVal.getItem(0).matrix.e);
 assert(Math.abs(moved-273)<4,'Не перенеслась позиция игрока на следующий этап');
 await click('tool:shot');await tap(343,172);await tap(550,174);assert.equal(await lines(),1);
 await click('steps');await click('edit:1');await q('.tb-input').fill('Завершение');await click('rename');await click('jump:1');
 assert.match(await q('.tb-step-label').innerText(),/Завершение/);
 await click('format');
 for(const [fmt,n] of [['6x5',13],['3x3',9],['4x5',12],['5x4',12],['5x5',13]]){
  await click('fmt:'+fmt);assert.equal(await ice.locator('[data-chip]').count(),n)
 }
 await click('close');
 await click('prev');await click('play');await p.waitForTimeout(300);await click('play');
 await click('frameNext');await click('stop');
 await click('save');await q('.tb-input').fill('Комбинация QA');await click('write');
 await p.reload();await ice.waitFor();await check(p);
 await click('library');await click('saved');await q('.tb-record').getByText('Комбинация QA',{exact:true}).click();
 assert.equal(await lines(),2);await click('next');assert.equal(await lines(),1);
 await click('export');
 const [dl]=await Promise.all([p.waitForEvent('download'),click('out:file')]);
 const data=JSON.parse(fs.readFileSync(await dl.path(),'utf8'));
 assert.equal(data.s.steps[1].name,'Завершение');
 await p.evaluate(()=>window.qaBack());await ice.waitFor({state:'hidden'});
 await p.click('nav a[href="#match"]');await enter();
 await click('full');await click('steps');
 await p.evaluate(()=>proSet({pro:"no"}));
 assert.equal(await p.locator('html.tb-lock,#v-tactics .tb-sheet').count(),0);
 await p.locator('html[data-ui=lite]').waitFor({state:'attached'});
 await ice.waitFor({state:'hidden'});await check(p);await p.context().close()
}
(async()=>{
 const b=await chromium.launch();
 try{
  for(const [state,opts] of [['none',{}],['wait',{}],['no',{cached:true}],['yes',{cached:true,guest:true}]])await denied(b,state,opts);
  console.log('OK Telegram Pro: none, wait, revoked, guest');
  await approved(b);assert.deepEqual(errors,[]);
  console.log('OK Telegram Pro: navigation, both themes, lineups, templates, touch, steps, formats, playback, save, reload, JSON, back, Lite')
 }finally{await b.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
