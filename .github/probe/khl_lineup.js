const fs = require('fs');
(async () => {
  const { chromium } = require('playwright');
  const b = await chromium.launch();
  const p = await b.newPage({ locale: 'ru-RU', viewport: { width: 1400, height: 900 } });
  await p.goto('https://www.khl.ru/calendar/1436/00/', { waitUntil: 'networkidle', timeout: 90000 });
  await p.waitForSelector('li.match-card', { state: 'attached', timeout: 60000 });
  const cards = await p.evaluate(() => [...document.querySelectorAll('li.match-card')].map(c => ({ href: (c.querySelector('a[href*="/game/"]') || {}).getAttribute?.('href') || '', t: c.innerText.replace(/\s+/g, ' ').trim() })));
  const c = cards.filter(c => /Салават/.test(c.t) && /Северсталь/.test(c.t));
  console.log('карточки Салават–Северсталь:', JSON.stringify(c));
  const hit = c.find(x => /06\.12|6 дек/i.test(x.t)) || c[c.length - 1];
  if (!hit) { console.log('нет карточки'); await b.close(); return }
  const id = (hit.href.match(/\/game\/\d+\/(\d+)/) || [])[1];
  for (const tab of ['preview', 'protocol', '']) {
    const url = `https://www.khl.ru/game/1436/${id}/${tab}${tab ? '/' : ''}`;
    try {
      await p.goto(url, { waitUntil: 'networkidle', timeout: 60000 }); await p.waitForTimeout(1500);
      const t = await p.evaluate(() => document.body.innerText.replace(/[ \t]+/g, ' ').replace(/\n{2,}/g, '\n'));
      const tabs = await p.evaluate(() => [...document.querySelectorAll('table')].length);
      console.log('URL', url, '| таблиц', tabs, '| символов', t.length);
      const i = t.search(/Состав|Нападающие|Вратар/);
      console.log('  фрагмент:', i >= 0 ? t.slice(Math.max(0, i - 100), i + 700).replace(/\n/g, ' | ') : 'слов «Состав/Нападающие/Вратар» нет');
      fs.writeFileSync(`out/khl-${tab || 'main'}.txt`, t);
    } catch (e) { console.log('URL', url, 'ошибка', String(e).slice(0, 150)) }
  }
  await b.close();
})();
