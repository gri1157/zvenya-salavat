// Автопроверка приложения без ИИ.
// Запуск: node .github/qa/check.js [путь к index.html] [папка для скриншотов]
// Проверяет: ошибки страницы, selfChecks(), горизонтальную прокрутку на 390 px во всех вкладках Lite и Pro.
// Печатает JSON и выходит с кодом 1, если есть проблемы.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const src = path.resolve(process.argv[2] || 'index.html');
const shots = process.argv[3] || '';
const LITE = ['game', 'games', 'board', 'league', 'players', 'table', 'leaders']; // 5 вкладок + старые ссылки
const PRO = ['match', 'match-tactics', 'match-dynamics', 'match-post', 'team', 'plr', 'gk', 'opp', 'club', 'club-agent', 'club-model', 'league'];

(async () => {
  let html = fs.readFileSync(src, 'utf8');
  if (!/^\s*<!doctype/i.test(html)) html = '<!doctype html><html lang="ru"><head><meta charset="utf-8"></head><body>' + html + '</body></html>';
  const url = 'https://checks.test/';
  const res = { file: src, errors: [], failedChecks: [], overflow: [], ok: true };
  const b = await chromium.launch();
  const pg = await b.newPage({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block', offline: true });
  pg.setDefaultTimeout(8000);
  await pg.addInitScript(() => localStorage.setItem('zv-onb', '1'));
  const selectMode = async ui => {
    await pg.locator(`[data-uiset="${ui}"]`).click();
    await pg.waitForFunction(mode => document.documentElement.dataset.ui === mode, ui);
  };
  pg.on('pageerror', e => res.errors.push(e.message));
  // Для всех сборщиков один локальный документ в памяти. Внешние запросы
  // не получают ни доступа к сети, ни HTML приложения вместо ожидаемого JSON.
  await pg.context().route('**/*', route => {
    const request = route.request();
    const target = new URL(request.url());
    target.hash = '';
    if (request.isNavigationRequest() && request.method() === 'GET' && target.href === url)
      return route.fulfill({body: html, contentType: 'text/html; charset=utf-8'});
    return route.abort();
  });
  await pg.goto(url + '#board');
  await pg.waitForTimeout(800);
  try {
    res.failedChecks = await pg.evaluate(() => (typeof selfChecks === 'function' ? selfChecks() : [{ok:false,n:'нет функции selfChecks'}]).filter(c => !c.ok).map(c => c.n ? [c.n,c.d].filter(Boolean).join(' — ') : c.t || c.name || JSON.stringify(c)));
  } catch (e) { res.errors.push('selfChecks: ' + e.message); }
  const ice = await pg.evaluate(() => {
    const bad = [];
    for (const [d,,,,rows] of AH) for (const [id, sec] of rows || []) {
      if ((sec != null) !== toiOK(d,id)) bad.push('подмена времени ' + d);
    }
    if (AHS.some((x,i) => x.gp && x.avg !== tSec(RAW[i][8]))) bad.push('среднее время игрока');
    const a=alertsTG(), b=alertsTG();
    if (JSON.stringify(a)!==JSON.stringify(b) || new Set(a.items.map(x=>x.k)).size!==a.items.length)
      bad.push('повтор или изменение ключа тревоги');
    const log=plog(a.d);
    for (const item of a.items) if (item.k.startsWith('toi:')) {
      const id=Number(item.k.split(':')[1]);
      if (log[id].slice(-5).some(x=>x.t==null || !toiOK(x.d,id))) bad.push('тревога по неполным сменам');
    }
    return bad;
  });
  res.failedChecks.push(...ice);
  // «Моя игра»: срок приёма прогнозов берётся из CAL, поэтому сыгранные матчи должны там оставаться
  const noCal = await pg.evaluate(() => GAMES.filter(g => g.d >= '2026-11-16' && !CAL.some(c => c[0] === g.d && /^\d\d:\d\d$/.test(c[1]))).map(g => g.d)).catch(e => [e.message]);
  if (noCal.length) res.failedChecks.push('в CAL нет сыгранных матчей или времени их начала: ' + noCal.join(', '));
  for (const [ui, views] of [['lite', LITE], ['pro', PRO]]) {
    await pg.goto(url + '#board');
    await pg.waitForTimeout(400);
    await selectMode(ui);
    for (const v of views) {
      await pg.goto(url + '#' + v);
      await pg.waitForTimeout(350);
      const w = await pg.evaluate(() => document.documentElement.scrollWidth);
      if (w > 391) res.overflow.push(`${ui}/${v}: ширина ${w}`);
      if (shots) { fs.mkdirSync(shots, { recursive: true }); await pg.screenshot({ path: path.join(shots, `${ui}-${v}.png`) }); }
    }
  }
  // Lite: вкладка «Лига» показывает таблицу и лидеров КХЛ вместе
  await pg.goto(url + '#board');
  await selectMode('lite');
  await pg.goto(url + '#league');
  await pg.waitForTimeout(350);
  const lg = await pg.evaluate(() => ['v-table', 'v-leaders'].every(id => !document.getElementById(id).hidden) && !!document.querySelector('nav a[href="#league"][aria-current="page"]'));
  if (!lg) res.failedChecks.push('Lite: вкладка «Лига» не показывает таблицу и лидеров');
  // Клуб: Генменеджер и Агент (бывшие роли) + диалог поиска по регламенту
  for (const role of ['club', 'club-agent']) {
    await pg.goto(url + '#board');
    await selectMode('pro');
    await pg.goto(url + '#' + role);
    await pg.waitForTimeout(400);
    const w = await pg.evaluate(() => document.documentElement.scrollWidth);
    if (w > 391) res.overflow.push(`pro/${role}: ширина ${w}`);
    const hasBtn = await pg.locator('[data-regopen]:visible').count();
    if (!hasBtn) res.failedChecks.push(`нет кнопки регламента в роли ${role}`);
    if (shots) { fs.mkdirSync(shots, { recursive: true }); await pg.screenshot({ path: path.join(shots, `pro-${role}.png`) }); }
  }
  await pg.locator('[data-regopen]:visible').first().click();
  await pg.locator('#regBox').waitFor();
  await pg.waitForTimeout(300);
  const regOk = await pg.evaluate(() => typeof regSearch === 'function' && !!REG && REG.a.length > 100);
  if (!regOk) res.failedChecks.push('поиск по регламенту не работает');
  await b.close();
  res.ok = !res.errors.length && !res.failedChecks.length && !res.overflow.length;
  console.log(JSON.stringify(res, null, 1));
  process.exit(res.ok ? 0 : 1);
})();
