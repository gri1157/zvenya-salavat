// node .claude/skills/zvenya-app/scripts/test-owner.cjs /tmp/owner-ui
// Переходим по кнопке /admin тестового владельца. За пределы loopback запросов нет.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {spawn}=require('node:child_process'),{once}=require('node:events');
const {createInterface}=require('node:readline'),{chromium}=require('playwright');
const origin='https://owner.test',sdk='https://telegram.org/js/telegram-web-app.js';
const out=process.argv[2];
if(out)fs.mkdirSync(out,{recursive:true});

function fakeSdk({initData,colorScheme,platform}){
 const noop=()=>{},night=colorScheme==='dark';
 const user=JSON.parse(new URLSearchParams(initData).get('user')||'null');
 window.Telegram={WebApp:{
  initData,initDataUnsafe:{user},colorScheme,platform,version:'8.0',isVersionAtLeast:()=>true,
  themeParams:{bg_color:night?'#161c24':'#ffffff',text_color:night?'#ffffff':'#101214'},
  ready(){window.qaReady=true},expand:noop,close:noop,onEvent:noop,disableVerticalSwipes:noop,
  setBackgroundColor:noop,setHeaderColor:noop,setBottomBarColor:noop,
  HapticFeedback:{notificationOccurred:noop,impactOccurred:noop,selectionChanged:noop},
  BackButton:{show:noop,hide:noop,onClick:f=>window.qaBack=f,offClick:noop},
  openLink(url){window.qaOpened=url},
 }}
}

