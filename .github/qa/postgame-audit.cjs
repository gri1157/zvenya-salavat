// Только чтение. Прогнозы живут в памяти, в Actions попадают только счётчики.
'use strict';
const fs = require('node:fs');
const { isDeepStrictEqual: eq } = require('node:util');
const { constOf } = require('../data/match_fetch.js');
const { todo } = require('../khl/khl_protocols.js');
const { scoreClosed } = require('./score.js');

const team = 'Салават Юлаев';
const day = 86400e3;
const ufa = ms => new Date(ms + 5 * 3600e3).toISOString().slice(0, 16);
const next = d => Date.parse(d + 'T00:00:00+05:00') + day;
const read = file => fs.readFileSync(file, 'utf8');
const json = file => JSON.parse(read(file));
const count = obj => Object.keys(obj).length;
const record = obj => !!obj && typeof obj === 'object' && !Array.isArray(obj);
const leagueRows = league => Object.values(league.g).filter(m => m.h === team || m.a === team);

// Не зависим от появления игры в GAMES. Не меняем дату во время ночного ОТ.
function dates(html, league, now) {
  const local = ufa(now);
  if (local.slice(11) < '04:30') return [];
  const all = [...constOf(html, 'CAL').map(c => c[0]), ...constOf(html, 'GAMES').map(g => g.d),
    ...leagueRows(league).map(m => m.d)];
  const first = ufa(now - 2 * day).slice(0, 10);
  return [...new Set(all)].filter(d => /^\d{4}-\d\d-\d\d$/.test(d) && d >= first && d < local.slice(0, 10)).sort();
}

// Доступ к GitHub только на шаге планирования. Успешный пустой gate не доказывает сбор.
async function history(get, days) {
  const workflows = (await get('actions/workflows?per_page=100')).workflows;
  const audit = workflows.find(w => w.path === '.github/workflows/postgame-audit.yml');
  const tasks = ['league', 'gate', 'match', 'khl-protocols', 'razbor', 'score', 'check'];
  const inactive = tasks.filter(t => !workflows.some(w => w.path === '.github/workflows/' + t + '.yml' && w.state === 'active'));
  const since = encodeURIComponent('>=' + new Date(next(days[0])).toISOString().slice(0, 19) + 'Z');
  const runs = [];
  for (let page = 1; ; page++) {
    const data = await get('actions/runs?branch=main&per_page=100&created=' + since + '&page=' + page);
    for (const r of data.workflow_runs) {
      const task = r.path.split('/').pop().replace(/\.yml$/, '');
      if (!tasks.includes(task) || r.conclusion === 'skipped') continue;
      const manual = r.event === 'workflow_dispatch' || r.run_attempt > 1;
      const start = Date.parse(r.created_at);
      const ok = r.conclusion === 'success' && !manual && ['schedule','workflow_run','push'].includes(r.event);
      const stages = [];
      if (ok && (task === 'gate' || task === 'match')) {
        const { jobs } = await get('actions/runs/' + r.id + '/jobs?per_page=100');
        for (const job of jobs.filter(j => j.conclusion === 'success')) {
          const done = name => job.steps?.some(s => s.name === name && s.conclusion === 'success');
          if (done('Внести матчи') && done('Сохранить')) stages.push('match');
          if (done('Очки') && done('Сохранить')) stages.push('score');
        }
      } else if (ok && task === 'score') stages.push('score');
      runs.push({ start, manual, stages, task });
    }
    if (page * 100 >= data.total_count) break;
    if (page >= 10 || !data.workflow_runs.length) throw Error('history');
  }
  if (!Number.isFinite(Date.parse(audit?.created_at))) throw Error('workflow');
  return { days, runs, inactive, enabled: Date.parse(audit.created_at) };
}

