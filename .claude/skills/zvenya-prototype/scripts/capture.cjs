// node capture.cjs before|after
// Real HTML and owner API on loopback. Offline Telegram bridge, synthetic data and clocks.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require('playwright'),{spawn}=require('node:child_process'),{once}=require('node:events'),{createInterface}=require('node:readline');
const version=process.argv[2]||'before';assert(['before','after'].includes(version));
const root=path.join(__dirname,version),out=path.join(__dirname,'shots',version);
fs.mkdirSync(out,{recursive:true});
const date=new Date('2026-12-14T08:00:00Z'),origin='https://zvenya.test',width=390,height=728;
const html='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>'+
 fs.readFileSync(path.join(root,'index.html'),'utf8')+'</body></html>';
const controls={};
const maps={
 'tactics':'#subtabs a[href="#match-tactics"]',
 'before':'#subtabs a[href="#match"]',
 'post':'#subtabs a[href="#match-post"]',
 'library':'#v-tactics .tb-scene [data-tb="library"]',
 'lineup':'#v-tactics .tb-scene [data-tb="lineup"]',
 'full':'#v-tactics .tb-scene [data-tb="full"]',
 'steps':'#v-tactics .tb-scene [data-tb="steps"]',
 'play':'#v-tactics .tb-scene [data-tb="play"]',
 'close':'#v-tactics .tb-sheet [data-tb="close"]',
 'back':'#v-tactics .tb-sheet [data-tb="back"]',
 'all':'#gLg [data-glg=""]',
 'season':'#gPer [data-gper="all"]',
 'refresh':'#view [data-act="refresh"]'
};
for(const t of ['home','games','mail','system'])maps['go:'+t]='#tabs [data-act="go:'+t+'"]';
for(const t of ['sal','toros','tolpar','nat'])maps['team:'+t]='#v-games [data-team="'+t+'"]';
for(const t of ['game','games','board','league','players','match','team','plr','gk','opp'])maps['nav:'+t]='nav a[href="#'+t+'"]';
async function snap(p,name){
 await p.evaluate(()=>document.fonts.ready);
 await p.waitForTimeout(140);
 const regions=await p.evaluate(({maps,width,height})=>{
  const result={};
  if(innerWidth!==width||innerHeight!==height||document.body.scrollWidth>width)throw Error('Incorrect viewport');
  if(/QA_PRIVATE|NaN|undefined|@@hero/.test(document.body.innerText))throw Error('Invalid screenshot data');
  for(const [key,sel] of Object.entries(maps)){
   for(const e of document.querySelectorAll(sel)){
    const r=e.getBoundingClientRect();
    const x=Math.max(0,Math.round(r.left)),y=Math.max(0,Math.round(r.top));
    const w=Math.min(width,Math.round(r.right))-x,h=Math.min(height,Math.round(r.bottom))-y;
    if(w<10||h<10||!e.contains(document.elementFromPoint(x+w/2,y+h/2)))continue;
    result[key]={x,y,w,h};break
   }
  }
  return result
 },{maps,width,height});
 controls[name]=regions;
 await p.screenshot({path:path.join(out,name+'.png'),type:'png',animations:'disabled',scale:'device'});
 console.log(name,Object.keys(regions).join(' '))
}
async function at(p,sel,y=8){
 const q=p.locator(sel);await q.waitFor();
 await q.evaluate((e,y)=>scrollTo({top:window.scrollY+e.getBoundingClientRect().top-y,behavior:'instant'}),y)
}
async function visit(browser,ui,theme,auth,run){
 const ctx=await browser.newContext({viewport:{width,height},deviceScaleFactor:2,isMobile:true,hasTouch:true,colorScheme:theme,reducedMotion:'reduce',locale:'ru-RU',timezoneId:'Asia/Yekaterinburg',serviceWorkers:'block'});
 const errors=[];
 try{
  await ctx.addInitScript(({ui,theme,init})=>{
   const noop=()=>{};
   let seed=2178;
   Math.random=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296);
   Object.assign(localStorage,{'zv-ui':ui,'zv-theme':theme,'zv-onb':'1','zv-lang':'ru'});
   if(ui==='pro')localStorage['zv-pro']='yes';
   window.Telegram={WebApp:{initData:init,initDataUnsafe:{user:{id:900,first_name:'Тест'}},colorScheme:theme,ready:noop,expand:noop,onEvent:noop,
    setHeaderColor:noop,setBackgroundColor:noop,disableVerticalSwipes:noop,HapticFeedback:{selectionChanged:noop,notificationOccurred:noop,impactOccurred:noop},
    BackButton:{show:noop,hide:noop,onClick:f=>window.qaBack=f}}};
  },{ui,theme,init:auth?auth.owner:'test-only'});
  await ctx.route('**/*',async r=>{
   const req=r.request(),url=new URL(req.url()),k=url.pathname;
   if(auth){
    if(url.origin==='https://owner.test'&&['/api/owner','/api/owner/state'].includes(k)&&req.method()==='GET'){
     const response=await r.fetch({url:auth.server+k+url.search,maxRedirects:0});
     if(!response.ok())errors.push('owner '+response.status());
     return r.fulfill({response})
    }
    if(req.url()==='https://telegram.org/js/telegram-web-app.js')return r.fulfill({contentType:'application/javascript',body:'/* offline */'});
    errors.push('Unexpected request in owner');return r.abort()
   }
   if(url.origin!==origin)return r.abort();
   if(k==='/')return r.fulfill({contentType:'text/html; charset=utf-8',body:html});
   const json=k==='/api/me'?{pro:'yes',again:0,id:'900',fav:[]}:k==='/api/leagues'?{leagues:[]}:
    k.startsWith('/api/c/')?{docs:[]}:k==='/api/public/chats'?{tabs:{}}:{};
   return r.fulfill({json})
  });
  const p=await ctx.newPage();
  p.setDefaultTimeout(7500);p.on('pageerror',err=>errors.push(err.message));
  if(auth){
   await p.clock.setFixedTime(date);await p.addInitScript(()=>{performance.now=()=>0})
  }else await p.clock.setFixedTime(date);
  await run(p);
  assert.deepEqual(errors,[])
 }finally{await ctx.close()}
}
async function pro(browser,theme){
 await visit(browser,'pro',theme,null,async p=>{
  const me=p.waitForResponse(origin+'/api/me');await p.goto(origin+'/#match-tactics');await (await me).finished();
  await p.locator('#v-tactics .tb-scene .tb-ice').waitFor();
  await p.waitForTimeout(300);
  await at(p,'#subtabs');
  await snap(p,'tactics-'+theme);
  if(theme==='dark'){
   for(const action of ['library','lineup']){
    await p.locator(maps[action]).tap();
    await p.locator('.tb-sheet').waitFor();
    await snap(p,action+'-dark');await p.locator(maps.close).tap();await p.locator('.tb-sheet').waitFor({state:'hidden'})
   }
  }
 })
}
async function lite(browser){
 await visit(browser,'lite','dark',null,async p=>{
  const me=p.waitForResponse(origin+'/api/me');await p.goto(origin+'/#games');await (await me).finished();
  await p.locator('#v-games:visible').waitFor();await p.waitForTimeout(300);
  for(const key of ['sal','toros','tolpar','nat']){
   const selector=maps['team:'+key];
   await p.locator(selector).tap();await p.locator(selector+'[aria-pressed=true]').waitFor();
   await at(p,'#v-games .teampick',172);
   await snap(p,'match-'+key)
  }
  await p.goto(origin+'/#game');
  await p.locator(maps.all).waitFor();await p.waitForTimeout(280);
  await at(p,maps.all,280);await snap(p,'predictions-dark')
 })
}
async function owner(browser){
 const fixture=path.join(root,'.claude/skills/zvenya-app/scripts/owner-fixture.py');
 const script='import runpy,time,sys; time.time=lambda:'+String(+date/1000)+'; runpy.run_path(sys.argv[1],run_name="__main__")';
 const child=spawn('python3',['-B','-u','-c',script,fixture,'--healthy'],{stdio:['pipe','pipe','inherit'],env:{PATH:process.env.PATH,PYTHONUTF8:'1'}}),end=once(child,'close');
 try{
  let auth;
  for await(const line of createInterface({input:child.stdout})){if(line.startsWith('{"server"')){auth=JSON.parse(line);break}}
  assert(auth&&/^http:\/\/127\.0\.0\.1:\d+$/.test(auth.server));
  await visit(browser,'owner','light',auth,async p=>{
   await p.goto(auth.url);
   await p.locator('#tabs:visible').waitFor();
   for(const name of ['home','mail']){
    await p.locator(maps['go:'+name]).tap();
    await p.locator(maps['go:'+name]+'[aria-current=page]').waitFor();
    await snap(p,'owner-'+name)
   }
  })
 }finally{child.stdin.end('\n');await end}
}
(async()=>{
 const b=await chromium.launch();
 try{
  const result=await Promise.allSettled([pro(b,'light'),pro(b,'dark'),lite(b),owner(b)]);
  for(const v of result)if(v.status==='rejected')throw v.reason;
  assert.equal(Object.keys(controls).length,11);
  fs.writeFileSync(path.join(out,'buttons.json'),JSON.stringify(Object.fromEntries(Object.entries(controls).sort()),null,2)+'\n');
 }finally{await b.close()}
})().catch(err=>{console.error(String(err.stack||err).replace(/open=[\w-]+/g,'open=***').slice(0,800));process.exitCode=1})
