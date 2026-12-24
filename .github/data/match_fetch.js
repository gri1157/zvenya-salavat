// Находит сыгранные матчи «Салавата», которых ещё нет в приложении, и выгружает их протоколы с khl.ru.
// Запуск (на GitHub, где khl.ru открывается в браузере): node .github/data/match_fetch.js index.html папка
// В папку пишет khl-<дата>.json (все таблицы страницы протокола) и todo.json — список дат по порядку.
// Номер матча на khl.ru берётся из кэша матчей лиги (.github/data/league-games.json, его утром обновляет «Статистика клубов КХЛ»),
// а если там нет — из календаря khl.ru. Без ИИ.
const fs = require('fs');
const path = require('path');
const SEASON = 1436;
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36';
const NAMES = { 'Торпедо': 'Торпедо НН', 'Драконы': 'Шанхай Дрэгонс', 'ХК Сочи': 'Сочи' };

function constOf(html, name) {
  const i = html.indexOf(`const ${name}=`);
  if (i < 0) throw new Error('нет ' + name);
  let s = i + name.length + 7, depth = 0, j = s, q = false;
  for (; j < html.length; j++) {
    const ch = html[j];
    if (q) { if (ch === '\\') j++; else if (ch === '"') q = false; continue }
    if (ch === '"') q = true; else if (ch === '[' || ch === '{') depth++; else if (ch === ']' || ch === '}') { if (--depth === 0) break }
  }
  return JSON.parse(html.slice(s, j + 1));
}

function missing(html, today) {
  const CAL = constOf(html, 'CAL'), GAMES = constOf(html, 'GAMES');
  const have = new Set(GAMES.map(g => g.d));
  const last = GAMES.length ? GAMES[GAMES.length - 1].d : '';
  return CAL.filter(c => c[0] < today && c[0] > last && !have.has(c[0])).map(c => ({ d: c[0], o: c[2], h: c[3] }));
}

// Список матчей и сводная таблица КХЛ обновляются независимо.
function needsStandings(html, todo) {
  if (!todo.length) return false;
  const gp = constOf(html, 'LTS').t?.['Салават Юлаев']?.gp;
  return !Number.isInteger(gp) || gp < constOf(html, 'GAMES').length + todo.length;
}

async function main() {
  const file = process.argv[2] || 'index.html', dir = process.argv[3] || '/tmp/match';
  fs.mkdirSync(dir, { recursive: true });
  const html = fs.readFileSync(file, 'utf8');
  const today = new Date(Date.now() + 5 * 3600e3).toISOString().slice(0, 10);
  const todo = missing(html, today);
  // Поздний протокол может опередить утреннюю таблицу. Обновляем её до
  // add_game, который сверяет очки, число матчей и баланс голов с TEAMS.
  if (needsStandings(html, todo)) {
    console.log('Обновляем отстающую статистику КХЛ перед добавлением протоколов');
    require('node:child_process').execFileSync(process.execPath,[path.join(__dirname,'league_build.js'),file],
      {stdio:'inherit', timeout:360000});
  }
  // ZV_FORCE=2026-12-04: выгрузить протокол матча, который уже внесён (например, дописать серию буллитов)
  for (const d of (process.env.ZV_FORCE || '').split(',').filter(Boolean)) {
    const c = constOf(html, 'CAL').find(c => c[0] === d);
    if (c && !todo.some(t => t.d === d)) todo.push({ d, o: c[2], h: c[3] });
  }
  fs.writeFileSync(path.join(dir, 'todo.json'), JSON.stringify(todo));
  if (!todo.length) { console.log('все сыгранные матчи уже в приложении'); return }
  console.log('нет в приложении:', todo.map(t => t.d + ' ' + t.o).join(', '));
  let cache = {};
  try { cache = JSON.parse(fs.readFileSync(path.join(__dirname, 'league-games.json'), 'utf8')).g } catch (e) { }
  const { chromium } = require('playwright');
  const b = await chromium.launch();
  const p = await b.newPage({ locale: 'ru-RU', userAgent: UA, viewport: { width: 1400, height: 900 } });
  let cards = null;
  for (const t of todo) {
    let id = (Object.values(cache).find(g => g.d === t.d && (g.h === 'Салават Юлаев' || g.a === 'Салават Юлаев')) || {}).id;
    if (!id) {
      if (!cards) {
        await p.goto(`https://www.khl.ru/calendar/${SEASON}/00/`, { waitUntil: 'networkidle', timeout: 90000 });
        await p.waitForSelector('li.match-card', { state: 'attached', timeout: 60000 });
        cards = await p.evaluate(() => [...document.querySelectorAll('li.match-card')].map(c => ({ href: (c.querySelector('a[href*="/game/"]') || {}).getAttribute?.('href') || '', t: c.innerText.replace(/\s+/g, ' ') })));
      }
      // карточка сыгранного матча с обеими командами; дату проверит add_game.py по заголовку протокола
      const opp = Object.entries(NAMES).find(([k, v]) => v === t.o)?.[0] || t.o;
      const c = cards.filter(c => /Салават/.test(c.t) && c.t.includes(opp) && /\d+ — \d+/.test(c.t));
      const ids = c.map(c => (c.href.match(/\/game\/\d+\/(\d+)/) || [])[1]).filter(Boolean).sort();
      id = ids[ids.length - 1];
      if (!id) { console.log(`${t.d}: матч не найден ни в кэше, ни в календаре khl.ru — протокола ещё нет`); break }
    }
    let raw = null, err;
    for (let k = 0; k < 3 && !raw; k++) {
      try {
        await p.goto(`https://www.khl.ru/game/${SEASON}/${id}/protocol/`, { waitUntil: 'networkidle', timeout: 90000 });
        await p.waitForSelector('table', { state: 'attached', timeout: 30000 });
        await p.waitForTimeout(1500);
        raw = await p.evaluate(() => {
          const ctx = t => { const caps = []; let el = t; for (let k = 0; k < 8; k++) { el = el.parentElement; if (!el) break; const hh = el.querySelector(':scope > h2, :scope > h3, :scope > h4, :scope > .title, :scope > [class*=title], :scope > [class*=head]'); if (hh) caps.push(hh.innerText.replace(/\s+/g, ' ').trim().slice(0, 80)); } return caps; };
          const rows = t => [...t.rows].map(r => [...r.cells].map(c => c.innerText.replace(/\s+/g, ' ').trim()));
          return { title: document.title, tables: [...document.querySelectorAll('table')].map((t, i) => ({ i, ctx: ctx(t), cls: t.className, rows: rows(t) })) };
        });
        if (!raw.tables.some(t => t.ctx[0] === 'Нападающие')) { raw = null; throw new Error('в протоколе ещё нет таблиц игроков') }
      } catch (e) { err = e; await p.waitForTimeout(3000) }
    }
    if (!raw) { console.log(`${t.d}: протокол ${id} не открылся: ${String(err).slice(0, 200)}`); break }
    raw.id = id;
    fs.writeFileSync(path.join(dir, `khl-${t.d}.json`), JSON.stringify(raw));
    console.log(`${t.d}: протокол ${id} выгружен, таблиц ${raw.tables.length}`);
  }
  await b.close();
}

module.exports = { missing, constOf, needsStandings, NAMES };
if (require.main === module) main().catch(e => { console.error(e); process.exit(1) });
