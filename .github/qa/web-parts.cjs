// Проверяем именно веб-сборку. Внешней сети, данных Telegram и прав записи в проект нет.
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process'),{gzipSync}=require('node:zlib');
const {chromium}=require('playwright');
const src=fs.readFileSync('index.html','utf8'),dir=fs.mkdtempSync(path.join(os.tmpdir(),'zv-parts-'));
const data=name=>JSON.parse(src.split('const '+name+'=')[1].split('\n')[0].trim().slice(0,-1));
async function main(){
 const body=execFileSync('python3',['-IB','.github/server/web_parts.py','index.html',dir],{encoding:'utf8',maxBuffer:10*1024*1024});
 assert.ok(gzipSync(body).length<gzipSync(src).length*.7);
 for(const needle of ['const REGT=', 'function initDynamics(', 'function initTactics(', 'const SHOT_MAP={"'])assert.ok(!body.includes(needle));
 const browser=await chromium.launch();
 try{
  const errors=[],parts=[],p=await browser.newPage({viewport:{width:390,height:844},offline:true,serviceWorkers:'block'});
  let loads=0,corrupt=true;
  p.setDefaultTimeout(13000);
  p.on('pageerror',e=>errors.push(e.message));
  await p.addInitScript(()=>{localStorage.setItem('zv-onb','1');localStorage.setItem('zv-ui','lite');window.Telegram={}});
  await p.route('**/*',route=>{
   const r=route.request(),u=new URL(r.url());
   if(u.origin!=='https://checks.test'||r.method()!=='GET')return route.abort();
   if(u.pathname==='/'&&r.isNavigationRequest()){
    loads++;
    return route.fulfill({contentType:'text/html; charset=utf-8',body:'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+body+'</body></html>'})
   }
   const m=/^\/zv-([a-z]+)-[\da-f]{24}\.js$/.exec(u.pathname);
   if(!m)return route.abort();
   parts.push(m[1]);
   if(m[1]==='leaders'&&corrupt){
    corrupt=false;
    return route.fulfill({contentType:'application/javascript',body:'window.corrupted=true'})
   }
   return route.fulfill({contentType:'application/javascript; charset=utf-8',path:path.join(dir,u.pathname.slice(1))})
  });
  await p.goto('https://checks.test/#game');
  const born=await p.evaluate(()=>performance.timeOrigin);
  const tab=async name=>{await p.evaluate(n=>location.hash=n,name);await p.waitForFunction(n=>!document.querySelector('#v-'+n).hidden,
   ({league:'leaders','match-tactics':'tactics','match-dynamics':'dynamics',team:'form',club:'gm'})[name]||name)};
  await tab('games');
  assert.deepEqual(parts,[]);
  const offline=await browser.newPage({offline:true,serviceWorkers:'block'});
  await offline.route('**/*',r=>r.request().isNavigationRequest()?r.fulfill({contentType:'text/html; charset=utf-8',body:src}):r.abort());
  await offline.goto('https://checks.test/#game');
  const stats=()=>({AH,KP,KG,GAMES,LGM});
  assert.deepEqual(await p.evaluate(stats),await offline.evaluate(stats));
  await offline.close();
  console.log('OK Lite, full protocols and opening without Pro files',gzipSync(src).length,gzipSync(body).length);
  await tab('league');
  await p.locator('#leadBody [role=status] button').click();
  await p.locator('#leadTable').waitFor();
  assert.equal(await p.evaluate(()=>window.corrupted),undefined);
  assert.deepEqual(await p.evaluate(()=>LGS),data('LGS'));
  assert.deepEqual(await p.evaluate(()=>selfChecks().filter(c=>!c.ok).map(c=>c.n)),[]);
  await tab('games');await tab('league');
  assert.deepEqual(parts,['leaders','leaders']);
  console.log('OK league, integrity, retry, unchanged leaders');
  await p.locator('[data-uiset="pro"]').first().click();
  await p.waitForFunction(()=>document.documentElement.dataset.ui==='pro');
  await tab('team');
  await p.waitForFunction(()=>document.querySelector('#teamXq [data-xq] details'));
  assert.deepEqual(await p.evaluate(()=>SHOT_MAP),data('SHOT_MAP'));
  await tab('match-dynamics');
  await p.waitForFunction(()=>!!dynamicsApp);
  await tab('match-tactics');
  await p.waitForFunction(()=>!!tacticsApp);
  await tab('club');
  await p.locator('#gmBody [data-regopen]').first().click();
  await p.locator('#regQ').waitFor();
  assert.equal(await p.evaluate(()=>REGT),data('REGT'));
  assert.ok(await p.evaluate(async()=>(await regLoad()).length>0));
  await p.evaluate(()=>regClose());
  await p.locator('[data-uiset="lite"]').first().click();
  assert.deepEqual(parts.sort(),['dynamics','leaders','leaders','rules','shots','tactics']);
  assert.equal(loads,1);assert.equal(await p.evaluate(()=>performance.timeOrigin),born);
  assert.deepEqual(errors,[]);
  console.log('OK Pro, shot data, dynamics, tactics, regulations and return to Lite')
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e.stack.slice(0,1100));process.exitCode=1}).finally(()=>fs.rmSync(dir,{recursive:true,force:true}));
