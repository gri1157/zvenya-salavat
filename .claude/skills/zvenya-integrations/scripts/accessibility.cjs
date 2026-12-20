// Проверка интерфейса на локальном коде и тестовой учётной записи, без обращения к Telegram.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const { chromium } = require('playwright');
const { AxeBuilder } = require('@axe-core/playwright');
const ru = require('axe-core/locales/ru.json');

const root = path.resolve(__dirname, '../../../..');
const output = process.argv[2];
if (!output || output.startsWith('-') || process.argv.slice(3).some(x => x !== '--strict')) {
  console.error('Укажите каталог отчёта. Допустимый флаг — --strict.');
  process.exit(2);
}
const html = '<!doctype html><html lang="ru"><head><meta charset="utf-8">' +
  '<meta name="viewport" content="width=device-width, initial-scale=1"></head><body>' +
  fs.readFileSync(path.join(root, 'index.html'), 'utf8') + '</body></html>';
const report = { version: html.match(/const APP_VERSION="([\d.]+)"/)[1], axe: require('axe-core').version, screens: [] };
const teams = { sal: 'Салават', toros: 'Торос', tolpar: 'Толпар', days: 'Матчи дня' };
const tabs = { home: 'Обзор', games: 'Матчи', mail: 'Рассылки', system: 'Система' };
const profiles = [390, 320].flatMap(width => ['light', 'dark'].map(theme =>
  ({width, height: width === 390 ? 844 : 680, theme})));
const rules = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

async function scan(page, profile, name) {
  // Дождаться смены темы и перемещения цветной подложки выбранной команды.
  await page.evaluate(async () => {
    const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
    await document.fonts.ready;
    await frame();
    await frame();
    const changes = document.getAnimations().filter(a =>
      a.playState === 'running' && a.effect.getComputedTiming().endTime <= 1200);
    await Promise.race([Promise.allSettled(changes.map(a => a.finished)), new Promise(resolve => setTimeout(resolve, 1300))]);
    await frame();
  });
  const metrics = await page.evaluate(() => ({
    width: document.documentElement.scrollWidth,
    viewport: document.documentElement.clientWidth,
    text: document.body.innerText.trim().length,
    theme: document.documentElement.dataset.zt || (document.documentElement.classList.contains('dark') ? 'dark' : 'light')
  }));
  assert.equal(metrics.theme, profile.theme);
  assert.equal(metrics.viewport, profile.width);
  assert(metrics.text > 10, 'Пустой экран');
  const results = await new AxeBuilder({ page }).withTags(rules).analyze();
  assert(results.passes.length > 0, 'Не удалось получить результаты axe-core');
  // Не включаем HTML, адрес страницы, пользовательские данные и сетевые заголовки.
  const problems = results.violations.map(v => ({
    id: v.id, help: ru.rules[v.id]?.help || v.help, impact: v.impact, count: v.nodes.length,
    examples: v.nodes.slice(0, 3).map(n => n.target.join(' > ').slice(0, 140)),
    contrast: v.nodes.flatMap(n => n.any.concat(n.all).map(c => c.data?.contrastRatio))
      .filter(r => typeof r === 'number' && Number.isFinite(r))
  }));
  const overflow = Math.max(0, metrics.width - metrics.viewport);
  report.screens.push({ name, width: profile.width, theme: profile.theme, overflow,
    problems, manual: results.incomplete.map(v => v.id) });
  console.log(`${profile.width} · ${profile.theme} · ${name} · правил с замечаниями ${problems.length} · выход за границу ${overflow} px`);
}

