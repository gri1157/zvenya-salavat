// Протоколы без браузера и сети. Запуск: node .github/data/test_league_games.js
const assert = require('node:assert/strict');
const { compact, check, write } = require('./league_games');

// Минимальные таблицы в формате pageTables. Минуты и 14 записей ленты
// взяты из match_stats и violations КХЛ, матч 902357 от 16.12.2026.
const incident = (side, entries) => ({
  cls: 'table__instance penalties-' + side,
  rows: [['Вр', 'Игрок', 'Мин', 'Нарушение'],
    ...entries.map(([time, n, value]) => [time, '№' + n, String(value), '']), ['Итого: ' + entries.length]],
});
const log = [
  incident('home', [['16:41', 33, 5], ['36:20', 95, 2], ['42:07', 24, 2], ['60:00', 33, 2], ['60:00', 59, 2]]),
  incident('visitor', [['09:05', 73, 5], ['36:20', 97, 2], ['39:38', 65, 2], ['42:07', 57, 2], ['45:42', 56, 2],
    ['51:20', 89, 2], ['60:00', 4, 10], ['60:00', 57, 2], ['60:00', 56, 2]]),
];
const group = (cap, numbers, pim = {}) => ({
  cap, rows: [['Игрок', '№', 'И', 'Штр'],
    ...numbers.map(n => ['', String(n), n === 60 || n === 82 ? '0' : '1', String(pim[n] || 0)])],
});
const players = [
  group('Вратари', [20, 82]),
  group('Защитники', [44, 96, 53, 58, 64, 7, 33], { 33: 9 }),
  group('Нападающие', [10, 95, 63, 14, 86, 16, 92, 71, 24, 94, 59, 29], { 95: 2, 24: 2, 59: 2 }),
  group('Вратари', [60, 35]),
  group('Защитники', [4, 32, 52, 43, 53, 18, 73, 89], { 4: 10, 73: 5, 89: 2 }),
  group('Нападающие', [61, 57, 13, 65, 97, 37, 71, 81, 56, 21, 72, 87], { 57: 6, 65: 2, 97: 2, 56: 4 }),
];
const title = 'Ак Барс - Салават Юлаев: протокол игры, матч КХЛ 16 декабря 2026';
const minutes = tables => compact(902357, { title, tables }, [6, 5]).pim;
assert.deepEqual(minutes(log), [13, 29]);
assert.deepEqual(minutes([...log, ...players]), [15, 31]);
assert.deepEqual(minutes([...log, ...players.slice(1)]), [13, 29], 'без вратарей нельзя брать сумму игроков');
const partial = JSON.parse(JSON.stringify(players));
partial[5].rows[2][3] = '-';
assert.deepEqual(minutes([...log, ...partial]), [13, 29], 'пропуск в графе Штр не равен нулю');
const missing = JSON.parse(JSON.stringify(players));
missing[4].rows.pop();
assert.deepEqual(minutes([...log, ...missing]), [13, 29], 'без Щербакова сумма гостей 29 совпадает с лентой случайно');
assert.deepEqual(minutes([...log, ...players, players[2]]), [13, 29], 'дублирование таблицы игроков');
assert.deepEqual(minutes([...log, ...log]), [13, 29], 'дублирование таблицы событий');

const total = value => ({ cap: 'Командные показатели', rows: [['Штр'], ['Всего'], [value]] });
assert.deepEqual(minutes([...log, total('15'), total('31')]), [15, 31]);
assert.deepEqual(minutes([...log, total('15'), total('')]), [13, 29]);
assert.deepEqual(minutes([total('0'), total('0')]), [0, 0]);
assert.deepEqual(minutes([incident('home', []), incident('visitor', [])]), [0, 0]);
assert.deepEqual(minutes([]), [null, null]);

