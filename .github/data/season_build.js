// Календари сезона 2026/27 с официальных сайтов лиг → .github/server/season.json:
// весь регулярный чемпионат КХЛ (khl.ru), ВХЛ (vhlru.ru) и МХЛ (mhl.khl.ru) — дата, начало по Москве (все три сайта дают время МСК),
// хозяева, гости, город матча и его часовой пояс. Сервер берёт отсюда время матчей «Тороса» и «Толпара» заранее,
// приложение — местное время матча и разницу с Уфой. Сайты лиг переносы матчей показывают сразу — сборщик идёт каждый день.
// Ещё сверяет время матчей «Салавата» в CAL (index.html) с khl.ru: другое время того же матча — поправляет CAL,
// другая дата или другой набор матчей — ничего не пишет в CAL и пишет, что не сошлось (код 1).
// Запуск (на GitHub, где сайты открываются в браузере): node .github/data/season_build.js [index.html] [--dry]
// Защита: лига собралась хуже прошлого раза (меньше матчей, у клуба пропали матчи, нет города) — остаётся её прошлый календарь, код 1.
const fs = require('fs');
const path = require('path');

const OUT = path.join(__dirname, '..', 'server', 'season.json');
const Y0 = 2026; // сезон 2026/27: июль–декабрь — 2026 год, январь–июнь — 2027
const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36';
const SRC = {
  khl: 'https://www.khl.ru/calendar/1436/00/',
  vhl: 'https://www.vhlru.ru/calendar/1430/0/',
  mhl: 'https://mhl.khl.ru/calendar/1440/', // + месяц/0/ — по месяцам, у каждого «Показать ещё»
};
const LEAGUE = { khl: 'КХЛ', vhl: 'ВХЛ', mhl: 'МХЛ' };
const MIN = { khl: 700, vhl: 700, mhl: 550 }; // меньше — страница собралась не вся
// Город матча (как его пишут сайты лиг) → часов от UTC. Россия без перехода на летнее время с 2014 г.,
// Казахстан — единый UTC+5 с 1 марта 2024 г. Нового города нет в списке — календарь лиги не обновляется, пока его не добавят.
const TZ = {
  'Калининград': 2,
  'Москва': 3, 'Санкт-Петербург': 3, 'Ярославль': 3, 'Череповец': 3, 'Нижний Новгород': 3, 'Казань': 3, 'Нижнекамск': 3, 'Альметьевск': 3,
  'Минск': 3, 'Бобруйск': 3, 'Сочи': 3, 'ФТ Сириус': 3, 'Сириус': 3, 'Мытищи': 3, 'Балашиха': 3, 'Химки': 3, 'Подольск': 3, 'Дмитров': 3,
  'Воскресенск': 3, 'Клин': 3, 'Чехов': 3, 'Серпухов': 3, 'Одинцово': 3, 'Красногорск': 3, 'Коломна': 3, 'Видное': 3, 'Солнечногорск': 3,
  'Тула': 3, 'Новомосковск': 3, 'Калуга': 3, 'Рязань': 3, 'Тамбов': 3, 'Пенза': 3, 'Воронеж': 3, 'Липецк': 3, 'Тверь': 3, 'Кирово-Чепецк': 3,
  'Киров': 3, 'Владимир': 3, 'Иваново': 3, 'Кострома': 3, 'Вологда': 3, 'Сыктывкар': 3, 'Белгород': 3, 'Курск': 3, 'Орёл': 3, 'Брянск': 3,
  'Смоленск': 3, 'Великий Новгород': 3, 'Псков': 3, 'Петрозаводск': 3, 'Архангельск': 3, 'Мурманск': 3, 'Чебоксары': 3, 'Йошкар-Ола': 3,
  'Саранск': 3, 'Волгоград': 3, 'Краснодар': 3, 'Ростов-на-Дону': 3, 'Ставрополь': 3, 'Набережные Челны': 3, 'Зеленодольск': 3,
  'Тольятти': 4, 'Самара': 4, 'Саратов': 4, 'Ижевск': 4, 'Ульяновск': 4, 'Астрахань': 4,
  'Уфа': 5, 'Нефтекамск': 5, 'Салават': 5, 'Стерлитамак': 5, 'Екатеринбург': 5, 'Верхняя Пышма': 5, 'Нижний Тагил': 5, 'Каменск-Уральский': 5,
  'Челябинск': 5, 'Магнитогорск': 5, 'Пермь': 5, 'Березники': 5, 'Курган': 5, 'Тюмень': 5, 'Тобольск': 5, 'Сургут': 5, 'Ханты-Мансийск': 5,
  'Нефтеюганск': 5, 'Нижневартовск': 5, 'Когалым': 5, 'Оренбург': 5, 'Орск': 5,
  'Астана': 5, 'Алматы': 5, 'Усть-Каменогорск': 5, 'Павлодар': 5, 'Караганда': 5, 'Темиртау': 5, 'Костанай': 5, 'Актобе': 5,
  'Омск': 6,
  'Новосибирск': 7, 'Барнаул': 7, 'Новокузнецк': 7, 'Кемерово': 7, 'Томск': 7, 'Красноярск': 7, 'Норильск': 7,
  'Иркутск': 8, 'Шанхай': 8, 'Пекин': 8, 'Харбин': 8,
  'Якутск': 9,
  'Владивосток': 10, 'Хабаровск': 10, 'Уссурийск': 10, 'Артём': 10, 'Находка': 10, 'Приморский край': 10,
  'Южно-Сахалинск': 11, 'Магадан': 11,
};
const RU_MON = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
const sp = s => String(s || '').replace(/\s+/g, ' ').trim();
const ymd = (m, d) => `${m >= 7 ? Y0 : Y0 + 1}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
const hm = s => { const m = sp(s).match(/^(\d{1,2}):(\d{2})/); return m ? `${m[1].padStart(2, '0')}:${m[2]}` : '' };

// ---------- разбор (без сети, проверяется тестом test_season.js) ----------
// КХЛ: строки календаря {dd: "12-15", cards: [{t: " 12:30мск ", pl: "Владивосток", nm: ["Адмирал", "Амур"], href: "/game/1436/902349/preview/"}]}
function khlRows(raw) {
  const out = [];
  for (const r of raw) {
    const m = String(r.dd || '').match(/^(\d{2})-(\d{2})$/);
    if (!m) throw new Error(`КХЛ: день без даты «${r.dd}»`);
    for (const c of r.cards) {
      const id = (String(c.href || '').match(/\/game\/\d+\/(\d+)/) || [])[1];
      const nm = (c.nm || []).map(sp);
      if (nm.length !== 2) throw new Error(`КХЛ ${r.dd}: не две команды (${nm.join(' / ')})`);
      out.push([ymd(+m[1], +m[2]), hm(c.t), nm[0], nm[1], sp(c.pl), id ? +id : 0]);
    }
  }
  return out;
}
// ВХЛ: дни {dt: "12 Декабря", ms: [{num: "№464", h, a, city, t: " 09:00 ", href: "https://online.vhlru.ru/online/904459.html"}]}
function vhlRows(raw, old = [], strip = []) {
  const out = [];
  for (const day of raw) {
    const m = sp(day.dt).toLowerCase().match(/^(\d{1,2}) ([а-яё]+)/);
    const mon = m ? RU_MON.indexOf(m[2]) + 1 : 0;
    if (!mon) throw new Error(`ВХЛ: день без даты «${day.dt}»`);
    for (const x of day.ms) {
      const num = +(sp(x.num).match(/\d+/) || [0])[0];
      if (!num || !sp(x.h) || !sp(x.a)) throw new Error(`ВХЛ ${sp(day.dt)}: не разобран матч ${JSON.stringify(x).slice(0, 200)}`);
      const row = [ymd(mon, +m[1]), hm(x.t), sp(x.h), sp(x.a), sp(x.city), num];
      // Перед вбрасыванием основной календарь меняет время на «подготовка».
      // Верхнее табло той же страницы ещё содержит время МСК. Игровые часы не подходят.
      const status = sp(x.status).toLowerCase();
      if (!row[1] && (status === 'подготовка' || (!/перен|отмен|уточн/.test(status) && /^\d+\s*:\s*\d+$/.test(sp(x.score))))) {
        const times = new Set(strip.filter(s => x.link && s.link === x.link && s.teams === x.teams &&
          /^\d+,\d+$/.test(x.teams) && sp(s.day).toLowerCase() === (+m[1] + ' ' + RU_MON[mon-1].slice(0,3)) &&
          /^(?:[01]?\d|2[0-3]):[0-5]\d мск$/i.test(sp(s.t))).map(s => hm(s.t)));
        const previous = old.filter(r => r[5] === num && r[0] === row[0] && r[2] === row[2] && r[3] === row[3] && r[4] === row[4]);
        if (times.size === 1) row[1] = [...times][0];
        else if (!times.size && previous.length === 1) row[1] = previous[0][1];
      }
      out.push(row);
    }
  }
  return out;
}
// МХЛ: {num: "#470", t: "11:00", d: "Вс, 13.12.2026", names: ["МХК Молот", "Толпар"], city: "Пермь"}
function mhlRows(raw) {
  return raw.map(x => {
    const d = sp(x.d).match(/(\d{2})\.(\d{2})\.(\d{4})/), num = +(sp(x.num).match(/\d+/) || [0])[0];
    const nm = (x.names || []).map(sp);
    if (!d || !num || nm.length !== 2) throw new Error(`МХЛ: не разобран матч ${JSON.stringify(x).slice(0, 200)}`);
    return [`${d[3]}-${d[2]}-${d[1]}`, hm(x.t), nm[0], nm[1], sp(x.city), num];
  });
}
// город не указан (у КХЛ так бывает в карточке) — самый частый город домашних матчей тех же хозяев; сколько заполнено — в лог
function fillCity(rows) {
  const by = {};
  for (const r of rows) if (r[4]) { const c = by[r[2]] = by[r[2]] || {}; c[r[4]] = (c[r[4]] || 0) + 1 }
  const who = [];
  const out = rows.map(r => { if (r[4] || !by[r[2]]) return r; const c = Object.entries(by[r[2]]).sort((a, b) => b[1] - a[1])[0][0]; who.push(`${r[0]} ${r[2]} — ${r[3]} → ${c}`); return [...r.slice(0, 4), c, r[5]] });
  return { rows: out, who };
}
// одинаковые матчи (страница показала дважды — «будущие» и «прошедшие», соседние страницы) — один раз; по дате и времени
function uniq(rows) {
  const by = new Map();
  for (const r of rows) { const k = r[5] || `${r[0]}|${r[2]}|${r[3]}`, o = by.get(k); if (!o || (!o[1] && r[1])) by.set(k, r) }
  return [...by.values()].sort((a, b) => a[0].localeCompare(b[0]) || a[1].localeCompare(b[1]) || a[5] - b[5]);
}
// Проверка лиги: что не так (пустой список — всё хорошо). today — «ГГГГ-ММ-ДД» по Уфе.
function check(lg, rows, old, today) {
  const bad = [];
  if (rows.length < MIN[lg]) bad.push(`${LEAGUE[lg]}: всего ${rows.length} матчей (ждём не меньше ${MIN[lg]})`);
  const cnt = rows2teams(rows), oc = old ? rows2teams(old) : {};
  for (const [t, n] of Object.entries(oc)) if ((cnt[t] || 0) < n) bad.push(`${LEAGUE[lg]}: у «${t}» было ${n} матчей, стало ${cnt[t] || 0}`);
  if (old && rows.length < old.length) bad.push(`${LEAGUE[lg]}: матчей было ${old.length}, стало ${rows.length}`);
  const noCity = [...new Set(rows.filter(r => !(r[4] in TZ)).map(r => r[4] || '(пусто)'))];
  if (noCity.length) bad.push(`${LEAGUE[lg]}: нет часового пояса для: ${noCity.join(', ')} — добавить в TZ`);
  const noTime = rows.filter(r => r[0] >= today && !r[1]);
  if (noTime.length > rows.length / 20) bad.push(`${LEAGUE[lg]}: у ${noTime.length} будущих матчей нет времени`);
  for (const r of rows) if (r[2] === r[3]) bad.push(`${LEAGUE[lg]}: ${r[0]} «${r[2]}» играет сам с собой`);
  return bad;
}
function rows2teams(rows) { const c = {}; for (const r of rows) for (const t of [r[2], r[3]]) c[t] = (c[t] || 0) + 1; return c }

// CAL «Салавата» в index.html против khl.ru. CAL: [["2026-12-15","17:00","Ак Барс",1],…] (время МСК, 1 — дома).
const KHL_NAMES = { 'Торпедо': 'Торпедо НН', 'Драконы': 'Шанхай Дрэгонс', 'ХК Сочи': 'Сочи' };
const SAL = 'Салават Юлаев';
function calSync(cal, khl, today) {
  const nm = s => KHL_NAMES[s] || s;
  const ours = khl.filter(r => r[2] === SAL || r[3] === SAL).map(r => ({ d: r[0], t: r[1], o: nm(r[2] === SAL ? r[3] : r[2]), h: r[2] === SAL ? 1 : 0 }));
  const fut = ours.filter(g => g.d >= today), calFut = cal.filter(c => c[0] >= today);
  const key = g => `${g.d}|${g.o}|${g.h}`;
  const have = new Set(calFut.map(c => key({ d: c[0], o: c[2], h: c[3] ? 1 : 0 }))), want = new Set(fut.map(key));
  const diff = [...[...want].filter(k => !have.has(k)).map(k => 'на khl.ru есть, в CAL нет: ' + k), ...[...have].filter(k => !want.has(k)).map(k => 'в CAL есть, на khl.ru нет: ' + k)];
  if (diff.length) return { cal, changed: [], diff };
  const changed = [];
  const out = cal.map(c => {
    const g = c[0] >= today && fut.find(x => x.d === c[0]);
    if (g && g.t && g.t !== c[1]) { changed.push(`${c[0]} ${c[2]}: ${c[1] || '—'} → ${g.t} мск`); const n = c.slice(); n[1] = g.t; return n }
    return c;
  });
  return { cal: out, changed, diff };
}

// Запасной источник только при недоступности сайта. Ошибки разбора и проверки
// карточек нельзя скрывать за успешным ответом другого источника.
class CalendarUnavailable extends Error {}

async function mobilePage(url, signal) {
  const response = await fetch(url, { signal, redirect: 'error', headers: { 'Cache-Control': 'no-cache' } });
  if (!response.ok) throw new Error('HTTP ' + response.status);
  return response.json();
}

// API отдаёт по 16 встреч. Переносы времени принимаем только при однозначной
// сверке ВСЕХ оставшихся игр. У МХЛ khl_id не равен номеру в календаре сайта.
async function mobileCalendar(lg, old, today, read = mobilePage) {
  const stage = { khl: 1436, mhl: 1440 }[lg];
  const end = `${Y0 + 1}-04-01`;
  const upcoming = old.filter(r => r[0] >= today);
  if (!stage || !upcoming.length || upcoming.some(r => r[0] >= end)) throw new Error('Нет опорного календаря');
  const key = (id, d, h, a) => lg === 'khl' ? id : JSON.stringify([d, h, a]);
  const pending = new Map(upcoming.map(r => [key(r[5], r[0], r[2], r[3]), r]));
  if (pending.size !== upcoming.length) throw new Error('Неоднозначный календарь');
  const ids = new Set(), rows = old.filter(r => r[0] < today);
  const midnight = d => Date.parse(d + 'T00:00:00+03:00') / 1000;
  const query = new URLSearchParams({
    'q[start_at_gt_time_from_unixtime]': midnight(today) - 1,
    'q[start_at_lt_time_from_unixtime]': midnight(end), order_direction: 'asc'
  });
  const budget = AbortSignal.timeout(120000);
  for (let page = 1; ; page++) {
    query.set('page', page);
    const items = await read(`https://khl.api.webcaster.pro/api/${lg}_mobile/events_v2.json?${query}`,
      AbortSignal.any([budget, AbortSignal.timeout(15000)]));
    if (!Array.isArray(items) || items.length > 16) throw new Error('Неизвестная страница календаря');
    for (const { event: e } of items) {
      if (e?.outer_stage_id !== stage || e.not_regular !== false || !Number.isSafeInteger(e.start_at) ||
          !Number.isSafeInteger(e.khl_id) || e.khl_id <= 0 || ids.has(e.khl_id) ||
          !['not_yet_started', 'in_progress', 'finished'].includes(e.game_state_key))
        throw new Error('Неверная стадия, статус или повтор матча');
      ids.add(e.khl_id);
      const when = new Date(e.start_at + 3 * 3600e3).toISOString();
      const d = when.slice(0, 10), t = when.slice(11, 16), h = sp(e.team_a?.name), a = sp(e.team_b?.name);
      const k = key(e.khl_id, d, h, a), r = pending.get(k);
      if (!r || d < today || d >= end || r[2] !== h || r[3] !== a || (!sp(e.location) && d !== r[0]))
        throw new Error('Не совпали дата, номер или стороны встречи');
      pending.delete(k);
      rows.push([d, t, h, a, sp(e.location) || r[4], r[5]]);
    }
    if (items.length < 16) break;
  }
  if (pending.size) throw new Error('В API нет матчей: ' + pending.size);
  return rows;
}

