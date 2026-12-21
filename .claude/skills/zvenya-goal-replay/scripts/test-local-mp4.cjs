// node .claude/skills/zvenya-goal-replay/scripts/test-local-mp4.cjs index.html [файл.mp4]
// Нужен браузер с H.264. FFmpeg создаёт тестовый ролик. Дополнительно можно передать известные записи матча 06.12.
'use strict';
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const assert=require('node:assert/strict'),{execFileSync}=require('node:child_process');
const {chromium}=require('playwright');
const html='<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><body>'+
  fs.readFileSync(process.argv[2]||'index.html','utf8')+'</body></html>';
const origin='https://mp4.test',tmp=fs.mkdtempSync(path.join(os.tmpdir(),'zv-mp4-'));
const file=path.join(tmp,'test.MP4');
async function run(){
  execFileSync('ffmpeg',['-loglevel','error','-f','lavfi','-i','testsrc2=size=320x180:rate=25',
    '-t','14','-c:v','libx264','-pix_fmt','yuv420p','-movflags','+faststart',file]);
  const b=await chromium.launch({executablePath:process.env.CHROME_PATH||undefined});
  try{
    const p=await b.newPage({viewport:{width:1280,height:850},serviceWorkers:'block'});
    p.setDefaultTimeout(8000);
    const errors=[],uploads=[];
    p.on('pageerror',e=>errors.push(e.message));
    await p.addInitScript(()=>{
      const noop=()=>{};
      if(location.search==='?mini')window.Telegram={WebApp:{initData:'test-only',initDataUnsafe:{user:{id:12345}},platform:'tdesktop',
        ready:noop,expand:noop,onEvent:noop,setHeaderColor:noop,setBackgroundColor:noop,colorScheme:'light',
        disableVerticalSwipes:noop,HapticFeedback:{impactOccurred:noop,notificationOccurred:noop,selectionChanged:noop},
        BackButton:{show:noop,hide:noop,onClick:noop}}};
      Object.assign(localStorage,{'zv-ui':'pro','zv-pro':'yes','zv-onb':'1','zv-lang':'ru','zv-team':'sal','zv-guest':'0'});
      const revoke=URL.revokeObjectURL.bind(URL);
      window.revoked=[];URL.revokeObjectURL=url=>{window.revoked.push(url);revoke(url)};
    });
    let attached=false,khlRequests=0;
    const clipId='f'.repeat(32);
    await p.route('**/*',r=>{
      const req=r.request(),url=new URL(req.url()),k=url.pathname;
      if(k.startsWith('/api/public/khl-replays/'))khlRequests++;
      if(req.postDataBuffer()?.length>100000||req.headers()['content-type']?.startsWith('multipart/'))uploads.push(k);
      if(url.origin!==origin)return r.abort();
      if(attached&&k==='/api/goal/recent')return r.fulfill({json:{items:[{
        d:'2026-12-19',us:1,them:0,t:755,mine:true,replay:{id:clipId,analysis:true}
      }]}});
      if(k==='/api/goal/'+clipId)return r.fulfill({json:{
        start:2,fps:5,numbers:{1:'87',2:'35?'},phases:[{t:3,label:'Бросок'}],
        frames:Array.from({length:16},(_,i)=>[[1,'g',11-i*.4,14],[2,'y',4.5,14],[3,'y',7,12]]),
        puck:Array.from({length:16},(_,i)=>i<8?[10-i*.4,14]:null)
      }});
      if(k==='/api/public/goal/'+clipId+'.mp4'){
        const body=fs.readFileSync(file),start=Number((req.headers().range||'').match(/bytes=(\d+)/)?.[1]||0);
        return r.fulfill({status:206,contentType:'video/mp4',body:body.subarray(start),
          headers:{'accept-ranges':'bytes','content-range':'bytes '+start+'-'+(body.length-1)+'/'+body.length}});
      }
      if(k==='/')return r.fulfill({contentType:'text/html; charset=utf-8',body:html});
      return r.fulfill({json:k==='/api/me'?{id:'12345',pro:'yes',features:{board:true},fav:[]}:
        k==='/api/leagues'?{leagues:[]}:k.startsWith('/api/c/')?{docs:[]}:k==='/api/public/chats'?{tabs:{}}:{items:[]}});
    });
    await p.goto(origin+'/#match-post');
    // Как в автономной оболочке Pro-MP4.html, без данных Telegram.
    await p.evaluate(()=>{if(IN_TG)throw Error('Ожидался автономный запуск');TG={};syncPostReview()});
    const host=p.locator('#zvDerby'),el=id=>host.locator('#'+id),v=el('frame video');
    const waitVideo=predicate=>p.waitForFunction(predicate);
    const waitSeek=()=>waitVideo(()=>{const v=document.querySelector('#zvDerby').shadowRoot.querySelector('video');return v&&!v.seeking&&v.readyState>=2});
    const pick=async(button,src)=>{
      const chooser=p.waitForEvent('filechooser');await button.click();await (await chooser).setFiles(src)
    };
    for(const day of ['2026-12-19','2026-12-16']){
      await p.locator('#razSel').selectOption(day);
      await p.locator('#postReplays [data-game-review]').click();
      if(day==='2026-12-16'){
        await el('cover .hintFile').waitFor();
        const previous=khlRequests;
        await el('mediaOptions summary').click();
        await el('mp4Only').check();
        await el('chips [data-id="4"]').click();
        await el('cover').filter({hasText:'MP4 не прикреплён'}).waitFor();
        assert.equal(await el('frame iframe').count(),0);
        assert.equal(khlRequests,previous);
        await el('mp4Only').uncheck();
        await el('mediaOptions summary').click();
      }
      await el('chips [data-id="1"]').click();
      await pick(el('cover .hintFile'),file);
      await el('playClip').waitFor();await waitSeek();
      const duration=await v.evaluate(x=>x.duration);
      assert(duration>=12&&await v.evaluate(x=>x.videoWidth>0&&!x.error),'Нужна видеодорожка длиной от 12 секунд');
      assert.equal(Number(await el('scrub').getAttribute('max')),duration);
      const positions=()=>el('skaters').innerHTML(),before=await positions();
      await el('play').click();
      await waitVideo(()=>document.querySelector('#zvDerby').shadowRoot.querySelector('video').currentTime>.35);
      await el('playClip').click();
      assert(await v.evaluate(x=>x.paused));assert.equal(await positions(),before);
      await el('nextPhase').click();await waitSeek();
      assert(await v.evaluate(x=>x.currentTime>1));
      await el('restart').click();await waitSeek();assert.equal(await v.evaluate(x=>x.currentTime),0);
      await el('speed').click();assert.equal(await v.evaluate(x=>x.playbackRate),.5);
      await el('scrub').evaluate(s=>{s.value=11;s.dispatchEvent(new Event('input'))});await waitSeek();
      await el('align').click();await waitSeek();
      const start=Number(await el('scrub').getAttribute('min')),end=Number(await el('scrub').getAttribute('max'));
      assert(Math.abs(await v.evaluate(x=>x.currentTime)-(11-end+start))<.03);
      await el('play').click();
      await el('sync').filter({hasText:'Синхронно с MP4'}).waitFor();
      await el('play').click();await el('nextPhase').click();await waitSeek();
      const offset=await v.evaluate(x=>x.currentTime)-Number(await el('scrub').inputValue());
      assert(Math.abs(offset-(11-end))<.03);assert.notEqual(await positions(),before);
      await el('mediaOptions summary').click();await el('rebind').click();
      await el('playClip').click();assert(await v.evaluate(x=>!x.paused));
      await el('views [data-id=ice]').click();assert(await v.evaluate(x=>x.paused));
      await el('views [data-id=dual]').click();
      const oldURL=await v.evaluate(x=>x.src);
      await el('mediaOptions summary').click();await pick(el('pickClip'),file);
      await el('sync').filter({hasText:'Плеер готов'}).waitFor();await waitSeek();
      assert(!await el('alignRow').isVisible());
      assert(Math.abs(await v.evaluate(x=>x.currentTime)-(11-end+start))<.03);
      assert(await p.evaluate(url=>window.revoked.includes(url),oldURL));
      await el('mediaOptions').evaluate(async el=>{
        const v=el.getRootNode().querySelector('video'),blob=await (await fetch(v.src)).blob();
        const dataTransfer=new DataTransfer();
        dataTransfer.items.add(new File([blob],'MY.MP4',{type:'application/octet-stream'}));
        el.dispatchEvent(new DragEvent('drop',{dataTransfer,bubbles:true,cancelable:true}));
        el.getRootNode().querySelector('#play').click();
      });
      await el('sync').filter({hasText:'Синхронно с MP4'}).waitFor();
      await el('play').click();assert(await v.evaluate(x=>x.paused&&!x.error));
      await pick(el('retry'),{name:'zero.mp4',mimeType:'video/mp4',buffer:Buffer.alloc(0)});
      await el('clipError').waitFor();assert(await v.isVisible());
      await pick(el('retry'),{name:'bad.mp4',mimeType:'video/mp4',buffer:Buffer.from('broken')});
      await el('cover').filter({hasText:'H.264'}).waitFor();
      await pick(el('cover .hintFile'),file);await el('sync').filter({hasText:'Плеер готов'}).waitFor();
      await el('mediaOptions summary').click();await el('rebind').click();
      await p.setViewportSize({width:320,height:720});
      assert(await el('alignRow').evaluate(x=>x.scrollWidth<=x.clientWidth));
      await p.setViewportSize({width:1280,height:850});
      await el('next').click();assert.equal(await v.count(),0);
      await el('closeDerby').click();
      console.log('OK',day,'· MP4',duration.toFixed(2),'с · обе кнопки, фазы, пауза, перемотка, скорость, повторная привязка, перенос, ошибки');
    }
    await p.locator('#razSel').selectOption('2026-12-19');
    await p.locator('#postReplays [data-game-review]').click();
    for(const [i,count] of [7,7,7].entries()){
      await el('chips [data-id="'+(i+1)+'"]').click();
      const phases=el('phases button');
      assert.equal(await phases.count(),count);
      for(let j=0;j<count;j++){
        await phases.nth(j).click();
        const numbers=await el('skaters text').allTextContents();
        assert(numbers.length>=4&&numbers.every(n=>/^\d{1,2}\*?$/.test(n)));
        // На 8,75 с камера уходит от ворот к Шулаку на синей линии.
        if(i===1&&j===4)assert.deepEqual(numbers.sort(),['11*','37','47','61','73']);
        else assert(numbers.includes('35'),'Нет вратаря, гол '+(i+1)+', фаза '+(j+1));
      }
      console.log('OK Адмирал ·',i+1,'· фазы с номерами',count);
    }
    for(const original of process.argv.slice(3)){
      await pick(el('cover .hintFile'),original);
      await el('scorer').filter({hasText:'Сучков'}).waitFor();
      await el('sync').filter({hasText:'Плеер готов'}).waitFor();
      await waitSeek();
      await el('tagsFrame').waitFor({state:'visible'});
      await p.waitForTimeout(320);
      assert(await el('tagsFrame').isVisible());
      assert(!await el('alignRow').isVisible());
      assert.equal(await el('loop').getAttribute('aria-pressed'),'true');
      const rows=await host.evaluate(h=>{
        const r=h.shadowRoot,q=s=>r.querySelector(s),slider=q('#scrub'),min=+slider.min;
        const frames=severstalPlan(min<1?317/30:0),counts=[];
        q('#views [data-id=ice]').click();
        for(const [i,f] of frames.frames.entries()){
          slider.value=f.t+.001;slider.dispatchEvent(new Event('input'));
          const keys=Object.keys(f.pos);
          for(const [attrs,id] of [['data-track','skaters'],['data-video-track','tagsFrame']]){
            const labels=r.querySelectorAll('#'+id+' ['+attrs+']');
            if(labels.length!==keys.length)throw Error('число игроков, кадр '+i);
            for(const el of labels){
              const k=el.getAttribute(attrs);
              if(!keys.includes(k)||el.querySelector('text').textContent!==frames.roles[k].n+(frames.inferred.includes(k)?'*':''))throw Error('номер, кадр '+i);
            }
          }
          const points=Array.from(r.querySelectorAll('[data-video-track]'),e=>e.transform.baseVal[0].matrix);
          if(points.some((v,j)=>points.slice(j+1).some(w=>Math.abs(v.e-w.e)<76&&Math.abs(v.f-w.f)<52)))throw Error('перекрытие подписей '+i);
          if(!!q('#puck g')!==!!f.puck)throw Error('шайба, кадр '+i);
          counts.push([keys.length,!!f.puck]);
        }
        q('#views [data-id=dual]').click();
        return counts;
      });
      assert.equal(rows.length,343);assert.equal(rows.filter(x=>x[0]===10).length,81);
      assert.equal(rows.filter(x=>x[1]).length,235);
      await el('phases button:nth-child(5)').click();await waitSeek();
      const cue=Number(await el('scrub').inputValue());
      assert(Math.abs(await v.evaluate(x=>x.currentTime)-cue)<.04);
      await el('play').click();
      await p.waitForFunction(t=>{
        const r=document.querySelector('#zvDerby').shadowRoot,v=r.querySelector('video');
        return !v.paused&&v.currentTime<t-2&&Math.abs(+r.querySelector('#scrub').value-v.currentTime)<.12;
      },cue);
      await el('play').click();await el('tags').click();assert(!await el('tagsFrame').isVisible());
      await el('tags').click();assert(await el('tagsFrame').isVisible());
      console.log('OK · автоматический выбор матча, 343 кадра, 235 отметок шайбы, обе панели, цикл, гол',cue);
      await el('next').click();await el('cover .hintFile').waitFor();
    }
    await el('closeDerby').click();
    attached=true;
    // У прикреплённого видео те же кадры и управление в опубликованном Mini App.
    await p.goto(origin+'/?mini#match-post');
    assert(await p.evaluate(()=>IN_TG));
    await p.locator('#razSel').selectOption('2026-12-19');
    p.on('filechooser',()=>errors.push('Диалог выбора в Mini App'));
    await p.locator('#postReplays [data-game-review]').click();
    await el('sync').filter({hasText:'Плеер готов'}).waitFor();await waitSeek();
    assert.equal(await host.locator('input[type=file],#pickClip,#mp4Only,.hintFile').count(),0);
    await el('retry').click();
    await el('sync').filter({hasText:'Плеер готов'}).waitFor();await waitSeek();
    assert.equal(await el('scrub').getAttribute('min'),'2');
    assert.equal(await el('scrub').getAttribute('max'),'5');
    assert.deepEqual((await el('skaters text').allTextContents()).sort(),['35*','87','Т3']);
    assert(!await el('alignRow').isVisible());assert(!await el('options').isVisible());
    await el('phases button:nth-child(2)').click();await waitSeek();
    assert(Math.abs(await v.evaluate(x=>x.currentTime)-3)<.02);
    await el('phases button:last-child').click();await waitSeek();
    assert.equal(await el('puck g').count(),0);
    await el('closeDerby').click();
    console.log('OK · разметка из /goal автоматически связана с прикреплённым MP4');
    assert.deepEqual(errors,[]);assert.deepEqual(uploads,[]);
  }finally{await b.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>fs.rmSync(tmp,{recursive:true,force:true}));
