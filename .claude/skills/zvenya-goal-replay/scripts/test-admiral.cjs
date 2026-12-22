// node .claude/skills/zvenya-goal-replay/scripts/test-admiral.cjs index.html
// «Салават Юлаев» — «Адмирал» 19.12.2026. Telegram, API и плеер заменены локальными ответами.
'use strict';
const fs = require('node:fs'), assert = require('node:assert/strict');
const {chromium} = require('playwright');
const origin = 'https://admiral.test', khl = 'https://api-video.khl.ru', day = '2026-12-19';
const html = '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><body>' +
  fs.readFileSync(process.argv[2] || 'index.html','utf8') + '</body></html>';
// Номера из протокола. Игроков вне поля зрения не требуем выводить на схеме.
const goals = [
  {us:1,them:0,t:755,mine:true,who:'Шипачёв',number:87,quote:2966528,teams:[[35,61,72,73,87,97],[35,65,77,92,97]]},
  {us:1,them:1,t:3448,mine:false,who:'Шулак',number:73,quote:2967428,teams:[[11,35,37,43,61],[11,19,35,47,71,73]]},
  {us:2,them:1,t:3780,mine:true,who:'Цулыгин',number:73,quote:2967504,teams:[[35,61,73,81],[22,35,36,73]]}
];
const rows = goals.map(({us,them,t,mine,who,quote})=>({us,them,t,mine,who,quote,
  src:khl+'/iframe/feed/start/free_'+'a'.repeat(32)+'/q'+quote+'/'+'b'.repeat(32)+'/1797456186?lang=ru'}));
// Независимые часы iframe. Ответы поступают только после команды приложения или шага теста.
const player = `<!doctype html><script>
  const state={currentTime:0,paused:true};
  const send=message=>parent.postMessage({type:'vjs_api',...message},'${origin}');
  onmessage=e=>{
    if(e.source!==parent||e.origin!=='${origin}'||e.data?.type!=='vjs_api')return;
    const {cmd,cmd_p}=e.data,args=JSON.parse(cmd_p);
    if(cmd==='pause'||cmd==='play')state.paused=cmd==='pause'||!!state.blocked;
    if(cmd==='currentTime'&&args.length)state.currentTime=args[0];
    if(cmd==='paused'&&state.omitFalse&&!state.paused)return send({event:'cmd_cb',cmd});
    if(cmd in state)send({event:'cmd_cb',cmd,value:state[cmd]});
  };
  send({event:'ready'});
</script>`;

async function checkGoal(p,i,where){
  const g=goals[i], score=g.us+':'+g.them, note=where+' · '+score;
  const host=p.locator('#zvPlayer > #zvDerby'), el=id=>host.locator('#'+id);
  await el('sync.ok').waitFor();
  assert.equal(await el('stage').getAttribute('data-view'),'dual',note);
  assert.equal(await el('chips [aria-pressed=true]').getAttribute('data-id'),String(i+1),note);
  const title=await el('scorer h2').innerText();
  assert(title.includes(score)&&title.includes(g.who)&&title.includes('№'+g.number),note+' · '+title);
  const iframe=el('frame iframe');
  assert.equal(await iframe.getAttribute('src'),rows[i].src,note);
  assert(await iframe.isVisible()&&await el('rink').isVisible(),note);
  const f=await (await iframe.elementHandle()).contentFrame();
  const start=Number(await el('scrub').getAttribute('min'));
  await f.waitForFunction(t=>Math.abs(state.currentTime-t)<.02,start);
  // Обратное направление. Изменение времени в плеере должно сдвинуть доску.
  await el('play').click();
  await f.waitForFunction(()=>!state.paused);
  await f.evaluate(t=>{
    state.currentTime=t;
    send({event:'cmd_cb',cmd:'currentTime',value:t});
  },start+.6);
  await p.waitForFunction(t=>Math.abs(+document.querySelector('#zvDerby').shadowRoot.querySelector('#scrub').value-t)<.03,start+.6);
  const counts=[[10,10,10,10,10,9,9],[10,9,9,9,5,10,9],[4,4,4,6,6,6,5]][i];
  assert.equal(await el('phases button').count(),counts.length,note);
  for(const [j,expected] of counts.entries()){
    await el('phases button').nth(j).click();
    const moment=Number(await el('scrub').inputValue());
    await f.waitForFunction(t=>state.paused&&Math.abs(state.currentTime-t)<.02,moment);
    const sides=await checkLabels(host,g,note+' · фаза '+(j+1));
    assert.equal(sides[0].size+sides[1].size,expected,note+' · число видимых игроков, фаза '+(j+1));
    if(i===1&&j===4){
      assert(!sides[0].has(35)&&sides[1].has(73),note+' · ворота вне кадра при приёме шайбы');
    }
  }
  const end=Number(await el('scrub').getAttribute('max'));
  await f.waitForFunction(t=>state.paused&&Math.abs(state.currentTime-t)<.02,end);
  const seen=await checkLabels(host,g,note);
  if(i===2){
    // К концу повтора Алалыкин закрыт Шулаком. Цулыгин и Шулак носят один номер.
    assert.deepEqual([...seen[0]],[73],note+' · уфимец в кадре после гола');
    assert(seen[1].has(35)&&seen[1].has(73),note+' · Кульбаков и Шулак');
    await el('phases button').nth(-2).click();
    const previous=Number(await el('scrub').inputValue());
    assert(previous<end,note+' · предыдущая фаза');
    await f.waitForFunction(t=>state.paused&&Math.abs(state.currentTime-t)<.02,previous);
    const before=await checkLabels(host,g,note+' · до перекрытия');
    assert.deepEqual([...before[0]].sort(),[61,73],note+' · Алалыкин и Цулыгин');
    assert(before[1].has(35),note+' · вратарь соперника');
  }else{
    assert(seen.every(team=>team.size>=2),note+' · мало игроков одной из команд');
  }
  console.log('OK',note,'·',g.who,'· номера двух команд',seen.map(s=>s.size).join('/'));
}

