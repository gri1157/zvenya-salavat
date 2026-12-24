// Проверка без сети: какие матчи «Протоколы КХЛ» соберёт заново. Запуск: node .github/khl/test_todo.js
const { todo, thin } = require('./khl_protocols.js');
const row = (km, sh) => [0, 0, 0, 0, 0, 0, 0, sh, 0, 0, km, 0, 0, 0];
const mk = (rows) => Array.from({ length: 20 }, () => row(...rows));
const html = ['const GAMES=[{"d":"2026-11-26"},{"d":"2026-11-29"},{"d":"2026-12-01"}];',
  'const KP=' + JSON.stringify({ '2026-11-26': mk([3.5, 19]), '2026-11-29': mk([1, 6]) }) + ';'].join('\n');
let bad = 0;
const eq = (name, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) bad++; console.log(ok ? '✓' : '✗', name, ok ? '' : JSON.stringify(got) + ' ≠ ' + JSON.stringify(want)) };
eq('неполный протокол и матч без протокола', todo(html, '2026-12-01'), ['2026-12-01', '2026-11-29']);
eq('полный протокол не трогаем', thin(html, '2026-11-30').includes('2026-11-26'), false);
const html2 = ['const GAMES=[{"d":"2026-11-29"}];', 'const KP=' + JSON.stringify({ '2026-11-29': mk([2.4, 13]) }) + ';'].join('\n');  // 20 игроков: 48 км, 260 смен
eq('частично дополненный протокол (48 км, 260 смен) тоже перезабираем', thin(html2, '2026-12-01'), ['2026-11-29']);
const html3 = ['const GAMES=[{"d":"2026-11-29"}];', 'const KP=' + JSON.stringify({ '2026-11-29': mk([2.3, 15.7]) }) + ';'].join('\n');  // 46 км, 314 смен — как самый короткий полный матч
eq('самый короткий полный матч не трогаем', thin(html3, '2026-12-01'), []);
const pending = html3 + '\nconst AH=[["2026-11-29",31,24,[],[[0,null,1,2]]]];';
eq('нет времени игрока при полной сумме смен', thin(pending, '2026-12-01'), ['2026-11-29']);
eq('время восстановлено', thin(pending.replace('null','940'), '2026-12-01'), []);
eq('резерв пропустил игроков', thin(html3.replace('"2026-11-29"}', '"2026-11-29","dr":[1,2]}'), '2026-12-01'), ['2026-11-29']);
eq('старый неполный (больше 5 дней) не перезапрашиваем', thin(html, '2026-12-06'), []);
if (bad) process.exit(1);
console.log('ВСЁ В ПОРЯДКЕ');
