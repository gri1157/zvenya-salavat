// разведка 4: пробный прогон сборщика календарей без записи
require('child_process').execFileSync('node', ['.github/data/season_build.js', 'index.html', '--dry'], { stdio: 'inherit' });
// 2026-12-12T04:53:52Z
