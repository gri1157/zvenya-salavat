// Протоколы без браузера и сети. Запуск: node .github/data/test_league_games.js
const assert = require('node:assert/strict');
const { compact, check, write } = require('./league_games');

// Минимальные таблицы в формате pageTables. Минуты и 14 записей ленты
// взяты из match_stats и violations КХЛ, матч 902357 от 16.12.2026.
const incident = (side, entries) => ({
  cls: 'table__instance penalties-' + side,
  rows: [['Вр', 'Игрок', 'Мин', 'Нарушение'],
    ...entries.map(([time, n, value]) => [time, '№' + n, String(value), '']), ['Итого: ' + entries.length]],
});
const log = [
  incident('home', [['16:41', 33, 5], ['36:20', 95, 2], ['42:07', 24, 2], ['60:00', 33, 2], ['60:00', 59, 2]]),
  incident('visitor', [['09:05', 73, 5], ['36:20', 97, 2], ['39:38', 65, 2], ['42:07', 57, 2], ['45:42', 56, 2],
    ['51:20', 89, 2], ['60:00', 4, 10], ['60:00', 57, 2], ['60:00', 56, 2]]),
];
const group = (cap, numbers, pim = {}) => ({
  cap, rows: [['Игрок', '№', 'И', 'Штр'],
    ...numbers.map(n => ['', String(n), n === 60 || n === 82 ? '0' : '1', String(pim[n] || 0)])],
});
const players = [
  group('Вратари', [20, 82]),
  group('Защитники', [44, 96, 53, 58, 64, 7, 33], { 33: 9 }),
  group('Нападающие', [10, 95, 63, 14, 86, 16, 92, 71, 24, 94, 59, 29], { 95: 2, 24: 2, 59: 2 }),
  group('Вратари', [60, 35]),
  group('Защитники', [4, 32, 52, 43, 53, 18, 73, 89], { 4: 10, 73: 5, 89: 2 }),
  group('Нападающие', [61, 57, 13, 65, 97, 37, 71, 81, 56, 21, 72, 87], { 57: 6, 65: 2, 97: 2, 56: 4 }),
];
const title = 'Ак Барс - Салават Юлаев: протокол игры, матч КХЛ 16 декабря 2026';
const minutes = tables => compact(902357, { title, tables }, [6, 5]).pim;
assert.deepEqual(minutes(log), [13, 29]);
assert.deepEqual(minutes([...log, ...players]), [15, 31]);
assert.deepEqual(minutes([...log, ...players.slice(1)]), [13, 29], 'без вратарей нельзя брать сумму игроков');
const partial = JSON.parse(JSON.stringify(players));
partial[5].rows[2][3] = '-';
assert.deepEqual(minutes([...log, ...partial]), [13, 29], 'пропуск в графе Штр не равен нулю');
const missing = JSON.parse(JSON.stringify(players));
missing[4].rows.pop();
assert.deepEqual(minutes([...log, ...missing]), [13, 29], 'без Щербакова сумма гостей 29 совпадает с лентой случайно');
assert.deepEqual(minutes([...log, ...players, players[2]]), [13, 29], 'дублирование таблицы игроков');
assert.deepEqual(minutes([...log, ...log]), [13, 29], 'дублирование таблицы событий');

const total = value => ({ cap: 'Командные показатели', rows: [['Штр'], ['Всего'], [value]] });
assert.deepEqual(minutes([...log, total('15'), total('31')]), [15, 31]);
assert.deepEqual(minutes([...log, total('15'), total('')]), [13, 29]);
assert.deepEqual(minutes([total('0'), total('0')]), [0, 0]);
assert.deepEqual(minutes([incident('home', []), incident('visitor', [])]), [0, 0]);
assert.deepEqual(minutes([]), [null, null]);

// 18 и 23 декабря КХЛ включила по одному нулевому эпизоду в число нарушений.
const kazan = incident('home', [['19:40',63,2],['33:48',33,0],['34:59',58,5],['37:46',92,2],['48:47',63,2]]);
kazan.rows[2][3] = 'Задержка соперника клюшкой';
const guests = incident('visitor', [['17:36',88,2],['19:23',29,2],['26:37',0,2],['30:03',55,5],['48:47',10,2],['57:08',24,2]]);
guests.rows[3][1] = 'Командный штраф';
assert.deepEqual(minutes([kazan,guests]), [11,15]);
const tractor = incident('visitor', [['24:51',13,2],['48:46',2,2],['56:27',20,0],['57:51',97,2]]);
tractor.rows[3][3] = 'Бросок клюшки';
assert.deepEqual(minutes([tractor]), [null,6]);
for (const missing of [1,2,3]) {
  const incomplete = structuredClone(tractor);
  incomplete.rows[3][missing] = '';
  assert.deepEqual(minutes([incomplete]), [null,null]);
}
assert.deepEqual(minutes([{...tractor,rows:tractor.rows.slice(0,-1)}]), [null,null]);

