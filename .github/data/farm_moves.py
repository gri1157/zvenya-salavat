"""Игроки «Салавата» в заявке «Тороса» / «Толпара» → отметка «в Торосе» / «в Толпаре» в составе «Салавата»
(INJ для полевых, GINJ для вратарей).
Запуск: python3 .github/data/farm_moves.py index.html [https://сервер | ответ.json] [--dry]
Источник — /api/public/teams сервера, поля toros.from_sal и tolpar.from_sal: кого сервер увидел в заявке на матч
(онлайн-трансляция ВХЛ, текстовая трансляция МХЛ или картинка состава в канале клуба — src "tg") и кто с тех пор не играл за «Салават». Только добавляет и обновляет отметки, ничего не удаляет:
когда игрок снова сыграет за «Салават», его отметку уберёт add_game.py.
Сервер не отвечает — ничего не меняет и выходит с кодом 0 (статистика фарм-клубов важнее)."""
import json, re, sys, urllib.request

# команда → (отметка, родительный падеж, источник заявки)
FARM = {'toros': ('в Торосе', '«Тороса»', 'онлайн-трансляция ВХЛ'), 'tolpar': ('в Толпаре', '«Толпара»', 'текстовая трансляция МХЛ')}
MARK = FARM['toros'][0]


def jdump(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':'))


def const(h, name):
    i = h.find('const %s=' % name)
    if i < 0: raise SystemExit('нет константы ' + name)
    st = i + len('const %s=' % name)
    v, end = json.JSONDecoder().raw_decode(h, st)
    return v, st, end


def goalies(h):
    """Имена вратарей из const G=[{n:..,name:"…",…}] (объекты JS, не JSON)."""
    i = h.find('const G=[')
    j = h.find('\nconst ', i + 1)
    return set(re.findall(r'\bname:"([^"]+)"', h[i:j])) if i >= 0 else set()


def note(x, key='toros'):
    y, m, d = x['d'].split('-')
    return 'в составе %s на матч %d.%d (%s)' % (FARM[key][1], int(d), int(m), 'картинка состава в канале клуба' if x.get('src') == 'tg' else FARM[key][2])


def latest_moves(teams):
    """На игрока оставляем одну заявку. При равной дате берём первую, как tmFromSal."""
    latest = {}
    for key in FARM:
        for row in ((teams or {}).get(key) or {}).get('from_sal') or []:
            name, day = row.get('name'), row.get('d')
            if not name or not isinstance(day, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day):
                continue
            if name not in latest or day > latest[name][1]['d']:
                latest[name] = (key, row)
    by_team = {key: [] for key in FARM}
    for key, row in latest.values():
        by_team[key].append(row)
    return by_team


def apply(h, from_sal, key='toros'):
    """Новый текст index.html и список изменений (from_sal — заявка команды key)."""
    mark = FARM[key][0]
    rows = const(h, 'RAW')[0]
    raw = {r[1] for r in rows if r[1]}
    # Старый ответ сервера не отменяет свежую сверку или возвращение с игровым временем.
    checked = const(h, 'ROSTER_AS_OF')[0] if 'const ROSTER_AS_OF=' in h else ''
    last = {}
    for day, _, _, keepers, skaters, *_ in const(h, 'AH')[0]:
        if day >= checked:
            for name, sec, *_ in list(keepers) + [(rows[i][1], t) for i, t, *_ in skaters]:
                if sec and sec > 0:
                    last[name] = max(day, last.get(name, ''))
    gk = goalies(h)
    done = []
    for c, names in (('INJ', raw - gk), ('GINJ', gk)):
        m, st, end = const(h, c)
        ch = False
        for x in from_sal:
            n = x.get('name')
            day = x.get('d') or ''
            if (n not in names or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day)
                    or day < checked or day <= last.get(n, '') or (m.get(n) or [''])[0] in (mark, 'не в команде')):
                continue
            m[n] = [mark, note(x, key)]
            ch = True
            done.append('%s: %s — %s' % (c, n, m[n][1]))
        if ch:
            h = h[:st] + jdump(m) + h[end:]
    return h, done


def main():
    a = [x for x in sys.argv[1:] if x != '--dry']
    path, src = a[0], (a[1] if len(a) > 1 else open('.github/server/host.txt').read().strip())
    try:
        if src.startswith('http'):
            with urllib.request.urlopen(src.rstrip('/') + '/api/public/teams', timeout=30) as r:
                j = json.loads(r.read())
        else:
            j = json.load(open(src, encoding='utf-8'))
    except Exception as e:
        print('сервер не ответил (%s) — отметки «в Торосе» не трогаю' % e)
        return
    h = open(path, encoding='utf-8').read()
    out, done = h, []
    for key, fs in latest_moves(j).items():
        out, dn = apply(out, fs, key)
        done += dn
        if not dn:
            print('новых игроков «Салавата» в заявке %s нет (после сверки: %d)' % (FARM[key][1], len(fs)))
    if done:
        print('\n'.join(done))
    if done and '--dry' not in sys.argv:
        open(path, 'w', encoding='utf-8').write(out)


if __name__ == '__main__':
    main()