async function offline(html, d, picks, stored, now) {
  const browser = await require('playwright').chromium.launch({ args: ['--disable-background-networking'] });
  try {
    const p = await browser.newPage({ offline: true, serviceWorkers: 'block' });
    const url = 'https://postgame.invalid/';
    await p.route('**/*', r => r.request().isNavigationRequest() && r.request().url() === url
      ? r.fulfill({ contentType: 'text/html; charset=utf-8', body: html }) : r.abort());
    await p.goto(url + '#board');
    await p.waitForFunction(() => typeof scorePick === 'function' && typeof razborTG === 'function');
    const calc = (await p.evaluate(scoreClosed, { seal: { [d]: picks }, now }))[d]?.s || {};
    const ui = await p.evaluate(({ d, picks, stored }) => {
      // До загрузки готовых очков рейтинг считает сам, после — берёт их из points.
      const errors = new Set();
      for (const data of [{ picks }, { picks, points: stored }]) {
        GSEAL = { [d]: data };
        for (const k of Object.keys(picks)) {
          const row = scoreUser(k);
          if (row.n !== 1 || ['mgr','coach','agent','tot'].some(f => row[f] !== stored[k]?.[f])) errors.add(k);
        }
      }
      return { recap: razborTG(d), errors: errors.size };
    }, { d, picks, stored });
    return { ...ui, calc };
  } finally { await browser.close(); }
}

// При той же численности у бота может остаться старая редакция очков.
// Читаем файлы по коммиту из статуса, без обращения к серверному хранилищу.
function deployedData(commit) {
  const sha = commit?.match(/^([a-f0-9]{7,40}) /)?.[1];
  if (!sha) return null;
  const load = file => JSON.parse(require('node:child_process').execFileSync('git',
    ['show', sha + ':.github/data/' + file + '.json'], { encoding: 'utf8', stdio: ['ignore','pipe','pipe'] }));
  try {
    const behind = require('node:child_process').spawnSync('git',
      ['merge-base', '--is-ancestor', sha, 'HEAD^'], { stdio: 'ignore' }).status === 0;
    return { results: load('results'), recap: load('razbor'), behind };
  } catch { return null; }
}

