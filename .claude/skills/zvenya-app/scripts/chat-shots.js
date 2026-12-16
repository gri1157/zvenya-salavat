// node chat-shots.js <каталог> <сценарий> <порт> [user|owner|notg] [ru,en] [dark,light] [menu|vote]
// Сначала python3 chat-srv.py <сценарий> <порт> <каталог> (в фоне). PNG и init-*.json — в <каталог>.
// HASH=#chat-tolpar-2026-12-16 открывает чат в Lite. UIM=pro с owner проверяет, что Pro показывает «Матч» без чатов.
// menu — долгое нажатие на чужое сообщение, «Ответить» и отправка; vote — голос в опросе.
const {chromium}=require('playwright');const fs=require('fs');const http=require('http');
const pro=process.env.UIM==='pro';
const [DIR,sc,port,who=pro?'owner':'user',langs='ru,en',themes='dark,light',extra='']=process.argv.slice(2);
const init=JSON.parse(fs.readFileSync(`${DIR}/init-${sc}.json`,'utf8'));
let h=fs.readFileSync(require('path').join(__dirname,'..','..','..','..','index.html'),'utf8');
h='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head><body>'+h+'</body></html>';
const proxy=(route)=>{const req=route.request(),u=new URL(req.url());
  return new Promise(res=>{const r=http.request({host:'127.0.0.1',port,path:u.pathname+u.search,method:req.method(),headers:Object.assign({},req.headers(),{'content-length':String((req.postDataBuffer()||Buffer.alloc(0)).length)})},rs=>{let b=[];rs.on('data',c=>b.push(c));rs.on('end',()=>{route.fulfill({status:rs.statusCode,headers:{'content-type':'application/json'},body:Buffer.concat(b)}).then(res)})});
    const pd=req.postDataBuffer();if(pd)r.write(pd);r.end()})};
(async()=>{const b=await chromium.launch();const out={};
for(const lang of langs.split(','))for(const theme of themes.split(',')){
  const ctx=await b.newContext({viewport:{width:390,height:844},deviceScaleFactor:2});
  const data=who==='notg'?null:(who==='owner'?init.owner:init.user);
  await ctx.addInitScript(([lang,theme,data,UIM])=>{try{localStorage.setItem('zv-onb','1');localStorage.setItem('zv-ui',UIM);localStorage.setItem('zv-lang',lang);localStorage.setItem('zv-theme',theme)}catch(e){}
    if(UIM==='pro')localStorage.setItem('zv-pro','yes');
    if(data){const noop=()=>{};const base={initData:data,initDataUnsafe:{},colorScheme:theme,themeParams:{},version:"8.0",platform:"ios",ready:noop,expand:noop,onEvent:noop,offEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,
      BackButton:{show:noop,hide:noop,onClick:noop},HapticFeedback:{impactOccurred:noop,selectionChanged:noop,notificationOccurred:noop},MainButton:{show:noop,hide:noop,setText:noop,onClick:noop},isVersionAtLeast:()=>true,openTelegramLink:noop,openLink:noop};
      window.Telegram={WebApp:new Proxy(base,{get:(t,k)=>k in t?t[k]:noop})}}},[lang,theme,data,process.env.UIM||'lite']);
  const p=await ctx.newPage();await p.clock.setFixedTime(new Date(init.now*1000));
  const errs=[];p.on('pageerror',e=>errs.push(e.message));
  if(pro)p.on('request',r=>{if(/^\/api\/(public\/)?chat/.test(new URL(r.url()).pathname))errs.push('Запрос чата в Pro')});
  await p.route(/fonts\.(googleapis|gstatic)|telegram\.org/,r=>r.abort());
  await p.route('http://zv.test/**',r=>{const u=r.request().url();if(u.includes('/api/'))return proxy(r);return r.fulfill({contentType:'text/html',body:h})});
  await p.goto('http://zv.test/'+(pro?'#match':'#games'));await p.waitForTimeout(1500);
  const k=`${sc}-${who}-${lang}-${theme}`+(pro?'-pro':'');
  if(pro){
    await p.evaluate(h=>location.hash=h,process.env.HASH||'#chat-sal');
    await p.waitForFunction(()=>location.hash==='#match'&&UI==='pro',null,{timeout:5000});
    if(await p.locator('a[href^="#chat"],#zvChat:visible,#zcList:visible').count())errs.push('Чат в Pro');
    await p.screenshot({path:`${DIR}/${k}.png`});
    out[k]={w:await p.evaluate(()=>document.documentElement.scrollWidth),errs};
    await ctx.close();continue
  }
  const ls=await p.$('#zcList');const lsOn=!!(ls&&await ls.isVisible());if(lsOn)await ls.screenshot({path:`${DIR}/${k}-list.png`});
  out[k]={list:lsOn?(await ls.innerText()).replace(/\n+/g,' | '):''};
  if(process.env.HASH)await p.evaluate(h=>location.hash=h,process.env.HASH);
  else if(lsOn)await p.click('#zcList .zc-li');
  else await p.evaluate(()=>location.hash="#chat-2026-12-16");
  await p.waitForTimeout(1800);
  await p.screenshot({path:`${DIR}/${k}.png`});
  out[k].text=(await p.$eval('#zvChat',e=>e.innerText)).replace(/\n+/g,' | ').slice(0,2200);
  out[k].w=await p.evaluate(()=>[document.documentElement.scrollWidth,document.getElementById('zcFeed').scrollWidth,document.getElementById('zcFeed').clientWidth]);
  if(extra==='menu'){const ms=await p.$$('.zc-m:not(.me)');const m=ms[ms.length-1];if(m){const bb=await m.boundingBox();await p.mouse.move(bb.x+20,bb.y+30);await p.mouse.down();await p.waitForTimeout(600);await p.mouse.up();await p.waitForTimeout(200);await p.screenshot({path:`${DIR}/${k}-menu.png`});
     out[k].menu=await p.$eval('#zcMenu',e=>e.innerText.replace(/\n+/g,' | '));
     const rep=await p.$('[data-zact="reply"]');if(rep){await rep.click();await p.waitForTimeout(200);await p.fill('#zcTa','Согласен, Кузнецов с Броссо отлично');await p.waitForTimeout(100);await p.screenshot({path:`${DIR}/${k}-reply.png`});
       await p.click('#zcSend');await p.waitForTimeout(800);out[k].afterSend=(await p.$eval('#zcFeed',e=>e.innerText)).slice(-300)}}}
  if(extra==='vote'){const o=await p.$('[data-zvote]');if(o){await o.click();await p.waitForTimeout(600);out[k].poll=await p.$eval('.zc-card.poll',e=>e.innerText.replace(/\n+/g,' | '))}}
  out[k].errs=errs;await ctx.close()}
console.log(JSON.stringify(out,null,1));await b.close()})();
