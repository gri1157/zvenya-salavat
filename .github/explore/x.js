// разведка 6: сборщик календарей по-настоящему; season.json (и CAL, если поменялся) — коммитом в эту же ветку
const { execFileSync: run } = require('child_process');
let code = 0;
try { run('node', ['.github/data/season_build.js', 'index.html'], { stdio: 'inherit' }) } catch (e) { code = 1 }
const st = run('git', ['status', '--porcelain']).toString(); console.log('изменения:\n' + st);
if (/season\.json|index\.html/.test(st)) {
  run('git', ['config', 'user.name', 'Claude']); run('git', ['config', 'user.email', 'noreply@anthropic.com']);
  run('git', ['add', '.github/server/season.json', 'index.html']);
  run('git', ['commit', '-qm', 'Календарь сезона КХЛ, ВХЛ, МХЛ: первая загрузка с сайтов лиг']);
  run('git', ['push', '-q', 'origin', 'HEAD:claude/project-thread-7lb1fg'], { stdio: 'inherit' });
  console.log('запушено');
}
console.log('код сборщика', code);