async function testPage(browser, profile, ui, auth, run) {
  const { width, height, theme } = profile;
  const ctx = await browser.newContext({ viewport: {width, height}, isMobile: true, hasTouch: true,
    colorScheme: theme, reducedMotion: 'reduce', locale: 'ru-RU', timezoneId: 'Asia/Yekaterinburg', serviceWorkers: 'block' });
  const errors = [];
  try {
    await ctx.addInitScript(({ ui, theme, initData }) => {
      const noop = () => {};
      localStorage.setItem('zv-ui', ui);
      localStorage.setItem('zv-onb', '1');
      localStorage.setItem('zv-theme', theme);
      localStorage.setItem('zv-lang', 'ru');
      if (ui === 'pro') localStorage.setItem('zv-pro', 'yes');
      window.Telegram = { WebApp: { initData, colorScheme: theme, initDataUnsafe: { user: { id: 900, first_name: 'Тест' } },
        ready: noop, expand: noop, onEvent: noop, setBackgroundColor: noop, setHeaderColor: noop, disableVerticalSwipes: noop,
        HapticFeedback: { selectionChanged: noop, impactOccurred: noop, notificationOccurred: noop },
        BackButton: { show: noop, hide: noop, onClick: noop } } };
    }, { ui, theme, initData: auth ? auth.owner : 'test-only' });
    // Разрешены только два GET на одноразовый стенд. Остальные ответы строятся в памяти.
    await ctx.route('**/*', async route => {
      const req = route.request(), url = new URL(req.url()), key = url.pathname;
      if (auth) {
        if (url.origin === 'https://owner.test' && ['/api/owner', '/api/owner/state'].includes(key) && req.method() === 'GET') {
          const response = await route.fetch({url: auth.server + key + url.search, maxRedirects: 0});
          if (!response.ok()) errors.push('Стенд владельца');
          return route.fulfill({response});
        }
        if (req.url() === 'https://telegram.org/js/telegram-web-app.js') {
          return route.fulfill({contentType: 'application/javascript', body: '/* Локальный Telegram */'});
        }
        if (req.method() !== 'GET') errors.push('Попытка записи');
        return route.abort();
      }
      if (url.origin !== 'https://zvenya.test') return route.abort();
      if (key === '/') return route.fulfill({contentType: 'text/html; charset=utf-8', body: html});
      if (key === '/api/public/matchdays') {
        const day = new Date(Date.now()+5*3600000).toISOString().slice(0,10);
        return route.fulfill({json:{days:{[day]:[[['16:30','Салават Юлаев','Адмирал','Уфа',
          [[2,1],'ОТ',[[1,0],[0,0],[0,1],[1,0]],[34,22],[],false]]],[['','Торос','Молот','',null]],[]]}}});
      }
      const json = key === '/api/me' ? {id: '900', pro: 'yes', fav: []} :
        key === '/api/leagues' ? {leagues: []} : key === '/api/public/chats' ? {tabs: {}} :
        key.startsWith('/api/c/') ? {docs: []} : {};
      return route.fulfill({json});
    });
    const page = await ctx.newPage();
    page.setDefaultTimeout(9000);
    page.on('pageerror', () => errors.push('Ошибка страницы'));
    await run(page);
    assert.deepEqual(errors, []);
  } finally { await ctx.close(); }
}

async function inspect(browser, profile, auth) {
  await testPage(browser, profile, 'lite', null, async p => {
    await p.goto('https://zvenya.test/#games');
    await p.locator('#v-games:visible').waitFor();
    for (const [key,label] of Object.entries(teams)) {
      const button = `#v-games button[data-team="${key}"]`;
      await p.locator(button).tap();
      await p.locator(button+'[aria-pressed="true"]').waitFor();
      if (key === 'days') await p.locator('#dayView .d-our summary').tap();
      await scan(p, profile, 'Матч · '+label);
    }
    await p.goto('https://zvenya.test/#game');
    await p.locator('#v-game:visible #gameBody:not(:empty)').waitFor();
    await scan(p, profile, 'Прогнозы');
  });
  await testPage(browser, profile, 'pro', null, async p => {
    await p.goto('https://zvenya.test/#match-tactics');
    await p.locator('#v-tactics .tb-scene').waitFor();
    await scan(p, profile, 'Pro · Тактика');
    await p.goto('https://zvenya.test/#match-dynamics');
    const dyn=p.locator('#v-dynamics');
    await dyn.locator('.phone[open] .page').waitFor();
    if(await dyn.locator('[data-a="heat"]').count()){
      await dyn.locator('[data-a="heat"]').tap();
      await scan(p,profile,'Pro · Тепловая карта');
      if(await dyn.locator('.hm-ice').count()){
        await dyn.locator('.hm-ice').focus();
        await p.keyboard.press('ArrowRight');
        await dyn.locator('.hm-detail').waitFor();
        await scan(p,profile,'Pro · Выбранный бросок');
      }
    }
  });
  await testPage(browser, profile, 'owner', auth, async p => {
    await p.goto(auth.url);
    for (const [key,label] of Object.entries(tabs)) {
      const tab = `#tabs [data-act="go:${key}"]`;
      await p.locator(tab).tap();
      await p.locator(tab+'[aria-current="page"]').waitFor();
      await scan(p, profile, 'Владелец · '+label);
    }
  });
}

