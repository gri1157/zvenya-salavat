// разведка 3: основной список календаря МХЛ (Толпар) и пагинация
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36';
const cut = (s, n) => String(s).slice(0, n);
(async () => {
  const { chromium } = require('playwright');
  const b = await chromium.launch();
  const p = await b.newPage({ locale: 'ru-RU', userAgent: UA, viewport: { width: 1400, height: 900 } });
  async function go(url, wait) {
    try { const r = await p.goto(url, { waitUntil: wait || 'domcontentloaded', timeout: 90000 }); await p.waitForTimeout(4000); console.log('\n##', url, 'status', r && r.status()); return r && r.status() < 400 }
    catch (e) { console.log('\n##', url, 'ERR', cut(e, 200)); return false }
  }
  for (const u of ['https://mhl.khl.ru/calendar/1440/0/15596/', 'https://mhl.khl.ru/calendar/1440/1/0/']) {
    if (!(await go(u))) continue;
    const r = await p.evaluate(() => {
      const more = [...document.querySelectorAll('a')].filter(a => /Показать еще/.test(a.textContent)).map(a => a.getAttribute('href'));
      // контейнер основного списка: ищем элементы с «#номер», не в слайдере
      const nums = [...document.querySelectorAll('*')].filter(e => e.children.length === 0 && /^#\d+$/.test(e.textContent.trim()) && !e.closest('.lslide'));
      const first = nums[0]; let box = first; for (let i = 0; i < 4 && box; i++) box = box.parentElement;
      const cont = nums.length ? nums[0].closest('section,main,.container,div[class*=calendar],div[class*=game]') : null;
      const anc = []; let e = first; for (let i = 0; i < 8 && e; i++) { anc.push(e.tagName + '.' + e.className); e = e.parentElement }
      return { more, n: nums.length, anc, item: box ? box.outerHTML.slice(0, 3500) : '', text: cont ? cont.innerText.replace(/\s+/g, ' ').slice(0, 2500) : '',
        tolpar: nums.map(x => { let b = x; for (let i = 0; i < 3; i++) b = b.parentElement; return b.innerText.replace(/\s+/g, ' ') }).filter(t => /Толпар/.test(t)).slice(0, 70) };
    });
    console.log('ещё:', JSON.stringify(r.more), 'номеров:', r.n); console.log('предки:', r.anc.join(' < '));
    console.log('элемент:', r.item); console.log('текст:', r.text); console.log('Толпар', r.tolpar.length, JSON.stringify(r.tolpar).slice(0, 5000));
  }
  await b.close();
})().catch(e => { console.error(e); process.exit(1) });
