// Сборщик календарей сезона без сети: node .github/data/test_season.js
// Сырые данные — в том виде, как их отдаёт страница (вёрстка khl.ru, vhlru.ru, mhl.khl.ru на 12.12.2026), и настоящий season.json.
const fs = require('fs');
const path = require('path');
const S = require('./season_build.js');
let ok = true;
const expect = (name, got, want) => {
  const g = JSON.stringify(got), w = JSON.stringify(want), good = g === w;
  ok = ok && good;
  console.log(good ? '✓' : '✗', name, good ? '' : `\n   получено: ${g}\n   ожидалось: ${w}`);
};

expect('КХЛ: дата «ММ-ДД» → год сезона, время «12:30мск», город, номер матча',
  S.khlRows([{ dd: '12-15', cards: [{ t: '\n 12:30мск ', pl: 'Владивосток', nm: ['Адмирал', 'Амур'], href: '/game/1436/902349/preview/' }] },
    { dd: '03-20', cards: [{ t: ' 14:30мск ', pl: 'Уфа', nm: [' Салават Юлаев ', 'Трактор'], href: '/game/1436/902719/preview/' }] }]),
  [['2026-12-15', '12:30', 'Адмирал', 'Амур', 'Владивосток', 902349], ['2027-03-20', '14:30', 'Салават Юлаев', 'Трактор', 'Уфа', 902719]]);
expect('ВХЛ: «12 Декабря» → дата, «№464», хозяева и гости, время мск; сыгранный — без времени',
  S.vhlRows([{ dt: ' 12 Декабря ', ms: [{ num: '№464', h: ' Металлург Нк ', a: 'ХК Норильск', city: ' Новокузнецк ', t: ' 09:00 ' }] },
    { dt: '10 Января', ms: [{ num: '№551', h: 'ХК Калуга', a: 'Торос', city: 'Калуга', t: '' }] }]),
  [['2026-12-12', '09:00', 'Металлург Нк', 'ХК Норильск', 'Новокузнецк', 464], ['2027-01-10', '', 'ХК Калуга', 'Торос', 'Калуга', 551]]);
expect('МХЛ: «Вс, 13.12.2026», «#470», левая команда — хозяева, город — текст под датой',
  S.mhlRows([{ num: '#470', t: '11:00', d: 'Вс, 13.12.2026', names: ['МХК Молот', 'Толпар'], city: '\n Пермь ' }]),
  [['2026-12-13', '11:00', 'МХК Молот', 'Толпар', 'Пермь', 470]]);
let bad = '';
try { S.mhlRows([{ num: '', t: '', d: '13.12.2026', names: ['Толпар'] }]) } catch (e) { bad = String(e) }
expect('МХЛ: не разобрался матч — ошибка, а не пустая строка', bad.startsWith('Error: МХЛ: не разобран матч'), true);
const dup = [['2026-12-13', '', 'МХК Молот', 'Толпар', 'Пермь', 470], ['2026-12-13', '11:00', 'МХК Молот', 'Толпар', 'Пермь', 470], ['2026-12-12', '09:00', 'А', 'Б', 'Уфа', 464]];
expect('один матч дважды («будущие» и «прошедшие», соседние страницы) — один раз, с временем; по дате', S.uniq(dup),
  [['2026-12-12', '09:00', 'А', 'Б', 'Уфа', 464], ['2026-12-13', '11:00', 'МХК Молот', 'Толпар', 'Пермь', 470]]);
expect('город не указан — домашний город хозяев',
  S.fillCity([['2026-12-01', '19:00', 'Драконы', 'СКА', 'Шанхай', 1], ['2026-12-05', '19:00', 'Драконы', 'ЦСКА', '', 2]]).rows.map(r => r[4]), ['Шанхай', 'Шанхай']);
const rows = [];
for (let i = 0; i < 800; i++) rows.push([`2027-0${1 + (i % 3)}-1${i % 10}`, '17:00', i % 2 ? 'Торос' : 'Барс', i % 2 ? 'Барс' : 'Торос', 'Нефтекамск', i + 1]);
expect('проверка лиги: всё на месте — пусто', S.check('vhl', rows, rows, '2026-12-12'), []);
expect('проверка лиги: стало меньше матчей, у клуба пропали матчи, город без пояса, нет времени впереди',
  S.check('vhl', rows.slice(0, 760).map((r, i) => i < 50 ? [r[0], '', r[2], r[3], 'Атлантида', r[5]] : r), rows, '2026-12-12'),
  ['ВХЛ: у «Барс» было 800 матчей, стало 760', 'ВХЛ: у «Торос» было 800 матчей, стало 760', 'ВХЛ: матчей было 800, стало 760',
    'ВХЛ: нет часового пояса для: Атлантида — добавить в TZ', 'ВХЛ: у 50 будущих матчей нет времени']);
