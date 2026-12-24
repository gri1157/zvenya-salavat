// Изолированная проверка плана. Без обращений к серверу, GitHub и Telegram.
const assert = require('node:assert/strict');
const { plan, available, chain } = require('./postgame_recovery.cjs');
const day = '2026-12-16';
const time = t => Date.parse('2026-12-17T' + t + ':00+05:00');
const now = time('10:43');
const calendar = [[day, '19:30', 'Ак Барс', 0], ['2026-12-17', '16:00', 'Адмирал', 1]];
function page(played, protocol, gp=1) {
  const games = played ? [{ d: day, gf: 5, ga: 6 }] : [];
  const rows = [['test',0,0,0,0,0,0,330,16,30,60]];
  const kp = protocol ? { [day]: rows } : {};
  return 'const LTS=' + JSON.stringify({t:{'Салават Юлаев':{gp}}}) + ';\nconst CAL=' + JSON.stringify(calendar) + ';\nconst GAMES=' + JSON.stringify(games) +
    ';\nconst KP=' + JSON.stringify(kp) + ';\n';
}
const meta = { d: day, h: 'Ак Барс', a: 'Салават Юлаев' };
function run(job, status = 'completed', ago = 0) {
  return { path: '.github/workflows/' + job + '.yml', status,
    updated_at: new Date(now - ago * 60000).toISOString() };
}
const base = { html: page(false, false), need: { 'нет_в_приложении': [day] },
  league: { g: {} }, recap: {}, results: {}, runs: [], now,
  seal: async () => { throw Error('Лишний запрос прогнозов'); } };
