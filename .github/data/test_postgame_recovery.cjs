// Изолированная проверка плана. Без обращений к серверу, GitHub и Telegram.
const assert = require('node:assert/strict');
const { plan, available } = require('./postgame_recovery.cjs');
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
async function test() {
  // Повторная сверка видит ту же пропущенную дату, даже если gate не создавал коммит.
  await verify({}, ['league']);
  await verify({ need: {} }, []);
  await verify({ now: time('04:29') }, []);
  await verify({ now: time('04:30') }, ['league']);
  await verify({ now: now + 3 * 86400e3 }, []);
  await verify({ now: now - 86400e3 }, []);
  const saved = {league: {g: {game: meta}}};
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