const cal = [['2026-12-01', '17:00', 'Ак Барс', 1], ['2026-12-15', '17:00', 'Торпедо НН', 0], ['2026-12-17', '19:30', 'Шанхай Дрэгонс', 1]];
const khl = [['2026-12-15', '19:30', 'Торпедо', 'Салават Юлаев', 'Нижний Новгород', 1], ['2026-12-17', '19:30', 'Салават Юлаев', 'Драконы', 'Уфа', 2],
  ['2026-12-17', '19:30', 'СКА', 'ЦСКА', 'Санкт-Петербург', 3]];
expect('CAL «Салавата»: время перенесли на khl.ru — CAL поправлен (названия клубов — как в приложении), сыгранные не трогаем',
  S.calSync(cal, khl, '2026-12-12'), { cal: [cal[0], ['2026-12-15', '19:30', 'Торпедо НН', 0], cal[2]], changed: ['2026-12-15 Торпедо НН: 17:00 → 19:30 мск'], diff: [] });
const r2 = S.calSync(cal, [khl[0]], '2026-12-12');
expect('CAL «Салавата»: на khl.ru другой набор матчей — CAL не тронут, расхождение в списке', [r2.cal === cal, r2.changed, r2.diff],
  [true, [], ['в CAL есть, на khl.ru нет: 2026-12-17|Шанхай Дрэгонс|1']]);

// настоящий season.json в репозитории
const F = path.join(__dirname, '..', 'server', 'season.json');
if (fs.existsSync(F)) {
  const j = JSON.parse(fs.readFileSync(F, 'utf8')), lgs = ['khl', 'vhl', 'mhl'];
  const all = lgs.flatMap(lg => j[lg] || []);
  expect('season.json: три лиги, строки [дата, ЧЧ:ММ или "", хозяева, гости, город, номер]', [lgs.every(lg => (j[lg] || []).length > 500),
    all.every(r => r.length === 6 && /^\d{4}-\d\d-\d\d$/.test(r[0]) && /^(\d\d:\d\d)?$/.test(r[1]) && r[2] && r[3] && r[2] !== r[3] && r[4] && r[5] > 0)], [true, true]);
  expect('season.json: у каждого города есть часовой пояс', [...new Set(all.map(r => r[4]))].filter(c => typeof j.tz[c] !== 'number'), []);
  const n = (lg, t) => (j[lg] || []).filter(r => r[2] === t || r[3] === t).length;
  expect('season.json: «Салават» — 68 матчей КХЛ, «Торос» — 58 ВХЛ, «Толпар» — 54 МХЛ', [n('khl', 'Салават Юлаев'), n('vhl', 'Торос'), n('mhl', 'Толпар')], [68, 58, 54]);
}
const blank = {num:'',t:'',d:'',names:['Динамо-Шинник','Красная машина Юниор'],city:'  '};
const prior = ['2026-12-19','17:00',...blank.names,'Бобруйск',498];
const assert = require('node:assert/strict');
const omsk = {num:'№548',h:'Омские Крылья',a:'Зауралье',city:'Омск',status:'подготовка',link:'https://online.vhlru.ru/online/904543.html',teams:'795,109'};
const banner = {link:omsk.link,teams:omsk.teams,day:'29 Дек',t:'14:00 мск'};
const scheduled = ['2026-12-29','14:00',omsk.h,omsk.a,omsk.city,548];
const start = (match, old=[], strip=[], dt='29 Декабря') => S.vhlRows([{dt,ms:[{...omsk,...match}]}],old,strip)[0][1];
assert.equal(start({},[],[banner]),'14:00');
assert.equal(start({},[scheduled]),'14:00');
assert.equal(start({status:'',score:'2:1'},[scheduled]),'14:00');
assert.equal(start({t:'15:30'},[scheduled],[banner]),'15:30');
assert.equal(start({},[scheduled],[{...banner,t:'14:30 мск'}]),'14:30');
assert.equal(start({},[scheduled],[banner,{...banner,t:'15:00 мск'}]),'');
for (const changed of [{teams:'109,795'},{day:'30 Дек'},{link:'другая'},{t:'02:27'},{t:'24:00 мск'}])
  assert.equal(start({},[],[{...banner,...changed}]),'');
