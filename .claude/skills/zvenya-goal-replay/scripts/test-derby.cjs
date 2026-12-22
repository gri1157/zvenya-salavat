// node .claude/skills/zvenya-goal-replay/scripts/test-derby.cjs index.html
// Все запросы перехвачены. Вместо видео проверяем команды и обратную связь iframe.
'use strict';
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
const { chromium } = require('playwright');
const file = process.argv[2] || 'index.html';
const origin = 'https://derby.test', khl = 'https://api-video.khl.ru';
const html = '<!doctype html><html lang="ru"><head><meta charset="utf-8">' +
  '<meta name="viewport" content="width=device-width, initial-scale=1"></head><body>' +
  fs.readFileSync(file, 'utf8') + '</body></html>';
const fixture = JSON.parse(fs.readFileSync(path.resolve(path.dirname(file), '.github/server/fixtures/derby_1612.json'), 'utf8'));
const final = Object.values(fixture.changes).reverse().find(change => change.goals).goals;
const quotes = [2955148,2955252,2955292,2955808,2956116,2956192,2956472,2956500,2956648,2956684,2956732];
const numbers = [95,61,29,57,97,63,16,72,58,16,81];
const items = [...final].reverse().map((j,i) => {
  const g = fixture.goals[j], quote = quotes[i], [them,us] = g.score.split(':').map(Number);
  const src = khl+'/iframe/feed/start/free_'+'a'.repeat(32)+'/q'+quote+'/'+'b'.repeat(32)+'/1797456186?lang=ru';
  return {us,them,t:g.time,who:g.author.name,mine:g.author.team_id===fixture.event.team_b.id,quote,src};
});
assert.equal(items.length,11);
const goals=JSON.parse(html.split('const derbyGoals=')[1].split('];')[0]+']');
assert.equal(goals.length,11);
const puckCounts=[10,5,6,15,12,4,7,9,6,7,7];
for(const [i,g] of goals.entries()){
  const {players,phases,track,inferred}=g.a;
  assert.equal(g.a.id,i+1);
  assert.equal(track.filter(p=>p[1]!==null).length,puckCounts[i]);
  track.forEach(([time,x,y],j)=>{
    assert(time>=phases[0].t && time<=phases.at(-1).t && (!j||time>track[j-1][0]));
    assert(x===null?y===undefined:x>=0&&x<=28&&y>=0&&y<=30);
  });
  assert.equal(new Set(Object.values(players).map(v=>v.join(':'))).size,Object.keys(players).length);
  for(const [key,[side,n]] of Object.entries(players)){
    assert(phases.some(phase=>phase.pos[key]));
    if(n==='В')continue;
    if(!n){assert(i===5 && key==='x');continue}
    assert((side==='s'?g.sal:g.ak).some(p=>p.n===Number(n)));
  }
  assert.deepEqual(inferred,({3:['x'],9:['d'],10:['y'],11:['c']})[i+1]||[]);
}
// Плеер в другом origin. Позиция меняется по команде или при явном шаге теста.
const player = `<!doctype html><body><script>
  const send = msg => parent.postMessage({type:'vjs_api',...msg}, '${origin}');
  window.media = {currentTime:0, paused:true};
  window.tick = seconds => {
    if (!media.paused) media.currentTime += seconds;
    send({event:'cmd_cb',cmd:'currentTime',value:media.currentTime});
  };
  onmessage = e => {
    if (e.source!==parent || e.origin!=='${origin}' || e.data?.type!=='vjs_api') return;
    const {cmd,cmd_p} = e.data, args = JSON.parse(cmd_p);
    if (cmd==='pause'||cmd==='play') media.paused = cmd==='pause';
    if (cmd==='currentTime' && args.length) media.currentTime = args[0];
    if (cmd in media) send({event:'cmd_cb',cmd,value:media[cmd]});
  };
  send({event:'ready'});
</script>`;
const errors = [];
async function session(browser, mode) {
  const ctx = await browser.newContext({viewport:{width:390,height:844}, hasTouch:true,
    isMobile:true, serviceWorkers:'block', timezoneId:'Asia/Yekaterinburg'});
  const p = await ctx.newPage();
  p.setDefaultTimeout(7500);
  p.on('pageerror',e=>errors.push(mode+': '+e.message));
  p.on('filechooser',()=>errors.push(mode+': открыт системный выбор файла'));
  await ctx.addInitScript(mode=>{
    if (window!==top) return;
    localStorage.setItem('zv-media-source','mp4');
    const noop=()=>{};
    window.Telegram={WebApp:{initData:'test-only', initDataUnsafe:{user:{id:12345},start_param:mode==='lite'?undefined:'derby-20261216-5'},
      ready:noop, expand:noop, onEvent:noop, setHeaderColor:noop, setBackgroundColor:noop,
      disableVerticalSwipes:noop, colorScheme:'light',
      HapticFeedback:{impactOccurred:noop,selectionChanged:noop,notificationOccurred:noop},
      BackButton:{show:noop,hide:noop,onClick:fn=>window.qaBack=fn}}};
    // В том числе устаревшее локальное разрешение Pro после отзыва доступа.
    Object.assign(localStorage,{'zv-ui':mode==='lite'?'lite':'pro','zv-pro':mode==='lite'?'':'yes','zv-guest':mode==='guest'?'1':'0',
      'zv-team':'sal','zv-onb':'1','zv-lang':'ru','zv-theme':'light'});
  },mode);
  let release, rows=items;
  const gate=new Promise(resolve=>{release=resolve}), frames=[];
  await ctx.route('**/*',async route=>{
    const req=route.request(), url=new URL(req.url()), k=url.pathname;
    if (url.origin===khl) {
      frames.push(url.href);
      if (!items.some(g=>g.src===url.href) || req.headers().referer || req.headers()['x-tg-init'])
        errors.push('Посторонний адрес или данные Telegram в запросе плеера');
      return route.fulfill({contentType:'text/html',body:player});
    }
    if (url.origin!==origin) return route.abort();
    if (k==='/') return route.fulfill({contentType:'text/html; charset=utf-8',body:html});
    if (k==='/api/me') {
      await gate;
      if (mode==='denied') return route.fulfill({status:403,json:{}});
      return route.fulfill({json:{id:'12345',pro:mode==='no'?'no':'yes',features:{board:mode!=='off'},again:0,fav:[]}});
    }
    if (k==='/api/public/khl-replays/2026-12-16')
      return route.fulfill({json:{items:[...rows].reverse()}});
    return route.fulfill({json:k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:
      k==='/api/public/chats'?{tabs:{}}:k==='/api/goal/recent'?{items:[]}:{}});
  });
  const host=p.locator('#zvPlayer > #zvDerby'), button=p.locator('#postReplays [data-post-review]');
  const overview=async()=>{
    const view=p.locator('#v-dynamics');
    await view.locator('dialog.phone[open] #zvLatestReview').waitFor({state:'attached'});
    assert.equal(await view.locator('button[data-derby-goal]').count(),0);
    assert.equal(await view.getByRole('button',{name:/Разбор 11 голов|11 goal breakdowns/}).count(),0);
  };
  const el=id=>host.locator('#'+id);
  const choose=(id,key)=>host.locator('#'+id+' button[data-id="'+key+'"]').click();
  const closed=()=>p.locator('#zvPlayer').waitFor({state:'detached'});
  const frame=host.locator('#frame iframe');
  const ready=async id=>{
    const g=items[id-1];
    await host.locator('#sync.ok').waitFor();
    assert.equal(await frame.count(),1);
    assert.equal(await frame.getAttribute('src'),g.src);
    assert.equal(await frame.getAttribute('sandbox'),'allow-same-origin allow-scripts allow-presentation');
    assert.equal(await frame.evaluate(f=>f.referrerPolicy),'no-referrer');
    assert.equal(await el('stage').getAttribute('data-view'),'dual');
    assert(await frame.isVisible() && await el('rink').isVisible());
    assert.equal(await host.locator('#chips [aria-pressed=true]').getAttribute('data-id'),String(id));
    const scorer=await el('scorer').innerText();
    assert(scorer.startsWith(g.them+':'+g.us) && scorer.includes(g.who.split(' ')[0]) && scorer.includes('№'+numbers[id-1]),scorer);
  };
  try {
    const requested=p.waitForRequest(origin+'/api/me');
    await p.goto(origin+(mode==='lite'?'/?review=derby-20261216-5':'/'));
    await requested;
    await p.waitForTimeout(360); // обработчик start_param запускается через 300 мс
    if (mode==='lite') assert.equal(await p.evaluate(()=>UI),'lite');
    assert.equal(await host.count(),0,'Разбор до проверки /me');
    assert.deepEqual(frames,[]);
    // Ставим метку в исходном документе до ответа /me. Не держим evaluate
    // открытым при смене маршрута. После перезагрузки метки уже не будет.
    await p.evaluate(()=>{initialProfile.then(()=>{window.qaProfileDone=true})});
    release();
    await p.waitForFunction(()=>window.qaProfileDone===true);
    if (mode!=='yes' && mode!=='lite') {
      await p.evaluate(()=>{location.hash='match-dynamics'});
      await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
      assert.equal(await host.count(),0,mode);
      assert.equal(await p.locator('#v-dynamics [data-review-day],#v-dynamics [data-derby-goal]').count(),0,mode);
      assert.deepEqual(frames,[]);
      return;
    }
    await ready(5);
    assert.equal(await host.evaluate(e=>e.shadowRoot?.mode),'open');
    assert.equal(await host.locator('#chips button').count(),11);
    assert.equal(await p.evaluate(()=>UI),'pro');
    if (mode==='lite') {
      await el('closeDerby').click();
      await closed();
      await overview();
      return;
    }
    const typography=await host.evaluate(h=>{
      const style=e=>{const c=getComputedStyle(e);return [c.fontFamily,c.fontSize,c.fontWeight,c.lineHeight,c.letterSpacing]};
      const r=h.shadowRoot;
      return {main:style(document.querySelector('header h1')),title:style(r.querySelector('h1')),
        body:style(document.body),review:style(h),
        controls:['#scorer div','#follow','#toPuck','#skaters text','#filters button','summary','#insight h3'].map(q=>style(r.querySelector(q))[0])};
    });
    assert.deepEqual(typography.main,typography.title);
    assert.deepEqual(typography.body,typography.review);
    assert(typography.controls.every(v=>v===typography.body[0]),JSON.stringify(typography));
    // Проверяем команды в обе стороны. Часы доски следуют времени плеера.
    const video=await (await frame.elementHandle()).contentFrame();
    const start=Number(await el('scrub').inputValue());
    await el('play').click();
    await video.waitForFunction(t=>!media.paused && Math.abs(media.currentTime-t)<.02,start);
    await video.evaluate(()=>tick(.33));
    await p.waitForFunction(t=>Math.abs(document.querySelector('#zvDerby').shadowRoot.querySelector('#scrub').value-t)<.02,start+.33);
    await el('play').click();
    await video.waitForFunction(()=>media.paused);
    await choose('filters','s');
    assert.equal(await host.locator('#chips button').count(),5);
    await choose('filters','k');
    assert.equal(await host.locator('#chips button').count(),6);
    await choose('filters','all');
    for (let i=1;i<=11;i++) {
      await choose('chips',i);
      await ready(i);
      const {players,inferred,track}=goals[i-1].a;
      assert.equal(await el('follow').inputValue(),'');
      const options=await el('follow').locator('optgroup option').evaluateAll(all=>all.map(o=>[o.value,o.textContent]));
      assert.equal(options.length,Object.values(players).filter(([,n])=>n).length);
      for(const [key,name] of options){
        const [team,n]=players[key], number=n==='В'?(team==='s'?35:20):n;
        assert(name.startsWith('№'+number+(inferred.includes(key)?'*':'')+' · '),name);
      }
      await el('toPuck').click();
      await host.locator('#puck g').waitFor({state:'attached'});
      assert.equal(await el('puckState').getAttribute('data-kind'),'seen');
      const playerKey=await host.locator('[data-track]').last().getAttribute('data-track');
      await el('follow').selectOption(playerKey);
      assert.equal(await host.locator('[data-track]').last().getAttribute('data-track'),playerKey);
      assert.equal(await el('followNote').isVisible(),false);
      const gap=track.find(point=>point[1]===null);
      await el('scrub').evaluate((input,t)=>{input.value=t;input.dispatchEvent(new Event('input'))},gap[0]);
      assert.equal(await el('puckState').getAttribute('data-kind'),'hidden');
      assert.equal(await host.locator('#puck g').count(),0);
      const phases=host.locator('#phases button');
      await phases.first().click();
      assert.equal(await phases.count(),5);
      const positions=()=>host.locator('#skaters > g').evaluateAll(gs=>gs.map(g=>g.getAttribute('transform')));
      const first=await positions();
      let previous=-1;
      for (let j=0;j<5;j++) {
        await phases.nth(j).click();
        const now=Number(await el('scrub').inputValue());
        assert(now>previous,'Фазы идут по времени ролика');
        previous=now;
        const xy=await positions();
        assert(xy.length>=3 && xy.every(x=>x && !/NaN|undefined/.test(x)));
        assert.equal(await phases.nth(j).getAttribute('aria-pressed'),'true');
        assert((await host.locator('#skaters title').allTextContents()).some(s=>s.includes(items[i-1].who.split(' ')[0])));
      }
      assert.notDeepEqual(await positions(),first);
      assert.equal(await host.locator('#map circle').count(),1);
      assert.equal(await el('nextPhase').isDisabled(),true);
      const titles=[];
      for (const plan of ['A','B']) {
        await choose('options',plan);
        assert(await el('scenario').isVisible());
        assert(await host.locator('#arrows path').count()>0);
        const initial=await positions();
        titles.push(await el('caption').innerText());
        await el('progress').evaluate(input=>{input.value='100';input.dispatchEvent(new Event('input'))});
        assert.notDeepEqual(await positions(),initial);
        assert.equal(await el('puckState').innerText(),'Модель');
      }
      assert.notEqual(titles[0],titles[1]);
      await choose('options','fact');
      assert.equal(await host.locator('#arrows path').count(),0);
      assert.equal(await el('scenario').isVisible(),false);
    }
    assert.deepEqual(new Set(frames),new Set(items.map(g=>g.src)));
    // У нижней кромки льда индикаторы перекрывали вратаря на узком экране.
    await p.setViewportSize({width:320,height:719});
    const coverage=await host.evaluate((h,goals)=>{
      const r=h.shadowRoot,q=s=>r.querySelector(s),box=s=>q(s).getBoundingClientRect();
      let seen=0,gaps=0;
      q('#views [data-id="ice"]').click();
      const input=q('#scrub');
      for(const {a} of goals){
        q('#chips [data-id="'+a.id+'"]').click();
        for(const [t,x,y] of a.track){
          input.value=t;input.dispatchEvent(new Event('input'));
          const puck=q('#puck g');
          if(x===null){if(puck)throw Error('Шайба скрыта '+a.id+' · '+t);gaps++}
          else{
            if(puck?.getAttribute('transform')!=='translate('+x+' '+y+')')throw Error('Метка шайбы '+a.id+' · '+t);
            seen++;
          }
          for(const node of r.querySelectorAll('#skaters [data-track]')){
            const key=node.dataset.track,[side,n]=a.players[key];
            const label=(n==='В'?(side==='s'?35:20):n||'?')+(a.inferred.includes(key)?'*':'');
            if(node.querySelector('text').textContent!==label)throw Error('Номер '+a.id+' · '+key);
          }
        }
      }
      q('#views [data-id="dual"]').click();
      return {seen,gaps,clear:box('#rink').bottom<=Math.min(box('#mark').top,box('#puckState').top)};
    },goals);
    assert.deepEqual(coverage,{seen:88,gaps:34,clear:true});
    await p.setViewportSize({width:390,height:844});
    await ready(11);
    await host.locator('#mediaOptions summary').click();
    const localControls=host.locator('input[type=file],#mp4Only,#pickClip,#restoreClip,#dropHint,.hintFile');
    assert.equal(await localControls.count(),0);
    assert.equal(await p.evaluate(()=>localStorage.getItem('zv-media-source')),'mp4');
    assert(await el('mediaOptions').evaluate(target=>{
      const dataTransfer=new DataTransfer();
      dataTransfer.items.add(new File(['test'],'video.mp4',{type:'video/mp4'}));
      return ['dragover','drop'].every(type=>!target.dispatchEvent(new DragEvent(type,{
        bubbles:true,cancelable:true,composed:true,dataTransfer
      })));
    }));
    assert.equal(await el('frame video').count(),0);
    await ready(11);
    await choose('chips',4);
    await ready(4);
    await p.evaluate(()=>window.qaBack());
    await closed();
    await overview();
    await p.evaluate(()=>{location.hash='match-post'});
    await p.locator('#v-toi #razSel').selectOption('2026-12-16');
    await button.click();
    await ready(5);
    // Один и тот же счёт с другим временем не должен открывать старую запись.
    rows=items.map((g,i)=>i===4?{...g,t:g.t+1}:g);
    await el('retry').click();
    await el('cover').filter({hasText:'ВИДЕО НЕДОСТУПНО'}).waitFor();
    assert.equal(await frame.count(),0);
    assert.equal(await localControls.count(),0);
    assert.equal(await el('retry').textContent(),'Обновить видео');
    await el('retry').click();
    await el('cover').filter({hasText:'ВИДЕО НЕДОСТУПНО'}).waitFor();
    assert.equal(await localControls.count(),0);
    await choose('views','ice');
    assert(await el('rink').isVisible());
    await choose('views','dual');
    await choose('options','A');
    assert(await host.locator('#arrows path').count()>0);
    rows=items;
    await el('retry').click();
    await ready(5);
    await el('closeDerby').click();
    await closed();
    await button.click();
    await ready(5);
    await p.evaluate(()=>setAppFeatures({board:false}));
    await closed();
    assert.equal(await button.isVisible(),false);
  } finally { release(); await ctx.close() }
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||undefined});
  try {
    for (const mode of ['no','denied','guest','off','lite','yes']) await session(browser,mode);
    assert.deepEqual(errors,[]);
    console.log('OK Дерби Pro. Telegram, проверка прав, 11 голов, 55 фаз, 22 варианта, команды плеера, повторная загрузка и закрытие. Сеть отключена.');
  } finally { await browser.close() }
})().catch(e=>{console.error(e,errors);process.exitCode=1});