async function scenario(browser,auth,width,theme,role,healthy){
 const host=new URL(auth.url),open=host.searchParams.get('open');
 assert.equal(host.origin+host.pathname,origin+'/api/owner');
 assert(open && /^http:\/\/127\.0\.0\.1:\d+$/.test(auth.server));
 const owner=role==='owner',initData=auth[role]||'',tag=role+'-'+width+'-'+theme;
 const opt={initData,colorScheme:theme,platform:width===390?'ios':'android'};
 const ctx=await browser.newContext({viewport:{width,height:width===390?844:680},colorScheme:theme,
  locale:'ru-RU',reducedMotion:'reduce',timezoneId:'Asia/Yekaterinburg',hasTouch:true,isMobile:true,serviceWorkers:'block'});
 const errors=[],actions=[],statuses=[];
 let sdkLoads=0;
 try{
  const p=await ctx.newPage();
  p.setDefaultTimeout(5000);
  if(healthy)await p.clock.install();
  p.on('pageerror',err=>errors.push(err.message));
  await ctx.route('**/*',async r=>{
   const req=r.request(),url=new URL(req.url()),route=url.pathname;
   if(req.url()===sdk){
    sdkLoads++;
    return r.fulfill({contentType:'application/javascript',body:'('+fakeSdk+')('+JSON.stringify(opt)+')'})
   }
   if(url.origin!==origin||!['/api/owner','/api/owner/action','/api/owner/state'].includes(route)){
    errors.push('Неожиданный запрос '+route);
    return r.abort()
   }
   const api=route!=='/api/owner';
   if(api){
    const headers=req.headers();
    if((headers['x-tg-init']||'')!==initData||headers['x-owner-open']!==open)errors.push('Неверные заголовки доступа');
    if(url.search)errors.push('Параметры переданы в адресе API');
    if(route.endsWith('/action'))actions.push(req.postDataJSON().op)
   }
   const response=await r.fetch({url:auth.server+route+url.search,maxRedirects:0});
   if(api){
    statuses.push(response.status());
    if(/QA_PRIVATE/.test(await response.text()))errors.push('Приватные данные в ответе')
   }
   return r.fulfill({response})
  });
  const doc=await p.goto(auth.url);
  assert.equal(doc.status(),200);
  assert.equal(doc.headers()['cache-control'],'no-store');
  assert.equal(doc.headers()['referrer-policy'],'no-referrer');
  assert.equal(sdkLoads,1);
  const el=sel=>p.locator(sel),btn=a=>el('[data-act="'+a+'"]:visible').last();
  const tap=async a=>btn(a).tap();
  async function check(label){
   assert.deepEqual(errors,[]);
   assert.doesNotMatch(await el('body').innerText(),/QA_PRIVATE|\bNaN\b|\bundefined\b|\[object Object\]/);
   const w=await p.evaluate(()=>Math.max(document.documentElement.scrollWidth,document.body.scrollWidth));
   assert(w<=width,tag+' · '+label+' · ширина '+w);
   const overflow=await el('#view,#sheet,#tabs,button,h1,h2,.card,.item').evaluateAll(nodes=>
    nodes.filter(e=>e.clientWidth>0&&e.scrollWidth-e.clientWidth>2).map(e=>[e.id||e.className,e.scrollWidth,e.clientWidth]));
   assert.deepEqual(overflow,[],tag+' · '+label+' · '+JSON.stringify(overflow));
   if(out)await p.screenshot({path:path.join(out,tag+'-'+label+'.png'),animations:'disabled'})
  }
  if(!owner){
   await el('#view .locked').filter({hasText:'Доступ закрыт'}).waitFor();
   assert.equal(await el('#tabs:visible,#view [data-act="test"]:visible').count(),0);
   assert.deepEqual(actions,[]);
   if(role==='pro')assert(statuses.length,'Не проверена подпись Pro');
   assert(statuses.every(n=>n===403));
   await check('denied');
   return
  }
  await el('#tabs').waitFor();
  await el('#view h1').filter({hasText:'Центр управления'}).waitFor();
  assert.equal(await p.evaluate(()=>window.qaReady),true);
  assert.equal(statuses[0],200);
  assert.equal(await el('html.dark').count(),theme==='dark'?1:0);
  await check(healthy?'healthy':'home');
  if(healthy){
   assert.match(await el('#view .hero').innerText(),/Всё в порядке/);
   await tap('health');await el('#sheet').waitFor();
   await p.evaluate(()=>window.qaBack());await el('#veil').waitFor({state:'hidden'});
   await tap('test');await btn('sendTest').waitFor();
   // Двигаем только таймер клиента. Открытый диалог также должен исчезнуть.
   await p.clock.fastForward(31*60*1000);
   await el('#view .locked').filter({hasText:'Доступ закрыт'}).waitFor();
   assert.equal(await el('#tabs:visible,#sheet:visible,#view .hero,#veil:visible').count(),0);
   assert.deepEqual(actions,[]);await check('expired');
   return
  }
  const state=async()=>{
   const r=await ctx.request.get(auth.server+'/api/owner/state',{headers:{'X-Tg-Init':initData,'X-Owner-Open':open}});
   assert.equal(r.status(),200);
   return r.json()
  };
  const initial=await state();
  assert.equal(initial.users.subscribers,11);
  assert.equal(initial.users.delta,2);
  assert.equal(initial.delivery[0].fail,1);
  assert.equal(initial.teams.toros.live,true);
  async function action(a,op){
   const [r]=await Promise.all([p.waitForResponse(origin+'/api/owner/action'),tap(a)]);
   assert.equal(r.status(),200,op);
   assert.equal(actions.at(-1),op);
   await el('#screen[aria-busy="false"]').waitFor();
   return r.json()
  }
  async function dismiss(){
   await el('#sheet [data-act="dismiss"]:visible').first().tap();
   await el('#veil').waitFor({state:'hidden'})
  }
  const go=t=>el('#tabs [data-act="go:'+t+'"]').tap();
  await tap('test');await btn('sendTest').waitFor();await check('test');
  assert.equal((await action('sendTest','test')).accepted,true);
  await el('#sheet').getByText('Telegram принял тест').waitFor();await check('tested');
  await dismiss();
  await go('games');await check('games');await tap('team:toros');await check('toros');
  assert.match(await el('#sheet').innerText(),/Только в приложении/);
  await tap('sources:toros');await el('#sheet').getByText('Спорт-Экспресс',{exact:false}).first().waitFor();
  await check('sources');await dismiss();
  await tap('room:toros');await tap('roomAsk:toros');
  assert.equal((await state()).chats.toros,true);
  await action('roomDo:toros','chat');await dismiss();
  assert.deepEqual((await state()).chats,{sal:true,toros:false,tolpar:true});
  await go('mail');await check('mail');
  assert.equal(await el('#view .total').innerText(),'80%');
  await tap('mailFilter:failed');
  assert.equal(await el('#view [data-act^="batch:"]').count(),1);
  await tap('batch:'+initial.delivery[0].id);await check('delivery');await dismiss();
  await go('system');await check('system');
  await tap('bot');await check('telegram');
  assert.match(await el('#sheet').innerText(),/Кнопка «Играть»\s*Подтверждена/);
  await dismiss();
  await tap('users');await check('users');
  const forecastDays=async()=>el('#sheet .kv span').allTextContents().then(labels=>labels.filter(v=>/^\d\d\.\d\d\.\d{4}$/.test(v)));
  const expected=initial.users.forecasts.slice().reverse().map(g=>g.d.split('-').reverse().join('.'));
  assert.deepEqual(await forecastDays(),expected);
  await dismiss();await tap('users');assert.deepEqual(await forecastDays(),expected);await dismiss();
  await tap('features');await check('features');await tap('featureAsk:board');
  assert.equal((await state()).features.board,true);
  await action('featureDo:board','feature');
  await el('#sheet [data-act="featureAsk:board"][aria-checked="false"]').waitFor();await dismiss();
  assert.deepEqual((await state()).features,{board:false,vote:true,recap:true});
  await tap('backup');await action('makeCopy','backup');
  await el('#sheet').getByText('Проверено файлов').waitFor();await check('backup');await dismiss();
  assert((await state()).manual.size>0);
  await tap('versions');await check('versions');
  assert.match(await el('#sheet').innerText(),/Версии совпадают/);
  if(initial.rollback){
   assert.equal(initial.rollback.version,initial.version);
   assert.match(initial.rollback.url,/^https:\/\/github\.com\/gri1157\/zvenya-salavat\/compare\/main\.\.\.rollback\/[.\w-]+\?expand=1$/);
   await tap('rollback');await check('rollback');
   await action('prepare','prepare');
   assert.equal(await p.evaluate(()=>window.qaOpened),undefined);
   await tap('github');
   assert.equal(await p.evaluate(()=>window.qaOpened),initial.rollback.url)
  }else{
   // При несовпадении версии центра и страницы откат закрыт.
   assert.equal(await btn('rollback').count(),0)
  }
  await dismiss();
  await tap('log');await check('log');await dismiss();
  await tap('alerts');await check('alerts');await dismiss();
  assert.deepEqual(actions,['test','chat','feature','backup',...(initial.rollback?['prepare']:[])]);
  assert(statuses.every(n=>n===200));
  assert.deepEqual(errors,[])
 }finally{await ctx.close()}
}

