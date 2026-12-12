// разведка: официальные календари КХЛ, ВХЛ, МХЛ 2026/27
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36';
const cut = (s, n) => String(s).slice(0, n);
(async () => {
  const { chromium } = require('playwright');
  const b = await chromium.launch();
  const p = await b.newPage({ locale: 'ru-RU', userAgent: UA, viewport: { width: 1400, height: 900 } });
  async function go(url, wait) {
    try { const r = await p.goto(url, { waitUntil: wait || 'domcontentloaded', timeout: 90000 }); await p.waitForTimeout(5000); console.log('\n##', url, 'status', r && r.status()); return r && r.status() < 400 }
    catch (e) { console.log('\n##', url, 'ERR', cut(e, 200)); return false }
  }
  const around = async (re, before, after) => p.evaluate(([re, b, a]) => { const h = document.documentElement.outerHTML; const m = h.search(new RegExp(re)); return m < 0 ? 'нет ' + re : h.slice(Math.max(0, m - b), m + a) }, [re, before, after]);
  const links = async re => p.evaluate(re => [...new Set([...document.querySelectorAll('a[href]')].map(a => a.getAttribute('href')).filter(h => new RegExp(re).test(h)))].slice(0, 40), re);
  // КХЛ
  if (await go('https://www.khl.ru/calendar/1436/00/', 'networkidle')) {
    const r = await p.evaluate(() => { const c = [...document.querySelectorAll('li.match-card')]; const fut = c.filter(x => !/\d+ — \d+/.test(x.innerText));
      return { n: c.length, fut: fut.length, first: c.slice(0, 2).map(x => x.innerText.replace(/\s+/g, ' ')), futs: fut.slice(0, 3).map(x => x.innerText.replace(/\s+/g, ' ')),
        sal: fut.filter(x => /Салават/.test(x.innerText)).slice(0, 3).map(x => x.innerText.replace(/\s+/g, ' ')),
        anc: (() => { const x = fut[0]; const out = []; let e = x; for (let i = 0; i < 6 && e; i++) { out.push(e.tagName + '.' + e.className); e = e.parentElement } return out })(),
        html: fut.length ? fut[0].outerHTML.slice(0, 2500) : '', prev: fut.length && fut[0].parentElement.previousElementSibling ? fut[0].parentElement.previousElementSibling.outerHTML.slice(0, 600) : '' } });
    console.log(cut(JSON.stringify(r), 7000));
  }
  // ВХЛ
  for (const u of ['https://www.vhlru.ru/calendar/', 'https://www.vhlru.ru/calendar/1430/']) {
    if (await go(u)) {
      const n = await p.evaluate(() => (document.body.innerText.match(/Начало матча/g) || []).length);
      console.log('Начало матча ×', n, 'текст:', cut((await p.evaluate(() => document.body.innerText)).replace(/\s+/g, ' ').split('Начало матча').slice(0, 1)[0].slice(-600), 700));
      console.log('HTML:', cut(await around('Начало матча', 2200, 600), 2900));
      console.log('ссылки:', JSON.stringify(await links('calendar')));
    }
  }
  // МХЛ (без подмены заголовков — как farm_build.js)
  if (await go('https://mhl.khl.ru/calendar/')) {
    console.log('текст:', cut((await p.evaluate(() => document.body.innerText)).replace(/\s+/g, ' '), 1500));
    console.log('HTML:', cut(await around('Толпар', 2200, 800), 3100));
    console.log('ссылки:', JSON.stringify(await links('calendar|PAGEN')));
  }
  // allhockey (запасной источник МХЛ)
  if (await go('https://allhockey.ru/stat/mhl/calendar')) {
    const t = (await p.evaluate(() => document.body.innerText)).replace(/\s+/g, ' ');
    const i = t.indexOf('2027'); console.log('текст:', cut(t, 600), '…', cut(t.slice(t.indexOf('01.2027') - 400), 900));
    console.log('ссылки:', JSON.stringify(await links('calendar|team')));
  }
  await b.close();
})().catch(e => { console.error(e); process.exit(1) });
