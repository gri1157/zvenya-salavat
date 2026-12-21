// node .claude/skills/zvenya-goal-replay/scripts/test-post.cjs index.html [каталог снимков]
// Проверяем навигацию при недоступном внешнем видео. Ни один запрос не покидает браузер.
'use strict';
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
const {chromium} = require('playwright');
const [file='index.html',out] = process.argv.slice(2);
const origin = 'https://postgame.test', derby = '2026-12-16', other = '2026-12-01';
// У первого гола 1 декабря есть вложение. У второго расходится время.
const recent = [
  {d:derby,us:1,them:1,t:379,mine:true,replay:{id:'a'.repeat(32)}},
  {d:other,us:1,them:0,t:2621,mine:true,replay:{id:'b'.repeat(32)}},
  {d:other,us:2,them:0,t:3570,mine:true,replay:{id:'c'.repeat(32)}}
];
const html = '<!doctype html><html lang="ru"><head><meta charset="utf-8">' +
  '<meta name="viewport" content="width=device-width, initial-scale=1"></head><body>' +
  fs.readFileSync(file,'utf8')+'</body></html>';
if (out) fs.mkdirSync(out,{recursive:true});

async function check(browser, mode, width=390, lang='ru', theme='light') {
  const name = [mode,width,lang,theme].join('-'), viewport = {width,height:width===320?672:844};
  const p = await browser.newPage({viewport,hasTouch:true,isMobile:true,serviceWorkers:'block',
    timezoneId:'Asia/Yekaterinburg',locale:lang==='ru'?'ru-RU':'en-US'});
  const errors = [];
  p.setDefaultTimeout(7500);
  p.on('pageerror', e=>errors.push(e.message));
  await p.addInitScript(({mode,lang,theme})=>{
    const noop=()=>{};
    window.Telegram={WebApp:{initData:'test-only',initDataUnsafe:{user:{id:12345}},
      ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,colorScheme:theme,
      disableVerticalSwipes:noop,HapticFeedback:{impactOccurred:noop,notificationOccurred:noop,selectionChanged:noop},
      BackButton:{show:noop,hide:noop,onClick:f=>window.qaBack=f}}};
    // Устаревший флаг Pro не должен давать доступ до ответа сервера.
    Object.assign(localStorage,{'zv-ui':mode==='lite'?'lite':'pro','zv-pro':'yes','zv-onb':'1',
      'zv-lang':lang,'zv-theme':theme,'zv-team':'sal','zv-guest':mode==='guest'?'1':'0'});
  },{mode,lang,theme});
  let release;
  const gate = new Promise(resolve=>{release=resolve});
  await p.route('**/*',async r=>{
    const req=r.request(),url=new URL(req.url()),k=url.pathname;
    if(url.origin!==origin) return r.abort();
    if(k==='/') return r.fulfill({contentType:'text/html; charset=utf-8',body:html});
    if(k==='/api/me'){
      await gate;
      if(mode==='denied') return r.fulfill({status:403,json:{}});
      return r.fulfill({json:{id:'12345',pro:mode==='no'?'no':'yes',features:{board:mode!=='off'},fav:[]}});
    }
    const json=k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:
      k==='/api/public/chats'?{tabs:{}}:k==='/api/goal/recent'?{items:recent}:
      k.startsWith('/api/public/khl-replays/')?{items:[]}:{};
    return r.fulfill({json});
  });
  const tab=p.locator('section#v-toi'), sel=tab.locator('#razSel'), review=tab.locator('[data-post-review]');
  const host=p.locator('#zvPlayer > #zvDerby'), close=host.locator('#closeDerby');
  const shot=async label=>{
    if(out) await p.screenshot({path:path.join(out,'post-'+name+'-'+label+'.png'),animations:'disabled'});
  };
  const fits=async locator=>{
    assert(await locator.evaluate(el=>el.clientWidth>0 && el.scrollWidth<=el.clientWidth+1 &&
      el.getBoundingClientRect().right<=innerWidth+1 && el.getBoundingClientRect().left>=-1),
      name+' · выход за границу '+locator);
  };
  const checkTheme=async expect=>{
    await p.locator('html[data-zt="'+expect+'"] [data-zt-set="'+expect+'"][aria-pressed=true]').waitFor({state:'attached'});
    assert.equal(await p.evaluate(()=>localStorage.getItem('zv-theme')),expect);
    const mismatch=await host.evaluate(el=>{
      const base=getComputedStyle(document.documentElement), panel=getComputedStyle(el);
      return ['--ink','--bg','--accent'].filter(k=>base.getPropertyValue(k).trim()!==panel.getPropertyValue(k).trim());
    });
    assert.deepEqual(mismatch,[],name+' · палитра разбора');
  };
  const closed=async()=>{
    await host.waitFor({state:'detached'});
    assert.equal(new URL(p.url()).hash,'#match-post');
    assert.equal(await sel.inputValue(),derby);
    await review.waitFor();
  };
  try{
    const request=p.waitForRequest(origin+'/api/me');
    await p.goto(origin+'/#match-post');
    await request;
    // В будущем матчи в архиве добавятся после дерби. Выбираем его явно.
    if(mode==='yes')await sel.waitFor();
    if(await sel.isVisible() && await sel.inputValue()!==derby)await sel.selectOption(derby);
    assert.equal(await p.locator('[data-post-review]:visible,#zvDerby').count(),0,'До ответа /me');
    await p.evaluate(()=>{initialProfile.then(()=>{window.qaProfileDone=true})});
    release();
    await p.waitForFunction(()=>window.qaProfileDone===true);
    if(mode!=='yes'){
      if(await sel.isVisible()) await sel.selectOption(derby);
      assert.equal(await p.locator('[data-post-review]:visible,#zvDerby').count(),0,mode);
      return;
    }
    await tab.waitFor();
    assert.equal(await tab.locator('#postMp4').count(),0);
    assert.equal(await sel.inputValue(),derby);
    await review.waitFor();
    assert.equal(await review.count(),1);
    await fits(tab);await fits(review);await fits(p.locator('html'));
    await review.evaluate(el=>el.scrollIntoView({block:'center',behavior:'instant'}));
    assert(await review.evaluate(el=>{
      const {x,y,width,height}=el.getBoundingClientRect();
      return el.contains(document.elementFromPoint(x+width/2,y+height/2));
    }),name+' · кнопка перекрыта');
    await shot('menu');
    await review.tap();
    await host.waitFor();
    assert.equal(await host.locator('#chips button').count(),11);
    assert.equal(await host.locator('#stage').getAttribute('data-view'),'dual');
    await checkTheme(theme);
    await fits(p.locator('#zvPlayer'));await fits(host);await fits(host.locator('main'));
    await shot('review');
    const changed=theme==='light'?'dark':'light';
    await host.locator('#theme').tap();
    await checkTheme(changed);
    await p.evaluate(()=>window.qaBack());
    await closed();
    // Два матча с тем же соперником. Разбор дерби нельзя привязать только по названию.
    await sel.selectOption(other);
    assert.equal(await sel.inputValue(),other);
    assert.equal(await review.count(),0,'На 01.12 остался разбор 16.12');
    const list=tab.locator('details.post-video');
    await list.locator('summary').tap();
    const clip=list.locator('button[data-clip]');
    await clip.first().waitFor();
    assert.equal(await clip.count(),1);
    assert.equal(await clip.getAttribute('data-clip-day'),other);
    assert.equal(await clip.getAttribute('data-clip'),recent[1].replay.id);
    assert.match(await clip.getAttribute('data-clip-title'),/^0:1/,'Счёт в порядке хозяева–гости');
    await fits(clip);
    await sel.selectOption(derby);
    assert.equal(await list.count(),0,'В дерби остались вложения за 01.12');
    await review.tap();
    await checkTheme(changed);
    await close.tap();
    await closed();
    await review.tap();
    await host.waitFor();
    await p.evaluate(()=>setAppFeatures({board:false}));
    await host.waitFor({state:'detached'});
    assert.equal(await review.isVisible(),false,'Доступ сохранён после отключения доски');
  }finally{
    release();
    await p.context().close();
    assert.deepEqual(errors,[],name);
  }
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||undefined});
  try {
    for (const mode of ['lite','guest','denied','no','off']) await check(browser,mode);
    for (const width of [320,390]) {
      await check(browser,'yes',width,'ru','light');
      await check(browser,'yes',width,'en','dark');
    }
    console.log('OK Pro → После игры. Доступ, смена матча, палитра и возврат. RU/EN, 320/390 px. Сеть отключена.');
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
