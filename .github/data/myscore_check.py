"""Сверка приложения с MyScore: счёт, авторы голов и передач «Салавата», состав и цифры игроков (время на льду, броски, плюс-минус).
Данные MyScore собирает .github/data/myscore.js в .github/data/myscore.json; приложение — index.html (GAMES, AH, RAW, TOI_BAD).
Несовпадение счёта или авторов голов — ошибка (запуск краснеет, владельцу приходит сообщение бота); остальное — предупреждения.
Запуск: python3 .github/data/myscore_check.py index.html [--days N] (по умолчанию сверяются матчи за последние 7 дней)."""
import json, os, sys, re, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
import add_game as A

US = 'Салават Юлаев'
norm = lambda s: s.lower().replace('ё', 'е').strip()
TR = dict(zip('абвгдезийклмнопрстуфцы', 'abvgdeziyklmnoprstufcy'), ё='e', ж='zh', х='kh', ч='ch', ш='sh', щ='sch', ъ='', ь='', э='e', ю='yu', я='ya')
lat = lambda s: ''.join(TR.get(ch, ch) for ch in norm(s)).replace('kh', 'h').replace('y', 'i').replace('j', 'i')
sur_ms = lambda s: norm(re.sub(r'\s+[А-ЯЁA-Z][а-яёa-z\-]{0,3}\.$', '', s.strip()).split()[0]) if s.strip() else ''
sec = lambda t: (lambda a, b: int(a) * 60 + int(b))(*t.split(':')) if re.match(r'^\d+:\d\d$', t or '') else None
num = lambda v: 0 if v in ('-', '', None) else int(v)


