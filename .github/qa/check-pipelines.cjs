// node .github/qa/check-pipelines.cjs — YAML и порядок сборщиков, без запуска задач и сетевых запросов.
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const path = require('node:path');
const cwd = path.join(__dirname, '..', 'workflows');
const ids = ['league', 'match', 'khl-protocols', 'myscore', 'score', 'razbor', 'so', 'check'];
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
console.log('Проверены YAML, синтаксис Bash и связи восьми задач. Задачи не запускались.');
