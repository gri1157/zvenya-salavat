// Проверки без сети после установки Chromium. node .github/khl/test_shot_map.js
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const { compact, readMap, verify, todo, merge, collect } = require('./shot_map');

const sal = 'Салават Юлаев', opp = 'Торпедо НН';
const game = {
  id: 999001, d: '2026-12-06', h: sal, a: opp, s: [2, 1], x: 'Б',
  sh: [2, 2], per: [[1, 0], [0, 1], [0, 0], [0, 0]], gl: [[89, 0, 'Цулыгин'], [1210, 1, 'Игрок']],
};
const clubs = { A: sal, B: 'Торпедо' };
function row(period, side, type, left, top, clock, number, player) {
  const id = 10000 + number;
  return `<li class="map-goals__goal-point filter-ready" style="left: ${left}%; top: ${top}%"
    data-period="0 ${period}" data-shottype="${type}" data-team="0 ${side}" data-player="0 ${id}">
    <div class="popup map-goals__popup">
      <img src="https://img.khl.ru/teamplayers/15554/${id}/160.jpg">
      <div class="map-goals__player-name"><p>${type === 1 ? 'Гол. ' : ''}${player}</p>
        <div> ${clubs[side]} <hr> н <hr> №${number} </div>
      </div>
      <time><img src="clock.svg"> ${clock}</time>
    </div>
  </li>`;
}
const points = [
  row(1, 'A', 2, 73.8, 72.8, '02:06', 13, 'Горшков Артём'),
  row(1, 'A', 1, 88.4, 58.8, '01:29', 73, 'Цулыгин Ярослав'),
  row(2, 'B', 1, 10.2, 59.6, '20:10', 66, 'Игрок Первый'),
  row(4, 'B', 2, 85.2, 17.2, '61:44', 29, 'Игрок Второй'),
].join('');
const snapshot = `<title>Салават Юлаев - Торпедо: текстовая трансляция игры КХЛ 06 декабря 2026</title>
  <div id="shots_map"><ul>${points}</ul></div>
  <div id="shots_map_mobile"><ul>${points}</ul></div>`;
const expected = { id: game.id, shots: [
  [0, 1, 89, 1, 884, 294, 73, 'Цулыгин Ярослав', 10073],
  [0, 1, 126, 0, 738, 364, 13, 'Горшков Артём', 10013],
  [1, 2, 1210, 1, 898, 202, 66, 'Игрок Первый', 10066],
  [1, 4, 3704, 0, 148, 414, 29, 'Игрок Второй', 10029],
] };

async function test() {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    const route = 'https://www.khl.ru/game/1436/999001/text/';
    await page.route('**/*', request => request.request().url() === route ?
      request.fulfill({ contentType: 'text/html; charset=utf-8', body: snapshot }) : request.abort());
    const raw = await page.evaluate(readMap, snapshot);
    const actual = compact(game, raw);
    assert.deepEqual(actual, expected);
    assert.deepEqual(await collect(page, game), actual);
    const away = { ...game, h: opp, a: sal };
    const other = await page.evaluate(readMap, snapshot.replace(/Салават Юлаев|Торпедо/g, s => s === sal ? 'Торпедо' : sal));
    const reverse = compact(away, other);
    assert.deepEqual(reverse.shots, expected.shots.map(([side, ...rest]) => [1 - side, ...rest]));
    console.log('✓ Один набор точек для снимка и страницы, хозяева и гости, второй период, ОТ и буллиты');

    for (const [key, value] of Object.entries({
      left: '100.1%', top: '', side: '0 X', period: '0 5', kind: '3', clock: '20:05',
      name: '<script>', jersey: '0', club: opp, player: '0 90909',
    })) {
      const rows = raw.rows.map((r, i) => i ? r : { ...r, [key]: value });
      assert.throws(() => compact(game, { ...raw, rows }), Error, key);
    }
    assert.throws(() => compact(away, raw), /заголовке/);
    assert.throws(() => compact({ ...game, d: '2026-12-05' }, raw), /дата/);
    assert.throws(() => verify({ ...game, id: 0 }, actual), /матча/);
    assert.throws(() => verify({ ...game, sh: [1, 3] }, actual), /в створ/);
    assert.throws(() => verify({ ...game, s: [3, 1] }, actual), /счёт/);
    assert.throws(() => verify({ ...game, gl: [[89, 0, 'Другой'], [1210, 1]] }, actual), /авторы/);
    assert.throws(() => verify({ ...game, gl: [[89, 0], [1211, 1]] }, actual), /моменты/);
    assert.throws(() => verify({ ...game, per: [[0, 0]] }, actual), /голы/);
    assert.throws(() => verify(game, { ...actual, shots: [...actual.shots, actual.shots[0]] }), /повтор/);
    assert.throws(() => verify(game, { ...actual, shots: actual.shots.map(s => [...s.slice(0, 8), 0]) }), /идентификатор/);
    const renumbered = compact(game, await page.evaluate(readMap, snapshot.replaceAll('№73', '№42')));
    assert.equal(renumbered.shots[0][6], 42);
    assert.equal(renumbered.shots[0][8], actual.shots[0][8]);
    console.log('✓ Валидация времени, клуба, номера, координат, сумм в створ, голов и дублей');

    const next = { ...game, id: 999002, d: '2026-12-07' };
    const games = { [game.id]: game, [next.id]: next, 999003: { ...game, id: 999003, h: 'Амур' } };
    const html = 'до\nconst SHOT_MAP={};\nпосле';
    const updated = merge(html, [[game, actual]]);
    assert.equal(updated.split('\n').length, 3);
    assert.deepEqual(todo(html, games), [next, game]);
    assert.deepEqual(todo(updated, games), [next]);
    assert.deepEqual(todo(updated.replace('999001', '999009'), games), [next, game]);
    assert.equal(merge(updated, [[game, actual]]), updated);
    assert.throws(() => merge(updated, [[next, actual]]), /матча/);
    assert.equal(merge(updated, [[next, { ...actual, id: next.id }]]).includes(JSON.stringify(actual)), true);
    console.log('✓ Повторный сбор только пропусков, сохранение проверенной карты и остального файла');
  } finally { await browser.close(); }
}
test().catch(e => { console.error(e); process.exitCode = 1; });
