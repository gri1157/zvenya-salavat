// node .claude/skills/zvenya-goal-replay/scripts/test-all-goals.cjs index.html
// Архив, финал до утренней загрузки и поздний повтор. Все запросы перехватываются.
'use strict';
const fs=require('node:fs'),assert=require('node:assert/strict');
const {chromium}=require('playwright');
const origin='https://postgame.test',khl='https://api-video.khl.ru',date='2026-12-01',derby='2026-12-16';
const html='<!doctype html><html lang="ru"><head><meta charset="utf-8">'+
  '<meta name="viewport" content="width=device-width, initial-scale=1"></head><body>'+
  fs.readFileSync(process.argv[2]||'index.html','utf8')+'</body></html>';
const clip=(quote,patch={})=>({us:1,them:0,t:2621,who:'Жаровский Александр',mine:true,quote,
  src:khl+'/iframe/feed/start/free_'+'a'.repeat(32)+'/q'+quote+'/'+'b'.repeat(32)+'/1797456186?lang=ru',...patch});
const correct=clip(100),wrong=[clip(101,{who:'Кузьмин Глеб'}),clip(102,{t:2622}),clip(103,{mine:false}),clip(104,{us:2})];

async function archive(p){
  const result=await p.evaluate(({derby,date})=>{
    const checked=(condition,what)=>{if(!condition)throw Error(what)};
    let games=0,all=0,modeled=0,shootouts=0;
    for(const g of GAMES.filter(x=>x.d<=derby)){
      const day=g.d,match=goalReviewGame(day),trace=LGM.sg[day];
      checked(match&&match.d===day&&match.home===!!g.h&&match.o===g.o,day+' · матч');
      checked(match.us===g.gf&&match.them===g.ga,day+' · итог');
      const bonus=Number(g.x==='Б');
      checked(match.goals.length===trace.length&&trace.length===g.gf+g.ga-bonus,day+' · игровые шайбы');
      games++;all+=trace.length;shootouts+=bonus;
      const models=day===derby?null:goalSequence(match);
      if(models)checked(models.length===trace.length,day+' · число схем');
      let us=0,them=0;
      trace.forEach(([t,side,who,assists],i)=>{
        const mine=(side===0)===!!g.h,goal=match.goals[i],key=day+' · '+t;
        if(mine)us++;else them++;
        checked(goal.mine===mine&&goal.t===t&&goal.who===who&&goal.us===us&&goal.them===them,key+' · протокол');
        checked(JSON.stringify(goal.a)===JSON.stringify(assists),key+' · передачи');
        if(day===derby)return;
        checked(Array.isArray(models),key+' · нет схемы');
        modeled++;
        const model=models[i],a=model.a,score=g.h?us+':'+them:them+':'+us;
        checked(model.t===t&&model.score===score&&model.mine===mine,key+' · табло');
        checked(a.id===i+1&&a.phases.length>=2&&a.phases[a.choice],key+' · фазы');
        checked(a.phases.every((ph,j)=>Number.isFinite(ph.t)&&(!j||ph.t>a.phases[j-1].t)&&
          Object.values(ph.pos).every(xy=>xy.length===2&&xy.every(Number.isFinite))),key+' · позиции');
        checked(a.track.length>=2&&a.track.every(([s,x,y],j)=>
          Number.isFinite(s)&&(!j||s>a.track[j-1][0])&&x>=0&&x<=28&&y>=0&&y<=30),key+' · шайба');
        checked(a.A&&a.B&&a.A.title!==a.B.title,key+' · варианты');
        for(const plan of [a.A,a.B])checked(plan.arrows.length&&plan.arrows.every(([id,x,y])=>
          (a.phases[a.choice].pos[id]||id==='z'&&a.defense)&&Number.isFinite(x)&&Number.isFinite(y)),key+' · маршрут');
      });
    }
    // Устаревшие координаты не должны попадать в разбор после правки протокола.
    const goal=goalReviewGame(date).goals[0],map=SHOT_MAP[date];
    checked(goal.number===97&&goal.shot?.length===2,date+' · автор и место броска');
    try{
      SHOT_MAP[date]={...map,shots:map.shots.map(r=>r[3]?[r[0],r[1],r[2]+1,...r.slice(3)]:r)};
      const stale=goalReviewGame(date);
      checked(stale.goals.every(g=>g.shot===null)&&goalSequence(stale).length===2,date+' · устаревшие точки');
    }finally{SHOT_MAP[date]=map}
    return {games,all,modeled,shootouts};
  },{derby,date});
  assert.deepEqual(result,{games:35,all:212,modeled:201,shootouts:3});
}

