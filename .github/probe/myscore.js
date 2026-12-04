// Проба 2: полная статистика игроков, матча и составы — как их видит посетитель страницы MyScore
// (кнопки «Показать статистику игроков» и «Больше»). Только чтение открытых страниц.
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const out = { pages: {} };
  const b = await chromium.launch();
  const ctx = await b.newContext({ locale: 'ru-RU' });
  const p = await ctx.newPage();
  const base = 'https://www.myscore.ru', id = 'MeF7u4Wo';
  const click = async re => { try { await p.getByText(re).first().click({ timeout: 5000 }); await p.waitForTimeout(3000); return true } catch (e) { return false } };
  const open = async tab => { await p.goto(`${base}/match/${id}/${tab}`, { waitUntil: 'domcontentloaded', timeout: 45000 }); await p.waitForTimeout(5000) };
  try {
    await open('#/match-summary/player-statistics/0');
    out.clickPlayers = await click(/Показать статистику игроков/i);
    out.pages.players = (await p.evaluate(() => document.body.innerText)).slice(0, 15000);
    await open('#/match-summary/match-statistics/0');
    out.clickMore = await click(/^Больше$/);
    out.pages.stats = (await p.evaluate(() => document.body.innerText)).slice(0, 8000);
    await open('#/match-summary/lineups');
    out.pages.lineups = (await p.evaluate(() => document.body.innerText)).slice(0, 8000);
  } catch (e) { out.err = String(e).slice(0, 300) }
  await b.close();
  fs.writeFileSync('myscore-probe2.json', JSON.stringify(out, null, 1));
  console.log('кнопки', out.clickPlayers, out.clickMore, out.err || '');
})().catch(e => { console.error(e); process.exit(1) });
