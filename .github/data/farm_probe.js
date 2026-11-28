// Разведка: какие таблицы и ссылки отдают сайты ВХЛ (Торос) и МХЛ (Толпар). Только для настройки сборщика.
const { chromium } = require('playwright');
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36';
async function dump(p, url) {
  const r = { url };
  try {
    await p.goto(url, { waitUntil: 'networkidle', timeout: 90000 });
    await p.waitForTimeout(2500);
    Object.assign(r, await p.evaluate(() => ({
      final: location.href, title: document.title,
      tables: [...document.querySelectorAll('table')].map(t => [...t.rows].slice(0, 80).map(x => [...x.cells].map(c => c.innerText.replace(/\s+/g, ' ').trim()))),
      links: [...document.querySelectorAll('a[href]')].map(a => [a.innerText.replace(/\s+/g, ' ').trim().slice(0, 40), a.getAttribute('href')]).filter(([t, h]) => /stat|club|team|player|roster|tolpar|toros|Толпар|Торос/i.test(h + t)).slice(0, 300),
      selects: [...document.querySelectorAll('select')].map(s => [...s.options].slice(0, 60).map(o => [o.value, o.text.trim()])),
    })));
  } catch (e) { r.err = String(e).slice(0, 300) }
  return r;
}
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ locale: 'ru-RU', userAgent: UA, viewport: { width: 1400, height: 900 } });
  const out = [];
  for (const u of ['https://www.vhlru.ru/stats/players/1430/all/15531/', 'https://www.vhlru.ru/stats/goalies/1430/all/15531/', 'https://www.vhlru.ru/clubs/',
    'https://mhl.khl.ru/clubs/', 'https://mhl.khl.ru/stats/players/', 'https://mhl.khl.ru/stats/goalies/']) out.push(await dump(p, u));
  // клубная страница Толпара из списка клубов
  const cl = (out[3].links || []).find(([t, h]) => /Толпар/i.test(t) || /tolpar/i.test(h));
  if (cl) { const u = new URL(cl[1], 'https://mhl.khl.ru/').href; out.push(await dump(p, u)); }
  const ct = (out[2].links || []).find(([t, h]) => /Торос/i.test(t) || /toros/i.test(h));
  if (ct) { const u = new URL(ct[1], 'https://www.vhlru.ru/').href; out.push(await dump(p, u)); }
  console.log(JSON.stringify(out));
  await b.close();
})();