// 18 и 23 декабря КХЛ включила по одному нулевому эпизоду в число нарушений.
const kazan = incident('home', [['19:40',63,2],['33:48',33,0],['34:59',58,5],['37:46',92,2],['48:47',63,2]]);
kazan.rows[2][3] = 'Задержка соперника клюшкой';
const guests = incident('visitor', [['17:36',88,2],['19:23',29,2],['26:37',0,2],['30:03',55,5],['48:47',10,2],['57:08',24,2]]);
guests.rows[3][1] = 'Командный штраф';
assert.deepEqual(minutes([kazan,guests]), [11,15]);
const tractor = incident('visitor', [['24:51',13,2],['48:46',2,2],['56:27',20,0],['57:51',97,2]]);
tractor.rows[3][3] = 'Бросок клюшки';
assert.deepEqual(minutes([tractor]), [null,6]);
for (const missing of [1,2,3]) {
  const incomplete = structuredClone(tractor);
  incomplete.rows[3][missing] = '';
  assert.deepEqual(minutes([incomplete]), [null,null]);
}
assert.deepEqual(minutes([{...tractor,rows:tractor.rows.slice(0,-1)}]), [null,null]);

// В сохранённом протоколе 26.11 есть штраф вратаря и два командных.
for (const [day, expected] of [[10, [10, 14]], [12, [4, 6]], [26, [8, 8]]]) {
  const raw = require('./fixtures/khl-2026-11-' + day + '.json');
  const tables = raw.tables.map(t => ({ ...t, cap: t.ctx[0] }));
  const game = compact(day, { title: raw.title, tables });
  assert.deepEqual(game.pim, expected);
  if (day !== 26) continue;
  assert.deepEqual(check(game), []);
  const g = compact(day, { title: raw.title, tables: tables.filter(t => !t.cls.includes('penalties-visitor')) });
  assert.deepEqual(g.pim, [8, null]);
  assert.match(check(g).join(' '), /штрафных минут/, 'не записывать в кэш неполный результат');
  const html = write('const LGM={};', { [day]: game }, game.d);
  const archive = JSON.parse(html.slice('const LGM='.length, -1));
  assert.deepEqual(['hpim', 'apim'].map(k => archive.g[0][archive.c.indexOf(k)]), expected);
}
console.log('✓ Штрафы КХЛ: дерби 16.12, неполные данные и три сохранённых протокола');

// Нижнекамск, 23.12. В HTML нет подтверждения минут гостей. У КХЛ явно 4:0.
async function missingMinutes(){
  const { confirmMinutes } = require('./league_games');
  const g = { id: 902384, d: '2026-12-23', h: 'Нефтехимик', a: 'Салават Юлаев', s: [2,1], pim: [4,null] };
  const card = { id: 3001695, khl_id: g.id, outer_stage_id: 1436, start_at: 1798043400000,
    team_a: { id: 36, name: g.h }, team_b: { id: 32, name: g.a }, game_state_key: 'finished', score: '2:1' };
  const players = Array.from({length: 22}, (_,i) => ({shirt_number: i+1, match_stats:[{id:'pim',val:0}]}));
  const event = { ...card, team_a: { ...card.team_a, pim: 4, players: players.map((p,i)=>({...p,match_stats:[{id:'pim',val:i<2?2:0}]})) }, team_b: { ...card.team_b, pim: 0, players },
    violations: [1055,2077].map(time => ({time, penalty_time: 2, violator: { team_id: 36 }})) };
  const schedule = async d => { assert.equal(d, g.d); return [{event: card}]; };
  const details = async id => { assert.equal(id, card.id); return {event}; };
  assert.deepEqual(await confirmMinutes(g, schedule, details), [4,0]);
  assert.deepEqual(await confirmMinutes({...g,pim:[null,0]}, schedule, details), [4,0]);
  assert.deepEqual(await confirmMinutes({...g,pim:[null,null]}, schedule, details), [4,0]);
  assert.deepEqual(g.pim, [4,null]);
  const skip = async () => assert.fail('Лишний запрос КХЛ');
  assert.deepEqual(await confirmMinutes({...g, pim: [4,0]}, skip, skip), [4,0]);
  assert.deepEqual(await confirmMinutes(g, async () => [{event: card},{event: card}], skip), g.pim);
  for(const change of [{id: 1}, {khl_id: 2}, {score: '1:2'}, {outer_stage_id: 1437},
      {start_at: card.start_at + 86400000}, {game_state_key: 'in_progress'}, {team_a: event.team_b},
      {team_b: {...event.team_b, name: 'Трактор'}}, {team_a: {...event.team_a, pim: 6}},
      {team_b: {...event.team_b, players: []}},
      {team_b: {...event.team_b, players: players.map(()=>players[0])}},
      {team_b: {...event.team_b, players: [...players.slice(1), {shirt_number:1,match_stats:[{id:'pim',val:2}]}]}},
      {violations: []}, {violations: [...event.violations, {penalty_time:2, violator:{team_id:32}}]},
      ...[null,undefined,'',false,-1,2].map(pim=>({team_b: {...event.team_b, pim}}))]) {
    assert.deepEqual(await confirmMinutes(g, schedule, async () => ({event: {...event,...change}})), g.pim);
  }
  console.log('✓ Явный ноль КХЛ, чужая игра и неполные данные');
}
missingMinutes().catch(e=>{console.error(e);process.exitCode=1});