// У сервера и razbor.json одна ячейка последней игры. Очки и протокол проверяем по каждой дате.
async function inspect(d, { html, league, results, recap, deployed, live, status, seal, plan, now }, calculate = offline, checkDelay = false) {
  const errors = [], pending = [], notes = [];
  function expect(ok, minute, label) {
    if (!ok) (now >= next(d) + minute * 60000 ? errors : pending).push(label);
  }
  const statsBy = 12 * 60, recapBy = 14 * 60, scoresBy = 15 * 60 + 40;
  const latest = d === plan.days.at(-1);
  const games = constOf(html, 'GAMES'), matches = games.filter(g => g.d === d), g = matches[0];
  const calendar = constOf(html, 'CAL').filter(c => c[0] === d);
  const leagueGames = leagueRows(league).filter(m => m.d === d), m = leagueGames[0];
  const stats = constOf(html, 'AH').filter(a => a[0] === d), a = stats[0];
  const rows = constOf(html, 'KP')[d] || [];
  const absentTime = a?.[4]?.filter(r => r[1] === null).length || 0;
  if (absentTime) notes.push('КХЛ пока не указала время на льду для ' + absentTime +
    ' из ' + a[4].length + ' полевых. Опубликовано смен — ' + rows.reduce((n,r) => n + (r[7] || 0), 0));
  const homeFirst = (us, them) => g.h ? [us, them] : [them, us];
  expect(matches.length === 1 && calendar.length === 1 && calendar[0][2] === g.o && calendar[0][3] === g.h,
    statsBy, 'матч и календарь');
  expect(leagueGames.length === 1 && g && eq([m.h, m.a], homeFirst(team, g.o)) &&
    eq(m.s, homeFirst(g.gf, g.ga)) && m.x === g.x, statsBy, 'итог и стороны по статистике КХЛ');
  expect(constOf(html, 'LTS').t?.[team]?.gp >= games.length, statsBy, 'число сыгранных матчей');
  expect(g && m && stats.length === 1 && a[3]?.length && a[4]?.length && eq(m.sh, homeFirst(a[1], a[2])) &&
    g.dr?.length && g.dr.every(id => a[4].some(r => r[0] === id)), statsBy, 'статистика игроков и броски');
  expect(g && m && g.g?.length === g.gf + g.ga - (g.x === 'Б' ? 1 : 0) &&
    eq(g.g.map(r => r[0]), m.gl?.map(r => Number(r[1] !== g.h))), statsBy, 'игровые голы без победного буллита');
  const playersReady = rows.length && new Set(rows.map(r => r[0])).size === rows.length &&
    g?.dr?.every(id => rows.some(r => r[0] === id)) && rows.filter(r => r[8] > 0 && r[10] > 0).length >= 3;
  // Малое число смен остаётся ошибкой протокола, но не отменяет сверку уже рассчитанных очков.
  const mainReady = !errors.length && !pending.length && playersReady;
  expect(playersReady && !absentTime && rows.length === g?.dr?.length &&
    !todo(html, ufa(now).slice(0, 10)).includes(d), recapBy, 'полнота протокола КХЛ');
  const published = constOf(live, 'GAMES').filter(r => r.d === d);
  expect(published.length === 1 && eq(published, matches) && eq(constOf(live, 'AH').filter(r => r[0] === d), stats)
    && (!latest || status.last_game === d), statsBy, 'публикация матча и статистики');
  expect(eq(constOf(live, 'KP')[d], rows), recapBy, 'публикация протокола');
  const version = live.match(/const APP_VERSION="([\d.]+)"/)?.[1];
  expect(version && status.version === version && status.bot_version === version, scoresBy, 'версии страницы и процесса бота');
  if (version !== html.match(/const APP_VERSION="([\d.]+)"/)?.[1]) notes.push('версия main ещё не опубликована');

  const picks = Object.hasOwn(seal, d) ? seal[d] : {}, result = results[d], stored = result?.s || {};
  if (!record(picks) || !record(stored)) throw Error('format');
  const n = count(picks);
  const ui = published.length === 1 ? await calculate(live, d, picks, stored, now) : null;
  const full = ui?.recap?.d === d && ui.recap.full && !!ui.recap.text &&
    (!latest || (recap.d === d && recap.full && recap.text === ui.recap.text &&
      status.razbor?.d === d && status.razbor.full && eq(deployed?.recap, recap)));
  expect(full, recapBy, 'полный разбор и его текст');
  const matched = Object.keys(picks).filter(id => Number.isFinite(stored[id]?.tot) && eq(stored[id], ui?.calc[id])).length;
  const total = Object.keys(picks).reduce((sum, id) => sum + (Number.isFinite(stored[id]?.tot) ? stored[id].tot : 0), 0);
  const sameGame = !n || (g && result && ['gf','ga','o','h','x'].every(k => result[k] === g[k]));
  expect(sameGame, scoresBy, 'матч в результатах');
  expect(ui && count(stored) === n && count(ui.calc) === n && matched === n && ui.errors === 0,
    scoresBy, 'индивидуальные очки и вклад в рейтинг');
  expect(deployed && eq(deployed.results[d], result), scoresBy, 'очки в версии рабочего бота');
  if (latest) {
    expect(status.razbor?.d === d && status.razbor.sent, recapBy, 'отметка отправки разбора');
  }
  const f = status.forecast;
  if (latest && !(f?.d > d && constOf(html, 'CAL').some(c => c[0] === f.d && c[0] === ufa(now).slice(0, 10)))) {
    expect(f?.d === d && f.closed === n && f.scored === n && f.missing === 0, scoresBy, 'покрытие прогнозов на сервере');
    expect(!n || (f?.d === d && f.sent), scoresBy, 'отметка отправки итогов');
  } else {
    expect(Object.hasOwn(seal, d), scoresBy, 'нет данных для подтверждения нуля прогнозов');
    notes.push('счётчики бота относятся к более поздней игре');
  }

  const runs = plan.runs.filter(r => r.start >= next(d) && r.start < next(d) + day);
  const manual = [...new Set(runs.filter(r => r.manual).map(r => r.task))];
  const matchedAt = Math.min(...runs.filter(r => r.stages.includes('match')).map(r => r.start));
  const scored = !n || runs.some(r => r.start >= matchedAt && r.stages.includes('score'));
  if (manual.length) notes.push('ручной запуск или повтор в этот день — ' + manual.join(', '));
  if (next(d) < plan.enabled) notes.push('игра до введения правила, автоматический цикл не подтверждаем');
  else {
    expect(Number.isFinite(matchedAt), scoresBy, 'нет автоматического внесения матча');
    expect(scored, scoresBy, 'нет автоматического расчёта очков после сбора');
    expect(!manual.length, scoresBy, 'проверить ручное вмешательство');
  }
  if (plan.inactive.length) errors.push('отключены задачи — ' + plan.inactive.join(', '));
  const report = { d, errors, pending, notes, skaters: rows.length, full: !!full, matched, closed: n, total };
  // При отставании сервера проверяем, что main уже даёт правильные очки и текст разбора.
  if (checkDelay && latest && errors.length && mainReady && sameGame && !manual.length && !plan.inactive.length &&
      Number.isFinite(matchedAt) && scored && next(d) >= plan.enabled &&
      recap.d === d && recap.full && recap.text && count(stored) === n &&
      (f?.d === d ? f.closed === n : Object.hasOwn(seal, d))) {
    const fresh = await calculate(html, d, picks, stored, now);
    report.wait = fresh.recap?.d === d && fresh.recap.full && fresh.recap.text === recap.text &&
      !fresh.errors && count(fresh.calc) === n &&
      Object.keys(picks).every(id => Number.isFinite(stored[id]?.tot) && eq(stored[id], fresh.calc[id]));
  }
  return report;
}

