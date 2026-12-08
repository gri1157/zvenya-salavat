const {chromium}=require('playwright');const {execSync}=require('child_process');
(async()=>{const b=await chromium.launch();const ctx=await b.newContext({userAgent:'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36'});const p=await ctx.newPage();
const go=async u=>{try{const r=await p.goto(u,{waitUntil:'networkidle',timeout:90000});console.log('GOTO',u,r&&r.status());return true}catch(e){console.log('ERR',u,e.message.slice(0,120));return false}};
await go('https://mhl.khl.ru/calendar/1440/00/');
const games=await p.evaluate(()=>[...document.querySelectorAll('a[href*="/game/1440/"]')].map(a=>{let e=a;for(let i=0;i<6&&e.parentElement;i++){e=e.parentElement;if(e.innerText.length>60)break}return [a.getAttribute('href'),e.innerText.replace(/\s+/g,' ').slice(0,160)]}).filter(x=>/Толпар/.test(x[1])));
console.log('TOLPAR',JSON.stringify(games.slice(0,12),null,0));
const g=games.find(x=>/06\.12/.test(x[1])&&/summary/.test(x[0]))||games.find(x=>/summary/.test(x[0]));
if(g){await go('https://mhl.khl.ru'+g[0]);
 const rows=await p.evaluate(()=>[...document.querySelectorAll('table')].map(t=>[...t.querySelectorAll('tr')].map(r=>[...r.children].map(c=>c.innerText.trim().replace(/\s+/g,' ')).join(' ¦ ')).slice(0,14)));
 rows.forEach((t,i)=>{if(t.join(' ').match(/Автор|Счет|Счёт/))console.log('TABLE',i,'\n'+t.join('\n'))});
 const head=await p.evaluate(()=>document.body.innerText.slice(0,1500).replace(/\n+/g,' | '));console.log('HEAD',head.slice(0,900));}
for(const u of ['https://mhl.khl.ru/standings/1440/','https://mhl.khl.ru/standings/1440/conference/','https://www.vhlru.ru/standings/1430/','https://www.vhlru.ru/stat/teams/1430/']){
 if(!await go(u))continue;const t=await p.evaluate(()=>document.body.innerText);const L=t.split('\n');const i=L.findIndex(x=>/Толпар|Торос/.test(x));console.log('STAND',u,L.length,i,L.slice(Math.max(0,i-12),i+4).join(' | ').slice(0,900))}
await b.close();
console.log(execSync(`python3 - <<'PY'
import urllib.request,re,html
UA={"User-Agent":"Mozilla/5.0 Chrome/124"}
def get(u):
  try:
    return urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=40).read().decode("utf8","replace")
  except Exception as e: return "ERR "+repr(e)[:100]
for u in ["https://www.sport-express.net/hockey/vhl/table/","https://www.sport-express.net/hockey/mhl/table/","https://www.sport-express.net/tag/toros-1591/table/","https://www.sport-express.net/tag/toros-1591/schedule/"]:
  t=get(u);x=re.sub(r"<[^>]+>"," ",t);x=re.sub(r"\\s+"," ",html.unescape(x));i=x.find("Торос");print("SE",u,len(t),x[max(0,i-300):i+300][:600])
PY`).toString());
})();
