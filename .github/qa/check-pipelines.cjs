// node .github/qa/check-pipelines.cjs — YAML и порядок сборщиков, без запуска задач и сетевых запросов.
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const path = require('node:path');
const cwd = path.join(__dirname, '..', 'workflows');
const ids = ['gate', 'league', 'match', 'khl-protocols', 'myscore', 'score', 'razbor', 'so', 'check'];
const parse = `import json, sys, yaml
print(json.dumps({k: yaml.load(open(k + '.yml', encoding='utf8'), Loader=yaml.BaseLoader)
                  for k in sys.argv[1:]}))`;
let parsed;
for (const python of ['python3', '/usr/bin/python3']) {
  parsed = spawnSync(python, ['-B', '-c', parse, ...ids], { cwd, encoding: 'utf8' });
  if (!parsed.error && !parsed.stderr.includes("No module named 'yaml'")) break;
}
assert.equal(parsed.status, 0, parsed.stderr || 'Нужен Python 3 с PyYAML');
const files = JSON.parse(parsed.stdout);
const scripts = {};
for (const [id, file] of Object.entries(files)) {
  const steps = Object.values(file.jobs).flatMap(job => job.steps);
  scripts[id] = steps.map(s => s.run).filter(Boolean).join('\n');
  for (const step of steps.filter(s => s.run)) {
    const input = step.run.replace(/\$\{\{.*?\}\}/g, 'value');
    const check = spawnSync('bash', ['-n'], { input, encoding: 'utf8' });
    assert.equal(check.status, 0, id + ' ' + step.name + ' ' + check.stderr);
  }
}
function follows(id, parent) {
  const trigger = files[id].on.workflow_run;
  assert.ok(trigger.workflows.includes(files[parent].name), id + ' после ' + parent);
  assert.deepEqual(trigger.types, ['completed']);
  if (id !== 'check') {
    assert.deepEqual(trigger.branches, ['main']);
    const job = Object.values(files[id].jobs)[0];
    assert.equal(job.steps.find(s => s.uses?.startsWith('actions/checkout@')).with.ref, 'main');
  }
}
const { plan, dispatch } = files.gate.jobs;
assert.equal(plan.needs, 'gate');
assert.equal(dispatch.needs, 'plan');
for (const job of [plan, dispatch]) {
  assert.match(job.if, /github.event_name == 'schedule'/);
  assert.match(job.if, /github.ref == 'refs\/heads\/main'/);
}
assert.deepEqual(plan.permissions, { contents: 'read', actions: 'read' });
assert.deepEqual(plan.outputs, { jobs: '${{ steps.plan.outputs.jobs }}' });
assert.deepEqual(plan.steps[0].with, { ref: 'main', 'persist-credentials': 'false' });
assert.equal(plan.steps.at(-1).env, undefined);
assert.match(scripts.gate, /actions\/runs\?branch=main&per_page=100[\s\S]+postgame_recovery\.cjs/);
assert.deepEqual(dispatch.permissions, { actions: 'write' });
assert.equal(dispatch.steps.length, 1);
assert.equal(dispatch.steps[0].uses, undefined);
assert.match(dispatch.if, /needs.plan.outputs.jobs != '\[\]'/);
assert.equal(dispatch.steps[0].env.JOBS, '${{ needs.plan.outputs.jobs }}');
assert.match(files.league.jobs.league.steps[0].with.ref, /github.ref == 'refs\/heads\/main' && 'main' \|\| github.sha/);
// Исполняем только фильтр разрешённых задач, без команды обращения к GitHub.
const command = dispatch.steps[0].run;
assert.match(command, /gh api --method POST "repos\/\$GITHUB_REPOSITORY\/actions\/workflows\/\$job\.yml\/dispatches" -f ref=main/);
const filter = command.match(/jq -es '([^']+)' <<< "\$JOBS"/)[1];
function allowed(input) {
  return spawnSync('jq', ['-es', filter], { input, encoding: 'utf8' }).status === 0;
}
for (const task of ['league','match','khl-protocols','score','razbor']) {
  assert.ok(allowed(JSON.stringify([task])), task);
  assert.ok('workflow_dispatch' in files[task].on);
}
for (const jobs of [[], ['khl-protocols','score'], ['razbor','score']]) assert.ok(allowed(JSON.stringify(jobs)));
for (const jobs of [['other'], ['../league'], ['match','league'], ['score','score'], ['score\nleague'], [1]]) {
  assert.ok(!allowed(JSON.stringify(jobs)));
}
assert.ok(!allowed('["other"] ["match"]'));
follows('match', 'league');
for (const child of ['khl-protocols', 'myscore', 'score']) follows(child, 'match');
follows('score', 'khl-protocols');
assert.ok(files.score.on.schedule.some(s => s.cron === '20 7,10 * * *'), 'Резерв очков в 15:20 Уфы');
follows('razbor', 'so');
for (const id of ['match', 'khl-protocols', 'score', 'razbor']) follows('check', id);
assert.doesNotMatch(scripts.league, /razbor_export/);
for (const [id, update] of [['match', 'add_game.py'], ['khl-protocols', 'kp_update.py']]) {
  const s = scripts[id];
  const positions = [update, 'qa/check.js', 'data/razbor_export.js', 'git add index.html .github/data/razbor.json .github/data/alerts.json', 'git commit'].map(t => s.indexOf(t));
  assert.ok(positions.every((v, i) => v >= 0 && (!i || v > positions[i-1])), id + ' порядок записи');
  assert.match(s, /git restore --worktree -- \.github\/data\/razbor.json \.github\/data\/alerts.json/);
  assert.doesNotMatch(s, /qa\/score\.js|\/api\/public\/seal/);
}
for (const id of ['score', 'razbor']) {
  assert.ok(files[id].on.schedule.length);
  assert.match(files[id].jobs[id].if, /workflow_run\.conclusion == 'success'/);
}
assert.match(scripts.score, /qa\/score\.js index\.html[\s\S]+git add \.github\/data\/results.json/);
console.log('Проверены YAML, синтаксис Bash и связи девяти задач. Задачи не запускались.');

// Сводка работает с независимыми итогами протоколов. При прежних цифрах время последней игры могло измениться.
const {checkedSeason} = require('../data/farm_build.js');
const proof = {'артем набиев': [11, 1, 1, '2026-12-20', 'ЦСК ВВС', 0, 0, '13:46']};
const season = [['Артём Набиев', 11, 1, 1, 2]];
assert.deepEqual(checkedSeason(season, () => proof), proof);
assert.throws(() => checkedSeason(season, () => { throw Error('нет протокола') }), /нет протокола/);
assert.throws(() => checkedSeason([['Артём Набиев', 12, 1, 1, 2]], () => proof), /расходятся/);
assert.throws(() => checkedSeason([['Артём Набиев', 11, 1, 1, 0]], () => proof), /Некорректная/);
assert.throws(() => checkedSeason(season.concat(season), () => proof), /Некорректная/);
const farm = spawnSync('python3', ['-B', path.join(__dirname, '../data/test_farm_protocols.py')], {encoding: 'utf8'});
assert.equal(farm.status, 0, farm.stderr);
