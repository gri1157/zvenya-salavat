// Проба MyScore/Flashscore: что отдают страницы матчей «Салавата» (результаты, статистика, составы, игроки) и какие запросы данных делает страница.
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const out = { tries: [], matches: [], pages: {}, feeds: [] };
  const b = await chromium.launch();
  const ctx = await b.newContext({ locale: 'ru-RU', userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36' });
  const p = await ctx.newPage();
  p.on('response', async r => { const u = r.url(); if (/flashscore|myscore/.test(u) && /\/x\/feed\/|\/feed\//.test(u)) { let t = ''; try { t = (await r.text()).slice(0, 3000) } catch (e) {} out.feeds.push({ u, s: r.status(), h: r.request().headers(), t }) } });
  let base = null;
  for (const host of ['https://www.myscore.ru', 'https://www.flashscore.ru', 'https://www.flashscore.com.ua', 'https://www.flashscore.com']) {
    try { const r = await p.goto(host + '/team/salavat-ufa/n7KcqQqF/results/', { waitUntil: 'domcontentloaded', timeout: 45000 }); await p.waitForTimeout(6000);
      const url = p.url(); const n = await p.$$eval('[id^="g_4_"]', e => e.length).catch(() => 0);
      out.tries.push({ host, status: r && r.status(), url, n }); if (n && !base) base = new URL(url).origin } catch (e) { out.tries.push({ host, err: String(e).slice(0, 200) }) }
    if (base) break }
  if (base) {
    out.matches = await p.$$eval('[id^="g_4_"]', es => es.slice(0, 6).map(e => ({ id: e.id.slice(4), t: e.innerText.replace(/\s+/g, ' ').trim() })));
    for (const m of out.matches.slice(0, 2)) {
      for (const tab of ['#/match-summary/match-summary', '#/match-summary/match-statistics/0', '#/match-summary/match-statistics/1', '#/match-summary/lineups', '#/match-summary/player-statistics/0']) {
        try { await p.goto(`${base}/match/${m.id}/${tab}`, { waitUntil: 'domcontentloaded', timeout: 45000 }); await p.waitForTimeout(5000);
          out.pages[m.id + ' ' + tab] = (await p.evaluate(() => document.body.innerText)).slice(0, 6000) } catch (e) { out.pages[m.id + ' ' + tab] = 'ERR ' + String(e).slice(0, 200) } } } }
  await b.close();
  fs.writeFileSync('myscore-probe.json', JSON.stringify(out, null, 1));
  console.log(JSON.stringify(out.tries), 'матчей:', out.matches.length, 'фидов:', out.feeds.length);
})().catch(e => { console.error(e); process.exit(1) });
