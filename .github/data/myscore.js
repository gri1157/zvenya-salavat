// MyScore (myscore.ru, сейчас открывается как Flashscore): после матчей «Салавата» читает открытые страницы матча так,
// как их видит посетитель, — статистику всех игроков, голы с передачами, удаления, судей, арену и зрителей —
// и складывает в .github/data/myscore.json. Нужно для сверки с khl.ru и как запасной источник. Без ИИ.
// Запуск: node .github/data/myscore.js [index.html] [сколько новых матчей за раз, по умолчанию 6]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const BASE = 'https://www.myscore.ru', TEAM = '/team/salavat-ufa/n7KcqQqF/results/';
const FILE = path.join(__dirname, 'myscore.json');

function gamesOf(html) {
  const i = html.indexOf('const GAMES='), e = html.indexOf('\n', i);
  return [...html.slice(i, e).matchAll(/\{"d":"(\d{4}-\d{2}-\d{2})","o":"([^"]+)","h":(\d)/g)].map(m => ({ d: m[1], o: m[2], h: +m[3] }));
}
const ymd = (dm) => { const [d, m] = dm.split('.').map(Number); const y = m >= 8 ? 2026 : 2027; return `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}` };

async function readMatch(p, id) {
  const go = async tab => { await p.goto(`${BASE}/match/${id}/${tab}`, { waitUntil: 'domcontentloaded', timeout: 60000 }); await p.waitForTimeout(5000) };
  await go('#/match-summary/match-summary');
  const sum = await p.evaluate(() => {
    const T = e => (e ? e.innerText : '').replace(/\s+/g, ' ').trim();
    const head = [...document.querySelectorAll('[class*="duelParticipant__home"] [class*="participant__participantName"], [class*="duelParticipant__away"] [class*="participant__participantName"]')].map(T).filter(Boolean);
    const sc = [...document.querySelectorAll('.detailScore__wrapper span')].map(T).filter(x => /^\d+$/.test(x)).map(Number);
    const status = T(document.querySelector('.detailScore__status'));
    const inc = []; let per = 0;
    document.querySelectorAll('.smv__verticalSections > *').forEach(el => {
      if (/headerSection/.test(el.className)) { per++; return }
      el.querySelectorAll('.smv__participantRow').forEach(r => {
        const side = /homeParticipant/.test(r.className) ? 'h' : 'a';
        const score = T(r.querySelector('[class*="incidentHomeScore"],[class*="incidentAwayScore"]'));
        inc.push({ per, side, t: T(r.querySelector('.smv__timeBox')), p: T(r.querySelector('.smv__playerName')), sub: T(r.querySelector('.smv__subIncident')).replace(/[()]/g, ''),
          a: [...r.querySelectorAll('.smv__assist a')].map(T), score })
      })
    });
    const body = document.body.innerText;
    const after = (lab) => { const i = body.indexOf(lab); if (i < 0) return null; return body.slice(i + lab.length, i + lab.length + 120).split('\n').map(s => s.trim()).filter(Boolean)[0] || null };
    const st = {}; const lines = body.split('\n').map(s => s.trim());
    ['Ударов в створ', 'Блок-но ударов', 'Удаления'].forEach(k => { const i = lines.indexOf(k); if (i > 0 && /^\d+$/.test(lines[i - 1]) && /^\d+$/.test(lines[i + 1] || '')) st[k] = [+lines[i - 1], +lines[i + 1]] });
    const i = lines.indexOf('СУДЬЯ:'), j = lines.indexOf('СТАДИОН:', i);
    const refs = i < 0 ? [] : lines.slice(i + 1, j > i ? j : i + 8).filter(x => x && x !== '-' && !/^\(.*\)$/.test(x));
    return { head, sc, status, inc, ref: refs.join(', ') || null, arena: after('СТАДИОН:'), att: after('ПОСЕЩАЕМОСТЬ:'), st }
  });
  await go('#/match-summary/player-statistics/0');
  try { await p.getByText(/Показать статистику игроков/i).first().click({ timeout: 6000 }); await p.waitForTimeout(3000) } catch (e) {}
  const tables = await p.evaluate(() => [...document.querySelectorAll('.playerStatsTable')].map(t => ({
    head: [...t.querySelectorAll('.ui-table__headerCell')].map(c => c.innerText.trim()),
    rows: [...t.querySelectorAll('.ui-table__row')].map(r => [...r.querySelectorAll('.playerStatsTable__cell')].map(c => c.innerText.trim()))
  })));
  return { id, ...sum, tables };
}

(async () => {
  const src = process.argv[2] || 'index.html', max = +(process.argv[3] || 6);
  // --date ГГГГ-ММ-ДД --out файл: один матч из календаря CAL, которого ещё нет в GAMES (запас для «Сборщика матча»)
  const oi = process.argv.indexOf('--date'), one = oi > 0 ? process.argv[oi + 1] : null, out1 = process.argv.includes('--out') ? process.argv[process.argv.indexOf('--out') + 1] : null;
  const html = fs.readFileSync(src, 'utf8');
  let games = gamesOf(html);
  if (one) { const ci = html.indexOf('const CAL='), ce = html.indexOf('\n', ci); const c = JSON.parse(html.slice(ci + 10, ce).replace(/;\s*$/, '')).find(x => x[0] === one);
    if (!c) { console.log(one + ': нет в календаре'); process.exit(2) } games = [{ d: one, o: c[2], h: c[3] }] }
  const db = one ? {} : fs.existsSync(FILE) ? JSON.parse(fs.readFileSync(FILE, 'utf8')) : {};
  const b = await chromium.launch();
  const p = await (await b.newContext({ locale: 'ru-RU', timezoneId: 'Europe/Moscow' })).newPage();
  let list = [];
  try {
    await p.goto(BASE + TEAM, { waitUntil: 'domcontentloaded', timeout: 60000 }); await p.waitForTimeout(6000);
    // ранние матчи сезона прячутся за «Показать больше матчей»: нажимаем, пока не дойдём до первого матча приложения
    for (let k = 0; k < 4; k++) {
      const dms = await p.$$eval('[id^="g_4_"]', es => es.map(e => ((e.querySelector('[class*="dateContent"]') || {}).innerText || '').trim().slice(0, 5)));
      const have = new Set(dms.filter(x => /^\d\d\.\d\d$/.test(x)).map(ymd));
      if (!games.some(g => !db[g.d] && !have.has(g.d))) break;
      try { await p.getByText(/Показать больше матчей/i).first().click({ timeout: 5000 }); await p.waitForTimeout(4000) } catch (e) { break }
    }
    list = await p.$$eval('[id^="g_4_"]', es => es.map(e => ({ id: e.id.slice(4), dm: ((e.querySelector('[class*="event__time"],[class*="dateContent"]') || {}).innerText || '').trim().slice(0, 6),
      home: ((e.querySelector('[class*="event__homeParticipant"]') || {}).innerText || '').trim(), away: ((e.querySelector('[class*="event__awayParticipant"]') || {}).innerText || '').trim() })));
  } catch (e) { console.log('MyScore не открылся:', String(e).slice(0, 200)); await b.close(); if (one) process.exit(3); return }
  // список идёт от новых к старым и после «Показать больше» захватывает прошлые сезоны с теми же датами: берём первое совпадение,
  // и только если соперник тот же, что в приложении
  const opp4 = s => s.toLowerCase().replace(/ё/g, 'е').replace(/[^а-яa-z]/g, '').slice(0, 4);
  const byDate = {}; list.forEach(x => { if (!/^\d\d\.\d\d\./.test(x.dm)) return; const d = ymd(x.dm.slice(0, 5)), g = games.find(z => z.d === d);
    if (!g || byDate[d]) return; const other = x.home === 'Салават Юлаев' ? x.away : x.away === 'Салават Юлаев' ? x.home : null;
    if (other && opp4(other) === opp4(g.o)) byDate[d] = x });
  const todo = games.filter(g => !db[g.d] && byDate[g.d]).slice(-max);
  console.log(`матчей на странице: ${list.length}, в приложении: ${games.length}, уже собрано: ${Object.keys(db).length}, сейчас: ${todo.map(g => g.d).join(', ') || 'ничего'}`);
  for (const g of todo) {
    try { const m = await readMatch(p, byDate[g.d].id); m.home = byDate[g.d].home; m.away = byDate[g.d].away;
      if (!m.tables.length || !m.sc.length) { console.log(g.d + ': страница без данных, попробую в следующий раз'); continue }
      db[g.d] = m; console.log(`${g.d}: ${m.home} ${m.sc.join(':')} ${m.away}, событий ${m.inc.length}, таблиц игроков ${m.tables.length} (${m.tables.map(t => t.rows.length).join('+')})`)
    } catch (e) { console.log(g.d + ': ошибка ' + String(e).slice(0, 160)) }
  }
  await b.close();
  if (one) { if (!db[one]) { console.log(one + ': MyScore не отдал матч'); process.exit(3) } fs.writeFileSync(out1 || 'myscore-' + one + '.json', JSON.stringify(db[one])); return }
  fs.writeFileSync(FILE, JSON.stringify(Object.fromEntries(Object.entries(db).sort()), null, 1) + '\n');
})().catch(e => { console.error(e); process.exit(1) });
