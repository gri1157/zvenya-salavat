// Данные только для доски. Ошибка плеера не прерывает сбор результатов.
'use strict';
const motion=require('./replay_motion.cjs');
const club='Салават Юлаев';
const shirt=n=>Number.isInteger(n)&&n>0&&n<=99;
const canon=s=>String(s||'').trim().split(/\s/)[0].toLowerCase().replace(/ё/g,'е').replace(/^маджио$/,'маджо');
const ufa=ms=>new Date(ms+5*3600000).toISOString().slice(0,10);

// Хозяева и гости в протоколе. Для доски первым всегда идёт «Салават».
// Ушедший на смену ассистент остаётся в передаче, но не попадает в шестёрку.
function readIce(tables,rows,gl,home){
  const teams=[{},{}],keepers=[new Set(),new Set()];
  for(const cap of ['Вратари','Защитники','Нападающие']){
    const pair=tables.filter(t=>t.cap===cap);
    if(pair.length!==2)continue;
    for(const [side,{rows}] of pair.entries()){
      const [head,...players]=rows;
      for(const r of players){
        const n=+r[head.indexOf('№')],name=r[head.indexOf('Игрок')]?.trim().split(/\s/)[0];
        if(!shirt(n)||!name||!/^[\p{L}’'.-]{1,60}$/u.test(name))continue;
        teams[side][n]=name;
        if(cap==='Вратари')keepers[side].add(n);
      }
    }
  }
  const score=[0,0];
  return rows.map((r,i)=>{
    const [clock,side,author,passes]=gl[i];
    score[side]++;
    const [number,...assists]=r.slice(5,-2).flatMap(c=>Array.from(c.matchAll(/№\s*(\d+)/g),m=>+m[1]));
    if(r[3]!==score.join(':')||!shirt(number)||assists.length!==passes.length||!assists.every(shirt))return null;
    const lists=r.slice(-2).map(cell=>(cell.match(/\d+/g)||[]).map(Number));
    if(lists.some(v=>!v.length||v.length>6||!v.every(shirt)||new Set(v).size!==v.length))return null;
    const order=home?[0,1]:[1,0];
    const onIce=order.map(s=>Object.fromEntries(lists[s].map(n=>[n,teams[s][n]||''])));
    const goalies=order.map(s=>lists[s].filter(n=>keepers[s].has(n)));
    return {clock,score:r[3],mine:home===!side,author,number,passes,assists,onIce,goalies};
  });
}

function embed(q,id){
  if(q?.free!==true||String(q.match_id)!==String(id)||!Number.isSafeInteger(q.id)||q.id<1)return;
  const src=q.iframe_code?.match(/\bsrc="([^"]+)"/)?.[1]?.replaceAll('&amp;','&');
  const m=src?.match(/^(?:https:)?\/\/api-video\.khl\.ru\/iframe\/feed\/start\/free_[\w-]+\/q(\d+)\/[\w-]+\/\d+\?[\w&%=.-]+$/);
  if(!m||+m[1]!==q.id||src.split('?')[0]!==q.iframe_url?.split('?')[0])return;
  return src.startsWith('//')?'https:'+src:src;
}

function clipFor(row,event){
  const matches=event.goals.filter(g=>g.score===row.score);
  const g=matches[0],team=(event.team_a.name===club)===row.mine?event.team_a:event.team_b;
  if(matches.length!==1||g.time!==row.clock||![1,2,3,4].includes(g.period)||
     g.author?.team_id!==team.id||g.author.shirt_number!==row.number||canon(g.author.name)!==canon(row.author))return;
  const src=embed(g.quote,event.khl_id);
  if(!src||event.goals.filter(x=>x.quote?.id===g.quote.id).length!==1)return;
  const {id:quote,start_ts:start,finish_ts:end}=g.quote;
  if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||end-start<5000)return;
  return {src,quote,start,end};
}