for (const changed of [{status:'перенесён'},{status:'время уточняется'},{status:'отменён'},{num:'№549'},{h:omsk.a,a:omsk.h}])
  assert.equal(start(changed,[scheduled]),'');
assert.equal(start({},[scheduled],[banner],'30 Декабря'),'');
console.log('✓ ВХЛ — подготовка, табло, перенос, новый старт, неоднозначное и игровое время');
expect('МХЛ — неполная карточка с единственным совпадением', S.mhlMonth([blank],12,[prior],()=>{}), [prior]);
assert.throws(()=>S.mhlMonth([blank],12,[prior,[...prior.slice(0,5),499]],()=>{}), /МХЛ: неоднозначная карточка/);
assert.throws(()=>S.mhlMonth([blank],11,[prior],()=>{}), /МХЛ: неоднозначная карточка/);
console.log('✓ МХЛ — неоднозначная пара и совпадение в другом месяце отклонены');

// Игры из семи аварийных запусков 12–22 декабря. МХЛ повторяет карточки на соседних страницах.
const raw = ([date,t,h,a,city,id]) => ({num:'#'+id,t,d:date.split('-').reverse().join('.'),names:[h,a],city});
// Снимок из season.json от 22.12.2026, чтобы последующие переносы не ломали сам сбор.
const december = [
  ['2026-12-12','','Крылья Советов','Сахалинские Акулы','Москва',464],
  ['2026-12-13','','Ирбис','Белые Медведи','Казань',468],
  ['2026-12-13','','Крылья Советов','Сахалинские Акулы','Москва',469],
  ['2026-12-14','','Ирбис','Белые Медведи','Казань',475],
  ['2026-12-16','','Алмаз','Сахалинские Акулы','Череповец',484],
  ['2026-12-17','','Алмаз','Сахалинские Акулы','Череповец',487],
  ['2026-12-18','','Красная Армия','МХК Спартак МАХ','Москва',492],
  ['2026-12-19','','Динамо-Шинник','Красная машина Юниор','Бобруйск',498],
  ['2026-12-19','','Мамонты Югры','Толпар','Ханты-Мансийск',500],
  ['2026-12-22','12:00','Тайфун','Амурские Тигры','Владивосток',512],
];
for (const id of [464,468,487,492,498,500,512]) {
  const game = december.find(r=>r[5]===id);
  const live = {...blank,names:game.slice(2,4)};
  const items = [live,...december.filter(r=>r!==game).map(raw),{...live,names:live.names.map(s=>' '+s+'\n')},live];
  const logs = [];
  const restored = S.mhlMonth(items,12,december,s=>logs.push(s));
  assert.deepEqual(S.uniq(restored), S.uniq(december));
  assert.equal(restored.length,december.length);
  assert.equal(logs.filter(s=>s.includes('№'+id)).length,1);
}
console.log('✓ МХЛ — семь случаев, повтор неполной карточки и парные матчи');
const moved = {...raw(prior), t:'18:30'};
assert.deepEqual(S.mhlMonth([blank,moved,blank],12,[prior],()=>{}), S.mhlRows([moved]));
for (const prev of [[], [[...prior.slice(0,2),...blank.names.slice().reverse(),'Уфа',498]],
  [['2025-12-19',...prior.slice(1)]], [prior,[...prior.slice(0,5),499]]]) {
  assert.throws(()=>S.mhlMonth([blank,blank],12,prev,()=>{}), /неоднозначная карточка/);
}
assert.throws(()=>S.mhlMonth([blank,{...blank,t:'17:00'}],12,[prior],()=>{}), /не разобран матч/);
assert.throws(()=>S.mhlMonth([blank,{...moved,names:['А','Б']}],12,[prior],()=>{}), /неоднозначная карточка/);
assert.throws(()=>S.mhlMonth([blank,{...moved,names:['А','Б']}],12,[prior,[...prior.slice(0,5),499]],()=>{}), /неоднозначная карточка/);
console.log('✓ МХЛ — приоритет свежего времени, отказ при подмене пары, сезона или неполных данных');

