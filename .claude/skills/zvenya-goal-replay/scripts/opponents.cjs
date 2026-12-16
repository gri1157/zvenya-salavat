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
    window.Telegram={WebApp:{ initData:'test-only', initDataUnsafe:{user:{id:12345}},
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
  const key=(g)=>withMP4 && g.us===1 ? '[data-clip="'+native.id+'"]' : '[data-khl="'+g.quote+'"]';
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
  await ctx.close();
}
(async()=>{
  if(out)fs.mkdirSync(out,{recursive:true});
  const browser=await chromium.launch();
  try{
    await check(browser,false);await check(browser,true);
    assert.deepEqual(errors,[]);
    console.log('OK 1:1 и 2:2, Lite, Pro, эпизоды, карта бросков, приоритет MP4. Внешний плеер не загружался.');
  }finally{await browser.close()}
})().catch(e=>{console.error(e,errors);process.exitCode=1});
