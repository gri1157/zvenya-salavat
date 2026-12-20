// node .github/qa/chat.js [каталог демонстрации] — проверки на локальных данных без Telegram и сети.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const out = process.argv[2];
const html = fs.readFileSync(path.resolve(__dirname, '../../index.html'), 'utf8');

function simulate() {
  const now = Math.floor(Date.now()/1000), day = new Date().toLocaleDateString('sv-SE',{timeZone:'Asia/Yekaterinburg'});
  const tabs = {}, rooms = {}, games = {};
  for (const [k, o, scorer, cheer, n] of [
    ['sal','Нефтехимик','Александр Жаровский','Вперёд, Салават!',32],
    ['toros','СКА-ВМФ','Павел Волокитин','Болеем за Торос!',14],
    ['tolpar','МХК Молот','Ярослав Ахметов','Молодцы, Толпар!',8],
    ['nat','Казахстан','Александр Жаровский']
  ]) {
    const room = (k==='sal'?'':k+'-')+day, kickoff = now-1170;
    const g = games[k] = {on:true,d:day,key:k,o,home:true,kickoff,ts:now,period:1,us:1,them:0,fin:false,x:'',
      goals:[{t:530,p:1,us:1,them:0,at:now-350,who:scorer,a:[],mine:true}],pens:[],events:[],sched:[],res:[]};
    if(k==='nat')continue;  // У сборной есть трансляция, но нет чата.
    tabs[k]={room,d:day,o,home:true,kickoff,open:true,fin:false,live:true,us:1,them:0,total:1,now:n};
    rooms[room]={...tabs[k],d:room,k,from:kickoff-3600,to:kickoff+86400,lv:k==='sal'?null:g,
      msgs:[{id:1,t:now-20,nm:'Болельщик',tx:cheer,a:'local',rx:{},myrx:[]}],last:1,ev:{},evmy:{},tabs,def:'sal'};
  }
  window.demoGames = games;
  window.chatRequests = [];
  window.fetch = async (input,opts={}) => {
    const {pathname,searchParams:q} = new URL(input,'https://chats.test');
    const json = x=>new Response(JSON.stringify(x),{headers:{'Content-Type':'application/json'}});
    if(/^\/api\/(public\/)?chat/.test(pathname))window.chatRequests.push(pathname);
    if(pathname==='/api/me')return json({pro:'yes',id:'123',fav:[]});
    if(pathname==='/api/public/chats'){
      if(window.waitList)await new Promise(resolve=>window.releaseList=resolve);
      return json({tabs,def:'sal'});
    }
    if(pathname==='/api/public/live')return json(games.sal);
    if(pathname==='/api/public/teams')return json(games);
    if(pathname==='/api/public/matchdays')return json({days:{[day]:[[['16:30','Салават Юлаев','Нефтехимик','Уфа',null]],[],[]]}});
    if(pathname==='/api/public/chat'){
      const id=q.get('d')||tabs[q.get('t')]?.room||day;
      if(window.waitRoom===id)await new Promise(resolve=>window.releaseRoom=resolve);
      return json(rooms[id]||{d:null});
    }
    if(pathname==='/api/chat/send'){
      const b=JSON.parse(opts.body), room=rooms[b.d];
      const msg={id:++room.last,tx:b.tx,t:Math.floor(Date.now()/1000),me:true,nm:'Вы',a:'me',rx:{},myrx:[]};
      room.msgs.push(msg);
      if(window.waitSend)await new Promise(resolve=>window.releaseSend=resolve);
      return json({msg,ok:true});
    }
    return json({});
  };
}
const prefix='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>';
const demo=prefix+'<script>('+simulate.toString()+')();if(!location.hash)location.hash="games";<\/script>'+
  html.replace(/<link[^>]*fonts.googleapis.com[^>]*>/g,'')+
  '<script>TG=TG||{initData:"DEMO"};LIVE=demoGames.sal;TMS=demoGames;NATL=TMS.nat;renderNat();renderLive();'+
  'document.querySelector("#v-games .teampick").insertAdjacentHTML("beforebegin",\'<p class="note" style="display:block!important;text-align:center" data-notr>Демо · Четыре матча одновременно</p>\');<\/script></body></html>';

