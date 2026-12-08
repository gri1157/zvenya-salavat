const {chromium}=require('playwright');
(async()=>{const b=await chromium.launch();const p=await b.newPage({locale:'ru-RU',userAgent:'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36',viewport:{width:1400,height:900}});
for(const u of ['https://www.vhlru.ru/standings/1430/','https://mhl.khl.ru/standings/1440/','https://mhl.khl.ru/standings/1440/conference/','https://mhl.khl.ru/standings/1440/division/']){
 try{const r=await p.goto(u,{waitUntil:'networkidle',timeout:90000});console.log('GOTO',u,r&&r.status())}catch(e){console.log('ERR',u,e.message.slice(0,100));continue}
 await p.waitForTimeout(1500);
 const T=await p.evaluate(()=>[...document.querySelectorAll('table')].map(t=>{let e=t,cap='';for(let i=0;i<5&&e;i++){e=e.previousElementSibling||e.parentElement;if(e&&e.innerText&&e.innerText.trim().length<80&&e.innerText.trim()){cap=e.innerText.trim();break}}return {cap,rows:[...t.rows].map(r=>[...r.cells].map(c=>c.innerText.replace(/\s+/g,' ').trim()))}}));
 console.log('TABLES',T.length, T.map(t=>t.rows.length).join(','));
 T.forEach((t,i)=>{const txt=t.rows.map(r=>r.join(' ¦ '));if(txt.some(x=>/Толпар|Торос/.test(x))||i<2){console.log('T',i,'cap=',t.cap,'n=',t.rows.length);console.log(txt.slice(0,3).join('\n'));const j=txt.findIndex(x=>/Толпар|Торос/.test(x));console.log('...',j,'\n'+txt.slice(Math.max(0,j-2),j+3).join('\n'))}});
 const tabs=await p.evaluate(()=>[...document.querySelectorAll('a,li,button')].map(a=>a.innerText.trim()).filter(x=>/конфер|дивизион|Запад|Восток|общая/i.test(x)&&x.length<40).slice(0,20));console.log('TABS',JSON.stringify(tabs));
}
await b.close()})();
