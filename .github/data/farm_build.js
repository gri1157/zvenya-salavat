// Торос (ВХЛ) и Толпар (МХЛ): личная статистика с официальных сайтов → TOROS_D, TOROS_F, TOROS_G, TOROS_ZERO, TOLPAR, TOLPAR_G
// и дата FARM_AT в index.html. Без ИИ. Запуск (на GitHub, где сайты открываются в браузере):
//   node .github/data/farm_build.js index.html [--dry]
// Защита: если таблицы пустые, в них чужой клуб или у кого-то стало меньше матчей — ничего не пишет, код 1.
const fs = require('fs');
const VHL = k => `https://www.vhlru.ru/stats/players/1430/${k}/15531/`;   // 26/27, Торос
const MHL = k => `https://mhl.khl.ru/stat/players/1440/${k}/234/`;        // 26/27, Толпар
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36';
const MON = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];

function constAt(html, name) {
  const key = `const ${name}=`, i = html.indexOf(key);
  if (i < 0) throw new Error('нет ' + name);
  const s = i + key.length; let depth = 0, j = s, q = false;
  for (; j < html.length; j++) {
    const ch = html[j];
    if (q) { if (ch === '\\') j++; else if (ch === '"') q = false; continue }
    if (ch === '"') q = true; else if (ch === '[' || ch === '{') depth++; else if (ch === ']' || ch === '}') { if (--depth === 0) break }
  }
  return { v: JSON.parse(html.slice(s, j + 1)), s, e: j + 1 };
}
const setConst = (html, name, v) => { const c = constAt(html, name); return html.slice(0, c.s) + JSON.stringify(v).replace(/</g, '\\u003c') + html.slice(c.e) };

// «Фамилия Имя Е.» → «Имя Фамилия»; если игрок уже был в приложении (тот же номер и фамилия) — прежнее написание
const flip = s => { const w = s.replace(/\s+[А-ЯЁA-Z][а-яёa-z]{0,2}\.$/, '').split(' '); return w.length >= 2 ? [...w.slice(1), w[0]].join(' ') : s };
const norm = s => s.toLowerCase().replace(/ё/g, 'е');
function nameOf(site, num, olds) {
  const sur = norm(site.split(' ')[0]);
  const hit = olds.find(r => r[1] === num && norm(r[0]).split(' ').slice(-1)[0] === sur) || olds.find(r => norm(r[0]).split(' ').slice(-1)[0] === sur && norm(r[0]).split(' ')[0] === norm(flip(site)).split(' ')[0]);
  return hit ? hit[0] : flip(site);
}

async function table(p, url, club) {
  let last;
  for (let t = 0; t < 3; t++) {
    try {
      await p.goto(url, { waitUntil: 'networkidle', timeout: 90000 });
      await p.waitForSelector('table', { state: 'attached', timeout: 30000 });
      await p.evaluate(() => { try { if (window.jQuery && jQuery.fn.dataTable) jQuery.fn.dataTable.tables().forEach(t => jQuery(t).DataTable().page.len(-1).draw()) } catch (e) { } });
      await p.waitForTimeout(1500);
      const T = await p.evaluate(() => [...document.querySelectorAll('table')].map(t => [...t.rows].map(r => [...r.cells].map(c => c.innerText.replace(/\s+/g, ' ').trim()))).filter(t => t.length > 1 && t[0].length > 10 && t[0].includes('Игрок')));
      if (!T.length) throw new Error('нет таблицы');
      const t0 = T[0], h = t0[0], c = k => h.indexOf(k);
      const cl = c('Клуб') >= 0 ? c('Клуб') : c('Команда');
      const rows = t0.slice(1).filter(r => r.length === h.length).map(r => Object.fromEntries(h.map((k, j) => [k || '_' + j, r[j]])));
      const bad = rows.filter(r => r[h[cl]] !== club);
      if (bad.length) throw new Error(`в таблице чужой клуб: ${bad[0][h[cl]]}`);
      return rows;
    } catch (e) { last = e; await p.waitForTimeout(3000) }
  }
  throw new Error(`${url}: ${String(last).slice(0, 200)}`);
}

