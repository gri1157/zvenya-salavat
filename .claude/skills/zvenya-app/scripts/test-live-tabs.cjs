// node .claude/skills/zvenya-app/scripts/test-live-tabs.cjs index.html [каталог снимков]
// Изолированный Telegram Mini App. Все HTTP-запросы перехвачены, видео условные.
'use strict';
const { chromium } = require('playwright');
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
const [file='index.html',out] = process.argv.slice(2);
const origin = 'https://tabs.test';
const doc = '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><body>'+
  fs.readFileSync(file,'utf8')+'</body></html>';
const d='2026-12-16', kickoff=Date.parse(d+'T21:30:00+05:00')/1000, ts=kickoff+4350;
const goals=[
  [210,'Артём Галимов',false,0,1,[]],
  [379,'Данил Алалыкин',true,1,1,[]],
  [442,'Равиль Якупов',false,1,2,[]],
  [1224,'Девин Броссо',true,2,2,['Шелдон Ремпал','Александр Алексеев']],
  [1765,'Александр Жаровский',true,3,2,['Мэттью Маджио']]
].map(([t,who,mine,us,them,a],i)=>({t,who,mine,us,them,a,replay:{id:(i+1).toString().repeat(32),analysis:false}}));
const live={on:true,fin:false,d,kickoff,ts,home:false,o:'Ак Барс',us:3,them:2,period:2,goals,
  pens:[{t:545,mine:true,who:'Ярослав Цулыгин',why:'Удар коленом'},{t:1001,mine:false,who:'Альберт Яруллин',why:'Толчок клюшкой'}],
  per:{ps:[{p:1,sc:[1,2],v:{sog:[14,10],pim:[5,5]}}]},source:'КХЛ',sources:[{name:'КХЛ',score:'3:2',period:2}]};
const teams={nat:{on:false},toros:{on:true,fin:false,key:'toros',d,kickoff,ts,home:true,o:'СКА-ВМФ',us:1,them:0,period:1,
  goals:[{t:530,mine:true,us:1,them:0,who:'Павел Волокитин',a:[]}],pens:[],events:[],sched:[],res:[]}};
