// Протоколы сайта КХЛ на GitHub (без браузера владельца): открывает khl.ru в Playwright, выполняет khl-browser.js
// и собирает протоколы матчей, которые уже есть в GAMES, но ещё нет в KP. Без ИИ.
// Запуск: node .github/khl/khl_protocols.js index.html khl.json  → потом python3 .github/khl/kp_update.py index.html khl.json
const fs = require('fs');
const path = require('path');
const SKIP = ['2026-09-20']; // протокол на сайте пустой
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36';

function keysOf(html, name) {
  const i = html.indexOf(`const ${name}=`);
  if (i < 0) throw new Error('нет ' + name);
  const m = html.slice(i).match(/"(\d{4}-\d{2}-\d{2})":/g) || [];
  return m;
}
// Протокол внесён, но неполный: сайт КХЛ сразу после матча отдаёт скорость и время на льду частично (29.11: 20 км вместо 65–75,
// 119 смен вместо 330–400). Такие матчи за последние 5 дней собираем заново, пока данные не дополнятся.
// У всех 29 полных протоколов сезона: от 45 км и от 313 смен (обычно 65–75 км и 330–400). Недособранный 29.11: 19,6 км / 119 смен, потом 47,5 км / 261 смена.
const MIN_KM = 40, MIN_SHIFTS = 300, RECHECK_DAYS = 5;
function thin(html, today) {
  const ki = html.indexOf('const KP='), ke = html.indexOf('\n', ki);
  let KP; try { KP = JSON.parse(html.slice(ki + 9, ke).replace(/;\s*$/, '')) } catch (e) { return [] }
  // Даже при достаточной сумме смен в AH могут оставаться явные пропуски времени.
  const missingTimes = new Set();
  const games = html.match(/^const GAMES=(\[.*\]);$/m);
  if (games) for (const g of JSON.parse(games[1])) {
    if (g.dr?.length < KP[g.d]?.length) missingTimes.add(g.d);
  }
  const ah = html.match(/^const AH=(\[.*\]);$/m);
  if (ah) for (const [d,,,,rows] of JSON.parse(ah[1])) {
    if (rows?.some(r => r[1] === null)) missingTimes.add(d);
  }
  const t = today ? new Date(today) : new Date();
  return Object.keys(KP).filter(d => {
    if ((t - new Date(d)) / 864e5 > RECHECK_DAYS) return false;
    const rows = KP[d] || [];
    const km = rows.reduce((a, r) => a + (+r[10] || 0), 0), sh = rows.reduce((a, r) => a + (+r[7] || 0), 0);
    return missingTimes.has(d) || (rows.length > 0 && (km < MIN_KM || sh < MIN_SHIFTS));
  });
}
function todo(html, today) {
  const gi = html.indexOf('const GAMES='), ge = html.indexOf('\n', gi);
  const games = [...html.slice(gi, ge).matchAll(/\{"d":"(\d{4}-\d{2}-\d{2})"/g)].map(m => m[1]);
  const ki = html.indexOf('const KP='), ke = html.indexOf('\n', ki);
  const have = new Set([...html.slice(ki, ke).matchAll(/"(\d{4}-\d{2}-\d{2})":\[\[/g)].map(m => m[1]));
  const miss = games.filter(d => !have.has(d) && !SKIP.includes(d));
  return miss.concat(thin(html, today).filter(d => games.includes(d) && !miss.includes(d)));
}

async function main() {
  const file = process.argv[2] || 'index.html', out = process.argv[3] || 'khl.json';
  const html = fs.readFileSync(file, 'utf8');
  const need = todo(html);
  if (!need.length) { console.log('все протоколы на месте'); fs.writeFileSync(out, ''); return }
  console.log('нет протоколов за:', need.join(', '));
  const { chromium } = require('playwright');
  const b = await chromium.launch();
  const p = await b.newPage({ locale: 'ru-RU', userAgent: UA, viewport: { width: 1400, height: 900 } });
  await p.goto('https://www.khl.ru/', { waitUntil: 'domcontentloaded', timeout: 90000 });
  await p.waitForTimeout(3000);
  await p.addScriptTag({ content: fs.readFileSync(path.join(__dirname, 'khl-browser.js'), 'utf8') });
  // номер матча — из кэша матчей лиги (его утром обновляет «Статистика клубов КХЛ»), иначе из календаря khl.ru
  let cache = {};
  try { cache = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'data', 'league-games.json'), 'utf8')).g } catch (e) { }
  let gs = null;
  const ids = [];
  for (const d of need) {
    let id = (Object.values(cache).find(g => g.d === d && (g.h === 'Салават Юлаев' || g.a === 'Салават Юлаев')) || {}).id;
    if (!id) {
      if (!gs) { gs = await p.evaluate(() => zvKHLGames()); console.log('календарь khl.ru:', JSON.stringify(gs.slice(-3))) }
      const dm = d.slice(8, 10) + '.' + d.slice(5, 7);
      id = (gs.find(x => x.played && x.date === dm) || {}).id;
    }
    if (id) ids.push(String(id)); else console.log(`${d}: номер матча на khl.ru не найден`);
  }
  if (!ids.length) { await b.close(); fs.writeFileSync(out, ''); return }
  p.on('console', m => { if (m.type() === 'log') console.log(m.text()) });
  const res = await p.evaluate(ids => zvKHL(ids, true), ids);
  await b.close();
  const j = JSON.parse(res);
  if (!j.C.length) { console.log('ни один протокол не собран'); process.exit(1) }
  fs.writeFileSync(out, res);
  console.log(`собрано протоколов: ${j.C.length} из ${ids.length}`);
}
module.exports = { todo, thin };
if (require.main === module) main().catch(e => { console.error(e); process.exit(1) });