function saveReport() {
  const cases = report.screens;
  const count = cases.filter(s => s.problems.length > 0 || s.overflow > 0).length;
  const grouped = new Map();
  for (const row of cases) for (const v of row.problems) {
    if (!grouped.has(v.id)) grouped.set(v.id, { ...v, screens: [] });
    grouped.get(v.id).screens.push(row.name + ' ' + row.width + ' ' + (row.theme === 'light' ? 'светлая' : 'тёмная'));
  }
  const lines = [
    '# Доступность приложения «Звенья Салавата»', '',
    `Версия ${report.version} · axe-core ${report.axe} · ${new Date().toISOString().slice(0,10)}`, '',
    `Проверено состояний — ${cases.length}. Замечания есть в ${count}. Повторяющиеся проблемы на разных экранах учтены отдельно.`,
    'Данные тестовые. Автоматическая проверка охватывает часть критериев WCAG A и AA. Сценарии с экранным диктором и жестами требуют ручной проверки.', '',
    '| Экран | Размер и тема | Правила с замечаниями | Выход за край |', '|---|---|---|---|',
    ...cases.map(s => `| ${s.name} | ${s.width} px, ${s.theme==='light'?'светлая':'тёмная'} | ${s.problems.map(v=>v.id).join(', ') || 'нет'} | ${s.overflow} px |`), ''
  ];
  for (const v of [...grouped.values()].sort((a,b) => b.screens.length-a.screens.length)) {
    lines.push('## ' + v.help, '', `Правило ${v.id}. Затронуто состояний — ${v.screens.length}.`, '');
    if (v.id==='color-contrast') lines.push('Проверьте сочетание цветов текста и фона. Для обычного текста требуется контраст не ниже 4,5 к 1, для крупного — 3 к 1.', '');
    if (v.id==='label-content-name-mismatch') lines.push('Сравните видимую подпись кнопки с её доступным именем. Включите видимую подпись целиком в имя для голосового управления.', '');
    const seen = new Set();
    for (const row of cases) {
      const problem = row.problems.find(x => x.id===v.id);
      if (!problem || seen.has(row.name + row.theme)) continue;
      seen.add(row.name + row.theme);
      const ratio = problem.contrast.length ? ' · минимальный контраст ' + Math.min(...problem.contrast).toLocaleString('ru-RU') + ' к 1' : '';
      lines.push(row.name+' · '+ (row.theme==='light'?'светлая':'тёмная') + ' · '+row.width+' px'+ratio, '',
        ...problem.examples.map(selector=>'    '+selector), '');
    }
  }
  lines.push('Полный список проверок с неопределённым результатом приведён в поле manual файла accessibility.json.');
  const raw = JSON.stringify(report,null,2);
  assert(!/QA_PRIVATE|open=|auth_date|initData|X-Tg-Init/i.test(raw), 'Недопустимые данные в отчёте');
  fs.mkdirSync(output, {recursive:true});
  fs.writeFileSync(path.join(output, 'accessibility.json'), raw+'\n');
  fs.writeFileSync(path.join(output, 'Доступность.md'), lines.join('\n')+'\n');
  if (count && process.argv.includes('--strict')) process.exitCode = 1;
}

(async () => {
  const browser = await chromium.launch();
  try {
    const svc = spawn('python3', ['-B','-u',path.join(root,'.claude/skills/zvenya-app/scripts/owner-fixture.py')],
      { stdio:['pipe','pipe','inherit'], env: {PATH:process.env.PATH,PYTHONUTF8:'1'} });
    const end = once(svc,'close');
    try {
      let auth;
      for await (const line of createInterface({input:svc.stdout})) {
        if (line.startsWith('{"server"')) { auth = JSON.parse(line); break; }
      }
      assert(auth && /^http:\/\/127\.0\.0\.1:\d+$/.test(auth.server) && new URL(auth.url).origin==='https://owner.test');
      for (const profile of profiles) await inspect(browser, profile, auth);
      // При старте сезона раздел может ожидать протоколы или координаты.
      const first=report.screens.filter(s=>s.width===profiles[0].width&&s.theme===profiles[0].theme);
      const heat=first.filter(s=>['Pro · Тепловая карта','Pro · Выбранный бросок'].includes(s.name));
      assert.equal(first.length,10+heat.length);
      for(const profile of profiles){
        const cases=report.screens.filter(s=>s.width===profile.width&&s.theme===profile.theme);
        assert.deepEqual(cases.map(s=>s.name),first.map(s=>s.name));
      }
    } finally { svc.stdin.end('\n'); assert.equal((await end)[0],0); }
  } finally { await browser.close(); }
  saveReport();
})().catch(err => {
  console.error(String(err.stack||err).replace(/open=[\w-]+/g,'open=***').slice(0,650));
  process.exitCode = 2;
});