async function check(browser){
  const context=await browser.newContext({viewport:{width:390,height:844},hasTouch:true,isMobile:true,
    serviceWorkers:'block',timezoneId:'Asia/Yekaterinburg'});
  const p=await context.newPage(),errors=[],frames=[];
  p.setDefaultTimeout(10000);
  p.on('pageerror',err=>errors.push(err.message));
  await context.addInitScript(()=>{
    if(window!==top)return;
    const noop=()=>{};
    window.Telegram={WebApp:{initData:'test-only',initDataUnsafe:{user:{id:12345}},
      ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,colorScheme:'light',
      disableVerticalSwipes:noop,HapticFeedback:{impactOccurred:noop,notificationOccurred:noop,selectionChanged:noop},
      BackButton:{show:noop,hide:noop,onClick:f=>window.qaBack=f}}};
    Object.assign(localStorage,{'zv-ui':'pro','zv-pro':'yes','zv-onb':'1','zv-lang':'ru','zv-team':'sal'});
  });
  let published=false;
  await context.route('**/*',route=>{
    const req=route.request(),u=new URL(req.url()),k=u.pathname;
    if(u.origin===khl){
      frames.push(u.href);
      if(req.headers().referer||req.headers()['x-tg-init'])errors.push('Данные приложения в плеере');
      return route.fulfill({contentType:'text/html',body:'<!doctype html><title>Плеер</title>'});
    }
    if(u.origin!==origin)return route.abort();
    if(k==='/')return route.fulfill({contentType:'text/html; charset=utf-8',body:html});
    if(k==='/api/me')return route.fulfill({json:{id:'12345',pro:'yes',features:{board:true},fav:[]}});
    if(k.startsWith('/api/public/khl-replays/')){
      const items=k==='/api/public/khl-replays/'+date?(published?[...wrong,correct]:wrong):[];
      return route.fulfill({json:{items}});
    }
    return route.fulfill({json:k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:
      k==='/api/public/chats'?{tabs:{}}:k==='/api/goal/recent'?{items:[]}:{}});
  });
  const panel=p.locator('section#v-toi'), sel=panel.locator('#razSel');
  const review=d=>panel.locator('[data-game-review="'+d+'"]');
  const host=p.locator('#zvPlayer > #zvDerby'),el=id=>host.locator('#'+id);
  const close=async()=>{await el('closeDerby').click();await host.waitFor({state:'detached'})};
  try{
    await p.goto(origin+'/#match-post');
    await p.evaluate(()=>initialProfile.then(()=>true));
    await archive(p);
    await sel.selectOption(date);
    await review(date).click();
    assert.equal(await host.locator('#chips button').count(),2);
    assert(await host.locator('#filters [data-id="k"]').isDisabled());
    assert.equal(await el('stage').getAttribute('data-view'),'dual');
    assert(await el('rink').isVisible());
    assert.match(await el('modelHint').innerText(),/протокол/i);
    await host.locator('#chips button[data-id="1"]').click();
    assert.match(await el('scorer').innerText(),/0:1.*Жаровский/s);
    await el('cover').filter({hasText:/недоступ|обновить|позже|нет подтверждённого/i}).waitFor();
    assert.equal(await host.locator('iframe').count(),0);
    const phases=host.locator('#phases button');
    assert(await phases.count()>=2);
    await phases.first().click();
    const start=Number(await el('scrub').inputValue());
    await el('play').click();
    await p.waitForFunction(t=>+document.getElementById('zvDerby').shadowRoot.getElementById('scrub').value>t,start);
    await el('toPuck').click();
    await host.locator('#puck g').waitFor({state:'attached'});
    for(const key of ['A','B']){
      await host.locator('#options [data-id="'+key+'"]').click();
      assert(await el('scenario').isVisible());
      assert(await host.locator('#arrows path').count()>0);
    }
    await host.locator('#options [data-id="fact"]').click();
    assert.deepEqual(frames,[]);
    published=true;
    const late=p.waitForRequest(correct.src);
    await el('retry').click();
    await late;
    const frame=host.locator('#frame iframe');
    assert.equal(await frame.getAttribute('src'),correct.src);
    await close();
    assert.equal(await sel.inputValue(),date);
    assert.deepEqual(frames,[correct.src]);

    // В матче без голов Уфы условный защитник виден только в вариантах обороны.
    const loss='2026-10-19';
    await sel.selectOption(loss);
    await review(loss).click();
    assert(await host.locator('#filters [data-id="s"]').isDisabled());
    const defense=host.locator('#skaters [data-track="z"] text');
    assert.equal(await defense.count(),0);
    await host.locator('#options [data-id="B"]').click();
    assert.equal(await defense.textContent(),'З');
    await host.locator('#options [data-id="fact"]').click();
    assert.equal(await defense.count(),0);
    await close();

    // В будущем выбираем день за последней загруженной игрой, чтобы архив не подменил финал.
    const d=await p.evaluate(()=>{
      const latest=razDates()[0];
      return latest<'2026-12-19'?'2026-12-19':new Date(Date.parse(latest)+86400000).toISOString().slice(0,10);
    });
    const final={d,o:'Амур',home:true,on:true,fin:true,us:1,them:0,
      goals:[{us:1,them:0,mine:true,t:150,who:'Жаровский',a:[]}]};
    await sel.selectOption(await p.evaluate(()=>razDates()[0]));
    await p.evaluate(data=>applyLive(data),final);
    await review(d).click();
    assert.equal(await host.locator('#chips button').count(),1);
    assert.match(await el('scorer').innerText(),/1:0.*Жаровский/s);
    assert.equal(await host.locator('iframe').count(),0);
    await close();
    await p.evaluate(data=>applyLive({...data,cancelled:true}),final);
    assert.equal(await p.evaluate(day=>goalReviewGame(day),d),null);
    assert.equal(await review(d).count(),0);
    assert.deepEqual(errors,[]);
  }finally{await context.close()}
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||undefined});
  try{
    await check(browser);
    console.log('OK Pro · 35 матчей, 212 игровых шайб, 201 автоматическая схема, поздний повтор, финал до утреннего сбора. Сеть отключена.');
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
