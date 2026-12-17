// Без Telegram и сети. Опциональный MP4 для локального запуска — 25 кадров с частотой 25 Гц.
const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const [file='index.html',out,mp4]=process.argv.slice(2);
// 12 синих кадров VP8 при 25 Гц для Chromium без поддержки кодека H.264 на CI.
const vp8=Buffer.from('GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZwEAAAAAAAL+EU2bdLpNu4tTq4QVSalmU6yBoU27i1OrhBZUrmtTrIHWTbuMU6uEElTDZ1OsggEjTbuMU6uEHFO7a1OsggLo7AEAAAAAAABZAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAVSalmsCrXsYMPQkBNgIxMYXZmNjEuNy4xMDNXQYxMYXZmNjEuNy4xMDNEiYhAfgAAAAAAABZUrmvIrgEAAAAAAAA/14EBc8WIbFM+Z5zpAKycgQAitZyDdW5kiIEAhoVWX1ZQOIOBASPjg4QCYloA4JCwgSC6gRKagQJVsIRVuYEBElTDZ/tzc59jwIBnyJlFo4dFTkNPREVSRIeMTGF2ZjYxLjcuMTAzc3PWY8CLY8WIbFM+Z5zpAKxnyKFFo4dFTkNPREVSRIeUTGF2YzYxLjE5LjEwMSBsaWJ2cHhnyKFFo4hEVVJBVElPTkSHkzAwOjAwOjAwLjQ4MDAwMDAwMAAfQ7Z1QT/ngQCjvYEAAIDQAgCdASogABIAAEcIhYWIhYSIAgICdaoD+AIIIQg9AP7/TRL//FhX8WFfxYV/8WFf/PzO7cX85gCjlYEAKACxAQAFEKwAGAAYWC/0AAhwAKOVgQBQALEBAAUQrAAYABhYL/QACHAAo5WBAHgAsQEABRCsABgAGFgv9AAIcACjlYEAoACxAQAFEKwAGAAYWC/0AAhwAKOVgQDIALEBAAUQrAAYABhYL/QACHAAo5WBAPAAsQEABRCsABgAGFgv9AAIcACjlYEBGACxAQAFEBAUYABhYL/QACHAAKOVgQFAALEBAAUQrAAYABhYL/QACHAAo5WBAWgAsQEABRCsABgAGFgv9AAIcACjlYEBkACxAQAFEKwAGAAYWC/0AAhwAKOVgQG4ALEBAAUQrAAYABhYL/QACHAAHFO7a5G7j7OBALeK94EB8YIBo/CBAw==','base64');
const body=mp4?fs.readFileSync(mp4):vp8, count=mp4?25:12;
const html='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>'+fs.readFileSync(file,'utf8')+'</body></html>';
const site='https://review.test',day='2026-12-16',id='a'.repeat(32),g={us:0,them:1,t:210,who:'Артём Галимов',mine:false,a:[]};
const fee={on:true,fin:false,d:day,o:'Ак Барс',home:false,period:1,kickoff:Math.floor(Date.now()/1000)-400,
  ts:Math.floor(Date.now()/1000),goals:[g,{us:1,them:1,t:379,mine:true,who:'Данил Алалыкин',a:[],replay:{id}}],us:1,them:1,pens:[],x:''};