async function checkChatModes(page,toros){
  const noChat=async()=>{
    await page.waitForFunction(()=>UI==='pro'&&!document.documentElement.classList.contains('zc-open'));
    assert.equal(await page.locator('a[href^="#chat"],#zvChat:visible,#zcList:visible,#zcFeed > *,#zcTa').count(),0);
    assert.deepEqual(await page.evaluate(()=>[ZC.interval,ZC.data,ZC.tabs,...window.chatRequests]),[null,null,null]);
  };
  await page.clock.install();
  await page.addInitScript(()=>{
    const noop=()=>{}, q=new URLSearchParams(location.search);
    Object.assign(localStorage,{'zv-ui':q.get('mode')||'pro','zv-pro':'yes','zv-lang':'ru','zv-onb':'1','zv-team':'toros'});
    window.Telegram={WebApp:{initData:'test',initDataUnsafe:{user:{id:123},start_param:q.get('start')},
      colorScheme:'light',ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,
      BackButton:{show:noop,hide:noop,onClick:fn=>window.testBack=fn}}};
  });
  await page.setViewportSize({width:390,height:844});
  await page.goto('https://chats.test/?mode=pro'+toros+'?tgWebAppData=test');
  await page.locator('#v-plan').waitFor();
  assert.equal(await page.evaluate(()=>location.hash),'#match');
  await noChat();
  await page.click('#subtabs a[href="#match-post"]');
  await page.locator('section#v-toi').waitFor();
  await noChat();
  await page.evaluate(()=>location.hash='#chat-sal');
  await page.waitForFunction(()=>location.hash==='#match');
  await page.clock.fastForward(95000);
  await noChat();
  await page.goto('https://chats.test/?mode=pro&start=chat-tolpar#team');
  await page.waitForFunction(()=>location.hash==='#match');
  await noChat();
  await page.goto('https://chats.test/?mode=lite&start=chat-toros#games');
  await page.waitForFunction(()=>ZC.data?.k==='toros');
  await page.clock.fastForward(4500);
  await page.waitForFunction(()=>window.chatRequests.filter(x=>x==='/api/public/chat').length>=2);
  await page.fill('#zcTa','Черновик Тороса');
  // Оба ответа Lite приходят после перехода в Pro. Они не должны заново открыть чат.
  await page.evaluate(()=>{window.waitRoom=ZC.d;window.waitList=true;zcTick();zcTabsFetch()});
  await page.waitForFunction(()=>window.releaseList&&window.releaseRoom);
  await page.evaluate(()=>{
    window.chatRequests.length=0;
    setUIMode('pro',true);
    window.waitRoom=null;window.waitList=false;window.releaseRoom();window.releaseList();
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await page.clock.fastForward(95000);
  await noChat();
  await page.click('[data-uiset="lite"]');
  await page.locator('#zcList a').click();
  await page.waitForFunction(()=>ZC.data?.k==='toros');
  assert.equal(await page.inputValue('#zcTa'),'Черновик Тороса');
  await page.evaluate(()=>window.testBack());
  await page.locator('#zvChat').waitFor({state:'hidden'});
  await page.click('[data-uiset="pro"]');
  await page.evaluate(()=>{window.chatRequests.length=0;zcEntry();zcTick()});
  await noChat();
}

async function checkBroadcasts(page,pick){
  const teams=['sal','toros','tolpar'];
  const row=page.locator('#v-games .teampick .seg');
  const dots=async () => row.locator('.lv-dot').evaluateAll(nodes=>nodes.map(n=>n.parentNode.dataset.team));
  const tab=async id=>{
    await page.locator('nav a.lite-only[href="#'+id+'"]').click();
    await page.locator('#v-'+id).waitFor();
  };
  const change=async updates=>page.evaluate(changes=>{
    for(const [k,v] of Object.entries(changes))Object.assign(k==='sal'?LIVE:TMS[k],v);
    renderLive();renderNat();
  },updates);
  await pick('days');
  assert.deepEqual(await dots(),teams);
  assert.equal(await page.locator('button[data-team=nat]').count(),0);
  await page.locator('#dayView .d-game').waitFor();
  assert.match(await page.innerText('#dayView'),/Нефтехимик/);
  assert.doesNotMatch(await page.innerText('body'),/Казахстан/);
  assert(!await page.locator('#zvFeedGames').isVisible());
  if(out)await page.screenshot({path:path.join(out,'days.png')});
  await tab('game');
  await page.locator('#zvFeedGame').waitFor();
  assert.match(await page.innerText('#zvFeedGame'),/Нефтехимик/);
  assert.doesNotMatch(await page.innerText('body'),/Казахстан|СКА-ВМФ|МХК Молот/);
  // После сирены прогноз остаётся на месте, даже если продолжаются все остальные игры.
  await change({sal:{fin:true}});
  assert(!await page.locator('#zvFeedGame').isVisible());
  assert(await page.locator('#gameBody h2').first().isVisible());
  assert.doesNotMatch(await page.innerText('body'),/Казахстан|СКА-ВМФ|МХК Молот/);
  await tab('games');
  assert.deepEqual(await dots(),teams.slice(1));
  await change({nat:{fin:true,period:3,us:5,them:1},toros:{period:4},tolpar:{intermission:true}});
  assert.deepEqual(await dots(),['toros','tolpar']);
  assert(await page.locator('#dayView .d-game').isVisible());
  assert.doesNotMatch(await page.innerText('body'),/Казахстан/);
  await change({toros:{fin:true},tolpar:{fin:true},sal:{on:false}});
  assert.deepEqual(await dots(),[]);
  await pick('sal');
  assert.doesNotMatch(await page.innerText('body'),/Казахстан/);
  await tab('game');
  assert.doesNotMatch(await page.innerText('body'),/Казахстан/);
  await tab('games');
  // Одно расписание не означает эфир. Периода без голов или гола без периода достаточно.
  await change({sal:{on:true,period:0,fin:false,goals:[]},toros:{period:0,fin:false,goals:[]}});
  assert.deepEqual(await dots(),[]);
  await change({sal:{period:1},toros:{goals:[{t:30,mine:true}]}});
  assert.deepEqual(await dots(),['sal','toros']);
  await page.emulateMedia({reducedMotion:'reduce'});
  assert.equal(await row.locator('.lv-dot').first().evaluate(n=>getComputedStyle(n).animationName),'none');
  await page.emulateMedia({reducedMotion:'no-preference'});
  await page.reload();
  await row.waitFor();
  for(const width of [320,390,768]){
    await page.setViewportSize({width,height:844});
    assert.deepEqual(await dots(),teams);
    assert(await row.evaluate(el=>{
      if(el.scrollWidth>el.clientWidth+1)return false;
      return [...el.querySelectorAll('.lv-dot')].every(dot=>{
        const d=dot.getBoundingClientRect(),b=dot.parentElement.getBoundingClientRect();
        return d.top>=el.getBoundingClientRect().top&&d.bottom<=b.top&&Math.abs(d.x+d.width/2-b.x-b.width/2)<1
          &&getComputedStyle(dot).animationName==='lvPulse'&&dot.parentElement.getAttribute('aria-label').includes('идёт трансляция');
      });
    }),'Индикаторы у трёх клубов при ширине '+width);
  }
}

(async () => {
  if(out){
    fs.mkdirSync(out,{recursive:true});
    fs.writeFileSync(path.join(out,'Чаты.html'),demo);
  }
  const browser=await chromium.launch();
  try{
    const page=await browser.newPage({viewport:{width:390,height:844},timezoneId:'Asia/Yekaterinburg'});
    const errors=[];
    page.on('pageerror',err=>errors.push(err.message));
    page.setDefaultTimeout(5000);
    await page.route('**/*',r=>r.request().isNavigationRequest()?r.fulfill({body:demo,contentType:'text/html; charset=utf-8'}):r.abort());
    await page.goto('https://chats.test/#games');
    const card=page.locator('#zcList a'), back=page.locator('[data-zc="close"]');
    const pick=async k=>{
      await page.locator('#v-games [data-team='+k+']').click();
      await page.locator('#v-games [data-team='+k+'][aria-pressed=true]').waitFor();
      if(k==='days'){await card.waitFor({state:'hidden'});return}
      await card.waitFor();
      assert.equal(await card.count(),1);
      const href=await card.getAttribute('href');
      assert.match(href,new RegExp('^#chat-'+(k==='sal'?'':k+'-')+'[0-9]{4}-[0-9]{2}-[0-9]{2}$'));
      assert((await card.innerText()).includes(({sal:'Салават',toros:'Торос',tolpar:'Толпар'})[k]));
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      return href;
    };
    const close=async()=>{await back.click();await page.locator('#zvChat').waitFor({state:'hidden'})};
    const open=async k=>{
      await card.click();await page.waitForFunction(k=>ZC.data?.k===k,k);
      assert(!(await page.locator('#zcSw').isVisible()));
      assert((await page.locator('#zcFeed').innerText()).includes(({sal:'Вперёд, Салават!',toros:'Болеем за Торос!',tolpar:'Молодцы, Толпар!'})[k]));
    };
    for(const k of ['sal','toros','tolpar']){
      await pick(k);
      assert.equal(await page.locator('#zvFeedGames:visible,#teamGames .natfeed:visible').count(),1);
      if(out)await page.screenshot({path:path.join(out,k+'.png')});
      await open(k);
      if(out)await page.screenshot({path:path.join(out,k+'-chat.png')});
      if(k==='sal')await page.fill('#zcTa','Черновик Салавата');
      else assert.equal(await page.inputValue('#zcTa'),'');
      await close();
    }
    await pick('days'); await pick('sal');await open('sal');
    assert.equal(await page.inputValue('#zcTa'),'Черновик Салавата');
    await page.evaluate(()=>{window.waitSend=true});
    await page.click('#zcSend');
    await page.waitForFunction(()=>!!window.releaseSend);await close();
    const toros=await pick('toros');
    await page.evaluate(id=>window.waitRoom=id,toros.slice(6));
    await card.click();await page.waitForFunction(()=>!!window.releaseRoom);
    await close();await pick('tolpar');await open('tolpar');
    await page.evaluate(()=>{window.releaseRoom();window.releaseSend()});
    await page.waitForTimeout(100);
    assert.equal(await page.evaluate(()=>ZC.data.k),'tolpar');
    assert(!/Торос|Черновик/.test(await page.locator('#zcFeed').innerText()));
    await close();
    await checkBroadcasts(page,pick);
    for(const w of [320,390,768]){
      await page.setViewportSize({width:w,height:844});
      for(const k of ['sal','toros','tolpar','days'])await pick(k);
    }
    await page.goto('https://chats.test/?team=sal'+toros);
    await page.waitForFunction(()=>ZC.data?.k==='toros');
    await close();
    assert.equal(await card.getAttribute('href'),toros);
    await page.evaluate(()=>{localStorage.setItem('zv-lang','en');localStorage.setItem('zv-theme','dark')});
    await page.goto("https://chats.test/?team=toros#games");
    await card.waitFor();
    assert.match(await card.innerText(),/Toros match chat/);
    assert.equal(await page.locator('#v-games [data-team=days]').innerText(),'Games');
    assert.equal(await page.locator('#v-games [data-team=toros]').getAttribute('aria-label'),'Toros, live');
    assert.equal(await page.locator('html').getAttribute('data-zt'),'dark');
    await page.evaluate(()=>{ZC.tabs.tabs.toros=null;zcEntry()});
    assert(!(await card.isVisible()));
    await checkChatModes(page,toros);
    assert.deepEqual(errors,[]);
    console.log('OK: Lite chat links, polling, drafts, delayed requests, Pro isolation, Telegram launch, feeds, live indicators, widths, English');
  } finally {await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
