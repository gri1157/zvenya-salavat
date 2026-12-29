"""Проверка сборщика матча без сети: три сохранённых протокола khl.ru (дома в овертайме, в гостях с буллитами,
дома с двумя вратарями) заново разбираются и должны дать те же записи GAMES и AH, что уже есть в приложении.
Запуск: python3 .github/data/test_add_game.py index.html"""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import add_game as A

h = open(sys.argv[1] if len(sys.argv) > 1 else 'index.html', encoding='utf-8').read()
GAMES, gs, ge = A.const(h, 'GAMES'); AH, _, _ = A.const(h, 'AH')
bad = 0
for D in ['2026-11-10', '2026-11-12', '2026-11-26']:
    raw = json.load(open(os.path.join(os.path.dirname(__file__), 'fixtures', 'khl-%s.json' % D), encoding='utf-8'))
    x = h[:gs] + A.jdump([g for g in GAMES if g['d'] < D]) + h[ge:]
    _, a1, a2 = A.const(x, 'AH'); x = x[:a1] + A.jdump([a for a in AH if a[0] < D]) + x[a2:]
    out, summary, notes = A.build(x, raw, D, '2026-11-28')
    ng = [g for g in A.const(out, 'GAMES')[0] if g['d'] == D][0]; og = [g for g in GAMES if g['d'] == D][0]
    na = [a for a in A.const(out, 'AH')[0] if a[0] == D][0]; oa = [a for a in AH if a[0] == D][0]
    ng['dr'] = sorted(ng['dr']); og = dict(og, dr=sorted(og['dr']))
    # время на льду khl.ru иногда уточняет задним числом — допускаем расхождение до 2 минут
    tm = lambda a: (a[:4], [(r[0], r[2], r[3]) for r in sorted(a[4])], [r[1] for r in sorted(a[4])])
    (n1, n2, n3), (o1, o2, o3) = tm(na), tm(oa)
    ok = ng == og and n1 == o1 and n2 == o2 and all(abs(a - b) <= 120 for a, b in zip(n3, o3))
    bad += not ok
    print(('ок  ' if ok else 'НЕТ ') + summary)
    if not ok:
        for k in og:
            if og[k] != ng.get(k): print('   ', k, og[k], '→', ng.get(k))
# новичок: незнакомый номер в протоколе — строка добавляется в конец RAW, матч вносится
D = '2026-11-26'
raw = json.load(open(os.path.join(os.path.dirname(__file__), 'fixtures', 'khl-%s.json' % D), encoding='utf-8'))
for t in raw['tables']:
    for r in t['rows']:
        if r and r[0] == 'Кузьмин Глеб': r[0], r[1] = 'Тестов Пётр И.', '99'
x = h[:gs] + A.jdump([g for g in GAMES if g['d'] < D]) + h[ge:]
_, a1, a2 = A.const(x, 'AH'); x = x[:a1] + A.jdump([a for a in AH if a[0] < D]) + x[a2:]
out, summary, notes = A.build(x, raw, D, '2026-11-28')
R = A.const(out, 'RAW')[0]
ok = R[-1][:4] == [99, 'Пётр Тестов', 'F', R[-1][3]] and any('Пётр Тестов' in n for n in notes) and len(R) - 1 in [g for g in A.const(out, 'GAMES')[0] if g['d'] == D][0]['dr']
bad += not ok
print(('ок  ' if ok else 'НЕТ ') + 'новичок №99 добавлен в состав и в матч')
# «-» вместо времени на льду: у одного игрока с пустой строкой — 0:00 и матч вносится; у трёх — протокол не готов
import copy
D = '2026-11-26'
base = json.load(open(os.path.join(os.path.dirname(__file__), 'fixtures', 'khl-%s.json' % D), encoding='utf-8'))
x = h[:gs] + A.jdump([g for g in GAMES if g['d'] < D]) + h[ge:]
_, a1, a2 = A.const(x, 'AH'); x = x[:a1] + A.jdump([a for a in AH if a[0] < D]) + x[a2:]
def dash(n):
    raw = copy.deepcopy(base); k = 0
    for t in raw['tables']:
        if not (t['rows'] and t['rows'][0][:2] == ['Игрок', '№'] and 'ВП/И' in t['rows'][0]): continue
        hd = t['rows'][0]; c = {q: hd.index(q) for q in hd}
        for r in t['rows'][1:]:
            if k < n and r[c['И']] == '1' and (r[c['Ш']] or '0') == '0' and (r[c['А']] or '0') == '0' and (r[c['Штр']] or '0') == '0':
                for q in ('Ш', 'А', '+/-', 'Штр', 'БВ', 'Вбр', 'ВВбр', 'СПр', 'БлБ'): r[c[q]] = '0'
                r[c['ВП/И']] = '-'; k += 1
    return raw
