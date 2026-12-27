// node .claude/skills/zvenya-goal-replay/scripts/opponents.cjs index.html [каталог снимков]
// Проверка выбора источника и привязки к голу. Внешние запросы, включая плеер КХЛ, блокируются.
'use strict';
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
const { chromium } = require('playwright');
const [file = 'index.html', out] = process.argv.slice(2);
const origin = 'https://opponent.test', d = '2026-12-06', o = 'Северсталь';
const html = '<!doctype html><html lang="ru"><head><meta charset="utf-8">' +
  '<meta name="viewport" content="width=device-width, initial-scale=1"></head><body>' +
  fs.readFileSync(file, 'utf8') + '</body></html>';
const goals = [
  { us:1, them:0, t:89, mine:true, who:'Ярослав Цулыгин', a:['Родуолд','Кулик'] },
  { us:1, them:1, t:2410, mine:false, who:'Иван Подшивалов', a:['Веряев','Думбадзе'] },
  { us:2, them:1, t:2675, mine:true, who:'Егор Сучков', a:['Жаровский','Алексеев'] },
  { us:2, them:2, t:2873, mine:false, who:'Томас Грегуар', a:['Калдис','Лишка'] }
];
const visitors = [2924800,2925016].map((quote,i) => {
  const {us,them,t,mine,who} = goals[i*2+1];
  const src = 'https://api-video.khl.ru/iframe/feed/start/free_' + 'a'.repeat(32) +
    '/q' + quote + '/' + 'b'.repeat(32) + '/1797456186?lang=ru&width=640&height=360';
  return { us,them,t,mine,who:who.split(' ').reverse().join(' '),quote,src };
});
const native = { id:'c'.repeat(32), analysis:false };
const errors = [];
async function derby(ctx,p,back) {
  const fixture=JSON.parse(fs.readFileSync(path.resolve(path.dirname(file),'.github/server/fixtures/derby_1612.json'),'utf8'));
  const final=Object.values(fixture.changes).reverse().find(change=>change.goals).goals;
  const quotes=[2955148,2955252,2955292,2955808,2956116,2956192,2956472,2956500,2956648,2956684,2956732];
  const day='2026-12-16', items=[...final].reverse().map((j,i)=>{
    const goal=fixture.goals[j],quote=quotes[i],[them,us]=goal.score.split(':').map(Number);
    return {us,them,t:goal.time,who:goal.author.name,mine:goal.author.team_id===fixture.event.team_b.id,
      quote,src:visitors[0].src.replace('/q'+visitors[0].quote+'/', '/q'+quote+'/')};
  });
  const goals=items.map(({us,them,t,mine})=>({us,them,t,mine,
    who:[...fixture.se_goals].reverse().find(r=>r[0]===t&&r[2]===them&&r[3]===us)[1],a:[]}));
  assert.equal(goals.at(-1).who,'Мэттью Маджо');
  const live={on:true,fin:false,home:false,d:day,o:'Ак Барс',period:3,us:5,them:6,goals,pens:[],x:'',
    kickoff:Math.floor(Date.now()/1000)-5100,ts:Math.floor(Date.now()/1000)};
  let publicItems=items,offline=false;
  await ctx.route(origin+'/api/public/live',route=>route.fulfill({json:live}));
  await ctx.route(origin+'/api/public/khl-replays/'+day,route=>offline?route.abort():route.fulfill({json:{items:publicItems}}));
  const link=g=>'replay-'+day+'-'+g.us+'-'+g.them;
  const frame=p.locator('#zvPlayer iframe'),last=items.at(-1);
  const go=async h=>p.evaluate(h=>location.hash=h,h);
  const verify=async g=>{
    await frame.waitFor({state:'attached'});
    assert.equal(await frame.getAttribute('src'),g.src);
    assert((await p.locator('#zvClipTitle').innerText()).startsWith(g.them+':'+g.us));
    assert.equal(await frame.getAttribute('sandbox'),'allow-same-origin allow-scripts allow-presentation');
    assert.equal(await frame.evaluate(f=>f.referrerPolicy),'no-referrer');
  };
  await p.goto(origin+'/?derby=1#'+link(items[0]));
  for(const [i,g] of items.entries()){
    if(i)await go(link(g));
    await verify(g);
    await back();
  }
  await go('games');
  const feed=p.locator('#zvFeedGames');
  await feed.locator('[data-khl="'+last.quote+'"]').waitFor();
  assert.equal(await feed.locator('[data-khl]').count(),11);
  offline=true;
  assert.equal(await p.evaluate(async day=>(await khlForDay(day,true)).length,day),11);
  offline=false;
  publicItems=items.slice(0,-1);
  await p.goto(origin+'/?start='+link(last));
  const waiting=p.locator('#zvPlayer [role=status]').filter({hasText:'Обновить'});
  await waiting.waitFor();
  assert.equal(await frame.count(),0);
  publicItems=items;
  await p.locator('#zvPlayer .zv-source button').click();
  await verify(last);
  await p.evaluate(()=>applyLive({...LIVE,goals:LIVE.goals.slice(0,-1),us:4,ts:LIVE.ts+1}));
  await p.locator('#zvPlayer').waitFor({state:'detached'});
  assert.equal(await p.locator('[data-khl="'+last.quote+'"]').count(),0);
  await go(link(last)+'-3456');
  await waiting.waitFor();
  assert.equal(await frame.count(),0);
  await back();
  goals.at(-1).replay=native;
  live.ts+=3;
  await p.evaluate(live=>applyLive(live),live);
  await go(link(last));
  await verify(last);
  await back();
  publicItems=items.slice(0,-1);
  await p.goto(origin+'/?fallback=1#'+link(last));
  const video=p.locator('#zvPlayer video');
  await video.waitFor({state:'attached'});
  assert.equal(await video.getAttribute('src'),'/api/public/goal/'+native.id+'.mp4');
  assert.equal(await frame.count(),0);
  await back();
}
// Telegram открывает повтор до ответа /me. Сохранённая настройка Pro не даёт права
// запрашивать разбор, а поздний ответ не должен оставлять владельца в плеере Lite.
async function delayedAccess(ctx,p,rows,withMP4) {
  const link='replay-'+d+'-1-1', clip='/api/goal/'+native.id;
  const boot=html.replace('</head>',`<script>Object.assign(localStorage,{'zv-ui':'pro','zv-pro':'yes'})</script></head>`);
  const live={on:true,fin:true,d,o,home:true,period:3,ts:Math.floor(Date.now()/1000),us:2,them:2,goals:rows,pens:[]};
  const pro=p.locator('#zvGoalPro'),sketch=p.locator('#zvPlayer .zv-sketch');
  const requests=[];
  let gate,profile;
  await ctx.route(origin+'/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/')return route.fulfill({contentType:'text/html; charset=utf-8',body:profile==='lite'?html:boot});
    if(path==='/api/public/live')return route.fulfill({json:live});
    if(path==='/api/me'){
      await gate;
      if(profile==='denied')return route.fulfill({status:403,json:{}});
      if(profile==='revoked')return route.fulfill({json:{pro:'no'}});
      return route.fallback();
    }
    if(path.startsWith('/api/goal/'))requests.push(path);
    if(path===clip)return route.fulfill({json:{manual:true,fps:25,frame_count:250}});
    return route.fallback();
  });
  for(const mode of ['hash','start','denied','revoked','lite']){
    profile=mode;
    requests.length=0;
    let release;
    gate=new Promise(resolve=>{release=resolve});
    const auth=p.waitForResponse(origin+'/api/me');
    await p.goto(origin+'/?test='+mode+(['hash','revoked'].includes(mode)?'#':'&start=')+link);
    await p.waitForFunction(link=>location.hash==='#'+link,link);
    await p.waitForTimeout(350);
    assert.deepEqual(requests,[]);
    assert.equal(await pro.count(),0);
    assert.equal(await sketch.isVisible(),false);
    release();
    assert.equal((await auth).status(),mode==='denied'?403:200);
    if(mode==='lite'){
      await sketch.waitFor();
      assert.equal(await p.evaluate(()=>UI),'lite');
      await sketch.click();
      await pro.waitFor();
      assert.equal(await p.evaluate(()=>UI),'pro');
      // Здесь для MP4 намеренно нет медиабайтов. Проверяем повторную загрузку.
      // Декодирование и два видимых окна проверяет test-review.cjs.
      if(withMP4){
        await pro.locator('#retry').waitFor();
        assert.equal(await pro.locator('video').getAttribute('src'),'/api/public/goal/'+native.id+'.mp4')
      }else assert(await pro.locator('#ice').isVisible());
      continue
    }
    if(mode==='denied'||mode==='revoked'){
      await p.locator(withMP4?'#zvPlayer video':'#zvPlayer iframe').waitFor({state:'attached'});
      if(mode==='revoked')assert.equal(await p.evaluate(()=>UI),'lite');
      assert.equal(await sketch.isVisible(),false);
      assert.equal(await pro.count(),0);
      assert.deepEqual(requests,[]);
    }else if(withMP4){
      const video=pro.locator('video');
      await video.waitFor({state:'attached'});
      assert.equal(await video.getAttribute('src'),'/api/public/goal/'+native.id+'.mp4');
      assert.equal(requests.filter(x=>x===clip).length,1);
    }else{
      await sketch.waitFor();
      const frame=await p.locator('#zvPlayer iframe').elementHandle();
      await sketch.click();
      await pro.locator('#pad').waitFor();
      assert(await pro.locator('iframe').evaluate((el,original)=>el===original,frame));
      assert(await pro.locator('iframe').isVisible());
    }
  }
}
async function check(browser, withMP4) {
  const ctx = await browser.newContext({ viewport:{width:390,height:844}, hasTouch:true,
    isMobile:true, serviceWorkers:'block', timezoneId:'Asia/Yekaterinburg' });
  const p = await ctx.newPage();
  p.setDefaultTimeout(7000);
  p.on('pageerror', e => errors.push(e.message));
  const rows = goals.map((g,i) => withMP4 && i===1 ? {...g,replay:native} : g);
  const recent = withMP4 ? [{...rows[1],d,o,home:true}] : [];
  const shots = async name => {
    if(out && !withMP4)await p.screenshot({path:path.join(out,name+'.png'),animations:'disabled'});
  };
  await ctx.addInitScript(() => {
    if(window !== top)return;
    const noop=()=>{};
    window.Telegram={WebApp:{ initData:'test-only', initDataUnsafe:{user:{id:12345},start_param:new URLSearchParams(location.search).get('start')},
      ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,
      disableVerticalSwipes:noop,colorScheme:'light',
      HapticFeedback:{impactOccurred:noop,selectionChanged:noop,notificationOccurred:noop},
      BackButton:{show:noop,hide:noop,onClick:fn=>window.qaBack=fn} }};
    Object.assign(localStorage,{'zv-ui':'lite','zv-team':'sal','zv-onb':'1','zv-lang':'ru','zv-theme':'light'});
  });
  const frames=[];
  await ctx.route('**/*', route => {
    const req=route.request(), url=new URL(req.url()), k=url.pathname;
    if(url.origin!==origin){
      if(url.hostname==='api-video.khl.ru'){
        frames.push(url.href);
        if(req.headers().referer || req.headers()['x-tg-init'])errors.push('Внешний запрос содержит данные приложения');
      }
      return route.abort();
    }
    if(k==='/')return route.fulfill({contentType:'text/html; charset=utf-8',body:html});
    if(k==='/api/me')return route.fulfill({json:{id:'12345',pro:'yes',again:0,fav:[]}});
    if(k==='/api/public/live')return route.fulfill({json:{on:true,fin:false,d,o,home:true,period:3,
      kickoff:Math.floor(Date.now()/1000)-5100,ts:Math.floor(Date.now()/1000),us:2,them:2,x:'',goals:rows,pens:[]}});
    if(k==='/api/public/khl-replays/'+d)return route.fulfill({json:{items:[...visitors].reverse()}});
    if(k==='/api/goal/recent')return route.fulfill({json:{items:recent}});
    return route.fulfill({json:k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:
      k==='/api/public/chats'?{tabs:{}}:{}});
  });
  const back=()=>p.evaluate(()=>window.qaBack());
  const key=(g)=>'[data-khl="'+g.quote+'"]';
  async function play(area,g,expected=1) {
    const button=area.locator(key(g));
    await button.waitFor();
    assert.equal(await area.locator('[data-khl],[data-clip]').count(),expected,'Один плеер на гол');
    assert.match(await button.getAttribute('aria-label'),/Северсталь|соперника/i);
    if(withMP4)return;
    await button.click();
    const frame=p.locator('#zvPlayer iframe');
    await frame.waitFor({state:'attached'});
    assert.equal(await frame.getAttribute('src'),g.src);
    assert.equal(await frame.evaluate(f=>f.referrerPolicy),'no-referrer');
    await back();
    await p.locator('#zvPlayer').waitFor({state:'detached'});
  }
  await p.goto(origin+'/#games');
  const feed=p.locator('#zvFeedGames');
  await feed.locator(key(visitors[1])).waitFor();
  assert.equal(await feed.locator('[data-khl],[data-clip]').count(),2);
  assert.deepEqual(await p.evaluate(({d,g})=>{
    const same=change=>!!khlGoal({d},{...g,...change});
    return [same({}),same({t:g.t+1}),same({mine:true}),same({who:'Иван Иванов'})]
  },{d,g:goals[1]}),[true,false,false,false]);
  for(const g of visitors){
    const row=feed.locator('li.lf-ev').filter({hasText:g.who.split(' ')[0]});
    assert((await row.innerText()).includes(g.us+':'+g.them));
    await play(row,g);
  }
  await shots('opponents-lite');
  await p.locator('.uisw [data-uiset="pro"]').click();
  const live=p.locator('#zvLive');
  for(const g of visitors)await play(live,g,2);
  await shots('opponents-pro');
  await p.evaluate(()=>location.hash='match-dynamics');
  const pro=p.locator('#v-dynamics');
  const tap=a=>pro.locator('button[data-a="'+a+'"]').first().click();
  // Проверяем библиотеку независимо от того, какой матч в приложении последний.
  await p.waitForFunction(()=>curView()==='dynamics'&&document.querySelector('#v-dynamics').shadowRoot?.querySelector('#zvClips'));
  const listing=await p.evaluate(async ({d,o,goals})=>{
    const box=document.body.appendChild(document.createElement('details'));
    const latest={id:d,opp:o,home:true,goals:goals.map(g=>({score:[g.us,g.them],s:g.t,us:g.mine,name:g.who,assist:g.a}))};
    await replayLibrary(box,null,latest);
    const result=[box.querySelectorAll('[data-khl]').length,box.querySelectorAll('[data-clip]').length];box.remove();
    return result
  },{d,o,goals});
  assert.deepEqual(listing,[2,0]);
  await tap('tab:matches');await tap('match:'+d);
  for(const [i,g] of visitors.entries()){
    await tap('ep:'+d+':'+(i*2+1));
    await play(pro.locator('#zvEpisode'),g);
    if(i===1)await shots('opponents-episode');
    await tap('back');
  }
  await tap('heat:'+d);await tap('hs:1');await tap('hm:2');
  await pro.locator('.hm-log summary').click();
  for(const [i,g] of visitors.entries()){
    const row=pro.locator('.hm-row').filter({hasText:i?'47:53':'40:10'});
    await row.click();
    await play(pro.locator('.hm-info'),g);
    if(i===1)await shots('opponents-heat');
  }
  if(withMP4)assert.deepEqual(frames,[]);
  else assert.deepEqual(new Set(frames),new Set(visitors.map(g=>g.src)));
  if(!withMP4)await derby(ctx,p,back);
  // При двух источниках в Telegram, Lite и Pro выбирается тот же официальный повтор.
  await delayedAccess(ctx,p,rows,false);
  if(withMP4){
    await ctx.route(origin+'/api/public/khl-replays/'+d,r=>r.fulfill({json:{items:[]}}));
    await delayedAccess(ctx,p,rows,true);
  }
  await ctx.close();
}
(async()=>{
  if(out)fs.mkdirSync(out,{recursive:true});
  const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||undefined});
  try{
    await check(browser,false);await check(browser,true);
    assert.deepEqual(errors,[]);
    console.log('OK Lite, Pro, эпизоды, карта бросков, приоритет КХЛ и резервный MP4. Дерби 11/11, старт Telegram, ожидание, обновление и отмена. Медленный /me, отказ и отзыв Pro для КХЛ и MP4. Внешний плеер не загружался.');
  }finally{await browser.close()}
})().catch(e=>{console.error(e,errors);process.exitCode=1});