async function check(browser){
  const ctx=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true,serviceWorkers:'block',timezoneId:'Asia/Yekaterinburg'});
  await ctx.addInitScript(()=>{
    const noop=()=>{};
    window.Telegram={WebApp:{initData:'offline',initDataUnsafe:{user:{id:12345}},colorScheme:'light',
      ready:noop,expand:noop,onEvent:noop,disableVerticalSwipes:noop,setHeaderColor:noop,setBackgroundColor:noop,
      BackButton:{show:noop,hide:noop,onClick:f=>window.testBack=f},
      HapticFeedback:{impactOccurred:noop,selectionChanged:noop,notificationOccurred:noop}}};
    Object.assign(localStorage,{'zv-ui':'lite','zv-team':'sal','zv-theme':'light','zv-onb':'1','zv-lang':'ru'});
  });
  const errors=[];
  await ctx.route('**/*',route=>{
    const url=new URL(route.request().url()), k=url.pathname;
    if(url.origin!==origin)return route.abort();
    if(k==='/')return route.fulfill({contentType:'text/html; charset=utf-8',body:doc});
    if(k.endsWith('.mp4'))return route.abort();
    const json=k==='/api/public/live'?live:k==='/api/public/teams'?teams:k==='/api/me'?{id:'12345',pro:'yes',fav:[]}:
      k==='/api/public/chats'?{tabs:{}}:k==='/api/goal/recent'?{items:[]}:k==='/api/leagues'?{leagues:[]}:
      k.startsWith('/api/c/')?{docs:[]}:{};
    return route.fulfill({json});
  });
  const p=await ctx.newPage();
  p.on('pageerror',err=>errors.push(err.message));
  p.setDefaultTimeout(9000);
  await p.clock.setFixedTime(new Date(ts*1000));
  const nav=hash=>p.locator('nav a:visible[href="#'+hash+'"]').click();
  const ui=mode=>p.locator('.uisw [data-uiset="'+mode+'"]').click();
  const shots=async name=>{
    if(!out)return;
    fs.mkdirSync(out,{recursive:true});
    await p.locator('#toast').waitFor({state:'hidden'});
    await p.evaluate(()=>window.scrollBy({top:document.querySelector('.livefeed:not([hidden])').getBoundingClientRect().top-120,behavior:'instant'}));
    await p.screenshot({path:path.join(out,name+'.png'),animations:'disabled'});
  };
  async function assertFeed(id,mode){
    const feed=p.locator('#'+id);
    await feed.locator('[data-clip-mode="'+mode+'"]').first().waitFor();
    assert.equal(await p.locator('.livefeed:visible,.natfeed:visible').count(),1);
    assert.equal(await p.locator('.livefeed [data-clip]').count(),goals.length);
    assert.equal(await feed.locator('.lv-num').innerText(),'2:3');
    assert.equal(await feed.locator('.lf-ev.goal').count(),goals.length);
    assert.equal(await feed.locator('.lf-ev.pen').count(),2);
    assert.match(await feed.innerText(),/Мэттью Маджио/);
    for(const g of goals){
      const row=feed.locator('.lf-ev.goal').filter({hasText:g.who});
      const button=row.locator('[data-clip="'+g.replay.id+'"]');
      assert.equal(await button.getAttribute('data-clip-mode'),mode);
      assert((await button.getAttribute('data-clip-title')).startsWith(g.them+':'+g.us));
    }
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=390));
    if(mode==='pro'){
      assert.equal(await p.locator('#zcList:visible,#zvChat:visible,nav [href="#game"]:visible').count(),0);
      assert.equal(await p.locator('#subtabs [href="#match"]').innerText(),'Эфир');
    }
  }
  async function hidden(hash){
    await p.evaluate(h=>location.hash=h,hash);
    await p.waitForFunction(h=>location.hash==='#'+h&&
      document.querySelector((h.startsWith('match-')?'#subtabs':'nav')+' a[aria-current="page"][href="#'+h+'"]')&&
      !document.querySelector('.livefeed:not([hidden])'),hash);
    assert.equal(await p.locator('.livefeed:visible,.natfeed:visible,.livebar:visible').count(),0);
  }
  async function intermission(id){
    const header=p.locator('#'+id+' .lv-top');
    const born=await p.evaluate(()=>performance.timeOrigin);
    await p.evaluate(()=>applyLive({...LIVE,intermission:true,ts:LIVE.ts+1}));
    assert.match(await header.innerText(),/2-й перерыв/i);
    assert.doesNotMatch(await header.innerText(),/матч идёт/i);
    assert.equal(await p.locator('#'+id+' .lv-num').innerText(),'2:3');
    await p.evaluate(()=>applyLive({...LIVE,intermission:false,period:3,ts:LIVE.ts+1}));
    assert.match(await header.innerText(),/3-й период/i);
    assert.equal(await p.evaluate(()=>performance.timeOrigin),born);
    await p.evaluate(()=>applyLive({...LIVE,period:2,ts:LIVE.ts+1}));
  }
  await p.goto(origin+'/#game');
  await p.waitForFunction(()=>PROACC==='yes'&&!!tmL('toros'));
  assert.equal(await p.locator('header > .lede.lite-only').count(),1);
  await assertFeed('zvFeedGame','lite');await shots('lite-game');
  await intermission('zvFeedGame');
  const clip=p.locator('#zvFeedGame .lf-ev.goal [data-clip]').first();
  await clip.click();
  await p.locator('#zvPlayer video').waitFor({state:'attached'});
  await p.evaluate(()=>window.testBack());await p.locator('#zvPlayer').waitFor({state:'detached'});
  await nav('games');await assertFeed('zvFeedGames','lite');await shots('lite-match');
  await intermission('zvFeedGames');
  await p.locator('#v-games .teampick [data-team="toros"]').click();
  await p.locator('#teamGames .natfeed').waitFor();
  assert.equal(await p.locator('.livefeed:visible').count(),0);
  assert.match(await p.innerText('#teamGames'),/СКА-ВМФ/);
  await nav('game');await assertFeed('zvFeedGame','lite');
  for(const h of ['players','league','board'])await hidden(h);
  await nav('game');await ui('pro');
  assert.equal(await p.locator('header > .lede.role-coach, header > .lede:visible').count(),0);
  await assertFeed('zvLive','pro');await shots('pro-match');
  await intermission('zvLive');
  for(const h of ['team','plr','gk','opp','club','league','match-dynamics','match-post','match-tactics'])await hidden(h);
  for(const h of ['games','game']){
    await p.evaluate(h=>location.hash=h,h);
    await p.waitForFunction(()=>location.hash==='#match');
    await assertFeed('zvLive','pro');
  }
  await p.locator('#zvLive .feed-nav button[data-stream="1"]').click();
  assert.match(await p.locator('#zvLive [data-part="1"]').innerText(),/14:10/);
  await p.evaluate(()=>applyLive({...LIVE,ts:LIVE.ts+1}));
  assert(await p.locator('#zvLive [data-part="1"]').isVisible());
  await p.locator('#zvLive .feed-nav button[data-stream="0"]').click();
  await assertFeed('zvLive','pro');
  await ui('lite');await p.locator('#teamGames .natfeed').waitFor();
  await nav('game');await assertFeed('zvFeedGame','lite');
  await p.evaluate(()=>applyLive({...LIVE,on:false,ts:LIVE.ts+1}));
  assert.equal(await p.locator('.livefeed:visible,.natfeed:visible').count(),0);
  assert.deepEqual(errors,[]);
  await ctx.close();
}
(async()=>{
  const browser=await chromium.launch();
  try{await check(browser);console.log('OK Lite «Игра» и «Матч», Pro «Матч», выбор команды, повторы, переходы и статистика')}
  finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