try:
    out, summary, notes = A.build(x, dash(1), D, '2026-11-28'); ok = any('записан 0:00' in q for q in notes)
except A.Bad as e:
    ok = False; print('   ', e)
bad += not ok; print(('ок  ' if ok else 'НЕТ ') + 'один «-» во времени на льду — 0:00, матч вносится')
try:
    A.build(x, dash(6), D, '2026-11-28'); ok = False
except A.Bad:
    ok = True
raw = dash(0)
for tb in raw['tables']:
    if tb['rows'] and tb['rows'][0][:2] == ['Игрок', '№'] and 'ВП/И' in tb['rows'][0]:
        hd = tb['rows'][0]; c = {q: hd.index(q) for q in hd}
        r = [r for r in tb['rows'][1:] if r[c['И']] == '1'][0]; r[c['ВП/И']] = '-'; break
try:
    out, summary, notes = A.build(x, raw, D, '2026-11-28')
    missing = [s[0] for s in A.const(out, 'AH')[0][-1][4] if s[1] is None]
    ok2 = len(missing) == 1 and missing == A.const(out, 'TOI_BAD')[0].get(D)
except A.Bad as e:
    ok2 = False; print('   ', e)
bad += not ok2; print(('ок  ' if ok2 else 'НЕТ ') + '«-» у игравшего — пропуск с отметкой, матч вносится')
bad += not ok; print(('ок  ' if ok else 'НЕТ ') + 'много «-» во времени на льду — протокол не готов, ничего не пишется')
# запасной путь: матч по MyScore (буллиты 10.11, овертайм 26.11) даёт тот же счёт, исход, состав и голы, что протокол khl.ru
import myscore_to_khl as M
import myscore_check

# 26.12 MyScore опубликовал таблицу полевых без колонки +/-. Сверяем остальные данные.
D = '2026-11-26'
m = json.load(open(os.path.join(os.path.dirname(__file__), 'fixtures', 'myscore-%s.json' % D), encoding='utf-8'))
sk = next(t for t in m['tables'] if t['head'][0] == 'ИГРОК')
row = next(r for r in sk['rows'] if 'САЛ' in r)
pm = sk['head'].index('+/-')
row[pm] = '+9'
assert any('плюс-минус' in w for w in myscore_check.check(h, {D: m}, days=0)[D]['warn'])
sk['head'].pop(pm)
for r in sk['rows']:
    r.pop(pm)
row[sk['head'].index('БР')] = '99'
m['sc'][0] += 1
report = myscore_check.check(h, {D: m}, days=0)[D]
assert any(w.startswith('счёт:') for w in report['crit'])
assert any('броски' in w for w in report['warn'])
assert sum('нет колонки +/-' in w for w in report['warn']) == 1
assert not any('плюс-минус' in w for w in report['warn'])
print('ок  MyScore без +/-: счёт и броски сверены, пропуск не заменяется нулём')

for D, game_id in [('2026-11-10', 902245), ('2026-11-12', 902252)]:
    # Публичные матчи с 20 полевыми. Как 23.12, у троих есть броски, но нет времени.
    doc = h[:gs] + A.jdump([g for g in GAMES if g['d'] < D]) + h[ge:]
    _, start, end = A.const(doc, 'AH')
    doc = doc[:start] + A.jdump([a for a in AH if a[0] < D]) + doc[end:]
    source = json.load(open(os.path.join(os.path.dirname(__file__), 'fixtures', 'khl-%s.json' % D), encoding='utf-8'))
    source['id'] = game_id
    home = next(g['h'] for g in GAMES if g['d'] == D)
    cut = []
    for role in ('Защитники', 'Нападающие'):
        board = [t['rows'] for t in source['tables'] if t['ctx'][:1] == [role]][1-home]
        head = board[0]
        for r in board[1:]:
            if len(cut) < 3 and r[2] == '1' and (r[head.index('БВ')] or '0').isdigit() and int(r[head.index('БВ')] or '0') > 0:
                r[head.index('ВП/И')] = '-'
                cut.append(r)
    assert len(cut) == 3
    early = A.dt.datetime.fromisoformat(D + 'T23:00:00+05:00')
    late = early + A.dt.timedelta(hours=13)
    for invalid, stamp in [(source, early), (dict(source, id=game_id+1), late), (dict(source, src='myscore'), late)]:
        try:
            A.build(doc, invalid, D, '2026-11-13', now=stamp)
        except A.Bad:
            continue
        raise AssertionError('преждевременное или неподтверждённое добавление')
    result, _, _ = A.build(doc, source, D, '2026-11-13', now=late)
    roster = A.const(result, 'AH')[0][-1][4]
    flags = A.const(result, 'TOI_BAD')[0][D]
    assert len(roster) == 20 and len(flags) == 3 and flags == sorted(r[0] for r in roster if r[1] is None)
    assert all(A.const(result, 'RAW')[0][i][8] == A.const(doc, 'RAW')[0][i][8] for i in flags)
    try:
        A.build(result, source, D, '2026-11-13', now=late)
    except A.Bad:
        pass
    else:
        raise AssertionError('повтор игры')
    print('ок  КХЛ %s — 20 игроков, три пропуска времени, повтор отклонён' % D)