async function checkLabels(host,g,note){
  const el=id=>host.locator('#'+id);
  assert(await el('tagsFrame').isVisible(),note+' · номера поверх видео скрыты');
  const {board,video,teams}=await host.evaluate(h=>{
    const r=h.shadowRoot;
    const labels=(container,key)=>Array.from(r.querySelectorAll(container+' ['+key+']'),tag=>
      [tag.getAttribute(key),tag.querySelector('text').textContent.trim()]).sort();
    const teams=Array.from(r.querySelectorAll('#follow optgroup'),group=>Array.from(group.children,o=>o.value));
    return {board:labels('#skaters','data-track'),video:labels('#tagsFrame','data-video-track'),teams};
  });
  assert.deepEqual(video,board,note+' · номера на доске и видео разошлись');
  assert.equal(teams.length,2,note+' · команды');
  const seen=[new Set(),new Set()];
  for(const [key,label] of board){
    const side=teams.findIndex(team=>team.includes(key));
    assert(side>=0&&/^\d{1,2}\*?$/.test(label),note+' · нет номера на форме '+key);
    const n=parseInt(label,10);
    assert(g.teams[side].includes(n),note+' · номер вне протокола '+label);
    assert(!seen[side].has(n),note+' · повтор номера у одной команды '+label);
    seen[side].add(n);
  }
  return seen;
}

async function mockTelegram(context,target){
    await context.addInitScript(start_param=>{
      if(window!==top)return;
      const noop=()=>{};
      window.Telegram={WebApp:{initData:'test-only',initDataUnsafe:{user:{id:12345},start_param},
        ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,colorScheme:'light',
        disableVerticalSwipes:noop,HapticFeedback:{impactOccurred:noop,notificationOccurred:noop,selectionChanged:noop},
        BackButton:{show:noop,hide:noop,onClick:noop}}};
      Object.assign(localStorage,{'zv-ui':'pro','zv-pro':'yes','zv-onb':'1','zv-lang':'ru','zv-team':'sal'});
    },target);
}

async function session(browser,deep){
  const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true,
    timezoneId:'Asia/Yekaterinburg',serviceWorkers:'block'});
  try{
    const p=await context.newPage(), errors=[];
    p.setDefaultTimeout(7000);
    p.on('pageerror',err=>errors.push(err.message));
    const {us,them,t,mine,who}=goals[0];
    const raw={d:day,us,them,t,mine,who,home:true,o:'Адмирал',replay:{id:'c'.repeat(32),analysis:false}};
    const target=deep===null?'':'replay-'+day+'-'+goals[deep].us+'-'+goals[deep].them+'-'+goals[deep].t;
    await mockTelegram(context,target);
    await context.route('**/*',route=>{
      const req=route.request(),url=new URL(req.url()),k=url.pathname;
      if(url.origin===khl){
        if(!rows.some(r=>r.src===url.href)||req.headers()['x-tg-init']||req.headers().referer)
          errors.push('Посторонний адрес или данные приложения в плеере');
        return route.fulfill({contentType:'text/html',body:player});
      }
      if(url.origin!==origin)return route.abort();
      if(k==='/')return route.fulfill({contentType:'text/html; charset=utf-8',body:html});
      if(k.startsWith('/api/public/goal/')){
        errors.push('В режиме Авто выбран неразмеченный MP4');
        return route.abort();
      }
      const json=k==='/api/me'?{id:'12345',pro:'yes',features:{board:true},fav:[]}:
        k==='/api/public/khl-replays/'+day?{items:[...rows].reverse()}:
        k==='/api/goal/recent'?{items:[raw]}:k==='/api/goal/'+raw.replay.id?{manual:true}:
        k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:k==='/api/public/chats'?{tabs:{}}:{};
      return route.fulfill({json});
    });
    if(target){
      await p.goto(origin+'/');
      await checkGoal(p,deep,'Telegram');
    }else{
      await p.goto(origin+'/#match-post');
      await p.waitForFunction(()=>typeof replayAllowed==='function'&&replayAllowed());
      await p.locator('#razSel').selectOption(day);
      const panel=p.locator('#postReplays'), host=p.locator('#zvDerby');
      const close=async()=>{await host.locator('#closeDerby').click();await host.waitFor({state:'detached'})};
      await panel.locator('[data-game-review="'+day+'"]').click();
      for(const i of goals.keys()){
        if(i)await host.locator('#chips button[data-id="'+(i+1)+'"]').click();
        await checkGoal(p,i,'После игры');
      }
      await close();
      const list=panel.locator('details.post-video');
      for(const [i,g] of goals.entries()){
        if(!await list.evaluate(d=>d.open))await list.locator('summary').click();
        const card=list.locator('button.zv-clip:not([data-manual-review])').filter({hasText:g.us+':'+g.them});
        await card.click();
        await checkGoal(p,i,'Карточка');
        await close();
      }
    }
    assert.deepEqual(errors,[]);
  }finally{await context.close()}
}
module.exports={origin,khl,player,checkLabels,mockTelegram};
if(require.main===module)(async()=>{
  const executablePath=process.env.CHROME_PATH||(!fs.existsSync(chromium.executablePath())&&fs.existsSync('/usr/bin/chromium')?'/usr/bin/chromium':undefined);
  const browser=await chromium.launch({executablePath});
  try{
    for(const deep of [null,0,1,2])await session(browser,deep);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
