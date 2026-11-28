// Разведка 3: ВХЛ с прокруткой и по амплуа; МХЛ — фильтр по клубу Толпар.
const { chromium } = require('playwright');
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36';
const grab = p => p.evaluate(() => ({
  final: location.href, title: document.title,
  tables: [...document.querySelectorAll('table')].map(t => [...t.rows].map(x => [...x.cells].map(c => c.innerText.replace(/\s+/g, ' ').trim()))).filter(t => t.length > 1 && t[0].length > 3),
  selects: [...document.querySelectorAll('select')].map(s => ({ name: s.name, id: s.id, o: [...s.options].map(o => [o.value, o.text.trim()]) })),
}));
async function dump(p, url, scroll) {
  const r = { url };
  try {
    await p.goto(url, { waitUntil: 'networkidle', timeout: 90000 });
    await p.waitForTimeout(2000);
    if (scroll) for (let k = 0; k < 8; k++) { await p.mouse.wheel(0, 4000); await p.waitForTimeout(800) }
    Object.assign(r, await grab(p));
  } catch (e) { r.err = String(e).slice(0, 300) }
  return r;
}
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ locale: 'ru-RU', userAgent: UA, viewport: { width: 1400, height: 900 } });
  const out = [];
  out.push(await dump(p, 'https://www.vhlru.ru/stats/players/1430/all/15531/', true));
  for (const k of ['forwards', 'defenses', 'goalies', 'skaters']) out.push(await dump(p, `https://www.vhlru.ru/stats/players/1430/${k}/15531/`));
  const m = await dump(p, 'https://mhl.khl.ru/stat/players/1440/forwards/');
  out.push({ url: m.url, final: m.final, selects: m.selects, n: (m.tables || []).map(t => t.length) });
  const team = (m.selects || []).flatMap(s => s.o).find(o => /Толпар/.test(o[1]));
  out.push({ team });
  if (team) {
    for (const k of ['forwards', 'defenses', 'goalies']) {
      for (const u of [`https://mhl.khl.ru/stat/players/1440/${k}/${team[0]}/`, `https://mhl.khl.ru/stat/players/1440/${k}/?team=${team[0]}`]) {
        const r = await dump(p, u); out.push({ url: u, final: r.final, err: r.err, tables: (r.tables || []).map(t => t.slice(0, 40)) });
      }
    }
    // через сам фильтр на странице
    try {
      await p.goto('https://mhl.khl.ru/stat/players/1440/forwards/', { waitUntil: 'networkidle', timeout: 90000 });
      const sel = await p.$$('select'); for (const s of sel) { const has = await s.evaluate((e, v) => [...e.options].some(o => o.value === v), team[0]); if (has) await s.selectOption(team[0]) }
      const btn = await p.$('text=Показать'); if (btn) { await btn.click(); await p.waitForLoadState('networkidle'); await p.waitForTimeout(2000) }
      const r = await grab(p); out.push({ via: 'form', final: r.final, tables: r.tables.map(t => t.slice(0, 40)) });
    } catch (e) { out.push({ via: 'form', err: String(e).slice(0, 300) }) }
  }
  console.log(JSON.stringify(out));
  await b.close();
})();
