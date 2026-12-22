// node test-dynamics.cjs index.html /tmp/dynamics
// Проверка Mini App на реальном index.html. Все обращения к серверу и Telegram заменены локальными ответами.
const {chromium}=require('playwright');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const [file='index.html',out]=process.argv.slice(2),origin='https://dynamics.test';
const html='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+
 fs.readFileSync(file,'utf8')+'</body></html>';
const errors=[];
if(out)fs.mkdirSync(out,{recursive:true});
async function open(b,pro,{cached=false,guest=false,direct=true,width=390,height=844,lang='ru',theme='light'}={}){
 const p=await b.newPage({viewport:{width,height},hasTouch:true,isMobile:true,locale:'ru-RU',timezoneId:'Asia/Yekaterinburg',serviceWorkers:'block'});
 p.setDefaultTimeout(5000);
 p.on('pageerror',e=>errors.push(e.message));
 await p.addInitScript(({cached,guest,lang,theme})=>{
  const noop=()=>{};
  window.Telegram={WebApp:{initData:'test-only',initDataUnsafe:{user:{id:12345,first_name:'QA'}},colorScheme:theme,
   ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,disableVerticalSwipes:noop,
   HapticFeedback:{impactOccurred:noop,notificationOccurred:noop,selectionChanged:noop},
   BackButton:{show:noop,hide:noop,onClick:f=>window.qaBack=f}}};
  localStorage['zv-lang']=lang;localStorage['zv-onb']='1';localStorage['zv-theme']=theme;
  localStorage['zv-ui']=cached?'pro':'lite';
  if(cached)localStorage['zv-pro']='yes';
  if(guest)localStorage['zv-guest']='1';
 },{cached,guest,lang,theme});
 // Даже при доступе в кэше ждём подтверждения от сервера.
 let release;
 const gate=new Promise(done=>{release=done});
 await p.route('**/*',async r=>{
  const req=r.request(),url=new URL(req.url()),k=url.pathname;
  if(url.origin!==origin)return r.abort();
  if(k==='/')return r.fulfill({contentType:'text/html; charset=utf-8',body:html});
  if(k==='/api/me'){
   if(req.headers()['x-tg-init']!=='test-only')errors.push('Missing Telegram header');
   await gate
  }
  if(!['GET','HEAD'].includes(req.method())&&k!=='/api/profiles')errors.push(req.method()+' '+k);
  const json=k==='/api/me'?{pro,again:0,id:'12345',fav:[]}:k==='/api/leagues'?{leagues:[]}:
   k.startsWith('/api/c/')?{docs:[]}:k==='/api/public/chats'?{tabs:{}}:{};
  return r.fulfill({json})
 });
 const me=p.waitForResponse(origin+'/api/me');
 await p.goto(origin+(direct?'/#match-dynamics':'/#board'));
 await p.locator('html.tg').waitFor({state:'attached'});
 const before=await p.locator('#v-dynamics .page').count();
 release();await (await me).finished();
 assert.equal(before,0,'Раздел появился до проверки Pro');
 await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r()))));
 return p
}
async function denied(b,pro,opts){
 const p=await open(b,pro,opts);
 await p.locator('html[data-ui=lite] [data-uiset=pro].locked').waitFor();
 assert.equal(await p.locator('#v-dynamics:visible,#subtabs a[href="#match-dynamics"]:visible').count(),0);
 await p.click('[data-uiset=pro]');
 await p.locator('#shName').filter({hasText:'Доступ по заявке'}).waitFor();
 assert.equal(await p.locator('#v-dynamics .page').count(),0);
 await p.context().close()
}
async function approved(b,opts){
 const p=await open(b,'yes',opts),scope=p.locator('#v-dynamics');
 const q=sel=>scope.locator(sel),action=a=>q('button[data-a="'+a+'"]').first(),tap=a=>action(a).tap();
 const pressed=async a=>assert.equal(await action(a).getAttribute('aria-pressed'),'true',a);
 const tgBack=()=>p.evaluate(()=>window.qaBack());
 const num=async el=>Number(await el.innerText());
 const sum=async sel=>(await q(sel).allInnerTexts()).reduce((a,v)=>a+Number(v),0);
 const check=async label=>{
  const text=await q('.phone').innerText();
  assert.doesNotMatch(text,/\b(NaN|Infinity|undefined)\b|\[object Object\]/);
  if(opts.lang==='en')assert.doesNotMatch(text,/[а-яё]/i,label);
  // Сопоставляем вычисленные стили в теневом дереве и обычном интерфейсе Pro.
  const mismatches=await q('.phone').evaluate(phone=>{
   const result=[];
   const compare=(elements,reference,fields)=>{
    const target=getComputedStyle(document.querySelector(reference));
    for(const element of elements){
     const style=getComputedStyle(element);
     for(const key of fields)if(style[key]!==target[key])
      result.push([element.localName,element.getAttribute('class'),reference,key,style[key],target[key]])
    }
   };
   const font=['fontFamily','fontSize','fontWeight','lineHeight','letterSpacing','fontVariantNumeric'];
   compare([phone],'body',font);
   for(const [selector,reference] of [['h1','.brand h1'],['h2','h2'],['h3','h3'],
    ['.back,.site,.zv-clip,.menurow','.btn'],['.periods button','.seg button'],['.tabs button','nav a'],
    ['.split b,.tallies b,.hm-metrics b','#v-board .tile b'],['button.gline,.line','table'],['.glabel,div.line:first-child>small','th']]){
    const elements=phone.querySelectorAll(selector);
    if(elements.length)compare(elements,reference,font)
   }
   compare(phone.querySelectorAll('.range, .note, .tag, .ticks, .gline span, .event, .goalrow, .dyb, select, option, svg, svg text'),'body',['fontFamily']);
   compare(phone.querySelectorAll('.bigstat b, .bigstat strong, .ephero .huge, .dyb-score, .goalrow strong, .periodsummary b'),'.brand h1',['fontFamily']);
   return result.slice(0,8)
  });
  assert.deepEqual(mismatches,[],label+' — отличаются шрифты Pro');
  if(label==='heat')assert(await q('.hm-switch .seg button').evaluateAll(nodes=>nodes.length===2&&nodes.every(n=>n.scrollWidth<=n.clientWidth+1&&n.offsetHeight<40)),'Подписи переключателя площадки должны помещаться в одну строку');
  for(const s of ['.phone','.scroll']){
   assert(await q(s).evaluate(el=>el.scrollWidth<=el.clientWidth+1),label+' '+s+' horizontal overflow')
  }
  if(out&&label)await p.screenshot({path:path.join(out,'dynamics-'+opts.width+'-'+opts.lang+'-'+label+'.png'),animations:'disabled'})
 };
 const enter=async()=>{
  await p.locator('#subtabs a[href="#match-dynamics"]').tap();
  await q('dialog.phone[open] .page').waitFor()
 };
 const checkTheme=async theme=>{
  assert.equal(await action('back').innerText(),opts.lang==='en'?'Back to match':'Назад к матчу');
  const ui=await q('dialog.phone[open]').evaluate(phone=>{
   const base=document.documentElement,root=getComputedStyle(base),panel=getComputedStyle(phone);
   const probe=document.createElement('span');
   probe.style.cssText='display:none;background:var(--accent);color:var(--accent-ink);border-color:var(--surface)';
   base.append(probe);
   const pro=getComputedStyle(probe),active=[pro.backgroundColor,pro.color],surface=pro.borderTopColor;
   probe.remove();
   const back=phone.querySelector('.back');
   const roles=['.back','.periods [aria-pressed=true]','.tabs [aria-current]'];
   const colors=roles.map(selector=>{
    const node=getComputedStyle(phone.querySelector(selector));
    return [node.backgroundColor,node.color]
   });
   return {theme:base.dataset.zt,expected:[root.backgroundColor,root.backgroundImage],actual:[panel.backgroundColor,panel.backgroundImage],
    surface,card:getComputedStyle(phone.querySelector('.card')).backgroundColor,active,colors,
    fits:back.offsetHeight>=44&&back.scrollWidth<=back.clientWidth+1&&phone.querySelector('.top').scrollWidth<=phone.clientWidth+1}
  });
  assert.equal(ui.theme,theme);
  assert.deepEqual(ui.actual,ui.expected,'Фон должен совпадать с основной темой Pro');
  assert.equal(ui.card,ui.surface);
  for(const pair of ui.colors)assert.deepEqual(pair,ui.active,'Кнопки должны использовать цвета темы Pro');
  assert(ui.fits,'Кнопка возврата должна целиком помещаться в шапке');
  const luminance=rgb=>rgb.match(/\d+/g).reduce((sum,n,i)=>{
   const c=n/255;
   return sum+[.2126,.7152,.0722][i]*(c<=.04045?c/12.92:((c+.055)/1.055)**2.4)
  },0);
  const [a,b]=ui.active.map(luminance);
  assert((Math.max(a,b)+.05)/(Math.min(a,b)+.05)>=4.5,'Контраст кнопки возврата ниже 4.5');
 };
 if(!opts.direct){
  await p.click('[data-uiset=pro]:not(.locked)');await p.click('nav a[href="#match"]');await enter()
 }else await q('dialog.phone[open] .page').waitFor();
 assert.equal(new URL(p.url()).hash,'#match-dynamics');
 const checkOverview=async()=>{
  const expected=await p.evaluate(()=>{
   const d=latestReviewDay(razDates()[0]||'');
   return goalReviewGame(d)?.goals?.length?[d]:[]
  });
  assert.equal(await q('button[data-derby-goal]').count(),0,'В обзоре осталась закреплённая кнопка дерби');
  assert.equal(await q('.page').getByRole('button',{name:/Разбор 11 голов|11 goal breakdowns/}).count(),0);
  assert.deepEqual(await q('#zvLatestReview button').evaluateAll(nodes=>nodes.map(b=>b.dataset.reviewDay)),expected);
  assert.equal(await q('#zvClips').count(),1,'Пропал список повторов');
 };
 await checkOverview();
 await check('overview');
 assert.match(await q('.phone').innerText(),opts.lang==='en'?/Game dynamics/:/Динамика матча/);
 if(!await action('p:0').count()){
  await q('.page .empty').waitFor();
  assert.equal(await p.evaluate(()=>GAMES.some(g=>Array.isArray(LGM.sg?.[g.d]))),false,'Есть протоколы, но не показано ни одной игры');
  await tgBack();await q('dialog.phone[open]').waitFor({state:'hidden'});await p.context().close();return
 }
 const theme=opts.theme==='light'?'dark':'light';
 assert.equal(await q('.phone').getAttribute('data-theme'),opts.theme);
 await checkTheme(opts.theme);
 await tap('theme');await q('.phone[data-theme='+theme+']').waitFor();await check(theme);
 await checkTheme(theme);
 await tap('rules');await q('.explanation').first().waitFor();await check('rules');await tgBack();await checkOverview();
 await pressed('p:0');
 const n=await sum('.split button b');
 assert(n>0);
 const goals=await sum('.tallies b');
 assert.equal(await q('.bars .pair').count(),13);
 await tap('seg:0');await pressed('seg:0');await tap('bin:0');await check();await tgBack();await pressed('seg:0');
 if(await action('benchmark').count()){await tap('benchmark');await check('comparison');await tap('back')}
 await tap('venue');await q('#modal[open]').waitFor();await check('venue');await tgBack();await q('#modal[open]').waitFor({state:'hidden'});
 if(await action('heat').count()){await tap('heat');await q('.hm-pick select').first().waitFor();await check('heat');await tgBack()}
 let places=0;
 for(const k of ['home','away','all']){
  await tap('venue');await tap('h:'+k);
  const count=await sum('.split button b');
  if(k==='all'){assert.equal(count,n);assert.equal(places,n)}
  else{
   places+=count;
   await tap('tab:matches');assert.equal(await q('button.gline').count(),count);
   await tap('tab:overview')
  }
 }
 for(const v of [1,2,3]){
  await tap('p:'+v);await pressed('p:'+v);assert.equal(await q('.bars .pair').count(),4);
  assert.equal(await sum('.split button b'),n);
  await tap('tab:situation');await pressed('p:'+v);await tap('cond:1');await pressed('cond:1');
  if(v!==1){await tap('cond:2');await pressed('cond:2')}
  await tap('cond:0');await check(v===3?'scenario':null);
  if(await action('list:good').count()){
   const good=await num(q('.bigstat strong'));
   await tap('list:good');assert.equal(await q('button.gline').count(),good);
   await tgBack();await pressed('cond:0')
  }
  await tap('tab:overview')
 }
 await tap('p:4');await pressed('p:4');const extra=await sum('.tallies b');
 await tap('tab:react');assert.equal(await q('.windows').count(),0);await check('ot');
 await tap('p:0');let total=0;
 for(const side of [1,0]){
  await tap('side:'+side);await pressed('side:'+side);
  const episodes=await q('.matrix i').count();total+=episodes;
  for(const i of [0,1,3,4,2]){
   await tap('w:'+i);await pressed('w:'+i);
   assert.equal(await sum('.choices button b'),episodes);
   assert.equal(await q('.matrix i').count(),episodes)
  }
 }
 assert.equal(total+extra,goals,'Реакции должны учитывать каждый гол основного времени один раз');
 await check('reaction');
 const first=await num(q('[data-a="phase:0"] b'));
 await tap('phase:0');assert.equal(await q('.event').count(),first);
 await tgBack();await pressed('w:2');await pressed('side:0');
 await tap('tab:matches');assert.equal(await q('button.gline').count(),n);
 const order=()=>q('button.gline').evaluateAll(rows=>rows.map(r=>r.dataset.a));
 const dates=await order();await tap('order:1');assert.deepEqual(await order(),dates.reverse());await check('matches');
 await q('button.gline').first().tap();await q('.gamehero').waitFor();await check('game');
 await tap('back');await tap('tab:overview');await tap('back');
 await p.waitForURL('**/#match');await q('dialog.phone[open]').waitFor({state:'hidden'});
 await enter();
 if(goals){
  // Исходная пятиминутка автоматически выбирается по максимальной сумме голов.
  await q('.picked').tap();
  const episode=q('.event').first(),id=await episode.getAttribute('data-a');
  await episode.tap();await check('episode');
  if(await action('w:0').count()){await tap('w:0');await pressed('w:0')}
  const board=q('button[data-a^="board:"]');
  await board.tap();await q('.dyb').waitFor();await check('board');
  const puck=q('.dyb-puck'),read=()=>puck.evaluate(el=>el.style.top);
  const start=await read();await puck.press('ArrowUp');assert.notEqual(await read(),start);
  await q('.dyb-steps button:last-child').tap();await q('.dyb-play').tap();await q('.dyb-running').waitFor();
  await q('.dyb-reset').tap();assert.equal(await read(),start);
  await tgBack();await board.waitFor();await tgBack();assert.equal(await episode.getAttribute('data-a'),id);
  await episode.tap();await board.tap();
  await p.evaluate(()=>proSet({pro:'yes',features:{board:false}}));
  await q('.dyb').waitFor({state:'hidden'});await board.waitFor({state:'hidden'});
  await q('.phone[open]').waitFor()
 }
 await p.evaluate(()=>proSet({pro:'no'}));
 await p.locator('html[data-ui=lite]').waitFor({state:'attached'});
 await scope.waitFor({state:'hidden'});
 assert(!await q('dialog[open]').count(),'После отзыва Pro остался открытый диалог');
 await p.context().close()
}
(async()=>{
 const b=await chromium.launch();
 try{
  for(const [state,opts] of [['none',{}],['wait',{}],['no',{cached:true}],['yes',{cached:true,guest:true}]])await denied(b,state,opts);
  console.log('OK Dynamics access: pending, denied, revoked, guest, cached session');
  for(const opts of [{width:390,height:844,lang:'ru',theme:'light',direct:false},{width:320,height:640,lang:'en',theme:'dark',direct:true,cached:true}]){
   await approved(b,opts);console.log('OK Dynamics',opts.width,opts.lang)
  }
  assert.deepEqual(errors,[])
 }finally{await b.close()}
})().catch(err=>{console.error(err,errors);process.exitCode=1});