for D in ['2026-11-10', '2026-11-26']:
    m = json.load(open(os.path.join(os.path.dirname(__file__), 'fixtures', 'myscore-%s.json' % D), encoding='utf-8'))
    if D == '2026-11-10':
        official = json.load(open(os.path.join(os.path.dirname(__file__), 'fixtures', 'khl-%s.json' % D), encoding='utf-8'))
        shorter = copy.deepcopy(m)
        rows = next(t['rows'] for t in shorter['tables'] if t['head'][0].upper() == 'ИГРОК')
        rows.remove(next(r for r in rows if 'САЛ' in r))
        try:
            M.convert(h, shorter, D, official)
        except A.Bad as err:
            assert 'отсутствуют игравшие' in str(err)
        else:
            raise AssertionError('в MyScore пропущен игрок КХЛ')
    og = [g for g in GAMES if g['d'] == D][0]
    x = h[:gs] + A.jdump([g for g in GAMES if g['d'] < D]) + h[ge:]
    _, a1, a2 = A.const(x, 'AH'); x = x[:a1] + A.jdump([a for a in AH if a[0] < D]) + x[a2:]
    CAL, c1, c2 = A.const(x, 'CAL')
    if not any(c[0] == D for c in CAL): x = x[:c1] + A.jdump(sorted(CAL + [[D, '19:00', og['o'], og['h']]])) + x[c2:]
    if D == '2026-11-10':
        import complete_roster as C
        official['id'] = 902245
        incomplete = A.build(x, M.convert(x, shorter, D), D, D)[0]
        fixed = C.complete(incomplete, x, shorter, official, D)
        assert len(A.const(incomplete, 'GAMES')[0][-1]['dr']) == 19
        assert len(A.const(fixed, 'GAMES')[0][-1]['dr']) == 20
        assert fixed == C.complete(fixed, x, shorter, official, D)
        changed, lo, hi = A.const(incomplete, 'SE')
        changed[next(iter(changed))][1] += 1
        edited = incomplete[:lo] + A.jdump(changed) + incomplete[hi:]
        assert edited == C.complete(edited, x, shorter, official, D)
        print('ок  дополнение состава MyScore данными КХЛ, повтор и защита от перезаписи правок')
    try:
        out, summary, notes = A.build(x, M.convert(x, m, D), D, '2026-11-28')
        ng = [g for g in A.const(out, 'GAMES')[0] if g['d'] == D][0]
        ok = all(ng[k] == og[k] for k in ('gf', 'ga', 'r', 'x', 'gk')) and sorted(ng['dr']) == sorted(og['dr']) and sorted(map(tuple, ng['g'])) == sorted(map(tuple, og['g']))
    except A.Bad as e:
        ok = False; print('   ', e)
    bad += not ok; print(('ок  ' if ok else 'НЕТ ') + 'MyScore → протокол %s: счёт, исход, состав и голы как у khl.ru' % D)
    if D == '2026-11-26':
        # 23.12.2026, КХЛ 902384. Вариант имени №81 проверяем в строке игрока, голе и передаче.
        def renamed(name):
            return json.loads(A.jdump(m).replace('Маджо М.', name))

        variant = renamed('Маджио М.')
        assert variant != m and M.convert(x, variant, D) == M.convert(x, m, D)
        roster, lo, hi = A.const(x, 'RAW')
        def with_roster(rows):
            return x[:lo] + A.jdump(rows) + x[hi:]

        conflict = with_roster(roster + [[98, 'Мэттью Маджио', 'F']])
        wrong_number = with_roster([[98, *r[1:]] if r[0] == 81 else r for r in roster])
        same_number = with_roster(roster + [[81, 'Другой Игрок', 'F']])
        updated = x.replace('Мэттью Маджо', 'Мэттью Маджио')
        assert M.convert(updated, variant, D) == M.convert(updated, m, D)
        duplicate = renamed('Маджио М.')
        rows = next(t['rows'] for t in duplicate['tables'] if t['head'] and t['head'][0].upper() == 'ИГРОК')
        rows.append(['Маджо М.'] + next(r[1:] for r in rows if r[0] == 'Маджио М.'))
        for page, data in [(x, renamed('Маджио А.')), (x, renamed('Маджио')), (conflict, variant),
                           (wrong_number, variant), (same_number, variant),
                           (x.replace('Мэттью Маджо', 'Михаил Маджо'), variant), (x, duplicate)]:
            try:
                M.convert(page, data, D)
            except A.Bad:
                continue
            raise AssertionError('MyScore принял неоднозначную запись №81')
        print('ок  MyScore распознаёт №81 и отклоняет дубли и неоднозначные данные')
