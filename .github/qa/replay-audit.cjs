// Только общедоступный протокол. Не запрашиваем Telegram, не запускаем сборщики и отправки.
'use strict';
const {readFileSync,appendFileSync}=require('node:fs');
const {dates}=require('./postgame-audit.cjs');
const club='Салават Юлаев';
function report(s){
  console.log(s);
  if(process.env.GITHUB_STEP_SUMMARY)appendFileSync(process.env.GITHUB_STEP_SUMMARY,s+'\n\n');
}
async function protocol(page,game){
  if(!Number.isSafeInteger(game.id)||game.id<1)throw Error('game');
  const {pageTables}=require('../data/league_games.js');
  const r=await page.goto('https://www.khl.ru/game/1436/'+game.id+'/protocol/',{waitUntil:'networkidle',timeout:50000});
  if(!r.ok())throw Error('HTTP '+r.status());
  await page.waitForSelector('table',{state:'attached',timeout:20000});
  const table=(await page.evaluate(pageTables)).tables.find(t=>t.cap==='Заброшенные шайбы');
  if(!table)throw Error('table');
  return table.rows;
}
function gameRows(rows){
  return rows.filter(r=>/^[1-4]$/.test(r[1])&&/^\d{1,2}:[0-5]\d$/.test(r[2])&&/^\d+:\d+$/.test(r[3]));
}
function recap(game,rows){
  const goals=gameRows(rows);
  if(!goals.length||goals.length!==game.gl?.length)throw Error('count');
  let h=0,a=0;
  return goals.map((r,i)=>{
    const [sec,away]=game.gl[i], [m,s]=r[2].split(':').map(Number);
    if(away)a++;else h++;
    if(m*60+s!==sec||r[3]!==h+':'+a)throw Error('time');
    const numbers=r.slice(5).map(c=>(c.match(/\d+/g)||[]).map(Number).join(',')).filter(Boolean);
    return game.d+' · '+r[3]+' · '+r[2]+' · номера по протоколу '+numbers.join(' / ');
  });
}
async function main(){
  const html=readFileSync('index.html','utf8'),league=JSON.parse(readFileSync('.github/data/league-games.json'));
  const targets=dates(html,league,Date.now());
  if(!targets.length)return report('В этом окне нет игр для проверки повторов.');
  const b=await require('playwright').chromium.launch();
  try{
    const page=await b.newPage({locale:'ru-RU',userAgent:'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36',serviceWorkers:'block',viewport:{width:1400,height:900}});
    // Та же последовательность, что при сборе календаря и протоколов КХЛ.
    await page.goto('https://www.khl.ru/calendar/1436/00/',{waitUntil:'networkidle',timeout:60000}).catch(()=>{});
    for(const day of targets){
      const games=Object.values(league.g).filter(g=>g.d===day&&(g.h===club||g.a===club));
      if(games.length!==1||!games[0].gl?.length){report(day+' · ждём протокол игровых голов.');continue}
      const game=games[0];
      try{
        for(const line of recap(game,await protocol(page,game)))report(line);
      }catch(e){
        const cause=/^(HTTP \d{3}|table|count|time|game)$/.test(e.message)?e.message:e.name;
        report('::warning::'+day+' · сверка номеров на льду с таблицей КХЛ не подтверждена ('+cause+').');
      }
    }
  }finally{await b.close()}
}
module.exports={gameRows,recap};
if(require.main===module)main().catch(()=>{console.error('::error::Проверка повторов не завершена');process.exitCode=1});
