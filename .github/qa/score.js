// Очки «Моей игры» для Telegram. Расчёт берём из scorePick в приложении.
// Запуск из корня проекта: node .github/qa/score.js [index.html]
const fs = require('node:fs');
const path = require('node:path');

const record = x => x && typeof x === 'object' && !Array.isArray(x);

// public_seal отдаёт лишь 60 дней. Закрытые прогнозы неизменны, /stop отключает
// уведомления, поэтому пропуск даты или псевдонима не означает удаление.
async function updateResults(previous, seal, calculate, now = Date.now()) {
  if (!record(previous) || !record(seal)) throw new Error('Ожидался словарь матчей');
  const ufaDay = offset => new Date(now + (5 + 24 * offset) * 3600e3).toISOString().slice(0, 10);
  const today = ufaDay(0);
  const pending = {};
  for (const [d, picks] of Object.entries(seal)) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(d) || d > today || !record(picks)) continue;
    // Пересчитываем все доступные закрытые прогнозы. Окно рассылки не влияет на рейтинг.
    if (Object.keys(picks).length) pending[d] = picks;
  }
  if (!Object.keys(pending).length) return previous;
  const scored = await calculate(pending, now);
  const out = { ...previous };
  for (const d of Object.keys(pending)) {
    const next = scored[d], old = previous[d];
    if (!next?.s || !Object.keys(next.s).length) continue;
    if (old?.s) {
      // При исправлении счёта нельзя смешивать очки по двум версиям матча.
      const changed = ['gf', 'ga', 'x', 'o', 'h'].some(k => old[k] !== next[k]);
      if (changed && Object.keys(old.s).some(pid => !next.s[pid])) {
        console.warn('Для изменения результата нужен полный список прогнозов за', d);
        continue;
      }
    }
    out[d] = { ...next, s: { ...old?.s, ...next.s } };
  }
  return out;
}

// Выполняется в контексте самой страницы. В файл попадают только очки,
// обезличенный код участника (pid_of в api.py) и его прогноз счёта.
function scoreClosed({ seal, now }) {
  const out = {};
  const goals = n => (typeof n === 'number' || typeof n === 'string' && /^\d+$/.test(n)) &&
    Number.isInteger(+n) && +n >= 0 && +n <= 20;
  for (const [d, picks] of Object.entries(seal)) {
    const g = GAMES.find(z => z.d === d);
    if (!g) continue;
    // Сборщик пишет GAMES раньше KP. Первое уведомление с очками не повторяется.
    // Ждём тройку по средней скорости, но не дольше 15:20 Уфы следующего дня.
    const deadline = Date.parse(d + 'T15:20:00+05:00') + 86400e3;
    if (now < deadline) {
      const rows = typeof KP !== 'undefined' && KP?.[d];
      if (!Array.isArray(rows)) continue;
      const ranked = new Set(rows.filter(r => r[8] > 0 && r[10] > 0).map(r => r[0]));
      if (ranked.size < 3 || g.dr?.some(id => !rows.some(r => r[0] === id))) continue;
    }
    const m = { o: g.o, h: g.h ? 1 : 0, gf: g.gf, ga: g.ga, x: g.x || '', s: {} };
    for (const [pid, pk] of Object.entries(picks)) {
      if (!/^[a-f0-9]{10}$/.test(pid) || !pk || !goals(pk.gf) || !goals(pk.ga) ||
          +pk.gf === +pk.ga || pk.w !== (+pk.gf > +pk.ga ? 'S' : 'O')) continue;
      const s = scorePick(d, pk);
      if (!s || ![s.mgr, s.coach, s.agent, s.tot].every(Number.isFinite)) continue;
      m.s[pid] = { mgr: s.mgr, coach: s.coach, agent: s.agent, tot: s.tot, gf: +pk.gf, ga: +pk.ga, w: pk.w };
    }
    out[d] = m;
  }
  return out;
}

async function calculate(seal, now) {
  const { chromium } = require('playwright');
  const src = path.resolve(process.argv[2] || 'index.html');
  let html = fs.readFileSync(src, 'utf8');
  if (!/^\s*<!doctype/i.test(html)) html = '<!doctype html><html lang="ru"><head><meta charset="utf-8"></head><body>' + html + '</body></html>';
  const pageUrl = 'https://score.invalid/';
  const browser = await chromium.launch();
  try {
    const pg = await browser.newPage();
    await pg.route('**/*', r => r.request().url().split('#')[0] === pageUrl ?
      r.fulfill({contentType:'text/html; charset=utf-8', body:html}) : r.abort());
    await pg.goto(pageUrl + '#board');
    await pg.waitForFunction(() => typeof scorePick === 'function' && typeof GAMES !== 'undefined');
    const scores = await pg.evaluate(scoreClosed, { seal, now });
    const checked = await pg.evaluate(({seal,scores}) => {
      GSEAL = Object.fromEntries(Object.keys(scores).map(d=>[d,{picks:seal[d]}]));
      const ids = new Set(Object.values(GSEAL).flatMap(v=>Object.keys(v.picks)));
      for (const id of ids) {
        const ui = scoreUser(id);
        const rows = Object.values(scores).map(m=>m.s[id]).filter(Boolean);
        if (ui.n!==rows.length || ['mgr','coach','agent','tot'].some(k=>ui[k]!==rows.reduce((t,r)=>t+r[k],0)))
          throw new Error('Расхождение с рейтингом приложения');
      }
      return ids.size;
    }, {seal,scores});
    console.log('Сверка с рейтингом приложения: участников',checked,'матчей',Object.keys(scores).length);
    return scores;
  } finally {
    await browser.close();
  }
}

async function main() {
  const host = process.env.SCORE_HOST || fs.readFileSync('.github/server/host.txt', 'utf8').trim();
  const res = await fetch(host + '/api/public/seal');
  if (!res.ok) throw new Error('сервер ответил ' + res.status);
  const file = '.github/data/results.json';
  const previous = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : {};
  const out = await updateResults(previous, await res.json(), calculate);
  const changed = Object.keys(out).filter(d => JSON.stringify(out[d]) !== JSON.stringify(previous[d]));
  if (!changed.length) return console.log('без изменений');
  fs.writeFileSync(file + '.tmp', JSON.stringify(out, null, 1) + '\n');
  fs.renameSync(file + '.tmp', file);
  console.log('обновлено:', changed.join(', '));
}

module.exports = { updateResults, scoreClosed };
if (require.main === module) main().catch(e => { console.error(e.message); process.exitCode = 1; });