// Время каждого представленного кадра берём с декодера. У часов табло
// отдельный, более редкий замер. Временные пиксели живут только в памяти.
async function sample(video,{seconds,vision}){
  if(!Number.isFinite(video.duration)||Math.abs(video.duration-seconds)>1.2||video.currentTime>3)return;
  const canvas=document.createElement('canvas');
  canvas.width=832;canvas.height=468;
  const ctx=canvas.getContext('2d',{willReadFrequently:true});
  const data=[],frames=[],until=performance.now()+26000;
  let prev,old,buffer,size=0,last=-1;
  const diff=(a,b)=>a.reduce((v,p,i)=>v+Math.abs(p-b[i]),0)/a.length;
  const capture=t=>{
    if(!video.videoWidth||video.paused||t<=last||t>18)return;
    if(!buffer&&video.buffered.length&&video.buffered.end(0)>7)buffer=video.buffered.end(0);
    // При смене сегмента декодер может повторно представить тот же кадр.
    const ms=Math.round(t*1000);
    if(frames.length&&ms<=frames.at(-1)[0])return;
    const store=vision&&t>=.5&&size<60e6&&frames.length<1080;
    if(!store&&t-last<.14)return;
    ctx.drawImage(video,0,0,832,468);
    if(store){
      const jpg=canvas.toDataURL('image/jpeg',.94).split(',')[1];
      frames.push([ms,jpg]);size+=jpg.length;
    }
    if(t-last<.14)return;
    last=t;
    const pix=ctx.getImageData(0,0,832,468).data,clock=[],ice=[];
    for(let y=437;y<457;y++)for(let x=396;x<407;x++)clock.push(pix[(y*832+x)*4+1]);
    for(let y=60;y<380;y+=6)for(let x=50;x<800;x+=6)ice.push(pix[(y*832+x)*4+1]);
    if(prev)data.push({t,tick:diff(clock,prev),change:diff(ice,old),light:ice.reduce((a,b)=>a+b)/ice.length});
    prev=clock;old=ice;
  };
  if(!video.requestVideoFrameCallback)vision=false;
  if(vision)video.playbackRate=.85;
  await new Promise((resolve,reject)=>{
    let id;
    const finish=()=>{
      clearTimeout(timer);
      if(vision)video.cancelVideoFrameCallback(id);else clearTimeout(id);
      resolve();
    };
    const timer=setTimeout(finish,until-performance.now());
    const next=()=>vision?video.requestVideoFrameCallback((_,m)=>step(m.mediaTime)):setTimeout(()=>step(video.currentTime),170);
    function step(t){
      if(video.ended||t>=18||Math.abs(video.duration-seconds)>1.2){finish();return}
      try{capture(t);id=next()}catch(e){reject(e);finish()}
    }
    id=next();
  });
  video.pause();
  if(Math.abs(video.duration-seconds)<=1.2)return {data,buffer,frames};
}

// Последние смены цифр с периодом в секунду рядом с первым переходом со льда
// на крупный план. Это оценка времени гола, не координаты и не точный кадр.
function estimate({data=[],buffer}={}){
  const candidates=data.filter((p,i)=>p.t>=5&&p.t<17&&p.change>54&&
    data[i-1]?.light>140&&data[i-1].t>p.t-.5&&
    data.slice(i,i+4).filter(v=>v.light<data[i-1].light-23).length>=2);
  const cut=candidates[0]?.t;
  // Когда включается заставка «Гол», исчезает весь циферблат. Поздняя смена
  // камеры в таком случае не должна отодвигать бросок на несколько секунд.
  const banner=data.find(p=>p.t>=6&&p.tick>75)?.t;
  const limit=Math.min(cut||18,banner||18);
  const ticks=[];
  for(const p of data){
    if(p.t>=limit-.35)break;
    if(p.tick>=12&&p.t-(ticks.at(-1)||-1)>.49)ticks.push(p.t);
  }
  // Учитываем разную частоту вывода кадров. Нужны три изменения табло
  // в ритме секундомера и пауза после последнего.
  const cadence=(t,n)=>ticks.some(p=>Math.abs(t-p-n)<.46);
  const stop=ticks.findLast(t=>{
    if(t<4||limit-t<.78||data.at(-1).t<t+.78||!cadence(t,1)||!cadence(t,2))return false;
    if((!(cut||banner)||limit-t<4.6)&&t===ticks.at(-1))return true;
    // За остановкой часов может идти анимация табло, а камера остаётся на льду.
    // Один поздний всплеск не отменяет длинный отсчёт и две секунды покоя.
    return t>=6&&limit-t>=2&&data.at(-1).t>=t+2&&cadence(t,3)&&cadence(t,4)&&
      !ticks.some(u=>u>t&&u<t+2);
  });
  if(!cut&&!stop)return;
  let at=stop||cut-1.7;
  if(stop&&cut&&cut-stop<=2.8)at=(stop+cut-1.7)/2;
  else if(stop&&banner&&banner-stop<=4.5)at=(stop+banner-3.2)/2;
  if(!(at>=4&&at<=16))return;
  // Подстройка действует только при подтверждении полной границы сегмента самим плеером.
  const shift=buffer&&Math.round(buffer/4)*4+.02-buffer;
  return {at:+at.toFixed(3),basis:stop?'clock':'cut',...(shift>.09&&shift<3.95?{shift:+shift.toFixed(3)}:{})};
}