# буллиты, а графа «В» у вратарей ещё пустая (так было 04.12): победителя даёт строка победного буллита на 65:00
import copy as _c
D = '2026-11-10'
raw = json.load(open(os.path.join(os.path.dirname(__file__), 'fixtures', 'khl-%s.json' % D), encoding='utf-8'))
for t in raw['tables']:
    if t['ctx'] and t['ctx'][0] == 'Вратари' and t['rows'] and 'В' in t['rows'][0]:
        k = t['rows'][0].index('В')
        for r in t['rows'][1:]: r[k] = '0'
x = h[:gs] + A.jdump([g for g in GAMES if g['d'] < D]) + h[ge:]
_, a1, a2 = A.const(x, 'AH'); x = x[:a1] + A.jdump([a for a in AH if a[0] < D]) + x[a2:]
og = [g for g in GAMES if g['d'] == D][0]
ng = [g for g in A.const(A.build(x, raw, D, '2026-11-28')[0], 'GAMES')[0] if g['d'] == D][0]
ok = (ng['gf'], ng['ga'], ng['r'], ng['x']) == (og['gf'], og['ga'], og['r'], og['x'])
bad += not ok; print(('ок  ' if ok else 'НЕТ ') + 'буллиты при пустой графе «В» у вратарей: итог %d:%d %s' % (ng['gf'], ng['ga'], ng['x']))
# серия буллитов: кто бил, кто забил, итог серии — в const SOS (10.11, проигрыш 1:2); ручной записи в SOS до сборки нет
D = '2026-11-10'
raw = json.load(open(os.path.join(os.path.dirname(__file__), 'fixtures', 'khl-%s.json' % D), encoding='utf-8'))
x = h[:gs] + A.jdump([g for g in GAMES if g['d'] < D]) + h[ge:]
_, a1, a2 = A.const(x, 'AH'); x = x[:a1] + A.jdump([a for a in AH if a[0] < D]) + x[a2:]
SO0, s1, s2 = A.const(x, 'SOS'); x = x[:s1] + A.jdump({k: v for k, v in SO0.items() if k < D}) + x[s2:]
rec = A.const(A.build(x, raw, D, '2026-11-28')[0], 'SOS')[0].get(D) or {}
sc = [(r[0], r[1], r[3]) for r in rec.get('r', []) if r[3]]
ok = rec.get('s') == [1, 2] and len(rec['r']) == 14 and [q[1] for q in sc] == ['Тянулин Артур', 'Ремпал Шелдон', 'Белозёров Андрей Ал.'] and [q[0] for q in sc] == [0, 1, 0] and rec == SO0.get(D)
bad += not ok; print(('ок  ' if ok else 'НЕТ ') + 'серия буллитов 10.11: 14 бросков, забили Тянулин, Ремпал и Белозёров, серия 1:2')
# дописать серию уже внесённого матча (так вносится 04.12, который собрали до появления SOS)
SOe, e1, e2 = A.const(h, 'SOS')
h_no = h[:e1] + A.jdump({k: v for k, v in SOe.items() if k != D}) + h[e2:]
out2, rec2 = A.so_only(h_no, raw, D)
ok = A.const(out2, 'SOS')[0].get(D) == SOe.get(D) == rec2
try:
    A.so_only(h_no, raw, '2026-11-12')   # этот матч закончился не буллитами
    ok = False
except A.Bad:
    pass