// Турнирные таблицы: ВХЛ — общая, МХЛ — дивизион «Толпара». Строка «1 | Омские Крылья | 30 | 19 | 2 | 2 | 1 | 2 | 4 | 75-43 | 49»
// (в МХЛ ещё пустая ячейка с эмблемой). Сверка: игры = В+ВО+ВБ+ПБ+ПО+П, очки = 2·(В+ВО+ВБ)+ПБ+ПО.
const ST_COLS = ['И', 'В', 'ВО', 'ВБ', 'ПБ', 'ПО', 'П', 'Ш', 'О'];
const cap = s => s.toLowerCase().replace(/(^|«)(\S)/g, (m, a, b) => a + b.toUpperCase());
function stRows(t, club) {
  const cells = t.rows.map(r => r.filter(c => c !== ''));
  const h = cells.findIndex(r => ST_COLS.every((k, i) => r[r.length - 9 + i] === k));
  if (h < 0) return null;
  const rows = cells.slice(h + 1).filter(r => r.length === 11 && /^\d+$/.test(r[0])).map(r => [+r[0], r[1], ...r.slice(2, 9).map(Number), r[9], +r[10]]);
  if (rows.length < 5 || !rows.some(r => r[1] === club)) return null;
  for (const r of rows) {
    const [, nm, gp, w, ow, sw, sl, ol, l, , pts] = r;
    if ([gp, w, ow, sw, sl, ol, l, pts].some(x => !Number.isInteger(x)) || gp !== w + ow + sw + sl + ol + l || pts !== 2 * (w + ow + sw) + sl + ol || !/^\d+-\d+$/.test(r[9]))
      throw new Error(`таблица не сходится: ${nm} ${r.join(' ')}`);
  }
  rows.forEach((r, i) => { if (r[0] !== i + 1) throw new Error(`места не по порядку: ${r[1]} на ${i + 1}-й строке`) });
  return rows.map(r => [r[0], r[1], r[2], r[10], r[9]]);   // место, клуб, игры, очки, шайбы
}
async function standings(p, url, club) {
  let last;
  for (let t = 0; t < 3; t++) {
    try {
      await p.goto(url, { waitUntil: 'domcontentloaded', timeout: 90000 });
      await p.waitForSelector('table', { state: 'attached', timeout: 30000 });
      await p.waitForTimeout(2500);
      const T = await p.evaluate(() => {
        const heads = [...document.querySelectorAll('body *')].filter(e => !e.children.length && /^(Конференция|Дивизион)\s/i.test(e.textContent.trim()) && e.textContent.trim().length < 40);
        return [...document.querySelectorAll('table')].map(t => ({
          before: heads.filter(h => h.compareDocumentPosition(t) & Node.DOCUMENT_POSITION_FOLLOWING).map(h => h.textContent.trim().replace(/\s+/g, ' ')),
          rows: [...t.rows].map(r => [...r.cells].map(c => c.innerText.replace(/\s+/g, ' ').trim()))
        }));
      });
      for (const tb of T) {
        const rows = stRows(tb, club);
        if (!rows) continue;
        const conf = [...tb.before].reverse().find(x => /^Конференция/i.test(x)), div = [...tb.before].reverse().find(x => /^Дивизион/i.test(x));
        const m = conf && conf.match(/«([^»]+)»/), dv = div && div.split(' ').slice(1).join(' ');
        return { rows, g: [m ? cap(m[1]) : '', dv ? `дивизион «${cap(dv)}»` : ''].filter(Boolean).join(', ') };
      }
      throw new Error(`нет таблицы с клубом ${club}`);
    } catch (e) { last = e; if (/не сходится|не по порядку/.test(String(e))) break; await p.waitForTimeout(3000) }
  }
  throw new Error(`${url}: ${String(last).slice(0, 200)}`);
}

const n = v => { const x = parseFloat(String(v).replace(',', '.')); return isNaN(x) ? 0 : x };
const mm = v => String(v || '0:00');

// Пересчёт делается один раз при изменении цифр клуба, до публикации. Никаких запросов из рассылки.
function checkedSeason(rows, previous, read) {
  const totals = new Map();
  for (const [player, gp, g, a, pts] of rows) {
    const key = norm(player);
    if (totals.has(key) || !Number.isInteger(gp) || gp < 1 ||
        (g !== null && (![g,a,pts].every(n => Number.isInteger(n) && n >= 0) || g + a !== pts)))
      throw new Error('Некорректная строка сезона: ' + player);
    totals.set(key, [gp, g, a]);
  }
  const agrees = proof => proof && Object.keys(proof).length === totals.size &&
    [...totals].every(([key, stats]) => proof[key]?.length === 8 && stats.every((n,i) => proof[key][i] === n));
  if (agrees(previous)) return previous;
  const actual = read();
  if (!agrees(actual)) {
    const mismatch = [...totals].filter(([key, stats]) => stats.some((n,i) => actual[key]?.[i] !== n));
    throw new Error('Сезон и протоколы расходятся: ' + (mismatch.map(([k]) => k).join(', ') || 'список игроков'));
  }
  return actual;
}