// В сохранённом протоколе 26.11 есть штраф вратаря и два командных.
for (const [day, expected] of [[10, [10, 14]], [12, [4, 6]], [26, [8, 8]]]) {
  const raw = require('./fixtures/khl-2026-11-' + day + '.json');
  const tables = raw.tables.map(t => ({ ...t, cap: t.ctx[0] }));
  const game = compact(day, { title: raw.title, tables });
  assert.deepEqual(game.pim, expected);
  if (day !== 26) continue;
  assert.deepEqual(check(game), []);
  const g = compact(day, { title: raw.title, tables: tables.filter(t => !t.cls.includes('penalties-visitor')) });
  assert.deepEqual(g.pim, [8, null]);
  assert.match(check(g).join(' '), /штрафных минут/, 'не записывать в кэш неполный результат');
  const html = write('const LGM={};', { [day]: game }, game.d);
  const archive = JSON.parse(html.slice('const LGM='.length, -1));
  assert.deepEqual(['hpim', 'apim'].map(k => archive.g[0][archive.c.indexOf(k)]), expected);
}
console.log('✓ Штрафы КХЛ: дерби 16.12, неполные данные и три сохранённых протокола');

// Нижнекамск, 23.12. В HTML нет подтверждения минут гостей. У КХЛ явно 4:0.
async function missingMinutes(){
  const { confirmMinutes } = require('./league_games');
  const g = { id: 902384, d: '2026-12-23', h: 'Нефтехимик', a: 'Салават Юлаев', s: [2,1], pim: [4,null] };
  const card = { id: 3001695, khl_id: g.id, outer_stage_id: 1436, start_at: 1798043400000,
    team_a: { id: 36, name: g.h }, team_b: { id: 32, name: g.a }, game_state_key: 'finished', score: '2:1' };
  const players = Array.from({length: 22}, (_,i) => ({shirt_number: i+1, match_stats:[{id:'pim',val:0}]}));
  const event = { ...card, team_a: { ...card.team_a, pim: 4, players: players.map((p,i)=>({...p,match_stats:[{id:'pim',val:i<2?2:0}]})) }, team_b: { ...card.team_b, pim: 0, players },
    violations: [1055,2077].map(time => ({time, penalty_time: 2, violator: { team_id: 36 }})) };
  const schedule = async d => { assert.equal(d, g.d); return [{event: card}]; };
  const details = async id => { assert.equal(id, card.id); return {event}; };
  assert.deepEqual(await confirmMinutes(g, schedule, details), [4,0]);
  assert.deepEqual(await confirmMinutes({...g,pim:[null,0]}, schedule, details), [4,0]);
  assert.deepEqual(await confirmMinutes({...g,pim:[null,null]}, schedule, details), [4,0]);
  assert.deepEqual(g.pim, [4,null]);
  const skip = async () => assert.fail('Лишний запрос КХЛ');
  assert.deepEqual(await confirmMinutes({...g, pim: [4,0]}, skip, skip), [4,0]);
  assert.deepEqual(await confirmMinutes(g, async () => [{event: card},{event: card}], skip), g.pim);
  for(const change of [{id: 1}, {khl_id: 2}, {score: '1:2'}, {outer_stage_id: 1437},
      {start_at: card.start_at + 86400000}, {game_state_key: 'in_progress'}, {team_a: event.team_b},
      {team_b: {...event.team_b, name: 'Трактор'}}, {team_a: {...event.team_a, pim: 6}},
      {team_b: {...event.team_b, players: []}},
      {team_b: {...event.team_b, players: players.map(()=>players[0])}},
      {team_b: {...event.team_b, players: [...players.slice(1), {shirt_number:1,match_stats:[{id:'pim',val:2}]}]}},
      {violations: []}, {violations: [...event.violations, {penalty_time:2, violator:{team_id:32}}]},
      ...[null,undefined,'',false,-1,2].map(pim=>({team_b: {...event.team_b, pim}}))]) {
    assert.deepEqual(await confirmMinutes(g, schedule, async () => ({event: {...event,...change}})), g.pim);
  }
  console.log('✓ Явный ноль КХЛ, чужая игра и неполные данные');
}
missingMinutes().catch(e=>{console.error(e);process.exitCode=1});
