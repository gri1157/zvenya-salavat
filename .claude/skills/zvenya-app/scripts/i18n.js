// node i18n.js file.html out.json — непереведённые фразы через window.zvI18nScan
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
(async()=>{let h=fs.readFileSync(process.argv[2],'utf8');h='<!doctype html><html lang="ru"><head><meta charset="utf-8"></head><body>'+h+'</body></html>';
const t=path.join(path.dirname(path.resolve(process.argv[3])),'i18n-page.html');fs.writeFileSync(t,h);
const b=await chromium.launch();const p=await b.newPage({viewport:{width:390,height:844}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
await p.route(/fonts\.(googleapis|gstatic)/,r=>r.abort());
if(process.env.ZV_QA_OFFLINE==='1'){
  await p.route('**/*',r=>r.request().isNavigationRequest()?r.fulfill({body:h,contentType:'text/html; charset=utf-8'}):r.abort());
  await p.goto('https://checks.test/');
}else await p.goto('file://'+t);
await p.waitForTimeout(1500);
const miss=await p.evaluate(()=>window.zvI18nScan());fs.writeFileSync(process.argv[3],JSON.stringify({miss,errs},null,1));
console.log('miss',Array.isArray(miss)?miss.length:miss,'errs',errs.length);await b.close()})();
