const {chromium}=require('playwright');
(async()=>{const b=await chromium.launch();const ctx=await b.newContext({userAgent:'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36'});const p=await ctx.newPage();
const go=async u=>{try{const r=await p.goto(u,{waitUntil:'networkidle',timeout:90000});console.log('GOTO',u,r&&r.status());return await p.content()}catch(e){console.log('ERR',u,e.message.slice(0,120));return ''}};
let h=await go('https://mhl.khl.ru/clubs/234/');
const links=[...new Set([...h.matchAll(/href="([^"]*(?:game|match|report|calendar|protocol)[^"]*)"/g)].map(m=>m[1]))];console.log('LINKS',links.slice(0,40).join('\n'));
h=await go('https://mhl.khl.ru/calendar/1440/00/');
const g=[...new Set([...h.matchAll(/href="(\/game\/[^"]+)"/g)].map(m=>m[1]))];console.log('GAMES',g.length,g.slice(0,5));
const txt=await p.evaluate(()=>document.body.innerText);const i=txt.indexOf('Толпар');console.log('CAL',txt.slice(Math.max(0,i-400),i+400).replace(/\n+/g,' | '));
// игры Толпара 06.12
const tg=[...h.matchAll(/<a[^>]+href="(\/game\/[^"]+)"/g)].map(m=>m[1]);
const ctxh=[];for(const m of h.matchAll(/href="(\/game\/[^"]+)"/g)){const seg=h.slice(Math.max(0,m.index-1500),m.index).replace(/<[^>]+>/g,' ').replace(/\s+/g,' ');if(/Толпар/.test(seg.slice(-500)))ctxh.push([m[1],seg.slice(-200)])}
console.log('TOLPAR GAMES',ctxh.slice(0,8).map(x=>x.join(' :: ')).join('\n'));
const gu=(ctxh.find(x=>/06\.12|6 дек/.test(x[1]))||ctxh[0]||[])[0];
if(gu){for(const suf of ['','protocol/','resume/']){const u='https://mhl.khl.ru'+gu.replace(/\/$/,'/')+suf;const hh=await go(u);const t=await p.evaluate(()=>document.body.innerText);
  console.log('=== ',u,t.length);const L=t.split('\n').filter(x=>/\d\d:\d\d|Гол|гол|Шайб|Счёт|Счет/.test(x)).slice(0,60);console.log(L.join(' | ').slice(0,3000))}}
// можно ли без браузера с куками
const ck=await ctx.cookies();console.log('COOKIES',ck.map(c=>c.name).join(','));
const https=require('https');const req=u=>new Promise(r=>https.get(u,{headers:{'User-Agent':'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36','Accept':'text/html','Accept-Language':'ru'}},s=>{let d='';s.on('data',c=>d+=c);s.on('end',()=>r([s.statusCode,d.length,d.slice(0,200)]))}).on('error',e=>r(['ERR',e.message])));
console.log('PLAIN',await req('https://mhl.khl.ru/calendar/1440/00/'));
await b.close()})();
