// Только локальные ответы. Время повторов учитывается без ожидания.
const assert = require('node:assert/strict');
const { collect, SECTIONS } = require('./league_build');

async function test(failures, permanent) {
  const visits = [], pauses = [];
  let opened = 0, closed = 0;
  const chromium = {async launch() {
    opened++;
    return {
      async close() { closed++; },
      async newPage() {
        return {
          async route() {},
          async goto(url, options) {
            assert.equal(options.waitUntil, 'commit');
            visits.push(url);
            const status = failures[0];
            if (status === 'timeout') {
              failures.shift();
              throw Object.assign(new Error('page.goto timeout'), {name:'TimeoutError'});
            }
            if (typeof status === 'number') failures.shift();
            return {ok:()=>typeof status!=='number', status:()=>status};
          },
          async waitForFunction(read) {
            const count = failures.shift() === 'partial' ? 21 : 22;
            const cells = (...values) => ({children:values.map(textContent=>({textContent}))});
            const clubs = Array.from({length:count}, (_,i)=>cells('Клуб '+i,'','40'));
            const table = {querySelectorAll:()=>[cells('Клуб','И'), ...clubs]};
            const data = require('node:vm').runInNewContext('('+read+')()', {document:{querySelectorAll:()=>[table]}});
            if (!data) throw new Error('table timeout');
            return {jsonValue:async()=>data};
          },
        };
      },
    };
  }};
  const task = collect({chromium, sleep:async ms=>pauses.push(ms)});
  if (permanent) await assert.rejects(task, permanent);
  else {
    const sections = await task;
    assert.deepEqual(Object.keys(sections), SECTIONS);
    for (const t of Object.values(sections)) assert.equal(t.rows.length,22);
  }
  assert.equal(closed,opened);
  assert.equal(opened,pauses.length+1);
  return {visits, pauses};
}

(async()=>{
  const {visits,pauses}=await test([null,'timeout',503,'partial']);
  assert.deepEqual(pauses,[3000,12000,30000]);
  assert.equal(visits.length,SECTIONS.length+3);
  assert.equal(new Set(visits.slice(1,5)).size,1);
  assert.equal(visits.filter(s=>s===visits[0]).length,1);
  assert.equal((await test(['timeout','timeout','timeout','timeout'],/standings.*4/)).visits.length,4);
  assert.equal((await test([403],/HTTP 403/)).visits.length,1);
  assert.equal((await test([429])).visits.length,SECTIONS.length+1);
  console.log('OK KHL section retry, incomplete table, permanent error, browser cleanup');
})().catch(e=>{console.error(e);process.exitCode=1});