bad += not ok; print(('ок  ' if ok else 'НЕТ ') + 'серия уже внесённого матча дописывается (--so), чужой матч без буллитов отклоняется')
# вратарь сыграл — снимается и его отметка в GINJ («в Торосе», травма)
D = '2026-11-26'
raw = json.load(open(os.path.join(os.path.dirname(__file__), 'fixtures', 'khl-%s.json' % D), encoding='utf-8'))
x = h[:gs] + A.jdump([g for g in GAMES if g['d'] < D]) + h[ge:]
_, a1, a2 = A.const(x, 'AH'); x = x[:a1] + A.jdump([a for a in AH if a[0] < D]) + x[a2:]
import farm_moves as F
GK = sorted(F.goalies(h))
_, g1, g2 = A.const(x, 'GINJ'); x = x[:g1] + A.jdump({n: ['в Торосе', 'проверка'] for n in GK}) + x[g2:]
_, r1, r2 = A.const(x, 'RET')
x = x[:r1] + A.jdump({n: ['2026-12-01', 'оценка'] for n in GK}) + x[r2:]
out, summary, notes = A.build(x, raw, D, '2026-11-28')
left = A.const(out, 'GINJ')[0]
ok = set(A.const(out, 'RET')[0]) == set(left) and 0 < len(left) < len(GK) and any('вратари сыграли' in n for n in notes)
bad += not ok; print(('ок  ' if ok else 'НЕТ ') + 'вратари, сыгравшие 26.11, убраны из GINJ; остальные (%d из %d) на месте' % (len(left), len(GK)))
# farm_moves: кого сервер видел в составе «Тороса» — «в Торосе» у «Салавата»; уже отмеченных и чужих не трогает
INJ0 = A.const(h, 'INJ')[0]; GINJ0 = A.const(h, 'GINJ')[0]
sk = [r[1] for r in A.const(h, 'RAW')[0] if r[1] and r[1] not in INJ0 and r[1] not in GK][0]
gk = [n for n in GK if n not in GINJ0][0]
fs = [{'name': sk, 'd': '2026-12-11', 'o': 'Динамо СПб'}, {'name': gk, 'd': '2026-12-11', 'o': 'Динамо СПб'}, {'name': 'Нет Такого', 'd': '2026-12-11', 'o': 'Динамо СПб'}]
ok = F.apply(h, fs)[1] == []
bad += not ok; print(('ок  ' if ok else 'НЕТ ') + 'сверку не перезаписывает устаревшая заявка фарма')
# Воспроизводим состояние до этой заявки для положительного сценария.
_, i1, i2 = F.const(h, 'ROSTER_AS_OF')
early = h[:i1] + '"2026-12-10"' + h[i2:]
_, i1, i2 = F.const(early, 'AH')
early = early[:i1] + A.jdump([a for a in AH if a[0] < '2026-12-11']) + early[i2:]
out, done = F.apply(early, fs)
I2, G2 = A.const(out, 'INJ')[0], A.const(out, 'GINJ')[0]
ok = (I2.get(sk) == ['в Торосе', 'в составе «Тороса» на матч 11.12 (онлайн-трансляция ВХЛ)'] and G2.get(gk, [''])[0] == 'в Торосе'
      and gk not in I2 and len(done) == 2 and 'Нет Такого' not in out and F.apply(out, fs)[1] == []
      and {k: v for k, v in I2.items() if k != sk} == INJ0)
bad += not ok; print(('ок  ' if ok else 'НЕТ ') + 'farm_moves: %s и вратарь %s — «в Торосе», повторно ничего не меняет' % (sk, gk))
# farm_moves, «Толпар»: «в Толпаре», в том числе вместо «в Торосе»
out3, done3 = F.apply(out, [{'name': sk, 'd': '2026-12-13', 'o': 'МХК Молот'}], 'tolpar')
ok = A.const(out3, 'INJ')[0].get(sk) == ['в Толпаре', 'в составе «Толпара» на матч 13.12 (текстовая трансляция МХЛ)'] and len(done3) == 1 and F.apply(out3, [{'name': sk, 'd': '2026-12-13', 'o': 'МХК Молот'}], 'tolpar')[1] == []
bad += not ok; print(('ок  ' if ok else 'НЕТ ') + 'farm_moves: заявка «Толпара» — %s «в Толпаре»' % sk)
# заявка с картинки канала клуба (src "tg") — так и написано в пояснении
ok = F.note({'d': '2026-12-11', 'o': 'Динамо СПб', 'src': 'tg'}) == 'в составе «Тороса» на матч 11.12 (картинка состава в канале клуба)'
bad += not ok; print(('ок  ' if ok else 'НЕТ ') + 'farm_moves: заявка с картинки канала — источник в пояснении')
print('ВСЁ В ПОРЯДКЕ' if not bad else 'ЕСТЬ ОШИБКИ'); sys.exit(1 if bad else 0)