async function observe(browser,clip,config,row,home){
  const ctx=await browser.newContext({viewport:{width:832,height:540},serviceWorkers:'block',acceptDownloads:false});
  const timer=setTimeout(()=>ctx.close().catch(()=>{}),110000);
  try{
    const p=await ctx.newPage();
    p.setDefaultTimeout(18000);
    await p.route('**/*',route=>{
      const req=route.request(),u=new URL(req.url());
      if(req.method()!=='GET'||u.protocol!=='https:')return route.abort();
      if(req.url()==='https://replay.invalid/'&&req.frame()===p.mainFrame())return route.fulfill({
        contentType:'text/html',body:'<!doctype html><style>body{margin:0}iframe{border:0}</style>'+
          '<iframe width="832" height="515" referrerpolicy="no-referrer" sandbox="allow-same-origin allow-scripts allow-presentation" allow="fullscreen; encrypted-media; autoplay" src="'+clip.src.replaceAll('&','&amp;')+'"></iframe>'});
      return /(^|\.)(khl\.ru|webcaster\.pro|yandex\.ru|yastatic\.net)$/.test(u.hostname)?route.continue():route.abort();
    });
    await p.goto('https://replay.invalid/',{waitUntil:'domcontentloaded'});
    const f=await (await p.locator('iframe').elementHandle()).contentFrame();
    await f.locator('button.vjs-big-play-button:visible,[aria-label="Воспроизвести видео"]:visible').first().click();
    await p.mouse.move(819,534);
    await f.waitForFunction(()=>document.querySelector('video')?.currentTime>0);
    const h=await f.locator('video').first().evaluateHandle(sample,{seconds:(clip.end-clip.start)/1000,vision:!!config});
    const info=await h.evaluate(x=>x&&({data:x.data,buffer:x.buffer,n:x.frames.length}));
    const cue=estimate(info);
    if(!cue||!info.n)return cue;
    const at=cue.at*1000;
    async function* frames(){
      for(let i=0;i<info.n;i+=12){
        const batch=await h.evaluate((x,[i,t])=>x.frames.slice(i,i+12).filter(([ms])=>ms>=t-6000&&ms<=t+1300),[i,at]);
        if(batch.length)yield batch;
      }
    }
    try{
      const track=await motion.analyse(config,frames(),row,home,cue);
      if(track)Object.assign(cue,track);
    }catch{} // Недостаток наблюдений не отменяет оценку по часам.
    return cue;
  }finally{clearTimeout(timer);await ctx.close()}
}

async function sync(g,{season,nm,calendar,details,measure,vision=false}){
  const same=e=>e?.khl_id===g.id&&e.outer_stage_id===season&&e.game_state_key==='finished'&&
    e.score===g.s.join(':')&&nm(e.team_a?.name)===g.h&&nm(e.team_b?.name)===g.a&&
    Number.isSafeInteger(e.start_at)&&ufa(e.start_at)===g.d;
  const cards=(await calendar(g.d)).map(r=>r.event).filter(same);
  if(cards.length!==1||!Number.isSafeInteger(cards[0].id))return;
  const {event}=await details(cards[0].id);
  if(!same(event)||event.id!==cards[0].id||event.start_at!==cards[0].start_at||!Array.isArray(event.goals))return;
  const work=[],retry=[];
  for(const row of g.ice){
    if(!row)continue;
    const clip=clipFor(row,event);
    if(!clip){delete row.clip;continue}
    const {quote,start,end}=clip,prev=row.clip;
    const cached=prev?.at&&prev.quote===quote&&prev.start===start&&prev.end===end;
    if(cached&&(!vision||prev.motion?.v===1))continue;
    if(!cached)row.clip={quote,start,end};
    const read=async(second=false)=>{
      try{
        const cue=await measure(clip,row,g.h===club);
        if(cue&&cue.at*1000<end-start){
          if(!cached||cue.motion)row.clip={quote,start,end,...cue};
        }
        else if(!second)retry.push(()=>read(true));
      }catch{} // Повторим при очередном штатном сборе. URL плеера в журнал не попадает.
    };
    work.push(read);
  }
  async function worker(queue){while(queue.length)await queue.shift()()}
  await Promise.all([worker(work),worker(work)]);
  // Сначала даём шанс всем роликам. Один повтор только для пропущенных
  // отметок при рабочем плеере, в пределах общего бюджета времени сбора.
  if(g.ice.some(r=>r?.clip?.at))await Promise.all([worker(retry),worker(retry)]);
}

async function collect(games,options){
  const now=Date.now(),since=ufa(now-7*86400000);
  let browser;
  const pipeline=motion.pipeline();
  async function measure(clip,row,home){
    if(Date.now()-now>300000)return;
    const config=await pipeline.get();
    if(!browser)browser=options.chromium.launch({channel:'chrome',headless:false,args:['--headless=new','--mute-audio']});
    return observe(await browser,clip,config,row,home);
  }
  try{
    for(const g of games.filter(g=>g.ice?.length&&g.d>=since).sort((a,b)=>b.d.localeCompare(a.d))){
      try{await sync(g,{...options,measure,vision:true})}catch{}
      const n=g.ice.filter(r=>r?.clip?.at).length;
      const tracked=g.ice.filter(r=>r?.clip?.motion).length;
      console.log((tracked===g.ice.length?'':'::warning::')+g.d+' · время по видео КХЛ '+n+'/'+g.ice.length+
        ', по кадрам '+tracked+'/'+g.ice.length+', составы '+g.ice.filter(Boolean).length+'/'+g.ice.length);
    }
  }finally{pipeline.close();if(browser)await browser.then(b=>b.close()).catch(()=>{})}
}
module.exports={readIce,clipFor,sample,estimate,observe,sync,collect,ufa};