const verify = async (overrides, expected) => assert.deepEqual(await plan({ ...base, ...overrides }), expected);
async function nizhnekamsk() {
  // 24 декабря, 06:23 Уфы. Allhockey не ответил. В архиве сезона ещё нет времени.
  const d = '2026-12-23', home = 'Нефтехимик', away = 'Салават Юлаев';
  const html = page(false, false).replace(JSON.stringify(calendar), JSON.stringify([[d, '19:30', home, 0]]));
  const row = [d, '', home, away, 'Нижнекамск', 902384];
  const season = { src: { khl: 'https://www.khl.ru/calendar/1436/00/' }, khl: [row] };
  const event = { khl_id: 902384, outer_stage_id: 1436, start_at: 1798043400000,
    team_a: { name: home }, team_b: { name: away, khl_id: 38 }, game_state_key: 'finished', score: '2:1' };
  const at = Date.parse('2026-12-24T06:23:30+05:00');
  let calls = 0;
  const opts = { ...base, now: at, html, readSeason: () => season, need: {}, getEvents: async date => {
    calls++; assert.equal(date, d); return [{ event }];
  } };
  assert.deepEqual(chain(await plan(opts)), ['league', 'match', 'khl-protocols', 'score']);
  assert.equal(calls, 1);
  await verify({ ...opts, now: at - 2 * 3600000 }, []);
  await verify({ ...opts, runs: [run('season','queued')] }, []);
  const unavailable = { ...opts, readSeason: () => { throw Error('season.json'); } };
  await verify(unavailable, []);
  await verify({ ...unavailable, need: { 'нет_в_приложении': [d] } }, ['league']);
  await verify({ ...opts, readSeason: () => ({ ...season, khl: [row, row] }) }, []);
  assert.equal(calls, 1);
  await verify({ ...opts, readSeason: () => ({ ...season, khl: [[d, '19:00', ...row.slice(2)]] }) }, []);
  await verify({ ...opts, html: html.replace('19:30', '') }, []);
  assert.equal(calls, 1);
  await verify({ ...opts, html: html.replace('"Нефтехимик",0', '"Нефтехимик",1'),
    readSeason: () => ({ ...season, khl: [[d, '19:30', away, home, 'Уфа', 902384]] }),
    getEvents: async () => [{ event: { ...event, team_a: event.team_b, team_b: event.team_a } }] }, ['league']);
  for (const delta of [{ game_state_key: 'postponed' }, { game_state_key: 'in_progress' },
      { score: '1:1' }, { score: '' }, { khl_id: 902385 }, { outer_stage_id: 1437 },
      { start_at: event.start_at + 86400000 }, { team_a: event.team_b, team_b: event.team_a },
      { team_b: { name: away, khl_id: 12 } }, { team_a: { name: 'Ак Барс' } }]) {
    await verify({ ...opts, getEvents: async () => [{ event: { ...event, ...delta } }] }, []);
  }
  await verify({ ...opts, getEvents: async () => [{ event }, { event }] }, []);
  await verify({ ...opts, getEvents: async () => { throw Error('timeout'); } }, []);
}
async function test() {
  await nizhnekamsk();
  // Повторная сверка видит ту же пропущенную дату, даже если gate не создавал коммит.
  await verify({}, ['league']);
  await verify({ need: {} }, []);
  await verify({ now: time('04:29') }, []);
  await verify({ now: time('04:30') }, ['league']);
  await verify({ now: now + 3 * 86400e3 }, []);
  await verify({ now: now - 86400e3 }, []);
  const saved = {league: {g: {game: meta}}};
  // Матч внесён через резерв раньше архива. Уточняем архив даже при пустом need.
  const inserted = {html: page(true, false).replace('"gf":5', '"h":0,"o":"Ак Барс","gf":5'), need: {}};
  await verify(inserted, ['league']);
  await verify({...inserted, league: {g: {wrong: {...meta, h: 'Нефтехимик'}}}}, ['league']);
  await verify({...inserted, runs: [run('season','in_progress')]}, []);
  await verify({...inserted, ...saved}, ['khl-protocols']);
  await verify({...inserted, ...saved, html: inserted.html.replace('"h":0','"h":1')}, ['khl-protocols']);
  const home = {html: inserted.html.replace('"h":0','"h":1').replace('"Ак Барс",0', '"Ак Барс",1')};
  await verify({...home, ...saved}, ['league']);
  await verify({...home, league: {g: {game: {...meta, h:meta.a, a:meta.h}}}}, ['khl-protocols']);
  await verify(saved, ['match']);
  await verify({...saved, html: page(false, false, 0)}, ['league']);
  await verify({...saved, html: page(false, false, 0), runs: [run('league', 'queued')]}, []);
  // На следующий день требуются уже два матча, но таблица учитывает лишь один.
  await verify({...saved, now: now + 86400e3}, ['league']);
  await verify({...saved, now: now + 86400e3, html: page(false, false, 2)}, ['match']);
  await verify({ league: { g: { game: { ...meta, h: meta.a, a: meta.h } } } }, ['league']);
  for (const job of ['league','match','khl-protocols','myscore','farm','season','so']) {
    for (const state of ['queued','in_progress','pending','waiting','requested']) {
      await verify({ runs: [run(job, state)] }, []);
      await verify({ html: page(true, true), runs: [run(job, state)] }, []);
    }
    assert.equal(available('match', [run(job, 'completed', 4)], now), false);
  }
  await verify({ runs: [run('league', 'completed', 44)] }, []);
  await verify({ runs: [run('league', 'completed', 45)] }, ['league']);
  await verify({ runs: [run('gate', 'in_progress')] }, ['league']);
  await verify({ html: page(true, false) }, ['khl-protocols']);
  const seal = async d => { assert.equal(d, day); return { first: {}, second: {} }; };
  await verify({ html: page(true, false), now: time('15:20'), seal }, ['khl-protocols','score']);
  const ready = { html: page(true, true), seal, results: { [day]: { s: { first: {} } } } };
  await verify(ready, ['razbor','score']);
  const failing = { ...ready, seal: async () => { throw Error('Сеть отключена'); } };
  const oldWarn = console.warn;
  try {
    console.warn = () => {};
    await verify(failing, ['razbor']);
    await verify({ ...failing, html: page(true, false), now: time('15:20') }, ['khl-protocols']);
    await assert.rejects(plan({ ...base, ...failing, recap: { d: day, full: true } }), /закрытые прогнозы/);
  } finally { console.warn = oldWarn; }
  await verify({ ...ready, runs: [run('score','queued')] }, ['razbor']);
  await verify({ ...ready, runs: [run('razbor','in_progress')] }, ['score']);
  await verify({ ...ready, recap: { d: day, full: true } }, ['score']);
  await verify({ ...ready, results: { [day]: { s: { first: {}, second: {} } } } }, ['razbor']);
  await verify({ ...ready, recap: { d: day, full: true }, seal: async () => ({}) }, []);
  await verify({ ...ready, recap: { d: day, full: true }, results: { [day]: { s: await seal(day) } } }, []);
  console.log('Проверены резерв, занятость очередей, сроки, полнота данных и отсутствие повторов.');
}
test().catch(err => { console.error(err); process.exitCode = 1; });
