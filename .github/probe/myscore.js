// Проба 3: разметка обзора матча (голы, удаления, информация о матче) и таблицы игроков — чтобы читать их по элементам, а не по тексту.
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const out = {};
  const b = await chromium.launch();
  const p = await (await b.newContext({ locale: 'ru-RU' })).newPage();
  const base = 'https://www.myscore.ru', id = 'MeF7u4Wo';
  await p.goto(`${base}/match/${id}/#/match-summary/match-summary`, { waitUntil: 'domcontentloaded', timeout: 45000 }); await p.waitForTimeout(6000);
  out.summary = await p.evaluate(() => { const s = document.querySelector('[class*="verticalSections"]') || document.querySelector('[class*="smv"]'); return s ? s.outerHTML.slice(0, 30000) : 'нет' });
  out.info = await p.evaluate(() => { const s = [...document.querySelectorAll('[class*="matchInfo"],[class*="mi__"]')][0]; return s ? s.outerHTML.slice(0, 6000) : 'нет' });
  out.header = await p.evaluate(() => { const s = document.querySelector('[class*="duelParticipant"]'); return s ? s.outerHTML.slice(0, 6000) : 'нет' });
  await p.goto(`${base}/match/${id}/#/match-summary/player-statistics/0`, { waitUntil: 'domcontentloaded', timeout: 45000 }); await p.waitForTimeout(5000);
  try { await p.getByText(/Показать статистику игроков/i).first().click({ timeout: 5000 }); await p.waitForTimeout(3000) } catch (e) {}
  out.players = await p.evaluate(() => { const t = document.querySelector('[class*="playerStatsTable"],[class*="ui-table"]'); return t ? t.outerHTML.slice(0, 20000) : 'нет' });
  await p.goto(`${base}/team/salavat-ufa/n7KcqQqF/results/`, { waitUntil: 'domcontentloaded', timeout: 45000 }); await p.waitForTimeout(5000);
  out.results = await p.evaluate(() => { const e = document.querySelector('[id^="g_4_"]'); return e ? e.outerHTML.slice(0, 5000) : 'нет' });
  await b.close();
  fs.writeFileSync('myscore-probe3.json', JSON.stringify(out, null, 1));
  console.log(Object.entries(out).map(([k, v]) => k + ':' + v.length).join(' '));
})().catch(e => { console.error(e); process.exit(1) });
