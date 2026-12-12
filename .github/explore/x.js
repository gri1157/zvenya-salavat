// разведка 2: структура календарей КХЛ, ВХЛ, МХЛ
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
  const around = async (re, before, after, nth) => p.evaluate(([re, b, a, nth]) => { const h = document.documentElement.outerHTML; const rx = new RegExp(re, 'g'); let m, k = 0; while ((m = rx.exec(h)) && k < nth) k++; return !m ? 'нет ' + re : h.slice(Math.max(0, m.index - b), m.index + a) }, [re, before, after, nth || 0]);
  const forms = async () => p.evaluate(() => [...document.querySelectorAll('select,form')].map(s => s.tagName + ' name=' + (s.name || '') + ' id=' + s.id + ' action=' + (s.action || '') + ' :: ' + [...(s.options || [])].slice(0, 40).map(o => o.value + '=' + o.text.trim()).join('; ')).join('\n').slice(0, 2500));
  // КХЛ: даты и матчи «Салавата»
  if (await go('https://www.khl.ru/calendar/1436/00/', 'networkidle')) {
    const r = await p.evaluate(() => [...document.querySelectorAll('li.calendar__row')].map(row => { const d = row.querySelector('.calendar__date'); return [d && d.getAttribute('data-date'), d && d.innerText.trim(), [...row.querySelectorAll('li.match-card')].map(c => { const nm = [...c.querySelectorAll('.match-card__name')].map(x => x.innerText.trim()); const t = (c.querySelector('.match-card__time') || {}).innerText || ''; const pl = (c.querySelector('.match-card__place') || {}).innerText || ''; const id = ((c.querySelector('a[href*="/game/"]') || {}).getAttribute?.('href') || '').match(/\/game\/\d+\/(\d+)/); return [t.replace(/\s+/g, ''), pl, nm.join(' – '), id && id[1]] })] }));
    console.log('дней', r.length, 'матчей', r.reduce((s, x) => s + x[2].length, 0), 'без даты', r.filter(x => !x[0]).length);
    console.log('первый', JSON.stringify(r[0]).slice(0, 400)); console.log('последний', JSON.stringify(r[r.length - 1]).slice(0, 400));
    const sal = []; for (const [dd, dt, cs] of r) for (const c of cs) if (/Салават/.test(c[2])) sal.push([dd, c[0], c[1], c[2]].join(' ')); console.log('Салават', sal.length, sal.slice(-25).join(' | '));
    const times = {}; for (const [, , cs] of r) for (const c of cs) times[c[0]] = (times[c[0]] || 0) + 1; console.log('время', JSON.stringify(times).slice(0, 600));
  }
  // ВХЛ
  if (await go('https://www.vhlru.ru/calendar/')) {
    const n = await p.evaluate(() => [document.querySelectorAll('.calendar-page__match-date-time').length, (document.documentElement.outerHTML.match(/calendar-page__match-team-name/g) || []).length]);
    console.log('время×', n[0], 'имён×', n[1]);
    console.log('формы:', await forms());
    console.log('HTML1:', cut(await around('№464', 2500, 3500), 6000));
    const tor = await p.evaluate(() => { const out = []; document.querySelectorAll('.calendar-page__match-body').forEach(m => { const t = m.textContent.replace(/\s+/g, ' ').trim(); if (/Торос/.test(t)) out.push(t) }); return out });
    console.log('Торос', tor.length, tor.slice(0, 3).join(' | '), '…', tor.slice(-3).join(' | '));
  }
  // МХЛ
  for (const u of ['https://mhl.khl.ru/calendar/', 'https://mhl.khl.ru/calendar/?PAGEN_3=2']) {
    if (await go(u)) {
      console.log('формы:', await forms());
      console.log('HTML превью:', cut(await around('/preview/', 3000, 1500, 0), 4500));
      const pg = await p.evaluate(() => [...document.querySelectorAll('a[href*="PAGEN"]')].map(a => a.getAttribute('href') + '=' + a.innerText.trim()).join(' '));
      console.log('страницы:', cut(pg, 800));
    }
  }
  await b.close();
})().catch(e => { console.error(e); process.exit(1) });
