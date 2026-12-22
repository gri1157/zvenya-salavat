// Только диагностика. Допустимые цепочки ограничены в chain и gate.yml.
const fs = require('node:fs');
const { constOf, missing, needsStandings } = require('./match_fetch.js');
const { todo } = require('../khl/khl_protocols.js');

const writers = ['league', 'match', 'khl-protocols', 'myscore', 'farm', 'season', 'so'];
const ufa = ms => new Date(ms + 5 * 3600e3).toISOString();

function available(job, runs, now) {
  // В этой группе GitHub оставляет только одну ожидающую задачу. Не вытесняем её.
  // Перед разбором и расчётом также ждём окончания записи в index.html.
  const group = writers.includes(job) ? writers : [...writers, job];
  return !runs.some(run => {
    const path = run.path?.split('/').pop()?.replace(/\.yml$/, '');
    if (!group.includes(path)) return false;
    if (run.status !== 'completed') return true;
    const elapsed = now - Date.parse(run.updated_at);
    // Учитываем промежуток между коммитом, workflow_run и чтением нового main.
    return !Number.isFinite(elapsed) || elapsed < 5 * 60000 || (path === job && elapsed < 45 * 60000);
  });
}

async function plan({ html, need, league, recap, results, runs, seal, now }) {
  const local = ufa(now), today = local.slice(0, 10);
  const first = ufa(now - 3 * 86400e3).slice(0, 10);
  // Даём закончить игру после полуночи. Сегодняшний матч никогда не собираем.
  if (local.slice(11, 16) < '04:30') return [];
  const pending = missing(html, today);
  const absent = pending.find(g => g.d >= first);
  const ready = job => available(job, runs, now) ? [job] : [];
  if (absent) {
    const saved = Object.values(league.g || {}).some(g => g.d === absent.d &&
      (absent.h ? g.h : g.a) === 'Салават Юлаев' && (absent.h ? g.a : g.h) === absent.o);
    // Сначала обновляем отстающую таблицу. После league сборщик запустится сам.
    if (saved) return ready(needsStandings(html, pending) ? 'league' : 'match');
    // Повторно используем подтверждённую дату даже при неизменившемся need.json.
    if (need['нет_в_приложении']?.includes(absent.d)) return ready('league');
    return [];
  }
  const games = constOf(html, 'GAMES');
  const game = games.at(-1), d = game?.d;
  if (!d || d < first || d >= today) return [];
  const jobs = [];
  const needsProtocol = todo(html, today).includes(d);
  if (needsProtocol) jobs.push(...ready('khl-protocols'));
  // Протокол сохраняет разбор и запускает расчёт. После 15:20 действует резерв score.js.
  if (needsProtocol && now < Date.parse(d + 'T15:20:00+05:00') + 86400e3) return jobs;
  if (!needsProtocol && (recap.d !== d || !recap.full)) jobs.push(...ready('razbor'));
  if (available('score', runs, now)) {
    let picks;
    try { picks = await seal(d); }
    catch {
      // Ошибка сервера прогнозов не должна задерживать протокол или разбор.
      if (!jobs.length) throw Error('Не удалось проверить закрытые прогнозы');
      console.warn('::warning::Закрытые прогнозы недоступны. Проверим очки при следующем запуске.');
      return jobs;
    }
    const saved = results[d]?.s || {};
    if (Object.keys(picks).some(pid => !Object.hasOwn(saved, pid))) jobs.push('score');
  }
  return jobs;
}

async function closed(day) {
  const host = fs.readFileSync('.github/server/host.txt', 'utf8').trim();
  if (!/^https:\/\/[A-Za-z0-9.-]+$/.test(host)) throw Error('Некорректный адрес приложения');
  const res = await fetch(host + '/api/public/seal', {
    redirect: 'error', signal: AbortSignal.timeout(15000), headers: { 'Cache-Control': 'no-cache' }
  });
  if (!res.ok) throw Error('Не удалось проверить число прогнозов, HTTP ' + res.status);
  let data;
  try { data = await res.json(); }
  catch { throw Error('Некорректный ответ при проверке прогнозов'); }
  return data[day] || {};
}

// Только фиксированные локальные workflows. Каждый читает main после предшественника.
function chain(jobs) {
  const stages = ['league', 'match', 'khl-protocols', 'score'];
  if (jobs.length === 1 && stages.includes(jobs[0])) return stages.slice(stages.indexOf(jobs[0]));
  if (['[]','["razbor"]','["razbor","score"]','["khl-protocols","score"]'].includes(JSON.stringify(jobs))) return jobs;
  throw Error('Недопустимый план восстановления');
}

async function main() {
  const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));
  const jobs = chain(await plan({
    html: fs.readFileSync('index.html', 'utf8'),
    need: read('.github/data/need.json'), league: read('.github/data/league-games.json'),
    recap: read('.github/data/razbor.json'), results: read('.github/data/results.json'),
    runs: read(process.argv[2]).workflow_runs, seal: closed, now: Date.now()
  }));
  console.log(jobs.length ? 'Нужен резервный запуск ' + jobs.join(', ') : 'Резервный запуск не требуется');
  fs.appendFileSync(process.env.GITHUB_OUTPUT, 'jobs=' + JSON.stringify(jobs) + '\n');
}

module.exports = { plan, available, chain };
if (require.main === module) main().catch(e => { console.error(e.message); process.exitCode = 1; });
