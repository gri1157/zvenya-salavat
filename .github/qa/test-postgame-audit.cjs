// Никакой сети, токенов, рабочих прогнозов и записи результатов.
'use strict';
const assert = require('node:assert/strict');
const { dates, history, inspect, audit, get } = require('./postgame-audit.cjs');
const d = '2026-12-23', side = 'Салават Юлаев';
const at = time => Date.parse('2026-12-24T' + time + ':00+05:00');
const page = data => 'const APP_VERSION="1.0.0";\n' +
  Object.entries(data).map(([k, v]) => 'const ' + k + '=' + JSON.stringify(v) + ';\n').join('');
const game = { d, h: 0, o: 'Соперник', gf: 1, ga: 2, x: 'Б', dr: [0,1,2], g: [[1],[0]] };
const src = { CAL: [[d, '19:30', game.o, 0]], GAMES: [game], LTS: { t: { [side]: { gp: 1 } } },
  AH: [[d, 31, 24, [['Вратарь']], [[0],[1],[2]]]],
  KP: { [d]: game.dr.map(id => [id,0,0,0,0,0,0,110,15,20,16]) } };
const league = { g: { first: { d, h: game.o, a: side, s: [2,1], x: 'Б', gl: [[10,1],[50,0]], sh: [24,31] } } };
const recap = { d, full: true, text: 'Разбор', sent: true };
const rows = { first: { tot: 20, coach: 5 }, second: { tot: 40, coach: 7 } };
const base = { html: page(src), live: page(src), now: at('15:40'), league, recap,
  seal: { [d]: { first: {}, second: {} } }, results: { [d]: { ...game, s: rows } },
  status: { last_game: d, version: '1.0.0', bot_version: '1.0.0', razbor: recap,
    forecast: { d, closed: 2, scored: 2, missing: 0, sent: true } } };
base.deployed = { recap, results: base.results };
const run = { path: '.github/workflows/gate.yml', event: 'schedule', run_attempt: 1, conclusion: 'success',
  created_at: new Date(at('06:00')).toISOString(), id: 7 };
const workflows = ['league','gate','match','khl-protocols','razbor','score','check','postgame-audit'].map(task =>
  ({ path: '.github/workflows/' + task + '.yml', created_at: '2026-12-22T10:00:00Z', state: 'active' }));
async function jobs(runs, outcome = 'success') {
  return history(async path => {
    if (path.startsWith('actions/workflows?')) return { workflows };
    if (path.startsWith('actions/runs?')) return { workflow_runs: runs, total_count: runs.length };
    assert.equal(path, 'actions/runs/7/jobs?per_page=100');
    return { jobs: ['Внести матчи','Очки'].map(name => ({ conclusion: 'success', steps: [{ name, conclusion: outcome }, { name: 'Сохранить', conclusion: outcome }] })) };
  }, [d]);
}