// ---------- сбор в браузере ----------
async function open(p, url, sel) {
  let err;
  for (let t = 0; t < 3; t++) {
    try {
      const r = await p.goto(url, { waitUntil: 'domcontentloaded', timeout: 90000 })
        .catch(e => { throw new CalendarUnavailable(String(e).slice(0, 200)) });
      if (r && r.status() >= 400) throw new CalendarUnavailable(`HTTP ${r.status()}`);
      await p.waitForSelector(sel, { state: 'attached', timeout: 45000 });
      await p.waitForTimeout(1500);
      return;
    } catch (e) {
      // У КХЛ и МХЛ остаётся штатный повтор через 20 с. Не тратим на тайм-ауты
      // шесть попыток подряд до обращения к независимому источнику.
      if (e instanceof CalendarUnavailable && url !== SRC.vhl) throw e;
      err = e;
      if (t < 2) await p.waitForTimeout(3000);
    }
  }
  throw new Error(`${url}: ${String(err).slice(0, 200)}`);
}
async function getKhl(p) {
  await open(p, SRC.khl, 'li.match-card');
  return khlRows(await p.evaluate(() => [...document.querySelectorAll('li.calendar__row')].map(row => {
    const d = row.querySelector('.calendar__date'), q = (c, s) => (c.querySelector(s) || {}).textContent || '';
    return { dd: d && d.getAttribute('data-date'), cards: [...row.querySelectorAll('li.match-card')].map(c => ({ t: q(c, '.match-card__time'), pl: q(c, '.match-card__place'),
      nm: [...c.querySelectorAll('.match-card__name')].map(x => x.textContent), href: (c.querySelector('a[href*="/game/"]') || { getAttribute: () => '' }).getAttribute('href') })) };
  })));
}
function vhlPage() {
  const q = (c, s) => c.querySelector(s)?.textContent || '';
  const ref = c => ({
    link: c.querySelector('a[href^="https://online.vhlru.ru/online/"]')?.href,
    teams: [...c.querySelectorAll('img[src*="/teams/ru/1430/"]')].map(i => i.src.match(/\/1430\/(\d+)\//)?.[1]).join(',')
  });
  const strip = [];
  let day = '';
  for (const c of document.querySelectorAll('.frontpage_calendar__day, .frontpage_calendar__match')) {
    if (c.classList.contains('frontpage_calendar__day')) day = c.textContent;
    else strip.push({ day, ...ref(c), t: q(c, '.frontpage_calendar__match-status time') });
  }
  const days = [...document.querySelectorAll('.calendar-page__day')].map(day => ({
    dt: q(day, '.calendar-page__day-date'), ms: [...day.querySelectorAll('.calendar-page__match')].map(m => ({
      ...ref(m), num: q(m, '.calendar-page__match-num'), status: q(m, '.calendar-page__match-status'), score: q(m, '.calendar-page__match-score_total'),
      h: q(m, '.calendar-page__match-team--home .calendar-page__match-team-name'), a: q(m, '.calendar-page__match-team--guest .calendar-page__match-team-name'),
      city: q(m, '.calendar-page__match-city'), t: q(m, '.calendar-page__match-date-time') }))
  }));
  return { days, strip };
}
async function getVhl(p, log, old) {
  await open(p, SRC.vhl, '.calendar-page__match');
  const { days, strip } = await p.evaluate(vhlPage);
  return vhlRows(days, old, strip);
}
async function mhlPage(p, url) {
  await open(p, url, '.b_calendar_item');
  return p.evaluate(() => ({
    items: [...document.querySelectorAll('.b_calendar_item')].map(it => {
      const q = s => (it.querySelector(s) || {}).textContent || '', c = it.querySelector('.b_calendar_item_col-center');
      return { num: q('.b_calendar_item_game_num'), t: q('.b_calendar_item_game_time'), d: q('.b_calendar_item_game_date'),
        names: [...it.querySelectorAll('.b_calendar_item_team_name')].map(x => x.textContent),
        city: c ? [...c.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join(' ') : '' };
    }),
    more: [...document.querySelectorAll('a[href*="PAGEN_"]')].map(a => a.href),
  }));
}
// Во время трансляции МХЛ иногда оставляет только названия двух клубов.
// Сопоставляем после обхода всех страниц, чтобы не спутать парные встречи.
function mhlMonth(items, month, old, log) {
  const blanks = new Map(), rows = [];
  for (const x of items) {
    const pair = (x.names || []).map(sp);
    // Одна и та же трансляция может попасть на несколько страниц без номера.
    if (![x.num,x.d,x.t,x.city].some(sp) && pair.length===2 && pair.every(Boolean)) blanks.set(JSON.stringify(pair),pair);
    else rows.push(...mhlRows([x]));
  }
  const ym = ymd(month,1).slice(0,7);
  const known = new Map(rows.map(r=>[r[5],r]));
  for (const [h,a] of blanks.values()) {
    const samePair = r=>r[0].slice(0,7)===ym && r[2]===h && r[3]===a;
    const prior = old.filter(samePair);
    const matches = prior.filter(r=>!known.has(r[5]));
    if (prior.some(r=>known.has(r[5]) && !samePair(known.get(r[5])))) throw new Error('МХЛ: неоднозначная карточка '+h+' — '+a);
    // Если все встречи уже разобраны по номерам, оставляем их свежие даты и время.
    if (prior.length && !matches.length) continue;
    if (matches.length!==1) throw new Error('МХЛ: неоднозначная карточка '+h+' — '+a);
    const r=matches[0];
    log('МХЛ: неполная карточка, оставлено прежнее расписание №'+r[5]+' '+r[0]+' '+h+' — '+a);
    rows.push(r.slice());
  }
  return rows;
}
async function getMhl(p, log, old=[]) {
  const all = [];
  for (const m of [9, 10, 11, 12, 1, 2, 3]) {
    const seen = new Set(), todo = [`${SRC.mhl}${m}/0/`];
    const items = [];
    while (todo.length && seen.size < 25) {
      const u = todo.shift();
      if (seen.has(u)) continue;
      seen.add(u);
      const r = await mhlPage(p, u);
      items.push(...r.items);
      for (const x of r.more) if (!seen.has(x)) todo.push(x);
    }
    all.push(...mhlMonth(items,m,old,log));
    log(`МХЛ, месяц ${m}: страниц ${seen.size}, карточек ${items.length}`);
  }
  return all;
}

// Страница может открыться успешно, пока лига ещё перестраивает календарь.
// Повторяем только её сбор, один раз, с той же проверкой полноты.
async function collectLeague(lg, load, old, today, log=console.log, wait=ms=>new Promise(resolve=>setTimeout(resolve,ms)), read=mobilePage) {
  function validate(rows) {
    const f = fillCity(uniq(rows));
    const bad = check(lg, f.rows, old, today);
    if (bad.length) throw new Error(bad.join('\n'));
    return f;
  }
  try { return validate(await load()) }
  catch (e) {
    log(LEAGUE[lg] + ': повтор через 20 с — ' + String(e).slice(0,300));
    await wait(20000);
    try { return validate(await load()) }
    catch (again) {
      if (!(e instanceof CalendarUnavailable && again instanceof CalendarUnavailable) || lg === 'vhl') throw again;
      log(LEAGUE[lg] + ': сайт повторно недоступен, сверяем по официальному API');
      const f = validate(await mobileCalendar(lg, old, today, read));
      log(LEAGUE[lg] + ': API подтвердил матчей с ' + today + ': ' + f.rows.filter(r => r[0] >= today).length);
      return f;
    }
  }
}

async function main() {
  const args = process.argv.slice(2), dry = args.includes('--dry'), file = args.find(a => !a.startsWith('--'));
  const old = fs.existsSync(OUT) ? JSON.parse(fs.readFileSync(OUT, 'utf8')) : {};
  const today = new Date(Date.now() + 5 * 3600e3).toISOString().slice(0, 10);
  const { chromium } = require('playwright');
  const b = await chromium.launch();
  const p = await b.newPage({ locale: 'ru-RU', userAgent: UA, viewport: { width: 1400, height: 900 } });
  const got = {}, errs = [];
  for (const [lg, get] of [['khl', getKhl], ['vhl', getVhl], ['mhl', getMhl]]) {
    try {
      const f = await collectLeague(lg, () => get(p, console.log, old[lg]), old[lg], today);
      got[lg] = f.rows;
      if (f.who.length) console.log(`${LEAGUE[lg]}: город не указан у ${f.who.length} матчей — взят домашний город хозяев: ${f.who.slice(0, 12).join('; ')}${f.who.length > 12 ? '…' : ''}`);
    } catch (e) { errs.push(`${LEAGUE[lg]}: сайт не собрался — ${String(e).slice(0, 300)}`) }
  }
  await b.close();
  const out = { v: 1, at: Object.assign({}, old.at), src: SRC, tz: TZ };
  for (const lg of ['khl', 'vhl', 'mhl']) {
    const rows = got[lg];
    if (rows) {
      const teams = rows2teams(rows), cities = [...new Set(rows.map(r => r[4]))];
      console.log(`${LEAGUE[lg]}: ${rows.length} матчей, ${Object.keys(teams).length} клубов, ${rows[0][0]} — ${rows[rows.length - 1][0]}; без времени впереди: ${rows.filter(r => r[0] >= today && !r[1]).length}`);
      console.log(`  города: ${cities.map(c => `${c}${c in TZ ? '' : ' (?)'}`).join(', ')}`);
      console.log(`  матчей у клубов: ${Object.entries(teams).sort((a, b) => b[1] - a[1]).map(([t, n]) => `${t} ${n}`).join(', ')}`);
      out[lg] = rows;
      out.at[lg] = new Date(Date.now() + 5 * 3600e3).toISOString().slice(0, 16).replace('T', ' ');
    } else if (old[lg]) out[lg] = old[lg];
  }
  // «Торос» и «Толпар» — главное: их матчи сверяем отдельно, чтобы видеть в логе
  for (const [lg, t] of [['vhl', 'Торос'], ['mhl', 'Толпар'], ['khl', SAL]]) {
    const g = (out[lg] || []).filter(r => r[2] === t || r[3] === t), fut = g.filter(r => r[0] >= today);
    console.log(`${t}: ${g.length} матчей в календаре, впереди ${fut.length}, ближайшие: ${fut.slice(0, 4).map(r => `${r[0]} ${r[1] || '—'} мск ${r[2]} — ${r[3]} (${r[4]})`).join('; ')}`);
  }
  let html = file && fs.existsSync(file) ? fs.readFileSync(file, 'utf8') : null;
  if (html && got.khl && out.khl === got.khl) {
    const m = html.match(/^const CAL=(\[.*?\]);?\s*$/m);
    const r = calSync(JSON.parse(m[1]), got.khl, today);
    if (r.diff.length) errs.push('CAL «Салавата» не сходится с khl.ru (CAL не тронут):\n  ' + r.diff.join('\n  '));
    if (r.changed.length) {
      console.log('CAL: время поменялось на khl.ru:\n  ' + r.changed.join('\n  '));
      html = html.replace(/^const CAL=\[.*?\];?\s*$/m, () => `const CAL=${JSON.stringify(r.cal)};`);
      if (!dry) fs.writeFileSync(file, html);
    } else if (!r.diff.length) console.log('CAL «Салавата» совпадает с khl.ru');
  }
  const same = ['khl', 'vhl', 'mhl'].every(lg => JSON.stringify(out[lg]) === JSON.stringify(old[lg]));
  if (!dry && !same) {
    fs.writeFileSync(OUT, '{"v":1,"at":' + JSON.stringify(out.at) + ',\n"src":' + JSON.stringify(out.src) + ',\n"tz":' + JSON.stringify(out.tz) + ',\n'
      + ['khl', 'vhl', 'mhl'].filter(lg => out[lg]).map(lg => `"${lg}":[\n` + out[lg].map(r => JSON.stringify(r)).join(',\n') + '\n]').join(',\n') + '\n}\n');
    console.log('season.json записан');
  } else console.log(same ? 'календари не изменились' : 'проверка, запись пропущена (--dry)');
  if (errs.length) { console.log('НЕ СОШЛОСЬ:\n ' + errs.join('\n ')); process.exit(1) }
}

module.exports = { collectLeague, mobileCalendar, getKhl, getMhl, mhlMonth, khlRows, vhlPage, vhlRows, mhlRows, uniq, fillCity, check, calSync, TZ };
if (require.main === module) main().catch(e => { console.error(e); process.exit(1) });