def check(h, ms, days=7, today=None):
    GAMES, _, _ = A.const(h, 'GAMES'); AH, _, _ = A.const(h, 'AH'); RAW, _, _ = A.const(h, 'RAW')
    try:
        BAD, _, _ = A.const(h, 'TOI_BAD')
    except A.Bad:
        BAD = {}
    today = today or (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=5)).date()
    since = (today - dt.timedelta(days=days)).isoformat() if days else '0000'
    ahby = {a[0]: a for a in AH}
    sur_raw = {i: norm(r[1].split()[-1]) for i, r in enumerate(RAW)}
    by_sur = {}
    for i, s in sur_raw.items():
        by_sur.setdefault(s, []).append(i)
    out = {}
    for g in GAMES:
        d = g['d']
        if d < since or d not in ms:
            continue
        m = ms[d]; crit, warn = [], []
        side = 'h' if m.get('home') == US else 'a' if m.get('away') == US else None
        if not side:
            out[d] = {'crit': ['на MyScore не найден «Салават» среди команд матча'], 'warn': []}; continue
        sc = m.get('sc') or []
        if len(sc) == 2:
            gf, ga = (sc[0], sc[1]) if side == 'h' else (sc[1], sc[0])
            if (gf, ga) != (g['gf'], g['ga']):
                crit.append('счёт: в приложении %d:%d, на MyScore %d:%d' % (g['gf'], g['ga'], gf, ga))
        # голы «Салавата»: автор и передачи
        app_goals = sorted((sur_raw.get(e[2], '?'), tuple(sorted(sur_raw[i] for i in (e[3], e[4]) if i is not None and i >= 0))) for e in g['g'] if e[0])
        ms_goals = sorted((sur_ms(x['p']), tuple(sorted(sur_ms(a) for a in x['a']))) for x in m.get('inc', []) if x.get('score') and x['side'] == side and x['p'])
        a_sc, m_sc = sorted(x[0] for x in app_goals), sorted(x[0] for x in ms_goals)
        if a_sc != m_sc:
            crit.append('авторы голов: в приложении %s, на MyScore %s' % (', '.join(a_sc) or '—', ', '.join(m_sc) or '—'))
        elif app_goals != ms_goals:
            warn.append('передачи: в приложении %s, на MyScore %s' % ('; '.join('%s (%s)' % (s, ', '.join(a)) for s, a in app_goals), '; '.join('%s (%s)' % (s, ', '.join(a)) for s, a in ms_goals)))
        # игроки
        sk = next((t for t in m.get('tables', []) if t['head'] and t['head'][0].upper() == 'ИГРОК'), None)
        if sk:
            H = [x.upper() for x in sk['head']]; c = {k: H.index(k) for k in H}
            if '+/-' not in c:
                warn.append('На MyScore нет колонки +/-, показатель не сверялся')
            ours = [r for r in sk['rows'] if len(r) == len(H) and r[c['КОМАНДА']] == 'САЛ']
            ah = ahby.get(d); ahp = {r[0]: r for r in (ah[4] if ah and ah[4] else [])}
            bad = BAD.get(d); seen = set()
            for r in ours:
                s = sur_ms(r[0]); ids = by_sur.get(s, [])
                if not ids and re.match(r'^[A-Za-z]', s):  # MyScore иногда пишет фамилию латиницей: Shaikhlislamov
                    ids = [i for i, x in sur_raw.items() if lat(x)[:6] == lat(s)[:6]]
                ids = [i for i in ids if i in g['dr']] or ids
                if len(ids) != 1:
                    warn.append('%s: нет такого игрока в составе приложения' % r[0]); continue
                i = ids[0]; seen.add(i)
                if i not in g['dr']:
                    warn.append('%s: на MyScore играл, в приложении нет в составе на матч' % r[0])
                a = ahp.get(i)
                if not a:
                    continue
                t = sec(r[c['ВР']]); toi_bad = bad == 'all' or (isinstance(bad, list) and i in bad)
                # MyScore не считает время овертайма: в матчах с ОТ допускаем до 5 минут разницы
                if t is not None and not toi_bad and abs(t - a[1]) > (300 if g.get('x') == 'ОТ' else 60):
                    warn.append('%s: время на льду %s, на MyScore %s' % (RAW[i][1], A.mmss(a[1]), r[c['ВР']]))
                if num(r[c['БР']]) != a[3]:
                    warn.append('%s: броски %d, на MyScore %d' % (RAW[i][1], a[3], num(r[c['БР']])))
                if '+/-' in c and num(r[c['+/-']]) != a[2]:
                    warn.append('%s: плюс-минус %+d, на MyScore %+d' % (RAW[i][1], a[2], num(r[c['+/-']])))
            miss = [RAW[i][1] for i in g['dr'] if i not in seen]
            if ours and miss:
                warn.append('нет в статистике MyScore: ' + ', '.join(miss))
        out[d] = {'crit': crit, 'warn': warn}
    return out


def main():
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    h = open(a[0] if a else 'index.html', encoding='utf-8').read()
    days = int(sys.argv[sys.argv.index('--days') + 1]) if '--days' in sys.argv else 7
    f = os.path.join(os.path.dirname(__file__), 'myscore.json')
    ms = json.load(open(f, encoding='utf-8')) if os.path.exists(f) else {}
    res = check(h, ms, days)
    bad = 0
    for d, r in sorted(res.items()):
        print('%s: %s' % (d, 'НЕ СХОДИТСЯ' if r['crit'] else 'есть расхождения' if r['warn'] else 'сходится'))
        for x in r['crit']: print('  ✗', x)
        for x in r['warn']: print('  •', x)
        bad += bool(r['crit'])
    if not res:
        print('сверять нечего: за последние %d дней матчей с данными MyScore нет' % days)
    if '--msi' in sys.argv:
        msi = {}
        for d, m in sorted(ms.items()):
            att = re.sub(r'\D', '', m.get('att') or '')
            msi[d] = [int(att) if att else None, m.get('arena') or None, m.get('ref') or None]
        _, st, en = A.const(h, 'MSI')
        new = h[:st] + A.jdump(msi) + h[en:]
        if new != h:
            open(a[0] if a else 'index.html', 'w', encoding='utf-8').write(new); print('MSI обновлён: %d матчей' % len(msi))
    json.dump(res, open(os.path.join(os.path.dirname(__file__), 'myscore-check.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