(async () => {
  const empty = page({ CAL: src.CAL, GAMES: [] });
  assert.deepEqual(dates(empty, { g:{} }, at('04:29')), []);
  assert.deepEqual(dates(empty, { g:{} }, at('04:30')), [d]);
  assert.deepEqual(dates(empty, league, at('04:30') + 2 * 86400e3), []);
  assert.deepEqual(dates(page({ ...src, CAL: [...src.CAL, ['2026-12-24'], ['2026-12-25']] }),
    league, at('06:00') + 86400e3), [d, '2026-12-24']);
  base.plan = await jobs([run]);
  const check = (changes = {}, output = {}) => inspect(d, { ...base, ...changes },
    async () => ({ calc: rows, errors: 0, recap, ...output }));
  const fail = async (part, changes, output) => assert.match((await check(changes, output)).errors.join(', '), part);
  const ok = await check();
  assert.deepEqual([ok.errors, ok.pending, ok.total, ok.matched], [[], [], 60, 2]);
  assert.deepEqual(await check(), ok);
  assert(!JSON.stringify(ok).includes('first'));
  const missed = page({ ...src, GAMES: [], KP: {}, AH: [] });
  const waiting = await check({ now: at('11:59'), html: missed, live: missed });
  assert.ok(waiting.pending.length && !waiting.errors.length);
  await fail(/матч и календарь/, { now: at('12:00'), html: missed, live: missed });
  await fail(/матч и календарь/, { html: page({ ...src, GAMES: [game, game] }) });
  await fail(/полнота/, { html: page({ ...src, KP: { [d]: src.KP[d].slice(1) } }) });
  const incomplete = page({ ...src, AH: [[d,31,24,[['Вратарь']],[[0,null],[1,723],[2,932]]]] });
  const missingIce = await check({html:incomplete, live:incomplete});
  assert.match(missingIce.notes.join(), /время на льду для 1 из 3/);
  assert.deepEqual(missingIce.errors, ['полнота протокола КХЛ']);
  await fail(/публикация/, { live: missed });
  await fail(/броски/, { html: page({ ...src, AH: [[d, 24, 31, [], []]] }) });
  await fail(/полный разбор/, { recap: { ...recap, text: 'Старый текст' } });
  await fail(/полный разбор/, { status: { ...base.status, razbor: { ...recap, full: false } } });
  await fail(/версии/, { status: { ...base.status, bot_version: '0.9' } });
  await fail(/покрытие/, { status: { ...base.status, forecast: { ...base.status.forecast, missing: 1 } } });
  await fail(/индивидуальные/, {}, { calc: { first: rows.second, second: rows.first } });
  await fail(/индивидуальные/, {}, { errors: 1 });
  await fail(/версии рабочего бота/, { deployed: { recap, results: { [d]: { ...game, s: { first: rows.second, second: rows.first } } } } });
  await fail(/полный разбор/, { deployed: { ...base.deployed, recap: { ...recap, text: 'Старая редакция' } } });
  await fail(/индивидуальные/, { results: {} });
  await fail(/покрытие/, { seal: {}, results: {} });
  const none = { seal: {}, results: {}, deployed: { recap, results: {} }, status: { ...base.status, forecast: { d, closed: 0, scored: 0, missing: 0 } } };
  assert.deepEqual((await check(none, { calc: {} })).errors, []);
  // Успешный сбор после контрольного срока опередил публикацию. Все ответы и часы подменены.
  const trigger = { ...run, head_branch: 'main' };
  const old = { live: missed, deployed: { behind: true, recap: {}, results: {} },
    status: { ...base.status, last_game: '2026-12-21', razbor: {} } };
  async function rollout({ event = trigger, source = {}, before = old, after = {}, calc = rows } = {}) {
    let elapsed = 0;
    const load = async () => ({ status: base.status, live: base.live, seal: base.seal, deployed: base.deployed,
      ...(elapsed ? (typeof after === 'function' ? after(elapsed) : after) : before), now: at('15:40') + elapsed });
    const { reports: [result] } = await audit({ ...base, ...source }, event, load,
      async () => ({ calc, errors: 0, recap }), async ms => { elapsed += ms; assert(elapsed <= 420000); },
      () => at('15:40') + elapsed);
    return { elapsed, result };
  }
  assert.deepEqual(await rollout(), { elapsed: 30000, result: ok });
  // Страница уже выложена, у процесса собственный цикл проверки версии.
  const changing = (state,ms=0) => ({status: { ...base.status, bot_version: '0.9.0',
    version_sync: { state, checked: (at('15:40') + ms) / 1000, since: at('15:40') / 1000 } }});
  const stages = ms => ms < 40000 ? changing('current',ms) : ms < 50000 ? changing('checking',ms) : {};
  assert.deepEqual(await rollout({ after: stages }), { elapsed: 50000, result: ok });
  assert.deepEqual(await rollout({ event: null, before: changing('busy') }), { elapsed: 10000, result: ok });
  const stuck = await rollout({ before: changing('current'), after: ms => changing('checking',ms) });
  assert.equal(stuck.elapsed, 90000);
  assert.deepEqual(stuck.result.errors, ['версии страницы и процесса бота']);
  for (const before of [changing('invalid'), changing('match'), changing('current',-310000),
    {status: { ...base.status, bot_version: '0.9.0' } }]) {
    const bad = await rollout({before});
    assert.equal(bad.elapsed, 0);
    assert.deepEqual(bad.result.errors, ['версии страницы и процесса бота']);
  }
  let calls = 0, delays = [];
  const read = () => get('https://test.invalid/', {}, async (_, options) => {
    assert.equal(options.method, 'GET');
    return ++calls === 2 ? {ok: true, text: () => 'ok'} : {ok: false, status: 502};
  }, ms => delays.push(ms));
  assert.equal(await read(), 'ok');
  await assert.rejects(read, /GET/);
  assert.equal(calls, 4);
  assert.deepEqual(delays, [10000,10000]);
  const expired = await rollout({ after: old });
  assert.equal(expired.elapsed, 420000);
  assert.match(expired.result.errors.join(), /публикация матча/);
  const noPicks = await rollout({ source: none, before: { ...old, seal: {}, status: none.status }, after: none, calc: {} });
  assert.equal(noPicks.elapsed, 30000);
  assert.deepEqual(noPicks.result.errors, []);
  const short = page({ ...src, KP: { [d]: src.KP[d].map((r,i) => i ? r : [...r.slice(0,7),79,...r.slice(8)]) } });
  const partial = await rollout({ source: { html: short }, after: { live: short } });
  assert.equal(partial.elapsed, 30000);
  assert.deepEqual(partial.result.errors, ['полнота протокола КХЛ']);
  assert.equal(partial.result.matched, 2);
  const shortSwap = await rollout({source: {html: short}, after: ms => ({live: short, ...stages(ms)})});
  assert.equal(shortSwap.elapsed, 50000);
  assert.deepEqual(shortSwap.result.errors, ['полнота протокола КХЛ']);
  const unsent = { status: { ...base.status, forecast: { ...base.status.forecast, sent: false } } };
  assert.deepEqual((await rollout({ after: unsent })).result.errors, ['отметка отправки итогов']);
  for (const args of [{ event: null }, { event: { ...trigger, conclusion: 'failure' } },
    { event: { ...trigger, run_attempt: 2 } }, { event: { ...trigger, event: 'workflow_dispatch' } },
    { before: unsent }, { before: { ...old, deployed: null } }, { source: { html: missed } },
    { before: { ...old, status: none.status } }, { before: { ...old, deployed: { ...old.deployed, behind: false } } },
    { source: { results: {} } }, { source: { recap: { ...recap, full: false } } },
    { source: { plan: await jobs([]) } }, { calc: { first: rows.second, second: rows.first } }]) {
    assert.equal((await rollout(args)).elapsed, 0);
  }
  await fail(/автоматического внесения/, { plan: await jobs([run], 'skipped') });
  await fail(/ручное/, { plan: await jobs([{ ...run, event: 'workflow_dispatch' }]) });
  await fail(/ручное/, { plan: await jobs([{ ...run, run_attempt: 2 }]) });
  await fail(/автоматического расчёта/, { plan: await jobs([]) });
  const before = { ...base.plan, runs: [{ start: at('05:00'), stages: ['score'] }, { start: at('08:00'), stages: ['match'] }] };
  await fail(/после сбора/, { plan: before });
  await fail(/отключены/, { plan: { ...base.plan, inactive: ['score'] } });
  const home = { ...game, h: 1, x: 'ОТ', g: [[1],[0],[0]] };
  const doc = page({ ...src, CAL: [[d,'17:00',game.o,1]], GAMES: [home] });
  const homeLeague = { g: { m: { d, h: side, a: game.o, x: 'ОТ', s: [1,2], gl: [[10,0],[50,1],[3620,1]], sh: [31,24] } } };
  const results = { [d]: { ...home, s: rows } };
  assert.deepEqual((await check({ html: doc, live: doc, league: homeLeague, results, deployed: { recap, results } })).errors, []);
  assert.deepEqual(rows.first, { tot: 20, coach: 5 });
  console.log('Сверка после матча — даты, сбор и резерв, статистика, ОТ, буллиты, разбор, рейтинг, пропуски и повторы проверены без сети.');
})().catch(e => { console.error(e); process.exitCode = 1; });
