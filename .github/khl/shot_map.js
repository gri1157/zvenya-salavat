// Карта бросков в створ «Салавата». Обрабатываем только игры с готовым протоколом.
// node .github/khl/shot_map.js index.html [--from каталог_со_снимками_ID.html]
const fs = require('node:fs');
const path = require('node:path');

const SAL = 'Салават Юлаев', SEASON = 1436;
const MONTHS = 'января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split(' ');
const ALIASES = new Map([['Торпедо', 'Торпедо НН'], ['Драконы', 'Шанхай Дрэгонс'], ['ХК Сочи', 'Сочи']]);
const team = n => ALIASES.get(n) || n;
const line = /^const SHOT_MAP=(\{[^\r\n]*\});$/m;
const check = (ok, msg) => { if (!ok) throw new Error(msg); };

// Один и тот же разбор DOM для страницы КХЛ и локального снимка. На сайте есть
// вторая копия точек в #shots_map_mobile, брать нужно только #shots_map.
function readMap(snapshot) {
  const doc = snapshot == null ? document : new DOMParser().parseFromString(snapshot, 'text/html');
  const text = e => (e?.textContent || '').replace(/\s+/g, ' ').trim();
  const roots = doc.querySelectorAll('#shots_map');
  if (roots.length !== 1) throw new Error('не найдена единственная карта #shots_map');
  const root = roots[0];
  const rows = Array.from(root.querySelectorAll('li.map-goals__goal-point'), li => {
    const info = li.querySelector('.map-goals__player-name');
    const detail = info?.querySelector('div');
    return {
      period: li.dataset.period, side: li.dataset.team, kind: li.dataset.shottype, player: li.dataset.player,
      photoId: li.querySelector('.map-goals__popup img')?.getAttribute('src')?.match(/\/teamplayers\/\d+\/(\d+)\//)?.[1],
      left: li.style.left, top: li.style.top, clock: text(li.querySelector('time')),
      club: text(detail?.firstChild), jersey: text(detail).match(/№\s*(\d+)$/)?.[1],
      name: text(info?.querySelector('p')).replace(/^Гол\.\s*/, ''),
    };
  });
  return { title: doc.title, rows };
}

function coordinate(value, scale) {
  check(/^\d+(?:\.\d+)?%$/.test(value), 'нет координаты');
  const n = parseFloat(value) * scale;
  check(n <= 100 * scale && Math.abs(Math.round(n) - n) < 1e-6, 'координата вне сетки КХЛ');
  return Math.round(n);
}

function compact(game, { title, rows }) {
  const m = title.match(/^(.+?) - (.+?): .*?(\d{1,2}) ([а-я]+) (\d{4})/);
  check(m && team(m[1]) === game.h && team(m[2]) === game.a, 'не совпадают команды в заголовке');
  const date = [m[5], String(MONTHS.indexOf(m[4]) + 1).padStart(2, '0'), m[3].padStart(2, '0')].join('-');
  check(date === game.d, 'не совпадает дата');
  const players = new Map();
  const shots = rows.map(r => {
    check(/^0 [AB]$/.test(r.side) && /^0 [1-4]$/.test(r.period) && /^[12]$/.test(r.kind), 'неизвестный тип броска, сторона или период');
    const away = r.side === '0 B';
    const club = away ? game.a : game.h;
    check(team(r.club) === club, 'не совпадает клуб игрока ' + r.name);
    check(/^0 [1-9]\d*$/.test(r.player) && /^\d{1,2}$/.test(r.jersey), 'нет номера или идентификатора игрока');
    check(!r.photoId || r.player === '0 ' + r.photoId, 'не совпадает идентификатор игрока');
    const label = [club, r.jersey, r.name].join('/');
    check(!players.has(r.player) || players.get(r.player) === label, 'не совпадают данные игрока');
    players.set(r.player, label);
    check(/^\d{1,2}:[0-5]\d$/.test(r.clock), 'время броска не указано');
    const [mm, ss] = r.clock.split(':').map(Number);
    const x = coordinate(r.left, 10), y = coordinate(r.top, 5);
    // КХЛ уже учла смену ворот. На шкале 1000 × 500 хозяева всегда атакуют вправо.
    // Для гостей поворачиваем всю площадку, включая дальние броски со своей половины.
    return [club === SAL ? 0 : 1, +r.period[2], mm * 60 + ss, r.kind === '1' ? 1 : 0,
      away ? 1000 - x : x, away ? 500 - y : y, +r.jersey, r.name, Number(r.player.slice(2))];
  });
  const entry = { id: game.id, shots: shots.sort((a, b) => a[2] - b[2]) };
  verify(game, entry);
  return entry;
}

function verify(game, entry) {
  check((game.h === SAL) !== (game.a === SAL), 'не матч Салавата');
  check(entry?.id === game.id && Array.isArray(entry.shots), 'нет карты этого матча');
  check(new Set(entry.shots.map(s => JSON.stringify(s))).size === entry.shots.length, 'повтор одной точки');
  const totals = [0, 0], goals = [], periods = [[0, 0], [0, 0], [0, 0], [0, 0]];
  for (const shot of entry.shots) {
    check(Array.isArray(shot) && shot.length === 9 && shot.slice(0, 7).every(Number.isInteger), 'формат точки');
    const [side, p, sec, scored, x, y, number, name, playerId] = shot;
    check([0, 1].includes(side) && [0, 1].includes(scored) && x >= 0 && x <= 1000 && y >= 0 && y <= 500, 'положение точки');
    check(p >= 1 && p <= 4 && sec >= (p - 1) * 1200 && sec <= Math.min(p * 1200, 3900), 'время вне периода');
    check(number > 0 && number <= 99 && typeof name === 'string' && name.length <= 100 && /\p{L}/u.test(name) && !/[<>\x00-\x1f]/.test(name), 'данные игрока');
    check(Number.isSafeInteger(playerId) && playerId > 0, 'идентификатор игрока');
    const teamIndex = game.h === SAL ? side : 1 - side;
    totals[teamIndex]++;
    if (scored) {
      periods[p - 1][teamIndex]++;
      goals.push([sec, teamIndex, name.split(' ')[0]]);
    }
  }
  check(totals.every((n, i) => n === game.sh[i]), 'в створ ' + totals.join(':') + ', в протоколе ' + game.sh.join(':'));
  // per и gl из league-games не включают победный буллит.
  check(periods.every((pair, p) => pair.every((n, i) => game.per[p][i] === n)), 'различаются голы по периодам');
  check(totals.every((_, i) => {
    const shootout = game.x === 'Б' && game.s[i] > game.s[1 - i] ? 1 : 0;
    return periods.reduce((n, pair) => n + pair[i], shootout) === game.s[i];
  }), 'не совпадает итоговый счёт');
  check(goals.length === game.gl.length && goals.every(([s, i], k) => s === game.gl[k][0] && i === game.gl[k][1]), 'не совпадают моменты голов');
  const surname = s => s.toLowerCase().replace(/ё/g, 'е');
  check(goals.every((goal, k) => !game.gl[k][2] || surname(goal[2]) === surname(game.gl[k][2])), 'не совпадают авторы голов');
}

function readCache(html) {
  const match = line.exec(html);
  check(match, 'не найдена строка const SHOT_MAP=…;');
  return JSON.parse(match[1]);
}

function todo(html, games = require('../data/league-games.json').g) {
  const cache = readCache(html);
  return Object.entries(games).filter(([key, g]) => {
    if (g.h !== SAL && g.a !== SAL || !g.s || !g.sh || !g.gl) return false;
    check(Number.isSafeInteger(g.id) && String(g.id) === key && /^\d{4}-\d{2}-\d{2}$/.test(g.d), 'неверный номер или дата матча');
    try { verify(g, cache[g.d]); return false; } catch { return true; }
  }).map(([, g]) => g).sort((a, b) => b.d.localeCompare(a.d));
}

function merge(html, entries) {
  const cache = readCache(html);
  for (const [game, entry] of entries) {
    verify(game, entry);
    cache[game.d] = entry;
  }
  const ordered = Object.fromEntries(Object.keys(cache).sort().map(d => [d, cache[d]]));
  return html.replace(line, () => 'const SHOT_MAP=' + JSON.stringify(ordered) + ';');
}

async function collect(page, game, folder) {
  if (folder) {
    const html = fs.readFileSync(path.join(folder, game.id + '.html'), 'utf8');
    return compact(game, await page.evaluate(readMap, html));
  }
  const route = '/game/' + SEASON + '/' + game.id + '/text/';
  const response = await page.goto('https://www.khl.ru' + route, { waitUntil: 'domcontentloaded', timeout: 45000 });
  check(response?.ok() && new URL(page.url()).pathname === route, 'страница недоступна ' + response?.status());
  await page.waitForFunction(n => document.querySelectorAll('#shots_map li.map-goals__goal-point').length >= n,
    game.sh[0] + game.sh[1], { timeout: 18000 });
  return compact(game, await page.evaluate(readMap));
}

async function main([file = 'index.html', flag, folder, ...rest]) {
  check(!flag || flag === '--from' && folder && !rest.length, 'ожидалось index.html [--from каталог]');
  const html = fs.readFileSync(file, 'utf8');
  const games = todo(html).filter(g => !folder || fs.existsSync(path.join(folder, g.id + '.html')));
  if (!games.length) { console.log('Нет новых карт для добавления'); return; }
  const browser = await require('playwright').chromium.launch();
  const entries = [];
  try {
    const page = await browser.newPage({ locale: 'ru-RU', viewport: { width: 1400, height: 900 }, offline: !!folder });
    for (const game of games) {
      try {
        const entry = await collect(page, game, folder);
        console.log(game.d, game.id, 'в створ', entry.shots.length);
        entries.push([game, entry]);
      } catch (e) {
        console.warn(game.d, game.id, 'пропуск, повторим позже:', e.message.split('\n')[0]);
      }
    }
  } finally { await browser.close(); }
  if (!entries.length) { console.warn('Нет подтверждённых карт, страница сохранена без изменений'); return; }
  check(fs.readFileSync(file, 'utf8') === html, 'страница изменилась во время сбора');
  const result = merge(html, entries);
  fs.writeFileSync(file, result);
  console.log('Добавлено карт:', entries.length, 'осталось без карты:', todo(result).length);
}

module.exports = { compact, readMap, verify, todo, merge, collect };
if (require.main === module) main(process.argv.slice(2)).catch(e => { console.error(e); process.exitCode = 1; });
