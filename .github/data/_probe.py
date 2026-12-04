import json, sys, os
sys.path.insert(0, '.github/data')
import add_game as A, myscore_to_khl as M
h = open('index.html', encoding='utf-8').read()
GAMES, gs, ge = A.const(h, 'GAMES'); AH, _, _ = A.const(h, 'AH')
for D in sys.argv[1:]:
    f = '/tmp/ms-%s.json' % D
    if not os.path.exists(f): print(D, 'нет файла MyScore'); continue
    m = json.load(open(f, encoding='utf-8'))
    og = [g for g in GAMES if g['d'] == D][0]
    x = h[:gs] + A.jdump([g for g in GAMES if g['d'] < D]) + h[ge:]
    _, a1, a2 = A.const(x, 'AH'); x = x[:a1] + A.jdump([a for a in AH if a[0] < D]) + x[a2:]
    try:
        raw = M.convert(x, m, D)
        out, summary, notes = A.build(x, raw, D, '2026-12-04')
        ng = [g for g in A.const(out, 'GAMES')[0] if g['d'] == D][0]
        print(D, 'собрано:', summary)
        for k in og:
            if og[k] != ng.get(k): print('   разница', k, og[k], '→', ng.get(k))
    except A.Bad as e:
        print(D, 'НЕ СОБРАНО:', e)