async function retries() {
  let calls = 0, pauses = 0;
  const collect = load => S.collectLeague('vhl',load,rows,'2026-12-12',()=>{},async()=>{pauses++});
  const f = await collect(()=>++calls===1 ? rows.slice(1) : rows);
  assert.deepEqual([calls,pauses,f.rows.length],[2,1,rows.length]);
  calls = pauses = 0;
  await collect(()=>{ calls++; return rows });
  assert.deepEqual([calls,pauses],[1,0]);
  calls = pauses = 0;
  await assert.rejects(collect(()=>{ calls++; throw new Error('недоступно') }),/недоступно/);
  assert.deepEqual([calls,pauses],[2,1]);
  await assert.rejects(collect(()=>rows.slice(1)), /матчей было 800, стало 799/);
  console.log('✓ Повтор только сбойной лиги, постоянную ошибку не скрываем');
}
async function reserve() {
  const today = '2026-12-27';
  const old = JSON.parse(fs.readFileSync(F, 'utf8'));
  const fake = (lg, [d,t,h,a,city,id]) => ({event:{
    outer_stage_id: lg === 'khl' ? 1436 : 1440, not_regular: false,
    khl_id: lg === 'khl' ? id : 903018 + id, game_state_key:'not_yet_started',
    team_a: {name:h}, team_b: {name:a}, location:city,
    start_at:Date.parse(d + 'T' + (t || '15:00') + ':00+03:00')
  }});
  for (const lg of ['khl','mhl']) {
    let attempts = 0, pages = 0;
    const p = {goto: async () => { attempts++; throw Error('net::ERR_CONNECTION_TIMED_OUT') }};
    const load = () => (lg === 'khl' ? S.getKhl(p) : S.getMhl(p,()=>{}));
    const future = old[lg].filter(r => r[0] >= today), items = future.map(r => fake(lg, r));
    const read = async url => {
      const {pathname,searchParams:q} = new URL(url);
      assert.equal(pathname, '/api/' + lg + '_mobile/events_v2.json');
      assert.equal(+q.get('q[start_at_gt_time_from_unixtime]'), 1798318799);
      assert.equal(+q.get('page'), ++pages);
      return items.slice((pages-1)*16, pages*16);
    };
    const first = items[0].event;
    first.start_at = Date.parse(today + 'T19:30:00+05:00');
    first.location = null;
    const result = await S.collectLeague(lg,load,old[lg],today,()=>{},async ms=>assert.equal(ms,20000),read);
    assert.equal(attempts,2);
    assert.equal(pages,Math.floor(future.length/16)+1);
    assert.deepEqual(result.rows.filter(r=>r[0]<today),old[lg].filter(r=>r[0]<today));
    assert.deepEqual(result.rows.find(r=>r[5]===future[0][5]),[today,'17:30',...future[0].slice(2)]);
    await assert.rejects(S.collectLeague(lg,load,old[lg],today,()=>{},async()=>{},async()=>[]),/нет матчей/);
    let reads = 0;
    const fallback = () => { reads++; return [] };
    await S.collectLeague(lg,()=>old[lg],old[lg],today,()=>{},async()=>{},fallback);
    await assert.rejects(S.collectLeague(lg,()=>old[lg].slice(1),old[lg],today,()=>{},async()=>{},fallback),/матчей было/);
    assert.equal(reads,0);
  }
  const home = ['2026-12-27','09:00','Кузнецкие Медведи','Реактор','Новокузнецк',533];
  const e = fake('mhl',home).event;
  const one = data => S.mobileCalendar('mhl',[home],today,async()=>data);
  for (const patch of [{not_regular:true},{outer_stage_id:1436},{team_a:e.team_b,team_b:e.team_a},
    {start_at:e.start_at+86400000},{game_state_key:'cancelled'},{start_at:null}])
    await assert.rejects(one([{event:{...e,...patch}}]));
  await assert.rejects(one([{event:e},{event:e}]),/повтор/);
  assert.deepEqual(await one([{event:e}]),[home]);
  console.log('✓ КХЛ и МХЛ: резерв при недоступности сайта, страницы, время и отказ при неполных данных');
}
retries().then(reserve).then(()=>{
  console.log(ok ? 'ВСЁ В ПОРЯДКЕ' : 'ЕСТЬ ОШИБКИ');
  process.exitCode = ok ? 0 : 1;
}).catch(e=>{ console.error(e); process.exitCode = 1 });