// Страница становится доступна до двух опросов новой версии процессом бота.
// Только свежий сигнал штатной смены. При матче, сбое или старом статусе не ждём.
function switching({status, live, now}, html) {
  const sync = status.version_sync;
  if (!['current', 'checking', 'busy'].includes(sync?.state)) return false;
  const age = now - sync.checked * 1000;
  const version = html.match(/const APP_VERSION="([\d.]+)"/)?.[1];
  return age >= -5000 && age <= 75000 && version && status.version === version &&
    live.includes('const APP_VERSION="' + version + '"') && status.bot_version && status.bot_version !== version &&
    (sync.state === 'current' || now - sync.since * 1000 <= 600000);
}

const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

// Сразу после автосбора зелёная проверка и серверный cron могут ещё не успеть за main.
// Ждём только отставание по конкретному матчу и только при подтверждённом старом коммите.
async function audit(source, run, load, calculate = offline,
    sleep = pause, clock = Date.now) {
  const { plan, results, recap } = source, d = plan.days.at(-1);
  let switchDeadline;
  async function readServer() {
    let data = await load();
    while (switching(data, source.html)) {
      switchDeadline ??= clock() + 90000;
      const left = switchDeadline - clock();
      if (left <= 0) break;
      await sleep(Math.min(10000, left));
      data = await load();
    }
    return data;
  }
  let snapshot = await readServer();
  const deadline = snapshot.now + 7 * 60000;
  const behind = () => snapshot.deployed?.behind && (snapshot.status.last_game < d ||
    !eq(snapshot.deployed.recap, recap) || !eq(snapshot.deployed.results[d], results[d]));
  const automatic = run?.head_branch === 'main' && run.conclusion === 'success' && run.run_attempt === 1 &&
    ['schedule', 'workflow_run', 'push'].includes(run.event);
  async function inspectAll(checkDelay) {
    const reports = [];
    for (const date of plan.days) {
      reports.push(await inspect(date, { ...source, ...snapshot }, calculate, checkDelay && !reports.some(r => r.errors.length)));
    }
    return reports;
  }
  let reports = await inspectAll(automatic && behind());
  if (reports.at(-1)?.wait) {
    const picks = snapshot.seal[d];
    while (behind() && eq(snapshot.seal[d], picks)) {
      const left = deadline - clock();
      if (left <= 0) break;
      await sleep(Math.min(30000, left));
      snapshot = await readServer();
    }
    reports = await inspectAll(false);
  }
  return { now: snapshot.now, reports };
}