// Один и тот же штатный разбор до и после публикации повтора. Эти часы искусственные.
async function autoReplays(){
  const {sync,estimate,sample}=require('./replay_sync.cjs'),{checkAuto}=require('../qa/replay-audit.cjs');
  const present=require('node:vm').runInNewContext('('+sample+')',{
    setTimeout,clearTimeout,performance,document:{createElement:()=>({
      getContext:()=>({drawImage(){},getImageData:()=>({data:new Uint8Array(832*468*4)})}),
      toDataURL:()=>'data:image/jpeg;base64,AA=='
    })}
  });
  const times=[3.341,3.403,3.4031,3.400,3.443,18];
  const captured=await present({
    duration:20,currentTime:0,videoWidth:832,buffered:{length:0},pause(){},cancelVideoFrameCallback(){},
    requestVideoFrameCallback(cb){queueMicrotask(()=>cb(0,{mediaTime:times.shift()}))}
  },{seconds:20,vision:true});
  assert.deepEqual(Array.from(captured.frames,([ms])=>ms),[3341,3403,3443]);
  const from=(d,id)=>{
    const f=require('./fixtures/khl-2026-11-'+d+'.json');
    const tables=f.tables.map(t=>({...t,cap:t.ctx[0]}));
    const g=compact(id,{title:f.title,tables});
    const goals=tables.find(t=>t.cap==='Заброшенные шайбы').rows;
    const data=JSON.parse(write('const LGM={};',{[id]:g},g.d).slice(10,-1)).replays[g.d];
    assert.deepEqual(checkAuto(g,data,goals),{measured:0,clips:0,total:g.gl.length});
    return g;
  };
  const away=from(10,1),game=from(26,902308);
  assert.equal(away.ice[0].mine,false);
  assert.equal(away.ice[0].onIce[1][61],'Хоружев');
  assert.equal(game.ice.length,7);
  assert.deepEqual(game.ice[0].goalies,[[35],[31]]);
  assert.equal(game.ice[0].onIce[1][97],'Галиев');
  assert.equal(game.ice.at(-1).clock,3704);
  const card={id:1,khl_id:game.id,game_state_key:'finished',score:game.s.join(':'),outer_stage_id:1436,
    team_a:{id:1,name:game.h},team_b:{id:2,name:game.a},start_at:Date.parse(game.d+'T19:00:00+05:00')};
  const goals=game.ice.map(r=>({author:{team_id:r.mine?1:2,name:r.author,shirt_number:r.number},time:r.clock,
    period:Math.ceil(r.clock/1200),score:r.score}));
  const event={...card,goals};
  let calls=0;
  const opts={season:1436,calendar:async()=>[{event:card}],details:async()=>({event}),nm:s=>s,
    measure:async()=>{calls++;return {at:10.5,basis:'clock'}}};
  await sync(game,opts);
  assert.equal(calls,0);
  for(const [i,g] of goals.entries()){
    const path='//api-video.khl.ru/iframe/feed/start/free_test/q'+(i+1)+'/abc/123';
    g.quote={id:i+1,match_id:game.id,free:true,start_ts:1010,finish_ts:72000,
      iframe_url:path,iframe_code:'<iframe src="'+path+'?lang=ru"></iframe>'};
  }
  goals.reverse();
  await sync(game,opts);await sync(game,opts);
  assert.equal(calls,7);
  const delayed=structuredClone(game);
  delete delayed.ice[0].clip.at;
  let retries=0;
  await sync(delayed,{...opts,measure:async()=>++retries===1?undefined:{at:9.5,basis:'cut'}});
  assert.equal(retries,2);
  assert.equal(delayed.ice[0].clip.at,9.5);
  assert.equal(delayed.ice[1].clip.at,10.5);
  assert(!JSON.stringify(game.ice).includes('iframe'));
  const data=JSON.parse(write('const LGM={};',{g:game},game.d).slice(10,-1)).replays[game.d];
  assert.equal(checkAuto(game,data).measured,7);
  const {pack,align}=require('./replay_motion.cjs');
  const test=structuredClone(game);
  const row=test.ice[0],people=[[0,35],[1,31],[1,0]];
  const frames=Array.from({length:20},(_,i)=>[9900+i*40,[[1,304-i,178],[2,604+i,295],[0,470,200+i]]]);
  assert(!pack({people,frames:frames.map(([t,pts])=>[t,[...pts,pts[0]]])},row));
  assert(!pack({people:[[0,0],[1,31],[1,31]],frames:frames.map(([t,pts])=>[t,[...pts,[3,611,244]]])},row));
  const motion=pack({people,frames},row);
  assert(motion&&motion.dots===20);
  const wide={people,frames:frames.concat([[12700,[]],[13300,[]]])};
  assert(!align(wide,row,{at:12.6,basis:'clock'}));
  const trimmed=align(wide,row,{at:12.6,basis:'cut'});
  assert.equal(trimmed.at,10.06);
  assert.deepEqual(trimmed.motion,motion);
  wide.frames.push([13400,[[1,200,200]]]);
  assert(!align(wide,row,{at:12.6,basis:'cut'}));
  let observed=0;
  const update={...opts,vision:true,measure:async(c,r)=>{
    observed++;
    if(r===row)return {at:10.5,basis:'clock',motion};
    throw Error('player offline')
  }};
  await sync(test,update);
  assert.equal(observed,7);
  assert.equal(test.ice[1].clip.at,10.5);
  const page=write('const LGM={};',{g:test},test.d);
  assert(!page.includes(motion.data));
  assert.equal(checkAuto(test,JSON.parse(page.slice(10,-1)).replays[test.d]).measured,7);
  await sync(test,update);
  assert.equal(observed,13,'готовая запись не обрабатывается повторно');
  goals.at(-1).quote.finish_ts++;
  await sync(test,{...update,measure:async()=>{throw Error('new cut')}});
  assert(!row.clip.motion&&!row.clip.at);
  goals.at(-1).quote.finish_ts--;
  goals[0].quote.start_ts++;
  goals[1].quote.free=false;
  goals[2].time++;
  goals[3].author.shirt_number++;
  goals[4].quote.match_id++;
  goals[5].quote.iframe_url='https://invalid.example/';
  await sync(game,opts);
  assert.equal(calls,8);
  assert.deepEqual(game.ice.map(r=>!!r.clip),[true,false,false,false,false,false,true]);
  const frame=t=>({t,tick:t<=11&&Number.isInteger(t)?22:0,change:t===13?83:15,light:t>=13?100:186});
  const dataPoints=Array.from({length:75},(_,i)=>frame(i/5));
  assert.equal(estimate({data:dataPoints}).basis,'clock');
  assert.equal(estimate({data:dataPoints.map(p=>({...p,tick:0}))}).basis,'cut');
  assert.equal(estimate({data:[]}),undefined);
  // Минск, 26.11, 2:2. Циферблат замер, затем сменилась графика без резкой склейки.
  const pause=Array.from({length:85},(_,i)=>{
    const t=i/5;
    return {t,tick:t===14.4?61:t===15.8?86:t<=10&&Number.isInteger(t)?30:0,light:165,change:20};
  });
  assert.deepEqual(estimate({data:pause}),{at:10,basis:'clock'});
}
autoReplays().catch(e=>{console.error(e);process.exitCode=1});
