// node .github/qa/check-pipelines.cjs — YAML и порядок сборщиков, без запуска задач и сетевых запросов.
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const path = require('node:path');
const cwd = path.join(__dirname, '..', 'workflows');
const ids = ['gate', 'league', 'match', 'khl-protocols', 'myscore', 'score', 'razbor', 'so', 'check', 'postgame-audit', 'replay-audit', 'season', 'season-watch', 'season-morning', 'season-preview', 'table', 'botcheck'];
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
  const steps = Object.values(file.jobs).flatMap(job => job.steps || []);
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
const calendar = files.season, preview = files['season-preview'];
follows('check','season');
assert.deepEqual(calendar.on.schedule.map(x=>x.cron), ['30 3 * * *','30 11 * * *']);
assert.ok('workflow_dispatch' in calendar.on);
assert.deepEqual(calendar.on.push.branches,['main']);
assert.deepEqual(calendar.on.push.paths,['.github/data/season_build.js','.github/workflows/season.yml']);
assert.equal(calendar.jobs.season.if, "github.ref == 'refs/heads/main'");
assert.match(scripts.season,/node \.github\/data\/test_season\.js/);
assert.match(scripts.season,/SEASON_FAIL=1/);
assert.ok(calendar.jobs.season.steps.some(s=>s.if==="env.SEASON_FAIL == '1'" && s.run.includes('exit 1')));
assert.deepEqual(Object.keys(preview.on),['pull_request']);
assert.ok(calendar.on.push.paths.every(p=>preview.on.pull_request.paths.includes(p)));
assert.deepEqual(preview.permissions,{contents:'read'});
assert.equal(preview.jobs.preview.steps[0].with['persist-credentials'],'false');
assert.match(scripts['season-preview'],/season_build\.js index\.html --dry\s+git diff --exit-code HEAD/);
const morning = files['season-morning'];
assert.deepEqual(Object.keys(morning.on).sort(), ['schedule','workflow_run']);
assert.deepEqual(morning.on.schedule, [{cron:'13 0 * * *'}]);
assert.deepEqual(morning.on.workflow_run, {workflows:[files.table.name], types:['completed'], branches:['main']});
assert.deepEqual(morning.concurrency, {group:'season-morning','cancel-in-progress':'false'});
assert.deepEqual(morning.permissions, {});
const {clock, start} = morning.jobs;
assert.match(clock.if,/github.ref == 'refs\/heads\/main'.*github.run_attempt == 1/);
assert.match(clock.if,/workflow_run.event == 'schedule'.*workflow_run.run_attempt == 1/);
assert.match(clock.if,/head_repository.full_name == github.repository/);
assert.equal(clock.permissions, undefined);
assert.equal(start.needs,'clock');
assert.match(start.if,/needs.clock.outputs.slot != '' && github.run_attempt == 1/);
assert.deepEqual(start.permissions, {actions:'write'});
assert.equal(start.steps[0].env.SLOT, '${{ needs.clock.outputs.slot }}');
assert.equal(clock.outputs.slot, '${{ steps.clock.outputs.slot }}');
for (const job of [clock,start]) {
  assert.equal(job.steps.length,1);
  assert.equal(job.steps[0].env.TZ, 'Asia/Yekaterinburg');
  assert.ok(!job.steps[0].uses);
}
assert.doesNotMatch(scripts['season-morning'],/telegram|checkout|git push|rerun|recovery_slot/i);
assert.equal(calendar.on.workflow_dispatch.inputs.morning_slot.type,'string');
assert.match(calendar['run-name'],/Утренний календарь/);
const watch = files['season-watch'];
assert.deepEqual(watch.on.schedule, [{cron:'35 4,12 * * *'}]);
assert.deepEqual(watch.on.workflow_run, {workflows:[files.gate.name,files.league.name,'Торос и Толпар'], types:['completed'], branches:['main']});
assert.deepEqual(watch.on.push.paths, ['.github/workflows/season-watch.yml','.github/data/season_recovery.py']);
assert.deepEqual(watch.concurrency, {group:'season-watch','cancel-in-progress':'false'});
const {plan: monitor, recover} = watch.jobs;
assert.deepEqual(monitor.permissions, {actions:'read',contents:'read'});
assert.equal(monitor.steps[0].with['persist-credentials'], 'false');
assert.equal(monitor.steps[1].env.MODE, 'watch');
assert.match(monitor.if,/workflow_run.event == 'schedule'/);
assert.equal(recover.needs,'plan');
assert.match(recover.if,/needs.plan.outputs.slot != '' && github.run_attempt == 1/);
assert.deepEqual(recover.permissions, {actions:'write'});
assert.equal(recover.steps.length,1);
assert.match(recover.steps[0].run,/workflows\/season\.yml[\s\S]*-X POST.*dispatches.*ref=main.*recovery_slot/);
assert.equal(scripts['season-watch'].match(/-X POST/g).length,1);
assert.doesNotMatch(scripts['season-watch'],/telegram|git push|rerun/i);
assert.equal(calendar.on.workflow_dispatch.inputs.recovery_slot.type,'string');
assert.match(calendar['run-name'],/Резерв календаря/);
assert.deepEqual(calendar.concurrency, {group:'league','cancel-in-progress':'false'});
const seasonSteps = calendar.jobs.season.steps;
assert.equal(seasonSteps[1].env.MODE,'collect');
assert.match(seasonSteps[1].if,/schedule.*recovery_slot.*morning_slot/);
assert.equal(seasonSteps[1].env.MORNING_SLOT, '${{ inputs.morning_slot }}');
assert.equal(seasonSteps[1].env.RECOVERY_SLOT, '${{ inputs.recovery_slot }}');
assert.equal(seasonSteps[1]['continue-on-error'], undefined);
assert.match(seasonSteps[2].if,/steps.window.outcome == 'success'.*steps.window.outputs.slot == ''/);
assert.match(seasonSteps[2].run,/SKIP=1/);
for (const step of seasonSteps.slice(3,-1)) assert.equal(step.if, "env.SKIP != '1'");
const { plan } = files.gate.jobs;
assert.equal(plan.needs, 'gate');
const trigger = files.gate.on;
assert.deepEqual(trigger.schedule, [{cron: '10 */3 * * *'}]);
assert.deepEqual(trigger.push.branches, ['main']);
assert.deepEqual(trigger.push.paths.slice().sort(), [
  '.github/workflows/gate.yml', '.github/data/postgame_recovery.cjs', '.github/data/league_games.js',
  '.github/data/match_fetch.js', '.github/data/add_game.py', '.github/data/myscore_to_khl.py',
  '.github/data/khl_calendar.cjs', '.github/khl/khl_protocols.js', '.github/khl/kp_update.py',
  '.github/data/complete_roster.py', '.github/khl/khl-browser.js'
].sort());
assert.ok(!trigger.workflow_run && !trigger.pull_request);
assert.match(plan.if, /github\.event_name == 'push'/);
assert.match(plan.if, /github\.run_attempt == 1/);
assert.doesNotMatch(plan.if, /workflow_dispatch/);
assert.equal(files.gate.concurrency['cancel-in-progress'], 'false');
for (const job of [plan]) {
  assert.match(job.if, /github.event_name == 'schedule'/);
  assert.match(job.if, /github.ref == 'refs\/heads\/main'/);
}
assert.deepEqual(plan.permissions, { contents: 'read', actions: 'read' });
assert.deepEqual(plan.outputs, { jobs: '${{ steps.plan.outputs.jobs }}' });
assert.deepEqual(plan.steps[0].with, { ref: 'main', 'persist-credentials': 'false' });
assert.equal(plan.steps.at(-1).env, undefined);
assert.match(scripts.gate, /actions\/runs\?branch=main&per_page=100[\s\S]+postgame_recovery\.cjs/);
assert.doesNotMatch(scripts.gate, /dispatches/);
assert.ok(files.check.on.workflow_run.workflows.includes(files.gate.name));
assert.match(scripts['khl-protocols'], /khl_protocols\.js[\s\S]*complete_roster\.py[\s\S]*kp_update\.py[\s\S]*diff-report\.py[\s\S]*check\.js/);
const { chain } = require('../data/postgame_recovery.cjs');
const stages = ['league','match','khl-protocols','score'];
for (const [i, task] of stages.entries()) assert.deepEqual(chain([task]), stages.slice(i));
for (const task of [...stages,'razbor']) {
  const call = files.gate.jobs[task];
  const prev = stages[stages.indexOf(task)-1];
  assert.deepEqual(call.needs, prev ? ['plan', prev] : 'plan');
  assert.equal(call.uses, './.github/workflows/' + task + '.yml');
  assert.ok(call.if.includes("contains(fromJSON(needs.plan.outputs.jobs), '" + task + "')"));
  assert.ok(call.if.includes("!cancelled() && !failure() && needs.plan.result == 'success'"));
  if (prev) assert.ok(call.if.includes("(needs." + prev + ".result == 'skipped' || needs." + prev + ".result == 'success')"));
  assert.ok('workflow_call' in files[task].on && 'workflow_dispatch' in files[task].on);
}
for (const jobs of [[], ['razbor'], ['khl-protocols','score'], ['razbor','score']]) assert.deepEqual(chain(jobs), jobs);
for (const jobs of [['other'], ['../league'], ['match','league'], ['score','score'], ['score\nleague'], [1], ['other','match']]) {
  assert.throws(() => chain(jobs));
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
assert.match(scripts.match, /myscore_to_khl\.py index\.html .*myscore-khl-\$d\.json \/tmp\/match\/khl-\$d\.json/);
assert.match(scripts.score, /qa\/score\.js index\.html[\s\S]+git add \.github\/data\/results.json/);
const audit = files['postgame-audit'];
for (const parent of ['score', 'razbor', 'gate']) follows('postgame-audit', parent);
assert.deepEqual(audit.permissions, { contents: 'read', actions: 'read' });
assert.equal(audit.jobs.audit.steps[0].with['persist-credentials'], 'false');
assert.ok(audit.on.schedule.some(s => s.cron === '47 5,7,9,10,12,15 * * *'));
assert.ok(!audit.on.workflow_dispatch && !audit.on.pull_request);
assert.match(scripts['postgame-audit'], /postgame-audit\.cjs --plan[\s\S]*postgame-audit\.cjs "/);
const auditPlan = audit.jobs.audit.steps.find(s => s.id === 'plan');
assert.match(auditPlan.env.RELEASE, /workflow_run.name != 'Привратник данных'/);
assert.match(auditPlan.run, /gate\.yml\/runs\?branch=main&event=push&head_sha=\$RELEASE/);
assert.match(auditPlan.run, /run_attempt == 1 and .*in_progress.*queued.*pending/);
assert.match(audit.concurrency.group, /Привратник данных.*'push'.*'postgame-audit-release'.*'postgame-audit'/);
assert.equal(audit.concurrency['cancel-in-progress'], 'false');
assert.ok(Number(audit.jobs.audit['timeout-minutes']) >= 15);
assert.doesNotMatch(scripts['postgame-audit'], /git push|dispatches|qa\/score\.js|telegram/i);
const bot = audit.jobs.bot;
assert.equal(bot.needs, 'audit');
assert.equal(bot.uses, './.github/workflows/botcheck.yml');
assert.match(bot.if, /needs.audit.outputs.due == 'true'/);
assert.match(bot.if, /workflow_run.name == 'Привратник данных'/);
assert.match(bot.if, /workflow_run.event == 'push'/);
assert.ok('workflow_call' in files.botcheck.on);
assert.deepEqual(files.botcheck.on.push, {branches: ['main'], paths: ['.github/server/botcheck.py']});
assert.deepEqual(files.botcheck.on.schedule, [{cron: '7,37 * * * *'}]);
assert.deepEqual(files.botcheck.permissions, {contents: 'read'});
assert.equal(files.botcheck.jobs.check.steps[0].with['persist-credentials'], 'false');
assert.match(scripts.botcheck, /server\/botcheck\.py/);
assert.doesNotMatch(scripts.botcheck, /dispatches|git push/);
const ci = files.check;
const prior = ci.jobs.prior;
assert.match(prior.if,/github.event_name == 'workflow_run' && github.event.workflow_run.conclusion == 'success'/);
assert.match(prior.if,/github.ref == 'refs\/heads\/main' && github.run_attempt == 1/);
assert.deepEqual(prior.permissions, {contents:'read', actions:'read'});
assert.equal(prior.steps[0].with.ref, '$' + '{{ github.sha }}');
assert.equal(prior.steps[0].with['persist-credentials'], 'false');
assert.equal(prior.steps[0].with['sparse-checkout'], '.github/qa/prior_check.py');
assert.equal(prior.steps[1].run, 'python3 -IB .github/qa/prior_check.py');
assert.equal(prior.outputs.existing, '$' + '{{ steps.history.outputs.existing }}');
assert.equal(ci.jobs.check.needs, 'prior');
assert.match(ci.jobs.check.name, /needs.prior.outputs.existing == 'true'.*&& 'Без повторной проверки' \|\| 'Автопроверка'/);
assert.match(ci.jobs.check.if, /^!cancelled\(\) && \(github.event_name != 'workflow_run' \|\| github.event.workflow_run.conclusion == 'success'\) && needs.prior.outputs.existing != 'true'$/);
assert.ok(ci.jobs.check.steps.some(s => s.name === 'Проверки по две без внешней сети'));
assert.ok(ci.jobs.check.steps.some(s => s.uses === 'actions/upload-artifact@v4' && s.with.name === 'screenshots' && s.with['if-no-files-found'] === 'error'));
const history = spawnSync('python3', ['-B', path.join(__dirname, 'test_prior_check.py')], {encoding:'utf8'});
assert.equal(history.status, 0, history.stderr);
assert.deepEqual(ci.on.push.branches, ['main']);
assert.ok(ci.on.push.paths.includes('index.html') && 'pull_request' in ci.on);
assert.equal(ci.permissions.contents, 'read');
assert.equal(ci.jobs.check.steps[0].with['persist-credentials'], 'false');
assert.match(scripts.check, /unshare --net[\s\S]+env -i[\s\S]+test_parallel\.py\s+exec python3 -B \.github\/qa\/parallel\.py/);
const checks = require('node:fs').readFileSync(path.join(__dirname, 'checks.tsv'), 'utf8')
  .trimEnd().split('\n').slice(1).map(line => line.split('\t').at(-1));
assert.ok(checks.includes('node .github/qa/test-postgame-audit.cjs'));
assert.ok(checks.includes('python3 .github/data/test_season_recovery.py'));
const replay=files['replay-audit'];
assert.deepEqual(replay.on.workflow_run.workflows,[files.match.name,files.razbor.name]);
assert.deepEqual(replay.on.workflow_run.branches,['main']);
assert.deepEqual(replay.on.workflow_run.types,['completed']);
assert.deepEqual(replay.permissions,{contents:'read'});
assert.equal(replay.jobs.replay.steps[0].with['persist-credentials'],'false');
assert.ok(replay.on.schedule.length);
assert.match(scripts['replay-audit'],/node .github\/qa\/replay-audit.cjs/);
assert.doesNotMatch(scripts['replay-audit'],/git push|dispatches|telegram/i);
assert.ok(checks.includes('node .claude/skills/zvenya-goal-replay/scripts/test-films.cjs index.html'));
console.log('Проверены YAML, синтаксис Bash и связи задач (' + ids.length + '). Задачи не запускались.');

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