function protocols(key) {
  const path = require('path').join(__dirname, 'farm_protocols.py');
  return JSON.parse(require('child_process').execFileSync('python3', ['-B', path, key], {encoding:'utf8', timeout: 360000}));
}

async function main() {
  const file = process.argv[2] || 'index.html', dry = process.argv.includes('--dry');
  let html = fs.readFileSync(file, 'utf8');
  const old = {}; for (const k of ['TOROS_D', 'TOROS_F', 'TOROS_G', 'TOROS_ZERO', 'TOLPAR', 'TOLPAR_G']) old[k] = constAt(html, k).v;
  const { chromium } = require('playwright');
  const b = await chromium.launch();
  const p = await b.newPage({ locale: 'ru-RU', userAgent: UA, viewport: { width: 1400, height: 900 } });
  const get = { vd: await table(p, VHL('defenses'), 'Торос'), vf: await table(p, VHL('forwards'), 'Торос'), vg: await table(p, VHL('goalies'), 'Торос'),
    md: await table(p, MHL('defenses'), 'Толпар'), mf: await table(p, MHL('forwards'), 'Толпар'), mg: await table(p, MHL('goalies'), 'Толпар') };
  // таблицы — отдельно: если сайт не открылся или таблица не сошлась, остаётся вчерашняя, статистика игроков обновляется
  const st = {};
  for (const [k, url, club, lg] of [['toros', 'https://www.vhlru.ru/standings/1430/', 'Торос', 'ВХЛ'], ['tolpar', 'https://mhl.khl.ru/standings/1440/', 'Толпар', 'МХЛ']]) {
    try { const r = await standings(p, url, club); st[k] = { lg, g: r.g, rows: r.rows }; const me = r.rows.find(x => x[1] === club); console.log(`${club}: ${me[0]}-е место${r.g ? ' (' + r.g + ')' : ''}, ${me[3]} очков в ${me[2]} матчах; клубов в таблице ${r.rows.length}`) }
    catch (e) { console.log(`таблица ${lg} не обновлена: ${String(e).slice(0, 300)}`) }
  }
  await b.close();
  const errs = [];
  const sk = (rows, olds) => rows.filter(r => n(r['И']) > 0).map(r => { const num = n(r['#'] ?? r['№']); return [nameOf(r['Игрок'], num, olds), num, n(r['И']), n(r['Ш']), n(r['А']), n(r['О']), n(r['+/-']), n(r['Штр']), n(r['БВ']), mm(r['ВП/И']), n(r['СПр']), n(r['БлБ'])] })
    .sort((a, b) => b[5] - a[5] || b[3] - a[3] || a[2] - b[2]);
  const oldAll = [...old.TOROS_D, ...old.TOROS_F, ...old.TOROS_G, ...old.TOLPAR, ...old.TOLPAR_G].map(r => [r[0], r[1]]);
  const TD = sk(get.vd, oldAll), TF = sk(get.vf, oldAll);
  const TG = get.vg.filter(r => n(r['И']) > 0).map(r => { const num = n(r['#']); return [nameOf(r['Игрок'], num, oldAll), num, n(r['И']), n(r['В']), n(r['П']), n(r['БВ']), n(r['ПШ']), n(r['И"0"']), mm(r['ВП']), n(r['%ОБ']), n(r['КН'])] }).sort((a, b) => b[2] - a[2]);
  const zeroG = get.vg.filter(r => n(r['И']) === 0).map(r => nameOf(r['Игрок'], n(r['#']), oldAll));
  const played = new Set([...TD, ...TF, ...TG].map(r => r[0]));
  const TZ = [...new Set([...old.TOROS_ZERO.filter(x => !played.has(x) && !get.vg.some(r => nameOf(r['Игрок'], n(r['#']), oldAll) === x)), ...zeroG])];
  const ts = (rows, pos) => rows.filter(r => n(r['И']) > 0).map(r => { const num = n(r['№']); return [nameOf(r['Игрок'], num, oldAll), num, pos, n(r['И']), n(r['Ш']), n(r['А']), n(r['О']), n(r['+/-']), n(r['Штр']), n(r['БВ']), mm(r['ВП/И'])] });
  const TP = [...ts(get.mf, 'F'), ...ts(get.md, 'D')].sort((a, b) => b[6] - a[6] || b[4] - a[4] || a[3] - b[3]);
  const TPG = get.mg.filter(r => n(r['И']) > 0).map(r => { const num = n(r['№']); return [nameOf(r['Игрок'], num, oldAll), num, n(r['И']), n(r['В']), n(r['П']), n(r['БВ']), n(r['ПШ']), mm(r['ВП']), n(r['%ОБ']), n(r['КН'])] }).sort((a, b) => b[2] - a[2]);
  if (TD.length < 5 || TF.length < 8 || TG.length < 1) errs.push(`Торос: мало игроков (защ ${TD.length}, нап ${TF.length}, вр ${TG.length})`);
  if (TP.length < 12 || TPG.length < 1) errs.push(`Толпар: мало игроков (полевых ${TP.length}, вр ${TPG.length})`);
  // у одного и того же игрока матчей не может стать меньше
  const gpIdx = { TOROS_D: [TD, 2], TOROS_F: [TF, 2], TOROS_G: [TG, 2], TOLPAR: [TP, 3], TOLPAR_G: [TPG, 2] };
  for (const [k, [nw, gi]] of Object.entries(gpIdx)) for (const o of old[k]) { const x = nw.find(r => r[0] === o[0]); if (x && x[gi] < o[gi]) errs.push(`${k}: у ${o[0]} матчей стало меньше (${o[gi]} → ${x[gi]})`) }
  if (errs.length) { console.log('НЕ СХОДИТСЯ, ничего не пишу:\n ' + errs.join('\n ')); process.exit(1) }
  const proof = constAt(html, 'FARM_CHECK').v;
  const groups = {
    toros: [...TF, ...TD].map(r => [r[0], ...r.slice(2, 6)]).concat(TG.map(r => [r[0],r[2],null,null])),
    tolpar: TP.map(r => [r[0], ...r.slice(3, 7)]).concat(TPG.map(r => [r[0],r[2],null,null]))
  };
  const blocked = new Set();
  for (const [key, rows] of Object.entries(groups)) {
    try { proof[key] = checkedSeason(rows, proof[key], () => protocols(key)); }
    catch (error) {
      blocked.add(key);
      console.error('::warning::' + key + ' — оставлены прежние данные. ' + error.message.split('\n')[0]);
    }
  }
  if (blocked.size === 2) throw new Error('Нет подтверждённых данных фарм-клубов');
  html = setConst(html, 'FARM_CHECK', proof);
  const now = new Date(Date.now() + 5 * 3600e3);
  const at = `${now.getUTCDate()} ${MON[now.getUTCMonth()]}`;
  const sum = (a, gi) => a.reduce((s, r) => s + r[gi], 0);
  console.log(`Торос: защитников ${TD.length}, нападающих ${TF.length}, вратарей ${TG.length}, без матчей ${TZ.length}; матчей у полевых ${sum(old.TOROS_D, 2) + sum(old.TOROS_F, 2)} → ${sum(TD, 2) + sum(TF, 2)}`);
  console.log(`Толпар: полевых ${TP.length}, вратарей ${TPG.length}; матчей у полевых ${sum(old.TOLPAR, 3)} → ${sum(TP, 3)}`);
  const newNames = [...TD, ...TF, ...TG, ...TP, ...TPG].map(r => r[0]).filter(x => !oldAll.some(o => o[0] === x));
  if (newNames.length) console.log('новые в списках: ' + [...new Set(newNames)].join(', '));
  if (!blocked.has('toros')) {
    html = setConst(html, 'TOROS_D', TD); html = setConst(html, 'TOROS_F', TF); html = setConst(html, 'TOROS_G', TG); html = setConst(html, 'TOROS_ZERO', TZ);
  }
  if (!blocked.has('tolpar')) {
    html = setConst(html, 'TOLPAR', TP); html = setConst(html, 'TOLPAR_G', TPG);
  }
  if (!blocked.size) html = html.replace(/const FARM_AT="[^"]*";/, `const FARM_AT="${at}";`);
  if (Object.keys(st).length) {
    const old = constAt(html, 'LEAGUE_ST').v;
    for (const k in st) old[k] = Object.assign(st[k], { at });
    html = setConst(html, 'LEAGUE_ST', old);
  }
  if (!blocked.has('toros')) html = html.replace(/статистика на \d\d\.\d\d\.\d{4}\n\/\/ защитники и нападающие/, `статистика на ${now.toISOString().slice(8, 10)}.${now.toISOString().slice(5, 7)}.${now.getUTCFullYear()}\n// защитники и нападающие`);
  if (!blocked.has('tolpar')) html = html.replace(/личная статистика на \d\d\.\d\d\.\d{4}/, `личная статистика на ${now.toISOString().slice(8, 10)}.${now.toISOString().slice(5, 7)}.${now.getUTCFullYear()}`);
  if (dry) { console.log('проверка пройдена, запись пропущена (--dry)'); return }
  fs.writeFileSync(file, html);
  console.log('Записано, дата ' + at);
}
module.exports = { flip, nameOf, stRows, cap, checkedSeason };
if (require.main === module) main().catch(e => { console.error(e); process.exit(1) });
