// node .github/qa/test-score.cjs — только искусственные прогнозы, без сервера и браузера.
const assert = require('node:assert/strict');
const vm = require('node:vm');
const { updateResults, scoreClosed } = require('./score.js');

const now = Date.parse('2026-12-15T19:00:00Z'); // 00:00 16 декабря по Уфе
const ancient = '2026-09-10', missing = '2026-11-22', old = '2026-12-12';
const recent = '2026-12-13', today = '2026-12-16', tomorrow = '2026-12-17';
const a = 'a123456789', b = 'b123456789', c = 'c123456789';
const pick = { w: 'S', gf: '3', ga: '2', name: 'PRIVATE' };
const point = { mgr: 100, coach: 0, agent: 0, tot: 100, w: 'S', gf: 3, ga: 2 };
const game = { o: 'Соперник', h: 0, gf: 3, ga: 2, x: '' };
const row = { ...game, s: { [a]: point, [b]: point } };
const previous = { [ancient]: row, [old]: row, [recent]: row };
const snapshot = JSON.stringify(previous);

const speed = id => [id, 0, 0, 0, 0, 0, 0, 18, 16, 33, 4];
function fixture(matches, received = [], KP = { [today]: [1, 2, 3].map(speed) }) {
  return (seal, now) => {
    received.push(...Object.keys(seal));
    const scored = vm.runInNewContext('(' + scoreClosed.toString() + ')({seal, now})', {
      seal, now, KP, GAMES: matches,
      scorePick: (d, pk) => ({ mgr: 150, coach: 10, agent: -5, tot: 155, private: pk.name }),
    });
    return JSON.parse(JSON.stringify(scored));
  };
}

(async () => {
  const never = () => assert.fail('Для пустого окна или старых результатов вызван расчёт');
  for (const seal of [{}, { [recent]: {} }, { [tomorrow]: { [a]: pick } }]) {
    assert.deepEqual(await updateResults(previous, seal, never, now), previous);
  }
  await assert.rejects(updateResults(previous, [], never, now));
  await assert.rejects(updateResults(previous, null, never, now));
  const games = [old, missing, recent, today].map(d => ({ ...game, d }));
  const received = [];
  const seal = {
    [old]: { [a]: pick },
    [missing]: { [a]: pick },
    [recent]: { [a]: pick, [b]: null, [c]: { ...pick, ga: null } },
    [today]: { [a]: pick, [b]: { gf: 0, ga: 2, w: 'O' }, 'private_user': pick },
  };
  const updated = await updateResults(previous, seal, fixture(games, received), now);
  assert.deepEqual(received, [old, missing, recent, today]);
  assert.deepEqual(updated[ancient], row); // вне 60-дневной выдачи
  assert.equal(updated[old].s[a].tot,155); // пересчёт за пределами окна рассылок
  assert.deepEqual(updated[old].s[b],point);
  assert.equal(updated[missing].s[a].tot, 155); // поздняя первая запись
  assert.equal(updated[recent].s[a].tot, 155); // три календарных дня включительно
  assert.deepEqual(updated[recent].s[b], point);
  assert.ok(!updated[recent].s[c]);
  assert.deepEqual(Object.keys(updated[today].s), [a, b]);
  assert.equal(updated[today].s[b].gf, 0);
  assert.doesNotMatch(JSON.stringify(updated), /PRIVATE|private_user/);
  assert.equal(JSON.stringify(previous), snapshot);
  assert.deepEqual(await updateResults(updated, seal, fixture(games), now), updated);

  const derby = [{ ...game, d: today, dr: [1, 2, 3, 4] }];
  const picks = { [today]: { [a]: pick } };
  const deadline = Date.parse('2026-12-17T10:20:00Z'); // 15:20 Уфы после повтора протоколов в 13:30
  const run = (kp, at, old = {}) => updateResults(old, picks, fixture(derby, [], kp), at);
  const maxOnly = id => Object.assign(speed(id), { 8: 0 });
  for (const kp of [{}, { [today]: [] }, { [today]: [1, 2, 3].map(speed) },
                    { [today]: [1, 2, 3, 4].map(maxOnly) }]) {
    assert.deepEqual(await run(kp, deadline - 1), {});
    assert.deepEqual(await run(kp, deadline - 1, previous), previous);
  }
  const ready = await run({ [today]: [1, 2, 3, 4].map(speed) }, now);
  assert.equal(ready[today].s[a].tot, 155);
  assert.deepEqual(await run({}, deadline - 1, ready), ready);
  assert.deepEqual(await run({}, deadline), ready);

  // Минута до полуночи Уфы. На том же матче после полуночи сверка продолжается.
  const before = await updateResults(previous, { [old]: { [a]: pick } }, fixture(games), now - 60_000);
  assert.equal(before[old].s[a].tot, 155);
  assert.deepEqual(await updateResults(previous, { [recent]: { [a]: pick } }, fixture([]), now), previous);
  const corrected = fixture([{ ...game, d: recent, gf: 4 }]);
  const partial = await updateResults(previous, { [recent]: { [a]: pick } }, corrected, now);
  assert.deepEqual(partial[recent], row);
  const full = await updateResults(previous, { [recent]: { [a]: pick, [b]: pick } }, corrected, now);
  assert.equal(full[recent].gf, 4);
  assert.equal(full[recent].s[b].tot, 155);
  console.log('OK: окно Уфы, история сезона, неполные ответы, поздний протокол и исправления.');
})().catch(e => { console.error(e); process.exitCode = 1; });
