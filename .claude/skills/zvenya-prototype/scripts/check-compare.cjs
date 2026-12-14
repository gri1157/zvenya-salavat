// Load only the standalone file. Reject every network request.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),{chromium}=require('playwright');
const html=fs.readFileSync(path.join(__dirname,'compare.html'),'utf8');
(async()=>{
 const browser=await chromium.launch();
 try{
  await Promise.all([[1366,860],[390,844],[320,680],[860,780]].map(async([width,height])=>{
   const m=width<=850;
   const ctx=await browser.newContext({viewport:{width,height},deviceScaleFactor:1,hasTouch:true,isMobile:m,offline:true,serviceWorkers:'block',locale:'ru-RU'});
   try{
    const p=await ctx.newPage(),errors=[];
    p.setDefaultTimeout(5000);
    p.on('pageerror',e=>errors.push(e.message));
    await p.route('**/*',r=>{errors.push('Network requested');return r.abort()});
    await p.setContent(html);
    const q=s=>p.locator(s),tap=s=>q(s).first().tap();
    const imageReady=async()=>p.evaluate(async()=>{for(const n of document.querySelectorAll('article img'))await n.decode()});
    const fit=async()=>{
     const [w,count]=await p.evaluate(()=>[document.body.scrollWidth,Array.from(document.querySelectorAll('article')).filter(e=>e.clientWidth>0).length]);
     assert(w<=width,'overflow '+width+' '+w);assert.equal(count,m?1:2);
     assert.deepEqual(errors,[])
    };
    await imageReady();await fit();
    const capture=async k=>{await imageReady();await p.screenshot({path:path.join(__dirname,'compare-'+width+k+'.png')})};
    await capture('');
    const open=async key=>{
     if(m)await tap('.mobile [data-act="menu"]');
     await tap((m?'#picker':'aside')+' button[data-view="'+key+'"]');await imageReady();await fit()
    };
    const hit=async key=>{await tap('article:visible [data-hit="'+key+'"]');await imageReady();await fit()};
    await tap('[data-act=links]:visible');await capture('-links');
    await hit('library');await hit('close');await hit('lineup');await tap('article:visible [data-act=back]');
    await open('match-sal');await hit('team:toros');await hit('team:tolpar');await hit('team:nat');await hit('nav:game');await hit('nav:games');
    await open('owner-home');await hit('go:mail');await hit('go:home');
    await tap('[data-act=zoom]:visible');await q('#zoom img').evaluate(n=>n.decode());
    for(const v of ['before','after'])await tap('#zoom [data-version="'+v+'"]');
    await tap('#zoom [data-act=dismiss]');
    for(const key of await q('aside button[data-view]').evaluateAll(nodes=>nodes.map(n=>n.dataset.view))){
     await open(key);
     if(m){
      await tap('.mobile [data-version=before]');await q('article[data-slot=before]').waitFor();
      await tap('.mobile [data-version=after]');await q('article[data-slot=after]').waitFor();
     }
     assert(await q('article img').evaluateAll(nodes=>nodes.every(n=>n.naturalWidth===780&&n.naturalHeight===1456)))
    }
    await fit();
    console.log('OK',width,'offline, all screens, navigation, zoom, links, both versions')
   }finally{await ctx.close()}
  }))
 }finally{await browser.close()}
})().catch(err=>{console.error(String(err.stack||err).slice(0,600));process.exitCode=1})