const row={...g,who:'Галимов Артём',quote:123,src:'https://api-video.khl.ru/iframe/feed/start/free_test/q123/local/1797456186?lang=ru'};
(async()=>{
 if(out)fs.mkdirSync(out,{recursive:true});
 const b=await chromium.launch({executablePath:process.env.CHROME_PATH||undefined});
 try{
  const page=await b.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true,serviceWorkers:'block'});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(7500);
  const shot=async name=>{if(out)await page.screenshot({path:path.join(out,name+'.png')})};
  await page.addInitScript(()=>{
   if(window!==top)return;
   const n=()=>{};
   window.Telegram={WebApp:{initData:'offline-test',initDataUnsafe:{user:{id:100}},ready:n,expand:n,onEvent:n,
    setHeaderColor:n,setBackgroundColor:n,disableVerticalSwipes:n,colorScheme:'light',BackButton:{show:n,hide:n,onClick:f=>window.testBack=f},
    HapticFeedback:{impactOccurred:n,selectionChanged:n,notificationOccurred:n}}};
   Object.assign(localStorage,{'zv-ui':'lite','zv-team':'sal','zv-onb':'1','zv-lang':'ru','zv-theme':'light'});
  });
  let frameLoads=0,grid=true;
  await page.route('**/*',r=>{
   const req=r.request(),url=new URL(req.url()),k=url.pathname;
   if(url.origin!==site){
    if(url.href===row.src){
     frameLoads++;
     assert(!req.headers()['x-tg-init']&&!req.headers().referer);
     return r.fulfill({contentType:'text/html',body:'<p>Mock KHL</p>'});
    }
    return r.abort()
   }
   if(k==='/')return r.fulfill({contentType:'text/html; charset=utf-8',body:html});
   if(k==='/api/me')return r.fulfill({json:{id:'100',pro:'yes',again:0,fav:[]}});
   if(k==='/api/public/live')return r.fulfill({json:fee});
   if(k==='/api/public/khl-replays/'+day)return r.fulfill({json:{items:[row]}});
   if(k==='/api/goal/'+id)return r.fulfill({json:grid?{manual:true,fps:25,frame_count:count}:{manual:true}});
   if(k==='/api/public/goal/'+id+'.mp4'){
    const range=/^bytes=(\d+)-(\d*)$/.exec(req.headers().range||'');
    const start=range?+range[1]:0,end=range&&range[2]?Math.min(body.length-1,+range[2]):body.length-1;
    const headers={'Accept-Ranges':'bytes','Content-Length':String(end-start+1)};
    if(range)headers['Content-Range']='bytes '+start+'-'+end+'/'+body.length;
    return r.fulfill({status:range?206:200,headers,contentType:mp4?'video/mp4':'video/webm',body:body.subarray(start,end+1)});
   }
   return r.fulfill({json:k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:k==='/api/public/chats'?{tabs:{}}:{}});
  });
  const pro=page.locator('#zvGoalPro'),panel=s=>pro.locator(s),click=s=>panel(s).click(),pad=panel('#pad');
  const back=()=>page.evaluate(()=>window.testBack());
  const openMovie=()=>page.locator('#zvLive [data-clip]').first().click();
  const tap=(x,y)=>pad.tap({position:{x,y}});
  const checkWidth=async()=>assert(await pro.evaluate(d=>d.scrollWidth<=d.clientWidth));
  const scheme=async name=>{
   await click('[data-pin="g"]');await tap(60,55);
   await click('[data-pin="y"]');await tap(140,80);
   await click('[data-pin="puck"]');await tap(110,70);await tap(104,90);
   assert.equal(await pad.locator('[data-marker]').count(),3);
   await click('[data-pin="line"]');await tap(60,55);await tap(160,130);
   await click('[data-opt="B"]');await tap(60,55);await tap(110,145);
   await shot(name+'-edit');
   await click('[data-opt="AB"]');await shot(name);await click('#run');
   await page.waitForTimeout(320);assert.equal(await pad.locator('g').count(),2);
   await checkWidth();
  };
  await page.goto(site+'/#games');
  await page.locator('#zvFeedGames [data-khl]').first().click();
  const sketch=page.locator('#zvPlayer .zv-sketch');
  await page.frameLocator('#zvPlayer iframe').getByText('Mock KHL').waitFor();
  assert(await sketch.isHidden());await back();
  await page.locator('.uisw [data-uiset="pro"]').click();
  await openMovie();await panel('#next').waitFor();
  assert.equal(await panel('#count').textContent(),'Кадр 1 / '+count);
  await click('#next');await click('#next');
  await page.waitForFunction(()=>{const v=document.querySelector('#zvGoalPro div').shadowRoot.querySelector('video');return v.paused&&!v.seeking&&v.readyState>=2&&Math.abs(v.currentTime-.082)<.003});
  await click('#prev');await click('#speed');
  assert.equal(await panel('video').evaluate(v=>v.playbackRate),.5);
  assert(await panel('#ice').isVisible()&&await panel('video').isVisible());
  await shot('frames');
  await click('[data-opt="A"]');await scheme('movie-plans');
  // На кадре и на льду разные координаты. Переключение не переносит фишки.
  await click('[data-view="video"]');
  assert.equal(await pad.locator('[data-marker]').count(),0);
  await click('[data-pin="g"]');await tap(65,55);
  assert.equal(await pad.locator('[data-marker]').count(),1);
  await click('[data-view="both"]');
  assert.equal(await pad.locator('[data-marker]').count(),3);
  await back();await openMovie();await click('[data-opt="AB"]');
  assert.equal(await pad.locator('[data-marker]').count(),3);
  await back();grid=false;await openMovie();await panel('#next').waitFor();
  assert.equal(await panel('#next').getAttribute('title'),'Вперёд на 0,1 с');
  await click('#next');assert.equal(await panel('#time').textContent(),'00:00,10');
  await back();grid=true;
  await page.locator('#zvLive [data-khl]').first().click();await sketch.waitFor();
  await page.locator('#zvPlayer iframe').evaluate(el=>window.initialFrame=el);
  await sketch.click();await panel('#pad').waitFor();
  assert(await panel('video').isHidden());assert(await panel('#player').isHidden());
  assert.equal(await pad.locator('[data-marker]').count(),0);
  assert(await panel('iframe').isVisible()&&await panel('#ice').isVisible());
  await click('[data-view="ice"]');assert(await panel('iframe').isHidden());
  await click('[data-view="video"]');assert(await panel('#ice').isHidden());
  await click('[data-view="both"]');assert(await panel('iframe').isVisible());
  await scheme('khl-plans');
  await click('#return');
  assert(await page.evaluate(()=>window.initialFrame===document.querySelector('#zvPlayer iframe')));
  await page.setViewportSize({width:320,height:740});await sketch.click();await checkWidth();
  assert.equal(await pad.locator('[data-marker]').count(),3);
  await click('#clear');await click('#clear');
  assert.equal(await pad.locator('[data-marker]').count(),0);
  await back();await sketch.waitFor();await sketch.click();
  await page.evaluate(()=>proSet({pro:'no'}));assert.equal(await pro.count(),0);
  assert.equal(await page.locator('#zvPlayer').count(),0);
  assert.equal(frameLoads,2);
  await page.goto(site+'/?link#replay-'+day+'-1-1');
  await sketch.click();
  await panel('#next').waitFor();
  assert(await panel('video').evaluate(v=>v.readyState>=1&&v.videoWidth>0));
  assert(await panel('#ice').isVisible()&&await panel('video').isVisible());
  await back();
  assert.deepEqual(errors,[]);
  console.log('OK Pro, '+(mp4?'MP4':'VP8')+', 25 fps, планы и фишки, сохранение, доска КХЛ, возврат без перезагрузки, отзыв Pro');
 } finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
