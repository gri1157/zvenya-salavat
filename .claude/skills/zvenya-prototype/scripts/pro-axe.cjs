// node pro-axe.cjs index.html OUTPUT [--strict]
// Реальный index.html, изолированные контексты Playwright и локальные ответы вместо Telegram и сервера.
const {chromium}=require('playwright');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const [file='index.html',out]=process.argv.slice(2),origin='https://tactics.test';
const html='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+
 fs.readFileSync(file,'utf8')+'</body></html>';
const errors=[];
assert(out && !out.startsWith('--'), 'Укажите папку для отчёта после пути к index.html');
fs.mkdirSync(out,{recursive:true});
const strict=process.argv.includes('--strict');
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
 await p.addScriptTag({path:require.resolve('axe-core/axe.min.js')});
 async function scan(label,scope='#v-tactics'){
  const violations=await p.evaluate(async scope=>{
   const args={runOnly:{type:'rule',values:['label-content-name-mismatch','button-name','color-contrast','target-size','aria-valid-attr-value','aria-allowed-attr']}};
   const a=await axe.run(scope==='#v-tactics'?{include:[['#v-tactics'],['.beta'],['.uisw']]}:scope,args);
   return a.violations.map(v=>[v.id,v.nodes.map(n=>[n.target.join(','),n.failureSummary.replace(/^Fix any of the following:\s*/, '')])])
  },scope);
  console.log(label,violations.map(([r,n])=>r+' '+n.length).join(', ')||'none');
  fs.writeFileSync(path.join(out,label+'-axe.json'),JSON.stringify(violations,null,2));
  if(strict && violations.length)errors.push(label+': '+violations.map(([r])=>r).join(', '));
 }
 const metrics=async label=>{
  const values=await p.evaluate(()=>Array.from(document.querySelectorAll('#v-tactics button,#v-tactics [role=button], .beta')).filter(el=>el.offsetWidth||el.getBoundingClientRect().width).map(el=>{
   const b=el.getBoundingClientRect();
   return [el.dataset.tb??el.dataset.chip??el.className,el.innerText?.replace(/\s+/g,' ')||el.textContent,el.getAttribute('aria-label'),el.title||'',Math.round(b.width),Math.round(b.height),getComputedStyle(el).fontSize]
  }));
  fs.writeFileSync(out+'/'+label+'-metrics.json',JSON.stringify(values,null,2))
 };
 for(const lang of ['ru','en']){
  if(lang==='en')await p.click('[data-lang=en]');
  await q('h2').filter({hasText:lang==='ru'?'Тактическая доска':'Tactics board'}).waitFor();
  for(const theme of ['light','dark']){
   await p.click('[data-zt-set='+theme+']');await p.locator('html[data-zt='+theme+']').waitFor();
   const label=lang+theme;
   await shot(label);await scan(label);await metrics(label);
   for(const mode of ['library','lineup','steps','matches','format','zone','export','swap:0','tool:more']){
    await click(mode);await q('.tb-sheet').waitFor(); await scan(label+'-'+mode,'.tb-sheet');
    await p.evaluate(()=>window.qaBack());
    if(await q('.tb-sheet').isVisible())await click('close');
   }
  }
  for(const [w,h] of [[320,568],[360,640],[390,844],[844,390],[700,900],[1024,760]]){
   await p.setViewportSize({width:w,height:h});
   await check(p);
   const crop=await q('.tb-scene').evaluate(e=>Array.from(e.querySelectorAll('h2, .tb-tool span, .tb-trans span'))
     .filter(n=>n.clientWidth&&n.scrollWidth>n.clientWidth).map(n=>n.innerText));
   if(crop.length)errors.push([lang,w,crop]);
   for(const suffix of ['','-full']){
    if(suffix)await click('full');
    await check(p);
    const tree=await p.accessibility.snapshot({root:await q('.tb-scene').elementHandle(),interestingOnly:false});
    fs.writeFileSync(path.join(out,lang+w+suffix+'-names.json'),JSON.stringify(tree,null,2));
   }
   await click('full');
  }
  await p.setViewportSize({width:390,height:844});
 }
 for(const [w,h] of [[320,568],[360,640],[375,757],[390,844],[414,896],[844,390],[700,900],[1024,760]]){
  await p.setViewportSize({width:w,height:h});await check(p);await shot('en'+w);
  await click('full');await check(p);await p.screenshot({path:out+'/full'+w+'.png'});
  await click('full');
 }
 await p.context().close()
}
(async()=>{const b=await chromium.launch();try{await approved(b);assert.deepEqual(errors,[])}finally{await b.close()}})().catch(e=>{console.error(e);process.exitCode=1})
