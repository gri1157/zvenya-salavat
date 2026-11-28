// Разведка 2: полные таблицы ВХЛ (есть ли «показать ещё») и страницы статистики МХЛ с фильтрами.
const { chromium } = require('playwright');
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36';
async function dump(p, url) {
  const r = { url };
  try {
    await p.goto(url, { waitUntil: 'networkidle', timeout: 90000 });
    await p.waitForTimeout(2500);
    Object.assign(r, await p.evaluate(() => ({
      final: location.href, title: document.title,
      tables: [...document.querySelectorAll('table')].map(t => [...t.rows].map(x => [...x.cells].map(c => c.innerText.replace(/\s+/g, ' ').trim()))).filter(t => t.length > 1 && t[0].length > 3),
      links: [...new Set([...document.querySelectorAll('a[href]')].map(a => a.getAttribute('href')))].filter(h => /stat|tolpar|roster|sostav|players\/\d/i.test(h)).slice(0, 200),
      buttons: [...document.querySelectorAll('button,.btn,[class*=more],[class*=load]')].map(b => (b.innerText || '').trim().slice(0, 40)).filter(Boolean).slice(0, 40),
      selects: [...document.querySelectorAll('select')].map(s => [...s.options].slice(0, 80).map(o => [o.value, o.text.trim()])),
    })));
  } catch (e) { r.err = String(e).slice(0, 300) }
  return r;
}
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ locale: 'ru-RU', userAgent: UA, viewport: { width: 1400, height: 900 } });
  const out = [];
  for (const u of ['https://www.vhlru.ru/stats/players/1430/all/15531/', 'https://mhl.khl.ru/stat/players/', 'https://mhl.khl.ru/stat/teams/', 'https://mhl.khl.ru/teams/tolpar/']) out.push(await dump(p, u));
  // ссылки статистики МХЛ с текущим сезоном → пробуем найти клубный фильтр
  const sl = (out[1].selects || []).flat().map(o => o[0]).filter(v => /\/stat\/players\/\d+/.test(v)).slice(0, 2);
  for (const v of sl) out.push(await dump(p, new URL(v, 'https://mhl.khl.ru/').href));
  console.log(JSON.stringify(out));
  await b.close();
})();