async function get(url, headers = {}, request = fetch, sleep = pause) {
  for (let attempt = 0; attempt < 2; attempt++) {
    if (attempt) await sleep(10000);
    try {
      const res = await request(url, { method: 'GET', headers: { ...headers, 'Cache-Control': 'no-cache' },
        signal: AbortSignal.timeout(20000), redirect: 'error' });
      if (res.ok) return await res.text();
    } catch { /* Не печатаем ответ, URL и заголовки. */ }
  }
  throw Error('GET');
}

function report(line) {
  console.log(line);
  if (process.env.GITHUB_STEP_SUMMARY) fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, line + '\n\n');
}

async function main() {
  const html = read('index.html'), league = json('.github/data/league-games.json');
  if (process.argv[2] === '--plan') {
    const days = dates(html, league, Date.now());
    if (!days.length) return report('Нет матчей для послематчевой сверки в этом окне.');
    const plan = await history(async path => JSON.parse(await get('https://api.github.com/repos/' +
      process.env.GITHUB_REPOSITORY + '/' + path, { Authorization: 'Bearer ' + process.env.GH_TOKEN })), days);
    fs.writeFileSync(process.argv[3], JSON.stringify(plan));
    fs.appendFileSync(process.env.GITHUB_OUTPUT, 'due=true\n');
    return;
  }
  const plan = json(process.argv[2]);
  const host = read('.github/server/host.txt').trim();
  if (!/^https:\/\/[A-Za-z0-9.-]+$/.test(host)) throw Error('host');
  const run = process.env.GITHUB_EVENT_NAME === 'workflow_run' && process.env.GITHUB_RUN_ATTEMPT === '1' &&
    json(process.env.GITHUB_EVENT_PATH).workflow_run;
  const results = json('.github/data/results.json'), recap = json('.github/data/razbor.json');
  const { now, reports } = await audit({ html, league, results, recap, plan }, run, async () => {
    const [live, picks, bot] = await Promise.all(['/', '/api/public/seal', '/api/public/status'].map(path => get(host + path)));
    const status = JSON.parse(bot), seal = JSON.parse(picks), now = Date.now();
    if (!record(seal) || !Number.isFinite(status.now) || Math.abs(now - status.now * 1000) > 120000) throw Error('stale');
    return { live, seal, status, now, deployed: deployedData(status.commit) };
  });
  report('## Послематчевая сверка · ' + ufa(now).replace('T', ' ') + ' по Уфе');
  for (const a of reports) {
    const d = a.d;
    const state = a.errors.length ? 'Ошибка' : a.pending.length ? 'Ожидание' : 'Данные совпали';
    report('**' + d + ' · ' + state + '** · строк протокола ' + a.skaters +
      ' · полный разбор ' + (a.full ? 'есть' : 'не подтверждён') +
      ' · совпало начислений ' + a.matched + '/' + a.closed + ' · сумма ' + a.total);
    for (const note of a.notes) report('- ' + note);
    if (a.pending.length) report('- До контрольного срока ожидаем — ' + a.pending.join(', '));
    if (a.errors.length) {
      report('- Расхождения — ' + a.errors.join(', '));
      console.error('::error::' + d + ' — ' + a.errors.join(', '));
      process.exitCode = 1;
    }
  }
}

module.exports = { dates, history, inspect, audit, get };
if (require.main === module) main().catch(e => {
  const why = { GET: 'нет свежего ответа источника после двух попыток', stale: 'устаревший или неполный ответ сервера',
    history: 'неполная история GitHub', workflow: 'не найдена задача сверки' };
  console.error('::error::Сверка не завершена — ' + (why[e.message] || 'проверьте формат данных и запуск браузера'));
  process.exitCode = 1;
});
