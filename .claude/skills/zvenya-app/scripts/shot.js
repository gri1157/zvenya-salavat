// Снимки приложения 390 px: node shot.js --out DIR [--html index.html] [--at 2026-12-08T21:00:00+05:00] [--hash games]
//   [--api api.json] [--team toros,tolpar,nat] [--sel "#teamGames"] [--langs ru,en] [--themes light,dark] [--ui lite|pro]
// api.json — ответы сервера: {"/api/public/teams": {...}, "/api/public/live": {...}}; прочие /api/ → 404, без --api сервер «лежит» (502).
// Печатает текст выбранного блока, ширину страницы (больше 390 — горизонтальная прокрутка, это ошибка) и ошибки JS.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const A={html:'index.html',at:'',hash:'games',api:'',team:'',sel:'',langs:'ru,en',themes:'light,dark',ui:'lite',out:''};
for(let i=2;i<process.argv.length;i+=2)A[process.argv[i].replace(/^--/,'')]=process.argv[i+1];
if(!A.out){console.error('нужен --out каталог (вне репозитория)');process.exit(2)}
fs.mkdirSync(A.out,{recursive:true});
let h=fs.readFileSync(A.html,'utf8');
h='<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head><body>'+h+'</body></html>';
const API=A.api?JSON.parse(fs.readFileSync(A.api,'utf8')):null;
(async()=>{const b=await chromium.launch();const out={};
for(const lang of A.langs.split(','))for(const theme of A.themes.split(',')){
  const ctx=await b.newContext({viewport:{width:390,height:844},deviceScaleFactor:1});
  await ctx.addInitScript(([lang,theme,ui])=>{try{localStorage.setItem('zv-onb','1');localStorage.setItem('zv-ui',ui);localStorage.setItem('zv-lang',lang);localStorage.setItem('zv-theme',theme)}catch(e){}},[lang,theme,A.ui]);
  const p=await ctx.newPage();if(A.at)await p.clock.setFixedTime(new Date(A.at));
  const errs=[];p.on('pageerror',e=>errs.push(e.message));
  await p.route(/fonts\.(googleapis|gstatic)/,r=>r.abort());
  await p.route('http://zv.test/**',r=>{const u=new URL(r.request().url());
    if(u.pathname.startsWith('/api/')){if(!API)return r.fulfill({status:502,body:''});
      return API[u.pathname]!==undefined?r.fulfill({json:API[u.pathname]}):r.fulfill({status:404,body:''})}
    return r.fulfill({contentType:'text/html',body:h})});
  await p.goto('http://zv.test/#'+A.hash);await p.waitForTimeout(1800);
  const k=`${lang}-${theme}`;out[k]={};
  for(const t of (A.team?A.team.split(','):[''])){
    if(t){await p.click(`#v-${A.hash} [data-team="${t}"]`).catch(e=>errs.push('нет кнопки команды '+t));await p.waitForTimeout(400)}
    const name=`${k}${t?'-'+t:''}`;const el=A.sel?await p.$(A.sel):null;
    if(el&&await el.isVisible()){await el.screenshot({path:path.join(A.out,name+'.png')});out[k][t||'sel']=(await el.innerText()).replace(/\n+/g,' | ').slice(0,1500)}
    else{await p.screenshot({path:path.join(A.out,name+'.png'),fullPage:true});out[k][t||'page']=A.sel?'(блок не виден)':'(весь экран)'}
  }
  out[k].pageW=await p.evaluate(()=>document.documentElement.scrollWidth);out[k].errs=errs;await ctx.close()}
console.log(JSON.stringify(out,null,1));await b.close()})();