async function run(browser,width,theme,healthy=false){
 const svc=spawn('python3',['-B','-u',path.join(__dirname,'owner-fixture.py'),...(healthy?['--healthy']:[])],{
  stdio:['pipe','pipe','inherit'],env:{PATH:process.env.PATH,PYTHONUTF8:'1'}
 });
 const end=once(svc,'close');
 let ok=false;
 try{
  const events=createInterface({input:svc.stdout});
  let auth;
  for await(const line of events){
   if(line.startsWith('{"server"')){auth=JSON.parse(line);break}
  }
  assert(auth,'Локальный сервер недоступен');
  for(const role of (healthy?['owner']:['pro','empty','owner']))await scenario(browser,auth,width,theme,role,healthy);
  ok=true
 }finally{
  svc.stdin.end(ok?'verify\n':'\n');
  const [code]=await end;
  if(ok)assert.equal(code,0,'Проверка отправки или архива')
 }
 console.log(healthy?'OK /admin, сводка, Назад и истечение сессии':'OK /admin, владелец, отказ Pro и без подписи, четыре раздела, копия и тест',width,theme)
}
(async()=>{
 const browser=await chromium.launch();
 try{
  await run(browser,390,'light');
  await run(browser,320,'dark');
  await run(browser,390,'light',true)
 }finally{await browser.close()}
})().catch(err=>{
 console.error(String(err.stack||err).replace(/open=[\w-]+/g,'open=***').slice(0,1200));process.exitCode=1
})
