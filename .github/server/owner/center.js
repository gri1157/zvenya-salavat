'use strict';
(function(){
const $=s=>document.querySelector(s),shirt={sal:'<svg aria-hidden="true" class="club-shirt" viewBox="0 0 76 70"><path fill="var(--shirt,#00843d)" stroke="#12386424" d="M24 4 11 10 1 43 14 48 20 33 19 65H57L56 33 62 48 75 43 65 10 52 4Z"/><path stroke="var(--stripe,#1b56a6)" stroke-width="8" d="M5 31 18 36M58 36 71 31M20 54H56M12 14l15-6M49 8l15 6"/><path stroke="white" stroke-width="2" d="M3 38 16 43M60 43 73 38M20 61H56"/><path d="M29 4q9 18 18 0" fill="#152744" stroke="white" stroke-width="2"/><text x="38" y="40" font-weight="800" font-size="17" text-anchor="middle" fill="var(--number,white)">СЮ</text></svg>',toros:'<svg aria-hidden="true" class="club-shirt" viewBox="0 0 76 70"><path fill="var(--shirt,#00843d)" stroke="#12386424" d="M24 4 11 10 1 43 14 48 20 33 19 65H57L56 33 62 48 75 43 65 10 52 4Z"/><path stroke="var(--stripe,#1b56a6)" stroke-width="8" d="M5 31 18 36M58 36 71 31M20 54H56M12 14l15-6M49 8l15 6"/><path stroke="white" stroke-width="2" d="M3 38 16 43M60 43 73 38M20 61H56"/><path d="M29 4q9 18 18 0" fill="#152744" stroke="white" stroke-width="2"/><text x="38" y="40" font-weight="800" font-size="17" text-anchor="middle" fill="var(--number,white)">Т</text></svg>',tolpar:'<svg aria-hidden="true" class="club-shirt" viewBox="0 0 76 70"><path fill="var(--shirt,#00843d)" stroke="#12386424" d="M24 4 11 10 1 43 14 48 20 33 19 65H57L56 33 62 48 75 43 65 10 52 4Z"/><path stroke="var(--stripe,#1b56a6)" stroke-width="8" d="M5 31 18 36M58 36 71 31M20 54H56M12 14l15-6M49 8l15 6"/><path stroke="white" stroke-width="2" d="M3 38 16 43M60 43 73 38M20 61H56"/><path d="M29 4q9 18 18 0" fill="#152744" stroke="white" stroke-width="2"/><text x="38" y="40" font-weight="800" font-size="17" text-anchor="middle" fill="var(--number,white)">ТП</text></svg>',nat:'<svg aria-hidden="true" class="club-shirt" viewBox="0 0 76 70"><path fill="var(--shirt,#00843d)" stroke="#12386424" d="M24 4 11 10 1 43 14 48 20 33 19 65H57L56 33 62 48 75 43 65 10 52 4Z"/><path stroke="var(--stripe,#1b56a6)" stroke-width="8" d="M5 31 18 36M58 36 71 31M20 54H56M12 14l15-6M49 8l15 6"/><path stroke="#dc253a" stroke-width="2" d="M3 38 16 43M60 43 73 38M20 61H56"/><path d="M29 4q9 18 18 0" fill="#152744" stroke="white" stroke-width="2"/><text x="38" y="40" font-weight="800" font-size="17" text-anchor="middle" fill="var(--number,white)">РФ</text></svg>'};
const paths={
 check:'m4 12 5 5L20 6',right:'m9 6 6 6-6 6',left:'m15 6-6 6 6 6',down:'m6 9 6 6 6-6',x:'M6 6l12 12M6 18 18 6',
 bolt:'m14 2-11 12h8l-1 8 11-13h-8z',
 shield:'M12 2c3 2 6 2 8.5 3.5v5c0 5-2 8.5-8.5 11.5C5.5 19 3.5 15.5 3.5 10.5v-5C6 4 9 4 12 2zM8 11.8l3 3 5.2-5.7',
 lock:'M6 10h12q2 0 2 2v7q0 2-2 2H6q-2 0-2-2v-7q0-2 2-2zm1 0V7a5 5 0 0 1 10 0v3m-5 5v2',
 server:'M5 3h14q2 0 2 2v3q0 2-2 2H5Q3 10 3 8V5q0-2 2-2zm0 11h14q2 0 2 2v3q0 2-2 2H5q-2 0-2-2v-3q0-2 2-2zM7 6.5h.2M7 17.5h.2',
 bot:'M12 3v4M9 3h3M7 7h10q3 0 3 3v7q0 3-3 3H7q-3 0-3-3v-7q0-3 3-3zM2 12v3m20-3v3M9 12v2m6-2v2',
 copy:'M3 7c0-5.7 18-5.7 18 0S3 12.7 3 7Zm0 0v10c0 5.6 18 5.6 18 0V7M3 12c0 5.6 18 5.6 18 0',
 refresh:'M20 11a8 8 0 0 0-14-4L3.5 9.5M3 4v6h6M4 13a8 8 0 0 0 14 4l2.5-2.5M21 20v-6h-6',
 home:'M5 3h4q1 0 1 1v6H4q-1 0-1-1V5q0-2 2-2Zm10 0h4q2 0 2 2v4q0 1-1 1h-6V4q0-1 1-1ZM4 14h6v6q0 1-1 1H5q-2 0-2-2v-4q0-1 1-1Zm10 0h6q1 0 1 1v4q0 2-2 2h-4q-1 0-1-1Z',
 rink:'M8 4h8q6 0 6 6v4q0 6-6 6H8q-6 0-6-6v-4q0-6 6-6zm4 0v5m0 6v5M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0M2 11h2v2H2m20-2h-2v2h2',
 send:'M21 3 3.2 10.2q-1.6.7 0 1.4l6.3 2.3 2.8 6.5q.7 1.8 1.4 0L21 3ZM9.5 13.9 21 3',
 sys:'M4 7h9m6 0h1M4 17h1.5m6 0H20M13 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0ZM5.5 17a3 3 0 1 0 6 0 3 3 0 1 0-6 0Z',
 clock:'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0m9-5v5l3 2',
 list:'M9 6h12M9 12h12M9 18h12M3 6h.5M3 12h.5M3 18h.5',
 moon:'M21 13A9 9 0 1 1 11 3a8 8 0 0 0 10 10Z',
 sun:'M7 12a5 5 0 1 0 10 0 5 5 0 1 0-10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
 issue:'M10 4 2.5 17Q1 20 4 20h16q3 0 1.5-3L14 4q-2-3-4 0ZM12 9v4m0 3.5v.1',
 chat:'M21 11.5a9.2 8.7 0 0 1-12.8 8L3 21l1.5-4.9A9.2 8.7 0 1 1 21 11.5ZM8 10h8m-8 4h5',
 antenna:'M10 11a2 2 0 1 0 4 0 2 2 0 1 0-4 0M12 13v9M7.5 7a6 6 0 0 0 0 8m9-8a6 6 0 0 1 0 8M4.6 4a10 10 0 0 0 0 14M19.4 4a10 10 0 0 1 0 14',
 activity:'M2 12h5l3-9 4 18 3-9h5',bell:'M18 9a6 6 0 0 0-12 0c0 6-3 6-3 8h18c0-2-3-2-3-8Zm-8 11q2 2 4 0',
 user:'M8 7a4 4 0 1 0 8 0 4 4 0 0 0-8 0M4 20c0-8 16-8 16 0',
 undo:'M3 10a9 9 0 1 1 1 7M3 4v6h6m3-3v5l3 2',
 split:'M5 6q0 5 7 5t7-5m-7 5v9M3 6l2-3 2 3m10 0 2-3 2 3',
 globe:'M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0m10-10q-8 10 0 20 8-10 0-20M2 12h20',
 more:'M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0M7 12h.7m4 0h.6m4 0h.7',
 arrow:'M6 18 18 6M8 6h10v10',doc:'M6 3h8l5 5v11q0 2-2 2H6q-1 0-1-2V5q0-2 1-2zm7 0v6h6M9 13h6m-6 4h5',
 phone:'M7 2h10q2 0 2 2v16q0 2-2 2H7q-2 0-2-2V4q0-2 2-2Zm4 16h2'
}
const I=(k,w=20)=>`<svg aria-hidden="true" class="ico" width="${w}" height="${w}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[k]}"/></svg>`;
const plane=`<span class="tgblue"><svg aria-hidden="true" viewBox="0 0 24 24" width="21" height="21"><path fill="white" d="M2 11.3 20.7 4c1.2-.4 1.8.2 1.5 1.6l-3 14c-.2 1.2-1 1.3-2 .7l-6-4.5q-1-.8 0-1.7L18 8.3q.7-.8-.4-.4l-9.2 5.9q-.6.5-1.8.1L2 12.6q-1.6-.6 0-1.3"/></svg></span>`;
const B=(a,html,cl='',label='',extra='')=>`<button type="button" class="${cl}" data-act="${a}" ${label?'aria-label="'+label+'"':''} ${extra}>${html}</button>`;
const pill=(v,c='')=>`<span class="pill ${c}">${v}</span>`,box=(k,c='')=>`<span class="box ${c}">${I(k,19)}</span>`;
const arr=I('right',16),item=(a,k,title,hint='',end='',tone='')=>{
 const v=(k?(k.startsWith('<')?k:box(k,tone)):'')+`<div class="grow"><h3>${title}</h3>${hint?'<small>'+hint+'</small>':''}</div>${end}`;
 return a?B(a,v+'<span class="end">'+arr+'</span>','item'):`<div class="item">${v}</div>`
};
const card=(x,cl='')=>`<div class="card ${cl}">${x}</div>`,group=(name,a='',label='')=>`<div class="spread group"><h2>${name}</h2>${a?B(a,label+arr,'link'):''}</div>`;
const kv=(a,b)=>`<div class="kv"><span>${a}</span><b>${b}</b></div>`,note=t=>`<p class="note">${t}</p>`;
const action=(a,t,k='',cls='primary')=>B(a,(k?I(k,18):'')+t,cls+' gap');
const toggle=(a,k,t,h,on)=>B(a,box(k)+`<div class="grow"><h3>${t}</h3><small>${h}</small></div><span class="switch ${on?'on':''}"><i></i></span>`,'item','','role="switch" aria-checked="'+on+'"');
const msg=(a,title,body,cl='warn')=>{let v=I(cl==='green'?'check':'issue',19)+`<div class="v grow"><b>${title}</b>${body}</div>`;return a?B(a,v+arr,'notice gap '+cl):`<div class="notice gap ${cl}">${v}</div>`};

const navs=[['home','home','Обзор'],['games','rink','Матчи'],['mail','send','Рассылки'],['system','sys','Система']];
const colors={sal:['#00843d','#1b56a6'],toros:['#143699','#24a8ef'],tolpar:['#133a7e','#00ba90'],nat:['#fafafa','#1647ac']};
const kits=k=>`<span class="jersey" style="--shirt:${colors[k][0]};--stripe:${colors[k][1]};--number:${k==='nat'?'#d72138':'#fff'}">${shirt[k]}</span>`;
const featureNames={board:['rink','Доска Pro','Раздел «Тактика» при следующем открытии'],vote:['list','Приём прогнозов','Новые прогнозы «Салавата»'],recap:['doc','Разбор матча','Утренняя рассылка в Telegram']};
const screen=$('#screen'),view=$('#view'),tabs=$('#tabs'),panel=$('#sheet'),veil=$('#veil'),banner=$('#notice');
const tg=window.Telegram?.WebApp,openKey=new URLSearchParams(location.search).get('open');
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const desc=t=>'<p>'+t+'</p>',empty=t=>'<div class="empty">'+t+'</div>';
const n=x=>Number.isFinite(x)?x.toLocaleString('ru-RU'):'—';
const pct=(total,ok)=>total?(100*ok/total).toLocaleString('ru-RU',{maximumFractionDigits:1})+'%':'—';
const local=(t,day=false)=>t?new Date(t*1000).toLocaleString('ru-RU',{timeZone:'Asia/Yekaterinburg',hour:'2-digit',minute:'2-digit',...(day?{day:'2-digit',month:'2-digit'}:{})}):'—';
const day=d=>d?esc(d.split('-').reverse().join('.')):'';
const timeOf=g=>g?.kickoff?local(g.kickoff,true):day(g?.d)||'Время не объявлено';
const upcoming=g=>g?esc(g.o)+' · '+timeOf(g):'Расписание уточняется';
const score=t=>t.us!=null&&t.them!=null?n(t.us)+' : '+n(t.them)+(t.x?' '+esc(t.x):''):'';
const clock=t=>t.clock?' · '+Math.floor(t.clock/60)+':'+String(t.clock%60).padStart(2,'0'):'';
const phase=t=>t.fin?'Завершён':t.intermission?'Перерыв':t.period?((t.period<=3?t.period+'-й период':t.period===4?'Овертайм':'Буллиты')+clock(t)):t.wait?'Ждём табло':'В ожидании';
const header=name=>`<div class="spread heading"><div><small>${I('lock',13)} Владелец</small><h1>${name}</h1></div><div class="tools">${B('refresh',I('refresh',19),'circle','Обновить показатели')}</div></div>`;
const keys=Object.keys(colors);
let s=null,tab='home',sheet='',type='all',filter='all',busy=false,focusBack,timer,lifetime,lastResult=null,latency=0,stale=false;
function titleOf(k){return k==='nat'?'Сборная России':esc(s.teams[k]?.name||'Группы')}
const attention=t=>t.stale||t.sync==='conflict'||t.fallback;
const delayText=t=>t.stale?'Нет свежего табло':t.sync==='conflict'?'Счёт расходится':t.fallback?'Резервный источник':'';
const history=()=>s.delivery;
const unreviewed=()=>history().find(r=>r.fail&&!s.ack.includes(r.id));
const tgOk=()=>s.telegram_setup.webhook&&s.telegram_setup.commands&&s.telegram_setup.menu;
const releaseLabel=()=>({match:'После матча',busy:'Завершаются операции',checking:'Проверяем выпуск',invalid:'Ошибка проверки'})[s.version_sync]||
 (s.version===s.bot_version?'Версии совпадают':'Ожидается обновление');
function warnings(){
 const a=[];
 if(stale)a.push(['refresh','Данные устарели','Связь с сервером прервалась. Обновите показатели.']);
 if(!tgOk())a.push(['bot','Нужна проверка Telegram','Проверьте вебхук, команды и кнопку «Играть».']);
 if(s.version!==s.bot_version||s.version_sync==='invalid')a.push(['versions','Обновление бота',releaseLabel()]);
 if(!s.backup.today)a.push(['backup','Суточная копия','Сегодняшний архив ещё не подтверждён.']);
 for(const k of keys)if(attention(s.teams[k]))a.push(['sources:'+k,titleOf(k)+' · '+delayText(s.teams[k]),'Проверить источники']);
 if(s.issues.length)a.push(['log','Сигнал мониторинга',esc(s.issues[0])]);
 return a
}
function hero(){
 const warn=warnings().length>0;
 const metrics=[['server','Сервер',stale?'—':latency+' мс','health'],['bot','Бот',tgOk()?'Работает':'Проверить','bot'],['copy','Копия',local(Math.max(s.manual?.t||0,s.backup.last||0)),'backup']];
 return `<section class="hero ${warn?'fault':''}"><svg class="art" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" viewBox="0 0 202 116" fill="none">
<defs>
 <linearGradient id="glass" x1="0" x2=".95" y1=".1" y2="1"><stop stop-color="#baffea"/><stop offset=".18" stop-color="#18ebae"/><stop offset=".60" stop-color="#03956e"/><stop offset="1" stop-color="#013e43"/></linearGradient>
 <linearGradient id="glass2" x1=".2" x2=".5" y2=".97"><stop stop-color="#55ffbd"/><stop offset="1" stop-color="#068757"/></linearGradient>
 <linearGradient id="rim" x1=".2" x2=".85" y1="0" y2="1"><stop stop-color="#fff"/><stop offset=".35" stop-color="#93ffdc"/><stop offset=".6" stop-color="#00b279"/><stop offset=".95" stop-color="#cdfff6"/></linearGradient>
 <linearGradient id="side" x1=".1" x2=".92" y1=".1" y2=".84"><stop stop-color="#c1ffea"/><stop offset=".25" stop-color="#07d487"/><stop offset=".56" stop-color="#83ffda"/><stop offset=".66" stop-color="#138566"/><stop offset="1" stop-color="#043e4c"/></linearGradient>
 <radialGradient id="aura"><stop stop-color="#42ffc8" stop-opacity=".85"/><stop offset="1" stop-color="#1bffc2" stop-opacity="0"/></radialGradient>
 <pattern id="dots" width="7" height="7" patternUnits="userSpaceOnUse"><circle cx="4" cy="3" r=".7" fill="#c3ffed" opacity=".27"/></pattern>
</defs>
<path fill="url(#dots)" opacity=".8" d="M25 0h177v116H25z"/>
<ellipse cx="126" cy="51" rx="74" ry="64" fill="url(#aura)" opacity=".52"/>
<g transform="matrix(.904 -.36 .97 .47 -4 96)" stroke="#59eeca" stroke-width="1" opacity=".41">
 <rect x="4" y="-19" width="240" height="104" rx="32"/><rect x="4" y="-15" width="240" height="104" rx="32" opacity=".4"/>
 <path d="M35-19V85M96-19V85M124-19V85M152-19V85M213-19V85" stroke-width="1.5"/><circle cx="124" cy="33" r="20"/>
 <circle cx="63" cy="7" r="15"/><circle cx="63" cy="59" r="15"/><circle cx="183" cy="7" r="15"/><circle cx="183" cy="59" r="15"/>
 <path d="M35 21a12 12 0 0 1 0 24M213 21a12 12 0 0 0 0 24" fill="#6affd8" fill-opacity=".26"/>
</g>
<ellipse cx="124" cy="89" rx="55" ry="11" fill="url(#aura)"/>
<g transform="translate(82 7) rotate(9 42 39)">
 <path d="M38 2 45 3 81 14V40C81 59 64 77 46 84L38 85Z" fill="url(#side)" stroke="url(#rim)" stroke-width="1.2"/>
 <path d="M38 2Q57 11 74 13V38C74 59 58 76 38 85C17 76 2 59 2 38V13Q19 11 38 2Z" fill="url(#glass)" stroke="url(#rim)" stroke-width="2.3" stroke-linejoin="round"/>
 <path d="M38 8Q55 16 68 18V38C68 56 56 70 38 79C20 70 8 56 8 38V18Q19 17 38 8Z" fill="#02634f" stroke="#92ffdd" stroke-width="1"/>
 <path d="M38 11Q54 18 65 20V38C65 54 54 68 38 76C22 67 11 54 11 38V20Q23 19 38 11Z" fill="url(#glass2)"/>
 <path d="M38 11Q54 18 65 20V38C65 54 54 68 38 76Z" fill="#025042" opacity=".24"/>
 <path d="M11 20Q23 19 38 11Q54 18 65 20V29L15 54Q10 45 11 20Z" fill="#fff" opacity=".16"/>
 <g stroke-width="7.5" stroke-linecap="round" stroke-linejoin="round"><path d="${warn?'M38 31v14m0 12v.2':'m23 44 11 10 20-23'}" stroke="#015e48" opacity=".58"/><path d="${warn?'M38 28v14m0 12v.2':'m23 41 11 10 20-23'}" stroke="#f1fffc"/></g>
</g>
<g fill="#c2ffe5"><path d="m78 27 1.5 5.5L85 34l-5.5 1.5L78 41l-1.6-5.5L71 34l5.5-1.5zM171 59l1.5 4.5L177 65l-4.5 1.5L171 71l-1.5-4.5L165 65l4.5-1.5z"/><circle cx="164" cy="15" r="1.6"/><circle cx="64" cy="59" r="1.5"/></g></svg>${B('health',`<span class="eyebrow"><i class="dot"></i>${stale?'Связь потеряна':'Система на связи'}</span><h2>${warn?'Нужна проверка':'Всё в порядке'}</h2><small>Проверено в ${local(s.now)} · Уфа</small>`,'heroTop')}<div class="metrics">${metrics.map(([i,l,v,a])=>B(a,`<small>${I(i,15)} ${l}</small><b>${v}</b>`)).join('')}</div></section>`
}
function spark(){
 const arr=history().slice().reverse();
 if(arr.length<2)return '';
 const high=Math.max(1,...arr.map(r=>r.ok)),low=Math.min(...arr.map(r=>r.ok));
 const pts=arr.map((r,i)=>[Math.round(i*144/(arr.length-1))+3,39-Math.round((r.ok-low)*31/Math.max(1,high-low))]);
 let curve='M'+pts[0].join(' ');
 for(let i=1;i<pts.length;i++){
  const [x,y]=pts[i],[xp,yp]=pts[i-1];curve+=' C'+(xp+7)+' '+yp+' '+(x-7)+' '+y+' '+x+' '+y
 }
 return `<svg class="spark" aria-label="Принято сообщений за рассылку" viewBox="0 0 152 51" fill="none"><defs><linearGradient id="sm" x2="0" y2="1"><stop stop-color="#20cb85" stop-opacity=".38"/><stop offset="1" stop-color="#20cb85" stop-opacity="0"/></linearGradient></defs><path d="${curve}V51H3Z" fill="url(#sm)"/><path d="${curve}" stroke="#13b36f" stroke-linecap="round" stroke-width="2.45"/><circle cx="147" cy="${pts[pts.length-1][1]}" r="3.5" fill="#13b36f"/></svg>`
}
function deliveryCard(){
 const r=history()[0];
 return card(B('go:mail',`<div class="spread"><div class="titleline">${plane}<h2>Доставка в Telegram</h2></div><span class="muted">${arr}</span></div>`+
 (r?`<div class="spread trend"><div class="v"><strong class="${r.fail?'warn':''}">${pct(r.n,r.ok)}</strong><small>Принято ${n(r.ok)} из ${n(r.n)}<br>${local(r.t,true)}</small>${r.fail?'<small class="warn">Без ответа · '+n(r.fail)+'</small>':''}</div>${spark()}</div>`:empty('Пока нет записей о рассылках.')),'wide')+B('test',I('send',17)+'Проверить доставку','secondary'),'sendcard gap')
}
function teamRow(k){
 const t=s.teams[k],g=t.on?t:t.next;
 const txt=t.live?`<span class="live"><i class="dot"></i>${phase(t)}</span>`:t.fin?'Завершён · '+day(t.d):g?timeOf(g)+' · '+esc(t.league):'Нет даты следующей игры';
 return item('team:'+k,kits(k),titleOf(k)+(g?.o?' <span class="muted" style="font-weight:440">– '+esc(g.o)+'</span>':''),attention(t)?'<b class="warn">'+delayText(t)+'</b>':txt,score(t)?'<span class="score">'+score(t)+'</span>':'')
}
function home(){
 const live=keys.filter(k=>s.teams[k].live),soon=keys.filter(k=>s.teams[k].on||s.teams[k].next).sort((a,b)=>(s.teams[a].next?.kickoff||Infinity)-(s.teams[b].next?.kickoff||Infinity));
 const warn=warnings(),problem=unreviewed();
 return header('Центр управления')+hero()+(warn.length?msg(...warn[0]):'')+deliveryCard()+
 (problem?msg('batch:'+problem.id,'Нет подтверждения · '+n(problem.fail),local(problem.t,true)+' · '+esc(problem.title)):'')+
 group(live.length?'Сейчас на льду':'Матчи команд','go:games','Все матчи')+card((live.length?live:soon.slice(0,2)).map(teamRow).join('')||empty('Нет активных игр. Расписание уточняется.'))+
 (s.priority?note('Сейчас приоритет у «Салавата». Матчи фарм-клубов доступны в приложении.'):'')+
 group('Контроль')+card(item('log','activity','Журнал событий','Проверки, ошибки и действия')+item('users','user','Подписчики',n(s.users.subscribers)+' с напоминаниями')+item('versions','undo','Версии и откат','Приложение · '+esc(s.version||'—')))
}
function chips(type,v,items){return '<div class="chips">'+items.map(([a,t])=>B(type+':'+a,t,a===v?'on':'','','aria-pressed="'+(a===v)+'"')).join('')+'</div>'}
function syncLabel(t){
 if(attention(t))return delayText(t);
 if(t.sync==='agree')return 'Счёт совпадает';
 if(t.sync==='single'||t.sources?.length===1)return 'Один источник';
 return t.source?esc(t.source):t.live?'Сверка ожидается':'Нет активной сверки'
}
function games(){
 const live=keys.filter(k=>s.teams[k].live),soon=keys.filter(k=>s.teams[k].next);
 const list=type==='live'?live:type==='soon'?soon:keys;
 return header('Матчи')+chips('filterTeams',type,[['all','Все · 4'],['live','В эфире · '+live.length],['soon','Скоро · '+soon.length]])+
 card(list.map(k=>type==='soon'?item('team:'+k,kits(k),titleOf(k),upcoming(s.teams[k].next)):teamRow(k)).join('')||empty('В этой группе нет матчей.'))+
 group('Источники счёта')+card(keys.map(k=>{const t=s.teams[k];return item('sources:'+k,'antenna',titleOf(k),syncLabel(t),t.sources.length?pill('Табло · '+t.sources.length,attention(t)?'warn':''):'',attention(t)?'warn':'')}).join(''))+
 group('Чаты команд')+card(['sal','toros','tolpar'].map(k=>{const c=s.teams[k].chat;return item('room:'+k,'chat',titleOf(k),c?'Сообщений · '+n(c.total)+' · В чате · '+n(c.now):'Нет ближайшей игры',pill(!s.chats[k]?'Пауза':c?.open?'Открыт':'Закрыт',!s.chats[k]?'warn':c?.open?'':'gray'))}).join(''))+
 note('Время указано по Уфе. Отдельного чата сборной нет.')
}
function mail(){
 const data=history(),total=data.reduce((a,b)=>a+b.n,0),failed=data.reduce((a,b)=>a+b.fail,0);
 const list=data.filter(r=>filter==='all'||r.fail).map(r=>item('batch:'+r.id,r.fail?'issue':'check',esc(r.title),local(r.t,true)+' · '+titleOf(r.team)+(s.ack.includes(r.id)?' · Просмотрено':''),pill(n(r.ok)+' из '+n(r.n),r.fail?'warn':''),r.fail?'warn':'')).join('');
 return header('Рассылки')+card(`<div class="row">${plane}<h3>Последние рассылки · ${data.length}</h3></div><div class="spread gap"><div><strong class="total">${pct(total,total-failed)}</strong><div class="small">Принято Telegram</div></div>${spark()}</div><div class="stat2"><div><b class="good">${n(total-failed)}</b><small>Принято</small></div><div><b class="${failed?'warn':''}">${n(failed)}</b><small>Без подтверждения</small></div></div>${action('test','Проверить доставку','send','secondary')}`,'block')+
 note('График показывает число принятых сообщений за рассылку. Telegram не сообщает о прочтении или звуке на телефоне.')+group('История','policy','Приоритет')+
 chips('mailFilter',filter,[['all','Все · '+data.length],['failed','Без ответа · '+data.filter(r=>r.fail).length]])+card(list||empty(data.length?'Нет отправок без подтверждения.':'История пока пуста.'))
}
function system(){
 return header('Система')+card(item('health','server','Сервер',stale?'Нет связи':'Ответ за '+latency+' мс')+item('bot','bot','Telegram-бот','Проверка при запуске',pill(tgOk()?'На связи':'Проверить',tgOk()?'':'warn'))+item('log','list','Журнал событий','Действия и предупреждения',s.issues.length?pill(n(s.issues.length),'warn'):''))+
 group('Управление')+card(item('features','sys','Функции приложения','Временное отключение разделов')+item('versions','undo','Версии и откат','Текущая версия · '+esc(s.version||'—'))+item('backup','copy','Резервные копии','Суточная · '+local(s.backup.last,true),pill(s.backup.today?'Есть':'Проверить',s.backup.today?'':'warn')))+
 group('Владелец')+card(item('alias','user','Мой игровой псевдоним',esc(s.alias||'Имя Telegram'))+toggle('alerts','bell','Оповещения о сбоях','Мониторинг в личном чате с ботом',s.alerts)+item('users','user','Подписчики и прогнозы','Сводка без имён')+item('access','lock','Доступ к центру','Только через /admin')+item('close','chat','Закрыть центр','Вернуться в Telegram'))
}

function content(kind,arg){
 const back=(a,label='Назад')=>action(a,label,'left','secondary gray');
 const t=s.teams[arg],r=history().find(e=>e.id===arg),c=t?.chat;
 const active=keys.some(k=>s.teams[k].live);
 switch(kind){
 case 'health':return ['Состояние системы',
  kv('Ответ сервера',stale?'Потеряна связь':latency+' мс')+kv('Приложение',esc(s.version||'—'))+kv('Бот при запуске',esc(s.bot_version||'—'))+kv('Последний запуск',local(s.started,true))+
  kv('Чаты с открытой записью',n(keys.filter(k=>s.teams[k].chat?.open).length))+kv('Проверено',local(s.now,true)+' · Уфа')+
  (warnings().length?warnings().filter(w=>w[0]!=='refresh').map(w=>msg(...w)).join(''):msg('','Проверки пройдены','Нет активных предупреждений.','green'))+
  action('refresh','Обновить показатели','refresh')+action('log','Журнал событий','list','secondary')];
 case 'bot':return ['Telegram-бот',
  kv('Версия при запуске',esc(s.bot_version||'—'))+kv('Адрес обработчика',s.telegram_setup.webhook?'Подтверждён':'Не подтверждён')+kv('Меню команд',s.telegram_setup.commands?'Подтверждено':'Нет подтверждения')+kv('Кнопка «Играть»',s.telegram_setup.menu?'Подтверждена':'Нет подтверждения')+
  kv('Проверено',local(s.telegram_setup.checked,true))+desc('Регистрация проверяется при запуске бота. Для проверки конкретного сообщения запустите личный тест.')+action('test','Проверить доставку','send')];
 case 'test':return ['Проверить доставку',
  desc('Бот отправит одно тестовое сообщение только в ваш личный чат. Подписчики ничего не получат.')+card(item('',plane,'Звенья Салавата','Личный чат владельца',pill('1 чат')))+
  desc('Следующую проверку можно провести через 30 секунд.')+action('sendTest','Отправить себе тест','send')+action('dismiss','Отмена','','secondary gray')];
 case 'tested':return ['Личная проверка',msg('',esc(lastResult.message),lastResult.accepted?'Проверьте уведомление на своём устройстве.':'Ответ не получен. Не повторяйте тест, пока не проверите чат.',lastResult.accepted?'green':'warn')+action('close','Вернуться в Telegram','chat')+action('dismiss','Готово','','secondary')];
 case 'users':{
  const u=s.users;
  return ['Подписчики и прогнозы',kv('Открыли бота',n(u.opened))+kv('Напоминания',n(u.subscribers))+kv('Ко вчерашнему дню',(u.delta>0?'+':'')+n(u.delta))+kv('«Матч онлайн»',n(u.online))+kv('Группы',n(u.groups))+kv('Лиги',n(u.leagues))+kv('Делали прогнозы',n(u.players))+
  (u.forecasts.length?group('Прогнозы по матчам')+u.forecasts.slice().reverse().map(g=>kv(day(g.d),n(g.count))).join(''):'')+action('dismiss','Закрыть','','secondary')]}
 case 'team':return [titleOf(arg),
  `<div class="row gap">${kits(arg)}<div class="grow v"><h2>${titleOf(arg)+(t.o?' – '+esc(t.o):'')}</h2><small>${esc(t.league)} · ${t.on?phase(t):'Нет трансляции'}</small></div><h2>${score(t)}</h2></div>`+
  (t.on?kv('Дата матча',timeOf(t))+kv('Обновлено',local(t.ts,true)):'')+
  kv('Рассылки',t.muted?'Только в приложении':'По личным настройкам')+
  (t.muted?desc('Сейчас играет «Салават». Бот пропускает события фарм-клубов без отправки после сирены.'):'')+
  card(item('sources:'+arg,'antenna','Источники и сверка',syncLabel(t))+(arg==='nat'?'':item('room:'+arg,'chat','Чат команды',!s.chats[arg]?'Запись приостановлена':c?.open?'Открыт':'Закрыт'))+item('policy','bell','Правила уведомлений'),'gap')+
  group('Ближайшие матчи')+(t.sched.map(g=>kv(esc(g.o),timeOf(g))).join('')||desc('Дат пока нет.'))+back('go:games','Все матчи')];
 case 'sources':return ['Сверка · '+titleOf(arg),
  desc(t.on?esc(t.o||t.name)+' · '+phase(t)+' · '+(score(t)||'Нет счёта'):'Сверка включается во время трансляции.')+
  (t.source?kv('Источник',esc(t.source)):'')+(t.ts?kv('Обновлено',local(t.ts,true)):'')+
  card(t.sources.map(v=>item('','globe',esc(v.name),v.final?'Итог':v.break?'Перерыв':v.period?phase(v):'Табло',pill(esc(v.score),t.sync==='conflict'?'warn':''))).join('')||empty('Нет проверенных табло для этого матча.'))+
  (t.on?msg('',syncLabel(t),t.score_only?'Доступен только счёт. Подробности могут запаздывать.':'Показаны только источники, от которых получены данные.',attention(t)?'warn':'green'):'')+
  (t.on&&!t.fin?action('retry:'+arg,'Запросить сверку','refresh'):'')+back('team:'+arg,'К матчу')];
 case 'room':return ['Чат · '+titleOf(arg),kv('Команда соперника',esc(c?.o||'—'))+kv('Матч',timeOf(c))+
  kv('Чат',!s.chats[arg]?'Только чтение':c?.open?'Открыт':'Закрыт')+kv('Сообщений',n(c?.total))+kv('Посетителей за минуту',n(c?.now))+
  desc('Тексты сообщений и имена участников в центре скрыты. Ограничение записи действует на все матчи этой команды до ручного включения.')+
  action('roomAsk:'+arg,s.chats[arg]?'Приостановить запись':'Разрешить запись','chat',s.chats[arg]?'secondary bad':'primary')+back('team:'+arg,'К матчу')];
 case 'roomAsk':return [s.chats[arg]?'Остановить запись?':'Разрешить запись?',
  desc('Команда «'+titleOf(arg)+'». '+(s.chats[arg]?'Сохраним историю и остановим новые сообщения, реакции и голоса.':'В часы работы чата участники смогут писать.')+' Остальные команды сохранят свои настройки.')+
  action('roomDo:'+arg,'Подтвердить','check',s.chats[arg]?'primary bad':'primary')+back('room:'+arg,'Отмена')];
 case 'policy':return ['Приоритет «Салавата»',desc(s.priority?'Сейчас «Салават» имеет приоритет.':'Сейчас все команды работают по настройкам подписчиков.')+
  card(keys.map(k=>item('',kits(k),titleOf(k),s.teams[k].muted?'События доступны в приложении':'По личным подпискам',pill(s.teams[k].muted?'Пауза':'Telegram',s.teams[k].muted?'gray':''))).join(''))+
  desc('Когда игры пересекаются, Telegram пропускает события «Тороса» и «Толпара». После сирены приходят только новые события. Для сборной действуют отдельные настройки.')+action('dismiss','Понятно')];
 case 'batch':
  if(!r)return ['Отчёт',desc('Обновите список рассылок.')+back('go:mail')];
  return ['Отчёт о рассылке',desc(titleOf(r.team)+' · '+local(r.t,true)+' · '+esc(r.title))+kv('Отправок',n(r.n))+kv('Принято Telegram',n(r.ok))+kv('Без подтверждения',n(r.fail))+
  (r.fail?r.errors.map(v=>kv(esc(v.reason),n(v.count))).join('')+msg('','Нет подтверждения','При обрыве связи Telegram мог принять сообщение. Автоматического повтора из центра нет.')+
  (s.ack.includes(arg)?desc('Отчёт просмотрен. Статистика сохранена.'):action('ack:'+arg,'Отметить как просмотренное','check')):msg('','Telegram подтвердил приём','Бот не отслеживает прочтение.','green'))+
  action('test','Проверить свой чат','send','secondary')+back('go:mail','Все рассылки')];
 case 'log':{
  const ev=[...s.audit,...history().map(x=>({t:x.t,title:esc(x.title)+' · '+n(x.ok)+' из '+n(x.n),warn:x.fail,a:'batch:'+x.id})),
   {t:s.started,title:'Бот запущен'},{t:s.backup.last,title:'Проверена суточная копия'}].filter(e=>e.t).sort((a,b)=>b.t-a.t);
  return ['Журнал событий',desc('Время Уфы · последние проверки и действия')+s.issues.map(x=>msg('',esc(x),'Сигнал мониторинга')).join('')+
   (s.last_alert?kv('Последний сигнал',local(s.last_alert,true)):'')+card(ev.map(e=>item(e.a||'',e.warn?'issue':'clock',esc(e.title),local(e.t,true),'',e.warn?'warn':'')).join('')||empty('Журнал пока пуст.'))+action('dismiss','Закрыть','','secondary')]}
 case 'alias':return ['Мой игровой псевдоним',desc('Имя в рейтинге и новых итогах. Очки и место сохранятся. В профиле Telegram ничего не изменится.')+
  '<label>Псевдоним<input id="rankingAlias" autocomplete="off" maxlength="24" placeholder="Например, Север" value="'+esc(s.alias||'')+'"></label>'+
  desc('До 24 символов. Русские и латинские буквы, цифры, пробел, дефис и подчёркивание.')+
  action('saveAlias','Сохранить','check')+(s.alias?action('resetAlias','Вернуть имя Telegram','','secondary'):'')];
 case 'access':return ['Доступ владельца',desc('Только назначенный владелец бота может открыть центр. Telegram подтверждает личность при каждом запросе. Доступ Pro не даёт прав управления.')+kv('Вход действует до',local(s.expires)+' · Уфа')+desc('Для повторного входа отправьте /admin в личном чате с ботом.')+action('close','Закрыть центр','lock')];
 case 'features':return ['Функции приложения',desc('Остановите отдельную функцию, не прерывая матчи и работу бота.')+
  card(Object.entries(featureNames).map(([k,[ico,t,h]])=>toggle('featureAsk:'+k,ico,t,h,s.features[k])).join(''))+desc('Изменения затронут всех пользователей. История и сохранённые данные останутся.')+action('dismiss','Готово')];
 case 'featureAsk':return [s.features[arg]?'Отключить функцию?':'Включить функцию?',
  desc('«'+featureNames[arg][1]+'» '+(s.features[arg]?'станет недоступна':'снова станет доступна')+' для всех пользователей. '+(arg==='board'?'На уже открытых устройствах настройка применится после перезапуска приложения.':arg==='recap'?'Изменится только отправка утреннего разбора ботом.':'Уже принятые прогнозы сохранятся.'))+
  action('featureDo:'+arg,s.features[arg]?'Отключить':'Включить','',s.features[arg]?'primary bad':'primary')+back('features','Отмена')];
 case 'alerts':return [s.alerts?'Отключить сигналы?':'Включить сигналы?',
  desc('Оповещения мониторинга о сбоях матчей, копий и рассылок '+(s.alerts?'перестанут приходить':'будут приходить')+' в ваш личный чат. Другие уведомления сохранят свои настройки.')+
  action('alertsDo','Подтвердить','bell')+action('dismiss','Отмена','','secondary gray')];
 case 'backup':return ['Резервные копии',kv('Суточная копия',local(s.backup.last,true))+kv('Архив за сегодня',s.backup.today?'Есть':'Не подтверждён')+kv('Суточных архивов',n(s.backup.count)+' из '+n(s.backup.limit))+
  (s.manual?kv('Ручная копия',local(s.manual.t,true))+kv('Проверено файлов',n(s.manual.files))+kv('Размер архива',n(Math.ceil(s.manual.size/1024))+' КБ'):'')+
  desc('В архив входят данные сервера, включая подписки и историю отправок. Исходный код хранится в GitHub, личные схемы — на устройстве.')+
  desc('Храним три последние ручные копии отдельно от суточных. При создании проверяем ZIP и JSON. Это проверка целостности файлов.')+
  action('makeCopy','Создать копию данных','copy')+action('versions','Версии приложения','undo','secondary')];
 case 'versions':return ['Версии и откат',kv('Приложение',esc(s.version||'—'))+kv('Бот при запуске',esc(s.bot_version||'—'))+kv('Синхронизация',releaseLabel())+kv('Копия данных',local(Math.max(s.manual?.t||0,s.backup.last||0),true))+
  (s.rollback?desc('Предыдущая версия '+esc(s.rollback.base)+' сохранена в GitHub. Центр подготовит копию данных и откроет сравнение версий.')+action('rollback','Подготовить откат','undo','secondary bad'):desc('Для этой версии проверьте историю изменений в GitHub.'))+
  action('backup','Проверить копии','copy','secondary')];
 case 'rollback':return ['Подготовка отката',kv('Сейчас',esc(s.version))+kv('Возврат к коду',esc(s.rollback?.base))+
  (active?msg('','Идёт матч','Дождитесь финальной сирены перед публикацией.'):'')+
  desc('Будет проверена закрытая копия данных. В GitHub откроется отдельная ветка отмены выпуска. Проверьте изменения перед слиянием. Само создание копии код не меняет.')+
  desc('После выпуска отката центр исчезнет. У подписчиков снова будут настройки предыдущей версии.')+
  action('prepare','Проверить копию данных','shield')+back('versions','Отмена')];
 case 'ready':return ['Копия проверена',kv('Данные на сервере',local(s.manual?.t,true))+desc('Дальше создайте запрос на слияние в GitHub. Дождитесь автоматических проверок. Ветка отменяет выпуск центра и повышает номер версии. Подписки и история не откатываются.')+
  action('github','Открыть сравнение в GitHub','arrow')+back('versions','К версиям')];
 default:return ['Обновить данные',action('refresh','Обновить','refresh')]
 }
}
function theme(){
 const dark=tg?.colorScheme==='dark';
 document.documentElement.classList.toggle('dark',dark);
 try{tg?.setHeaderColor(dark?'#0b1c19':'#f1f6f4');tg?.setBackgroundColor(dark?'#0b1c19':'#f1f6f4')}catch{}
}
function backMode(){
 try{(sheet||tab!=='home')?tg.BackButton.show():tg.BackButton.hide()}catch{}
}
function hide(){
 sheet='';panel.replaceChildren();veil.hidden=true;view.inert=tabs.inert=false;
 if(focusBack?.isConnected)focusBack.focus({preventScroll:true});backMode()
}
function show(k){
 if(!sheet)focusBack=document.activeElement;
 const [name,body]=content(...k.split(':'));sheet=k;
 panel.innerHTML=`<div class="top"><div class="spread"><h2 id="modalName">${name}</h2>${B('dismiss',I('x',19),'circle gray','Закрыть окно')}</div></div>${body}`;
 view.inert=tabs.inert=true;veil.hidden=false;panel.scrollTop=0;panel.focus({preventScroll:true});backMode()
}
function render(keep=false){
 const pos=keep?view.scrollTop:0;
 tabs.hidden=false;
 tabs.innerHTML=navs.map(([k,ico,v])=>B('go:'+k,`<span>${I(ico,21)}</span>${v}${k==='mail'&&unreviewed()||k==='games'&&keys.some(x=>attention(s.teams[x]))?'<i class="dot"></i>':''}`,tab===k?'on':'','',tab===k?'aria-current="page"':'')).join('');
 view.innerHTML='<div class="page">'+(stale&&tab!=='home'?msg('refresh','Нет связи','Обновить показатели'):'')+({home,games,mail,system}[tab]())+'</div>';
 view.scrollTop=pos;backMode()
}
function notify(text,bad=false){
 clearTimeout(timer);
 banner.innerHTML=B('clear',`<div class="row">${box(bad?'issue':'check',bad?'warn':'')}<b class="grow">${esc(text)}</b>${I('x',14)}</div>`,'banner');
 timer=setTimeout(()=>banner.replaceChildren(),5000)
}
function closed(lost=false){
 s=null;lastResult=null;clearTimeout(lifetime);hide();banner.replaceChildren();tabs.hidden=true;tabs.replaceChildren();
 view.innerHTML=`<div class="locked"><div class="circle">${I('lock',32)}</div><h1>${lost?'Нет связи':'Доступ закрыт'}</h1><p>${lost?'Проверьте подключение и повторите запрос.':'Откройте свежую кнопку из команды /admin в личном чате владельца. Подписка Pro не даёт прав управления.'}</p>${lost?B('refresh','Повторить запрос','primary'):''}${tg?.initData?B('close','Закрыть','secondary'):''}</div>`
}
async function request(payload){
 const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),payload?28000:13000);
 const headers={'X-Tg-Init':tg.initData,'X-Owner-Open':openKey};
 const options={cache:'no-store',credentials:'omit',redirect:'error',headers,signal:controller.signal};
 if(payload){options.method='POST';headers['Content-Type']='application/json';options.body=JSON.stringify({...payload,nonce:s.nonce,revision:s.revision})}
 try{
  const res=await fetch('/api/owner/'+(payload?'action':'state'),options);
  const data=await res.json().catch(()=>({}));
  if(!res.ok)throw Object.assign(new Error(data.error||'Сервис временно недоступен.'),{status:res.status});
  if(!payload&&(!data.nonce||!data.teams||!Array.isArray(data.delivery)))throw Error();
  return data
 }finally{clearTimeout(timeout)}
}
async function update(payload=null,after='',silent=false){
 if(busy)return;
 if(!tg?.initData||!openKey){closed();return}
 busy=true;screen.setAttribute('aria-busy','true');
 if(!silent)view.querySelector('.tools .circle')?.classList.add('spin');
 let result=null,failed=null;
 const oldSheet=sheet;
 try{
  if(payload){
   try{result=await request(payload)}catch(err){
    if(err.status===401||err.status===403)throw err;
    failed=err.status?err.message:'Нет ответа. Проверьте состояние, прежде чем повторять действие.'
   }
  }
  const start=performance.now(),next=await request(null);
  latency=Math.max(1,Math.round(performance.now()-start));
  if(!s&&payload)return;
  s=next;stale=false;
  clearTimeout(lifetime);lifetime=setTimeout(()=>closed(),Math.max(1,s.expires-s.now)*1000);
  hide();render(true);
  if(failed){notify(failed,true);return}
  if(payload){
   lastResult=result;
   if(after)show(after);
   if(after!=='tested')notify(result.message);
   if(payload.op==='retry')setTimeout(()=>{if(s&&!sheet&&!document.hidden)update(null,'',true)},6000)
  }else if(!silent&&after==='refresh'){
   if(oldSheet==='health')show('health');notify('Данные обновлены · '+local(s.now))
  }
 }catch(err){
  if(err.status===401||err.status===403)closed();
  else if(!s)closed(true);
  else{
   stale=true;hide();render(true);
   notify(payload?'Проверьте состояние перед повтором. Ответ мог задержаться.':'Сервер не ответил. Показаны последние данные.',true)
  }
 }finally{busy=false;screen.setAttribute('aria-busy','false');view.querySelector('.tools .circle')?.classList.remove('spin')}
}
function run(a){
 const [k,v]=a.split(':');
 if(k==='clear'){banner.replaceChildren();return}
 if(k==='close'){closed();try{tg?.close()}catch{}return}
 if(busy)return;
 banner.replaceChildren();
 if(k==='refresh'){update(null,'refresh');return}
 if(!s)return;
 if(k==='dismiss'){hide();return}
 if(k==='go'){hide();type=filter='all';tab=v;render();return}
 if(k==='filterTeams'){type=v;render(true);return}
 if(k==='mailFilter'){filter=v;render(true);return}
 if(k==='github'){
  const target=s.rollback,version=/^1\.115\.(\d+)$/.exec(s.version);
  // При пропущенном выпуске возвращаемся к последней рабочей версии.
  const base=/^1\.115\.([1-9]\d*)$/.exec(target?.base||'');
  const previous=base?Number(base[1]):0;
  if(version&&previous>0&&previous<Number(version[1])&&target?.version===s.version&&target.base==='1.115.'+previous&&
     target.url==='https://github.com/gri1157/zvenya-salavat/compare/main...rollback/'+s.version+'-to-'+previous+'?expand=1'){
   try{tg.openLink(s.rollback.url)}catch{window.open(s.rollback.url,'_blank','noopener,noreferrer')}
  }return
 }
 const send=(op,params={},after='')=>stale?notify('Сначала обновите показатели.',true):update({op,...params},after);
 switch(k){
 case 'saveAlias':{
  const key=document.getElementById('rankingAlias').value.trim();
  if(!/^[А-Яа-яЁёA-Za-z0-9][А-Яа-яЁёA-Za-z0-9 _-]{0,23}$/.test(key))return notify('Начните с буквы или цифры и проверьте символы',true);
  send('alias',{key},'alias');break}
 case 'resetAlias':send('alias',{key:''},'alias');break;
 case 'featureDo':send('feature',{key:v,enabled:!s.features[v]},'features');break;
 case 'roomDo':send('chat',{key:v,enabled:!s.chats[v]},'room:'+v);break;
 case 'alertsDo':send('alerts',{enabled:!s.alerts});break;
 case 'sendTest':send('test',{},'tested');break;
 case 'prepare':send('prepare',{},'ready');break;
 case 'makeCopy':send('backup',{},'backup');break;
 case 'retry':send('retry',{key:v});break;
 case 'ack':send('ack',{key:v},'batch:'+v);break;
 default:show(a)
 }
}
function back(){run(sheet?'dismiss':tab==='home'?'close':'go:home')}
document.addEventListener('click',e=>{const b=e.target.closest('[data-act]');if(b)run(b.dataset.act)});
document.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();back()}});
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&s&&!busy&&sheet!=='alias')update(null,'',true)});
window.addEventListener('pagehide',()=>closed());
theme();
try{tg.ready();tg.expand();tg.BackButton.onClick(back);tg.onEvent('themeChanged',theme)}catch{}
update().then(()=>{if(s&&new URLSearchParams(location.search).get('panel')==='alias')show('alias')});
setInterval(()=>{if(s&&!busy&&!sheet&&!document.hidden)update(null,'',true)},30000)
})();
